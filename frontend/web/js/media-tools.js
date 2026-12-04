const openMedia=()=>new Promise((resolve,reject)=>{
  const r=indexedDB.open('alertasilente-signs',1);
  r.onupgradeneeded=()=>r.result.createObjectStore('videos');
  r.onsuccess=()=>resolve(r.result);r.onerror=()=>reject(r.error);
});
async function media(user, op, value){
  const db=await openMedia();
  try{return await new Promise((res,rej)=>{let result;
    const tx=db.transaction('videos',op==='get'?'readonly':'readwrite'),s=tx.objectStore('videos');
    const request=op==='get'?s.get(user):op==='put'?s.put(value,user):s.delete(user);
    request.onsuccess=()=>{result=request.result;};tx.oncomplete=()=>res(result);tx.onerror=()=>rej(tx.error);
  });}finally{db.close();}
}
export const clearSigns=user=>media(user,'delete');
class Signs extends HTMLElement {
  connectedCallback(){
    this.innerHTML='<section class="card"><details><summary>Mis mensajes en lengua de señas</summary><p>Videos personales guardados solo en este dispositivo. Puedes grabar un mensaje o elegir un video.</p><label>Título <input maxlength="80"></label><input type="file" accept="video/*" capture="user"><button data-rec>Grabar con cámara</button><button data-end disabled>Terminar grabación</button><button data-save>Guardar video elegido</button><video data-preview playsinline muted hidden></video><p role="status"></p><div data-list></div></details></section>';
    this.urls=[];this.items=[];this.ready=false;const msg=t=>this.querySelector('[role=status]').textContent=t;
    this.load().catch(e=>msg(e.message));
    this.onclick=async e=>{const b=e.target;
      try{
        if(b.hasAttribute('data-rec')){
          if(this.stream || this.starting)return;this.starting=true;
          try{const stream=await navigator.mediaDevices.getUserMedia({video:{facingMode:'user'},audio:false});
            if(!this.isConnected){stream.getTracks().forEach(t=>t.stop());return;}
            this.stream=stream;const preview=this.querySelector('[data-preview]');preview.hidden=false;preview.srcObject=stream;await preview.play();
            const chunks=[],r=new MediaRecorder(stream);this.rec=r;r.ondataavailable=e=>{if(e.data.size)chunks.push(e.data);};
            r.onstop=()=>{this.stop();if(!this.isConnected)return;this.clip=new Blob(chunks,{type:r.mimeType});msg('Grabación lista. Escribe un título y pulsa Guardar.');};
            r.start();this.querySelector('[data-end]').disabled=false;this.querySelector('[data-save]').textContent='Guardar video';this.timer=setTimeout(()=>{if(r.state==='recording')r.stop();},30000);
          }catch(e){this.stop();throw e;}finally{this.starting=false;}
        }else if(b.hasAttribute('data-end'))this.rec?.stop();
        else if(b.hasAttribute('data-save')){
          if(!this.ready || this.rec?.state==='recording')return;
          const blob=this.clip || this.querySelector('[type=file]').files[0];const title=this.querySelector('[maxlength]').value.trim();
          if(!title || !blob || blob.size>24*1024*1024 || !blob.type.startsWith('video/'))throw Error('Elige un video de hasta 24 MB y escribe su título.');
          const next=[...this.items,{title,blob}];await media(this.dataset.user,'put',next);this.clip=null;this.querySelector('[type=file]').value='';await this.load();
        }else if(b.dataset.remove!==undefined){
          const next=this.items.filter((_,i)=>i!==Number(b.dataset.remove));await media(this.dataset.user,'put',next);await this.load();
        }
      }catch(ex){msg(ex.message);}
    };
  }
  stop(){clearTimeout(this.timer);this.stream?.getTracks().forEach(t=>t.stop());this.stream=null;const p=this.querySelector('[data-preview]');p.srcObject=null;p.hidden=true;this.querySelector('[data-end]').disabled=true;}
  disconnectedCallback(){if(this.rec?.state==='recording')this.rec.stop();this.stop();this.urls.forEach(u=>URL.revokeObjectURL(u));}
  async load(){this.items=(await media(this.dataset.user,'get'))||[];if(!this.isConnected)return;this.ready=true;const list=this.querySelector('[data-list]');list.replaceChildren();this.urls.forEach(u=>URL.revokeObjectURL(u));this.urls=[];
    this.items.forEach(({title,blob},i)=>{const name=document.createElement('p'),video=document.createElement('video'),del=document.createElement('button');name.textContent=title;
      const url=URL.createObjectURL(blob);this.urls.push(url);video.controls=true;video.width=240;video.src=url;del.textContent='Eliminar '+title;del.dataset.remove=i;list.append(name,video,del);});
  }
}
customElements.define('local-signs',Signs);
let ocrLibrary;
export async function createBoardReader() {
  if(window.TextDetector){
    const detector=new TextDetector();return {read:async source=>(await detector.detect(source)).map(l=>l.rawValue),close:()=>{}};
  }
  const base=new URL('../vendor/ocr/',import.meta.url);
  ocrLibrary ||= new Promise((resolve,reject)=>{
    const script=document.createElement('script');script.src=new URL('tesseract.min.js',base).href;
    script.onload=()=>resolve(window.Tesseract);script.onerror=()=>reject(Error('No se pudo cargar el lector de texto.'));document.head.append(script);
  }).catch(e=>{ocrLibrary=null;throw e;});
  const lib=await ocrLibrary;
  const worker=await lib.createWorker('eng',1,{workerPath:new URL('worker.min.js',base).href,
    corePath:new URL('core.wasm.js',base).href,langPath:base.href,gzip:false,workerBlobURL:false});
  await worker.setParameters({tessedit_char_whitelist:'ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789- ',tessedit_pageseg_mode:6});
  return {read:async source=>[(await worker.recognize(source)).data.text],close:()=>worker.terminate()};
}
class Board extends HTMLElement {
  connectedCallback(){
    this.innerHTML='<details><summary>Leer un tablero con la cámara</summary><label>Turno buscado <input maxlength="24" placeholder="B-24"></label><p>Encuadra únicamente el tablero. El texto se procesa en tu dispositivo.</p><button data-start>Leer tablero</button><button data-stop>Detener cámara</button><video playsinline muted style="max-width:100%"></video><p role="status"></p></details>';
    this.querySelector('[data-stop]').onclick=()=>this.stop();
    this.querySelector('[data-start]').onclick=()=>this.run().catch(e=>{this.stop();this.msg(e.message);});
  }
  msg(t){this.querySelector('[role=status]').textContent=t;}
  stop(){this.epoch=(this.epoch||0)+1;this.reader?.close();this.reader=null;this.stream?.getTracks().forEach(t=>t.stop());this.stream=null;this.querySelector('video').srcObject=null;}
  disconnectedCallback(){this.stop();}
  async run(){this.stop();const epoch=this.epoch;
    const target=this.querySelector('input').value.trim().toUpperCase();if(!target)throw Error('Introduce el turno que buscas.');
    this.msg('Preparando lector de texto local…');
    const reader=await createBoardReader();if(epoch!==this.epoch){reader.close();return;}this.reader=reader;
    const stream=await navigator.mediaDevices.getUserMedia({video:{facingMode:'environment'}});
    if(!this.isConnected || epoch!==this.epoch){stream.getTracks().forEach(t=>t.stop());return;}
    const video=this.querySelector('video');this.stream=stream;video.srcObject=stream;await video.play();let count=0;
    const canvas=document.createElement('canvas');
    while(epoch===this.epoch && this.isConnected){
      canvas.width=video.videoWidth;canvas.height=video.videoHeight;canvas.getContext('2d').drawImage(video,0,0);
      const lines=await reader.read(canvas);
      if(epoch!==this.epoch)return;
      count=lines.some(l=>l.toUpperCase().split(/\s+/).includes(target))?count+1:0;
      this.msg('Buscando '+target+'…');
      if(count>=3){this.stop();this.msg('Turno detectado: '+target);navigator.vibrate?.([250,150,250]);return;}
      await new Promise(r=>setTimeout(r,400));
    }
  }
}
customElements.define('board-reader',Board);