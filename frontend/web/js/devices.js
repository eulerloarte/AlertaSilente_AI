import {apiHeaders} from './auth.js';
import {liveStream, pollMs} from './kit.js';
// Cola de esta cuenta. Una conexión se confirma después de recibir una respuesta de la API.
export function connectCloud(store, {onState = () => {}, onSync = () => {}} = {}) {
  const request = new AbortController();
  let inFlight = null;
  let lastReport = '';
  const pending = () => store.extra('pending', []);
  const report = status => {
    const stamp = `${status}:${pending().length}:${store.extra('syncRejected', 0)}`;
    if (!request.signal.aborted && stamp !== lastReport) {
      lastReport = stamp;
      onState(status);
    }
    return status;
  };
  const idle = () => store.settings?.retentionDays === 0 ? 'paused' : 'idle';
  const check = async probe => {
    let synced = false;
    try {
      if (idle() === 'paused') return report('paused');
      report('syncing');
      if (probe && !pending().length) {
        const response = await fetch('/api/me', { credentials: 'same-origin', signal: request.signal });
        if (!response.ok) return report(response.status === 401 ? 'session' : 'error');
      }
      for (const event of pending()) {
        if (request.signal.aborted) return 'idle';
        if (idle() === 'paused') return report('paused');
        const response = await fetch('/api/events', { method: 'POST', headers: apiHeaders, credentials: 'same-origin',
          signal: request.signal, body: JSON.stringify(event) });
        if (request.signal.aborted) return 'idle';
        if (response.ok) synced = true;
        else if ([400, 413, 422].includes(response.status)) store.setExtra('syncRejected', store.extra('syncRejected', 0) + 1);
        else return report(response.status === 401 || response.status === 403 ? 'session' : 'error');
        store.setExtra('pending', pending().filter(item => item.eventId !== event.eventId));
      }
      return report('online');
    } catch {
      return report('error');
    } finally {
      if (synced && !request.signal.aborted) onSync();
    }
  };
  function flush(probe = false) {
    if (request.signal.aborted) return Promise.resolve('idle');
    if (!probe && !pending().length) return Promise.resolve('idle');
    if (!inFlight) inFlight = check(probe).finally(() => { inFlight = null; });
    return inFlight;
  }
  const resume = () => { void flush(); };
  const timer = setInterval(resume, pollMs);
  globalThis.addEventListener?.('online', resume);
  report(idle());
  resume();
  return {
    queue(event) {
      if (request.signal.aborted || idle() === 'paused') return;
      if (store.setExtra('pending', [...pending(), event]) === false) { report('storage'); return; }
      resume();
    },
    retry: () => flush(true),
    close() { request.abort(); clearInterval(timer); globalThis.removeEventListener?.('online', resume); },
  };
}
// Teléfono vinculado a la PC: canal en vivo con latido y reconexión automática + sondeo de respaldo cada 6 s.
export function connectDevices(store, onLive, {onState=()=>{}, extra={}}={}) {
  const device=localStorage.getItem('as.device.id') || crypto.randomUUID();
  localStorage.setItem('as.device.id',device);
  let active=true,busy=false;
  async function call(op, args={}) {
    const r=await fetch('/api/devices',{method:'POST',headers:apiHeaders,body:JSON.stringify({device,op,...args})});
    const data=await r.json(); if(!r.ok) throw new Error(data.error || 'PC no disponible.');return data;
  }
  async function tick() {
    if(busy || !active)return;
    busy=true;
    try{
      for(const event of store.extra('pending',[])){
        if(!active)return;
        const r=await fetch('/api/events',{method:'POST',headers:apiHeaders,body:JSON.stringify(event)});
        if(!r.ok)throw new Error('No se pudo sincronizar.');
        store.setExtra('pending',store.extra('pending',[]).filter(v=>v.eventId!==event.eventId));
      }
      const cursor=store.extra('cursor',null);
      const d=await call('poll',cursor===null?{}:{cursor});
      if(!active)return;
      store.setExtra('devices',d.devices);store.setExtra('receipts',d.viewed);
      for(const r of d.records){
        if(r.payload.source==='mobile' || store.events.some(e=>e.eventId===r.event))continue;
        const a={...r.payload,eventId:r.event,source:'pc',timestamp:r.ts*1000};
        if(store.extra('receive',true)){
          if(r.payload.source==='ticket' && Date.now()-a.timestamp<15000)onLive(a);
          else store.addEvent(a,0);
        }
      }
      store.setExtra('cursor',d.cursor);
    } finally {busy=false;}
  }
  const safeTick=()=>tick().catch(()=>{});
  const stream=liveStream('/api/stream',{
    alert:a=>{if(!active || !store.extra('receive',true))return;
      if(store.extra('liveSeen',[]).includes(a.eventId))return;
      store.setExtra('liveSeen',[a.eventId,...store.extra('liveSeen',[])].slice(0,250));
      onLive({...a,source:'pc'});},
    ...extra,
  },{onOpen:safeTick,onState});                       // al reconectar se piden los avisos que llegaron mientras tanto
  const timer=setInterval(safeTick,pollMs);safeTick();
  return {
    device,call,stream,
    queue(event){store.setExtra('pending',[...store.extra('pending',[]),event]);safeTick();},
    async configure(name,receive){await call('configure',{name,receive});store.setExtra('receive',receive);await tick();},
    async subscribe(){
      if(!('PushManager' in window) || !('serviceWorker' in navigator))throw new Error('Este navegador no admite Web Push.');
      if(await Notification.requestPermission()!=='granted')throw new Error('Permiso de notificaciones denegado.');
      const {key}=await call('pushKey');
      const reg=await navigator.serviceWorker.ready;
      let sub=await reg.pushManager.getSubscription();
      if(!sub)sub=await reg.pushManager.subscribe({userVisibleOnly:true,applicationServerKey:Uint8Array.from(atob(key.replace(/-/g,'+').replace(/_/g,'/')),c=>c.charCodeAt(0))});
      await call('subscribe',{subscription:sub.toJSON()});
    },
    async mutePush(){
      const reg=await navigator.serviceWorker?.getRegistration?.();
      const sub=await reg?.pushManager?.getSubscription?.();
      if(sub)await sub.unsubscribe();
      await call('mutePush');
    },
    async unlink(){await call('unlink');this.close();},
    close(){active=false;clearInterval(timer);stream.close();}
  };
}
