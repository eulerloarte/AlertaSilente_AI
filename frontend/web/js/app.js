// AlertaSilente · app web, móvil y de escritorio (edición 3: una sola interfaz para la PC, el navegador y el APK).
// Sin frameworks: HTML por plantillas y delegación de eventos.
import './rooms.js';
import './places.js';
import { clearSigns } from './media-tools.js';
import { connectCloud, connectDevices } from './devices.js';
import { icon } from './icons.js';
import { AlertEngine, PRIORITY_LABEL } from './engine.js';
import { Yamnet } from './yamnet.js';
import { Monitor } from './monitor.js';
import { MicCapture } from './audio.js';
import { Store } from './store.js';
import { detectServer, apiHeaders } from './auth.js';
import { LocalAccounts, ServerAccounts, openDatabase } from './accounts.js';
import { createAccountUI } from './accounts_ui.js';
import { normalizeCredential, describePassword, listenOnce, speechSupported, dictationActive, cancelDictation } from './dictation.js';
import { computeOffsets, normalizeFeedback } from './adaptation.js';
import { AmbientProfile, protectedLabels } from './ambient.js';
import { api, esc, host, enableHost, onHost, closeHost, hostCall, hostStatus, speak, canSpeak, setVoiceLang, scanQR, buzz } from './kit.js';

const $ = (s, r = document) => r.querySelector(s);
const hhmm = ts => new Date(ts).toLocaleTimeString('es', { hour: '2-digit', minute: '2-digit' });
const fullDate = ts => new Date(ts).toLocaleString('es', { day: '2-digit', month: 'short', hour: '2-digit', minute: '2-digit' });
const initialCaptions = () => ({ on: false, lines: [], lineId: 0, interim: '', draft: '', status: '' });

const state = {
  view: 'home', mode: 'local', user: null, account: null, admin: null, hello: null, listen: 'idle', status: 'Toca el botón para empezar a escuchar.',
  lastAlert: null, recent: [], captions: initialCaptions(), hist: { text: '', min: 0 }, top: null,
  authScreen: 'login', sharedUnavailable: false, open: {}, unseenMem: [], installEvt: null, dictConsent: false, serverOnline: false, host: false,
  history: null, cloudSync: 'idle',
};
let rules = [], vibration = {}, store, engine, yamnet, monitor, auth, wakeLock = null, recog = null, stream = null;

// ---------------------------------------------------------------- lugares (perfiles de detección)
const DEFAULT_OFF = () => rules.filter(r => r.defaultOn === false).map(r => r.key);
const only = keys => rules.map(r => r.key).filter(k => !keys.includes(k));
const PRESETS = {
  casa: { label: 'Casa', icon: 'home', desc: 'Timbre, puerta, alarmas, agua, cocina', sensitivity: 0.5, disabled: () => [...new Set([...DEFAULT_OFF(), 'car_horn', 'reversing'])], prio: {} },
  bebe: { label: 'Casa con bebé', icon: 'baby', desc: 'El llanto avisa como crítico', sensitivity: 0.6, disabled: () => [...new Set([...DEFAULT_OFF(), 'car_horn', 'reversing'])], prio: { baby_cry: 4 } },
  noche: { label: 'De noche', icon: 'moon', desc: 'Solo lo urgente: humo, alarmas, golpes, vidrio', sensitivity: 0.4,
    disabled: () => only(['fire_alarm', 'alarm', 'baby_cry', 'glass_break', 'explosion', 'scream', 'siren', 'knock', 'doorbell']), prio: {} },
  calle: { label: 'En la calle', icon: 'map-pin', desc: 'Sirenas, bocinas, vehículos, gritos', sensitivity: 0.5,
    disabled: () => only(['siren', 'car_horn', 'reversing', 'explosion', 'scream', 'dog_bark', 'fire_alarm', 'alarm']), prio: {} },
  trabajo: { label: 'Trabajo o estudio', icon: 'desktop', desc: 'Teléfono, puerta, alarmas, gritos', sensitivity: 0.5,
    disabled: () => only(['phone', 'doorbell', 'knock', 'fire_alarm', 'alarm', 'scream', 'explosion', 'glass_break', 'siren', 'speech']), prio: {} },
};
const QUEST = [['tested', 'Prueba una alerta', 'play'], ['listened', 'Escucha con el micrófono', 'mic'], ['preset', 'Elige dónde estás', 'map-pin'],
  ['linked', 'Conecta la PC y tu teléfono', 'smartphone'], ['room', 'Entra a una sala con tu grupo', 'users']];
const LIMITS = 'No reemplaza alarmas certificadas de incendio o humo. Puede fallar o avisar sin motivo.';
const quest = () => store.extra('quest', {});
function questDone(key) {
  const q = quest(); if (q[key]) return;
  q[key] = Date.now(); store.setExtra('quest', q);
  const done = QUEST.filter(([k]) => q[k]).length;
  toast(done === QUEST.length ? '¡Todo listo! Completaste la preparación.' : `Paso completado: ${QUEST.find(x => x[0] === key)[1]} (${done}/${QUEST.length})`);
  if (state.view === 'home') renderView(false);
}

// ---------------------------------------------------------------- utilidades de interfaz
function toast(msg, kind = '', ms = 3600) {
  const el = document.createElement('div');
  el.className = 'toast ' + kind;
  el.setAttribute('role', kind === 'err' ? 'alert' : 'status');
  el.innerHTML = (kind === 'err' ? icon('alert', 20) : icon('check', 20)) + `<span>${esc(msg)}</span>`;
  $('#toasts').append(el);
  setTimeout(() => el.remove(), ms);
}
document.addEventListener('as-toast', e => toast(e.detail.msg, e.detail.err ? 'err' : '', e.detail.err ? 5500 : 3600));
document.addEventListener('as-quest', e => questDone(e.detail));

function dialog({ title, body, ok = 'Aceptar', cancel = 'Cancelar', danger = false, checkbox = null }) {
  return new Promise(resolve => {
    const d = $('#dlg');
    d.innerHTML = `<form method="dialog" class="stack-s"><h2>${esc(title)}</h2><p class="muted">${esc(body)}</p>
      ${checkbox ? `<label class="row"><input type="checkbox" id="dlg-check"> <span class="small">${esc(checkbox)}</span></label>` : ''}
      <div class="actions">${cancel ? `<button class="btn ghost" value="cancel">${esc(cancel)}</button>` : ''}
      <button class="btn ${danger ? 'danger' : ''}" value="ok" id="dlg-ok" ${checkbox ? 'disabled' : ''}>${esc(ok)}</button></div></form>`;
    const chk = $('#dlg-check', d);
    if (chk) chk.onchange = () => { $('#dlg-ok', d).disabled = !chk.checked; };
    d.onclose = () => resolve(d.returnValue === 'ok');
    d.showModal();
  });
}

const prioHtml = p => `<span class="prio p${p}"><span class="bars">${[1, 2, 3, 4].map(i => `<i class="${i <= p ? 'on' : ''}"></i>`).join('')}</span>${PRIORITY_LABEL[p]}</span>`;
const badge = (a, size = '') => `<span class="badge ${size}" style="background:${esc(a.color)}">${icon(a.icon, size === 'lg' ? 34 : 24)}</span>`;
const ruleOf = key => rules.find(r => r.key === key);
const HEARD = { silence: 'Silencio', music: 'Música', speech: 'Voz' };
const labelOfClass = name => { const n = String(name).toLowerCase(); const r = rules.find(x => x.patterns.some(p => p.toLowerCase() === n)); return r ? r.label : HEARD[n] || 'Otro sonido'; };

// Modo oscuro (edición 4): botón visible en la barra, en el menú lateral y en la pantalla de acceso.
// El tema elegido con el botón vale para este dispositivo (también antes de iniciar sesión); en Ajustes -> Apariencia
// sigue la opción «Auto», que copia el modo del sistema.
const DEVICE_THEME = 'as.theme.device';
const deviceTheme = () => { try { return localStorage.getItem(DEVICE_THEME); } catch { return null; } };
function effectiveTheme() {
  const t = store.settings.theme;
  return t === 'auto' && ['light', 'dark'].includes(deviceTheme()) ? deviceTheme() : t;
}
const isDark = () => { const t = effectiveTheme(); return t === 'dark' || (t === 'auto' && matchMedia('(prefers-color-scheme: dark)').matches); };
function themeButton() {
  const dark = isDark();
  return `<button class="icon-btn theme-btn" data-action="theme-toggle" aria-pressed="${dark}" title="${dark ? 'Cambiar a modo claro' : 'Cambiar a modo oscuro'}"
    aria-label="${dark ? 'Modo oscuro activado. Cambiar a modo claro' : 'Modo claro activado. Cambiar a modo oscuro'}">${icon(dark ? 'sun' : 'moon', 22)}</button>`;
}
function toggleTheme() {
  const next = isDark() ? 'light' : 'dark';
  try { localStorage.setItem(DEVICE_THEME, next); } catch { /* sin almacenamiento: solo esta sesión */ }
  store.update({ theme: next }); applyAppearance(); syncSettingsToServer();
  document.querySelectorAll('.theme-btn').forEach(b => { b.outerHTML = themeButton(); });
  if (state.view === 'settings' && $('#view')) renderView(false);
}
function applyAppearance() {
  const s = store.settings, root = document.documentElement;
  root.dataset.theme = effectiveTheme();
  if (s.highContrast) root.dataset.contrast = 'high'; else delete root.dataset.contrast;
  root.style.setProperty('--scale', s.fontScale);
  root.toggleAttribute('data-bigtext', s.fontScale >= 1.4);
  $('meta[name="theme-color"]').content = s.highContrast ? '#000000' : isDark() ? '#0B181D' : '#0B5563';
  setVoiceLang(s.captionLang);
}
// A14 · lo aprendido de las correcciones de este dispositivo (la PC aprende aparte, en su base de datos)
const learnedOffsets = () => (store && store.extra('adaptive', true) ? store.extra('learned', {}) : {});
const engineSettings = s => ({ sensitivity: s.sensitivity, confirmK: s.confirmK, confirmN: s.confirmN, disabled: s.disabled,
  priorityOverrides: s.priorityOverrides, thresholdOffsets: learnedOffsets() });

// ---------------------------------------------------------------- servidor (opcional)
let syncTimer = null;
function syncSettingsToServer() {
  if (state.mode !== 'server' || !state.user) return;
  const account = state.user;
  clearTimeout(syncTimer);
  syncTimer = setTimeout(() => {
    if (state.user !== account) return;
    const s = store.settings;
    fetch('/api/profile-settings', { method: 'PUT', headers: apiHeaders, credentials: 'same-origin', body: JSON.stringify({ theme: s.theme, captionLang: s.captionLang, fontScale: s.fontScale, highContrast: s.highContrast }) }).catch(() => {});
    // En la ventana de la PC, los mismos ajustes gobiernan la detección con el micrófono de la computadora.
    if (state.host) fetch('/api/settings', { method: 'PUT', headers: apiHeaders, credentials: 'same-origin', body: JSON.stringify({ ...engineSettings(s), flash: s.flash, vibration: s.vibration, highContrast: s.highContrast, fontScale: s.fontScale, retentionDays: s.retentionDays,
      place: placeKey(), ambientFilter: store.extra('ambientFilter', true) }) }).then(() => refreshHost()).catch(() => {});
  }, 600);
}
function postEventToServer(a, latencyMs) {
  if (state.mode !== 'server' || !state.user || a.source === 'pc' || state.host || store.settings.retentionDays <= 0) return;
  stream?.queue({ ...a, latencyMs });
}
async function pullServerSettings() {
  try {
    const r = await fetch('/api/profile-settings', { credentials: 'same-origin' });
    if (r.ok) store.replaceSettings({ ...store.settings, ...(await r.json()) });
    if (state.host) { const pc = await api('/api/settings'); store.replaceSettings({ ...store.settings, ...engineSettings(pc), flash: pc.flash, vibration: pc.vibration, retentionDays: pc.retentionDays }); }
    engine.setSettings(engineSettings(store.settings)); applyAppearance();
  } catch { /* sin conexión: se usan los ajustes locales */ }
}
function openPcStream() {
  if (state.host) { openHostStream(); return; }
  if (stream || state.mode !== 'server') return;
  if (state.hello?.cloud) {
    stream = connectCloud(store, {
      onState: status => {
        state.cloudSync = status;
        const box = $('#cloud-sync-status');
        if (box) box.textContent = cloudSyncMessage();
        const button = $('[data-action="cloud-retry"]');
        if (button) button.disabled = ['syncing', 'paused'].includes(status);
        updateHistoryResults();
      },
      onSync: invalidateHistory,
    });
    return;
  }
  if (!window.EventSource) return;
  stream = connectDevices(store, a => deliverAlert(a, 0), {
    onState: up => {
      const was = state.serverOnline; state.serverOnline = up;
      if (up) questDone('linked');
      if (was !== up && state.view === 'devices') renderView(false);
      if (was && !up) toast('Se perdió la conexión con la PC. Reconectando…', 'err', 4000);
    },
    extra: { ticket: t => { if (t.user === state.user) buzz([500, 150, 500, 150, 500]); } },
  });
}
let hostOff = null;
function openHostStream() {
  enableHost(true);
  hostOff?.();
  hostOff = onHost((name, d) => {
    if (name === 'pcalert') deliverAlert({ ...d, source: d.source === 'simulated' ? 'simulated' : 'pc', eventId: 'pc-' + d.timestamp + d.key }, 0, true);
    else if (name === 'status') { state.top = d.top; state.latencyMs = Math.round(d.latencyMs || 0); setStatus(d.top?.length ? 'Te avisaré cuando oiga algo importante.' : 'Escuchando… (silencio)'); renderTop(); }
    else if (name === 'caption') {
      if (state.captions.on) { appendCaption('other', d.text); renderCaptionsOnly(); }
    }
    else if (name === 'captionError' && state.captions.on) { state.captions.on = false; captionStatus(d.message); }
    else if (name === 'error') { toast(d.message, 'err', 6000); refreshHost(); }
    else if (name === 'lan') { toast('La red cambió: el código QR para los teléfonos se renovó.', '', 6000); refreshHost(); }
    else if (name === 'reconnected') refreshHost();
    else if (name === 'remote') {
      if (host.status) host.status.remote = d;
      if (d.state === 'on') { toast('Enlace por internet listo: escanéalo desde cualquier red.'); questDone('linked'); }
      if (d.state === 'error' && d.error) toast(d.error, 'err', 7000);
      if (state.view === 'devices') renderView(false);
    }
  });
  refreshHost();
}
async function refreshHost() {
  try {
    const s = await hostStatus();
    if (s.lan) questDone('linked');
    const listening = s.monitoring ? 'listening' : 'idle';
    if (listening !== state.listen) { state.listen = listening; if (state.view === 'home') renderView(false); renderChrome(); }
    if (state.view === 'devices' || state.view === 'sounds') renderView(false);
  } catch { /* ventana cerrándose */ }
}

// ---------------------------------------------------------------- avisos sin ver
// Un aviso queda «sin ver» hasta que la persona lo confirma: si la alerta se cierra sola, sigue arriba en Inicio.
// Con retención 0 no se guarda nada en el dispositivo: la lista vive solo mientras la app está abierta.
function unseenList() {
  const days = store.settings.retentionDays;
  return days > 0 ? store.extra('unseen', []).filter(a => Date.now() - a.timestamp < days * 86400000) : state.unseenMem;
}
function saveUnseen(list) {
  const keep = list.slice(0, 20);
  state.unseenMem = keep;
  store.setExtra('unseen', store.settings.retentionDays > 0 ? keep : []);
  renderUnseen();
}
function addUnseen(a) {
  const item = { eventId: a.eventId, key: a.key, title: a.title, priority: a.priority, icon: a.icon, color: a.color,
    source: a.source, repeats: a.repeats || 1, timestamp: a.timestamp || Date.now() };
  saveUnseen([item, ...unseenList().filter(x => x.eventId !== a.eventId)]);
}
const markSeen = id => saveUnseen(unseenList().filter(x => x.eventId !== id));
const sourceText = a => a.source === 'simulated' ? 'Prueba' : a.source === 'pc' ? 'Lo oyó la PC' : a.source === 'ticket' ? 'Turno de atención' : 'Lo oyó este dispositivo';
const alertRow = a => `<div class="item">${badge(a)}<div class="grow"><div class="t">${esc(a.title)}${a.repeats > 1 ? ` <span class="muted">×${a.repeats}</span>` : ''}</div>
  <div class="m">${hhmm(a.timestamp)} · ${sourceText(a)}</div></div>${prioHtml(a.priority)}</div>`;
function unseenHtml() {
  const list = [...unseenList()].sort((a, b) => b.priority - a.priority || b.timestamp - a.timestamp);
  if (!list.length) return `<p class="unseen-none">${icon('check', 20)}<span>No tienes avisos sin ver.</span></p>`;
  return `<div class="row spread wrap"><h2>Sin ver: ${list.length}</h2><button class="btn secondary" data-action="seen-all">${icon('check', 18)}Ya los vi</button></div>
    <div class="list unseen-list">${list.slice(0, 3).map(alertRow).join('')}</div>
    ${list.length > 3 ? `<details data-fold="unseen" ${state.open.unseen ? 'open' : ''}><summary>Ver ${list.length - 3} más</summary><div class="list">${list.slice(3).map(alertRow).join('')}</div></details>` : ''}`;
}
function renderUnseen() {
  const el = $('#unseen'); if (!el) return;
  el.innerHTML = unseenHtml(); el.classList.toggle('has', unseenList().length > 0); placeUnseen();
}
// Con avisos pendientes van antes del estado de escucha, para verse sin desplazar; sin avisos, debajo.
function placeUnseen() {
  const el = $('#unseen'), hero = $('.home .hero'); if (!el || !hero) return;
  if (el.classList.contains('has')) hero.before(el); else hero.after(el);
}

// ---------------------------------------------------------------- alertas
function deliverAlert(a, latencyMs = 0, fromHost = false) {
  const s = store.settings;
  a.eventId ||= globalThis.crypto?.randomUUID?.() || String(Date.now()) + '-' + Math.random();
  if (state.trial?.key === a.key && ['builtin', 'native', 'pc'].includes(a.source)) state.trial.hit = true;
  state.lastAlert = a;
  state.recent.unshift(a); state.recent.length = Math.min(state.recent.length, 8);
  if (!fromHost) store.addEvent(a, latencyMs);
  if (a.source === 'simulated') questDone('tested');
  if (a.source === 'simulated' || !store.extra('historyOnly', []).includes(a.key)) { addUnseen(a); enqueueAlert(a); }
  postEventToServer(a, latencyMs);
  if (!store.extra('historyOnly', []).includes(a.key) && s.notifications && document.hidden && 'Notification' in window && Notification.permission === 'granted') {
    navigator.serviceWorker?.ready.then(reg => reg.showNotification(a.title, { body: a.message, tag: a.key, vibrate: vibration[String(a.priority)], requireInteraction: a.priority >= 3, icon: 'img/icon-192.png' })).catch(() => {});
  }
  if (state.view === 'home') renderView(false);
}

let overlayTimer = null, currentAlert = null, previousFocus = null;
const pendingAlerts = [];
function enqueueAlert(a) {
  if (!currentAlert) previousFocus = document.activeElement;
  if (currentAlert && currentAlert.priority >= a.priority) {
    pendingAlerts.push(a);
    $('#pending-count').textContent = pendingAlerts.length + ' pendiente(s)';
    return;
  }
  if (currentAlert) pendingAlerts.push(currentAlert);
  showOverlay(a);
}
function showOverlay(a) {
  currentAlert = a;
  if (a.source !== 'native' && store.settings.vibration && navigator.vibrate) navigator.vibrate(vibration[String(a.priority)] || [300]);
  const o = $('#overlay');
  o.style.setProperty('--glow', a.color + '99');
  o.style.setProperty('--alert', a.color);
  o.classList.toggle('flash', store.settings.flash);
  o.dataset.prio = a.priority;
  const rep = a.repeats > 1 ? ` <span class="muted">(×${a.repeats})</span>` : '';
  o.innerHTML = `<div class="panel"><span class="badge xl" style="background:${esc(a.color)}">${icon(a.icon, 72)}</span>
    <h2>${esc(a.title)}${rep}</h2><p class="msg">${esc(a.message)}</p>${prioHtml(a.priority)}
    <p>${a.source === 'simulated' ? 'Prueba' : a.source === 'pc' ? 'Lo oyó la PC' : a.source === 'ticket' ? 'Turno de atención' : 'Lo oyó este dispositivo'} · <span id="pending-count">${pendingAlerts.length} pendiente(s)</span></p>
    ${a.key !== 'ticket' ? `<div class="row wrap feedback"><button class="btn small ghost-light" data-action="alert-feedback" data-value="Correcto">${icon('check', 16)}Era ese sonido</button>
      <button class="btn small ghost-light" data-action="alert-feedback" data-value="Incorrecto">${icon('x', 16)}Falsa alarma</button></div>` : ''}</div>
    <div class="overlay-foot"><button class="btn" data-action="dismiss">${icon('check', 20)} Entendido</button></div>`;
  o.classList.add('show');
  $('[data-action="dismiss"]', o).focus();
  clearTimeout(overlayTimer);
  if (a.priority < 4) overlayTimer = setTimeout(hideOverlay, a.priority >= 3 ? 14000 : 8000);
}
function hideOverlay(confirm = false) {
  if (confirm === true && currentAlert?.source === 'pc' && !state.host) stream?.call('viewed', { event: currentAlert.eventId }).catch(() => {});
  clearTimeout(overlayTimer);
  if (confirm === true && currentAlert) markSeen(currentAlert.eventId);
  if (pendingAlerts.length) { pendingAlerts.sort((a, b) => b.priority - a.priority); showOverlay(pendingAlerts.shift()); return; }
  currentAlert = null;
  if (previousFocus?.isConnected) previousFocus.focus();
  previousFocus = null; $('#overlay').classList.remove('show'); if (navigator.vibrate) navigator.vibrate(0);
}
function relearnLocal() {
  const offsets = store.extra('adaptive', true)
    ? computeOffsets(normalizeFeedback(store.extra('feedback', [])), Date.now(), store.events, rules, store.settings.priorityOverrides) : {};
  store.setExtra('learned', offsets); engine.setSettings(engineSettings(store.settings));
  return offsets;
}
async function recordFeedback(alert, value) {
  const key = alert.key, r = ruleOf(key), verdict = value === 'Incorrecto' ? 'falsa' : 'ok';
  const list = store.extra('feedback', []);
  list.push({ key, label: r ? r.label : key, value, verdict, ts: Date.now() });
  store.setExtra('feedback', list.slice(-2000));
  const name = r ? r.label : key;
  // Lo que oyó la PC se corrige en la PC (ella ajusta su propio motor); lo que oyó este dispositivo, aquí.
  if (state.mode === 'server' && (state.host || alert.source === 'pc')) {
    try {
      const d = await api('/api/feedback', { key, verdict, eventTs: alert.timestamp ? alert.timestamp / 1000 : undefined });
      state.adaptation = null;
      const o = (d.offsets || []).find(x => x.key === key);
      if (verdict === 'falsa') toast(o ? `La PC avisará de «${name}» solo cuando esté más segura (+${o.points} puntos de exigencia).` : 'Gracias, lo anotamos.', '', 6500);
    } catch (e) { toast(e.message, 'err'); }
    return;
  }
  const before = learnedOffsets()[key] || 0, after = relearnLocal()[key] || 0;
  if (verdict === 'falsa' && after > before) toast(`Desde ahora «${name}» avisará solo cuando esté más seguro (+${Math.round(after * 100)} puntos de exigencia). Lo puedes deshacer en Ajustes \u2192 Aprendizaje.`, '', 7500);
  else if (verdict === 'falsa' && r && r.priority >= 4) toast(`«${name}» es crítico: nunca se vuelve menos sensible. Si da muchas falsas alarmas, revisa dónde está el micrófono.`, '', 7500);
  else toast('Gracias, lo anotamos.');
}

// A15 · perfil del ruido de fondo por lugar en este dispositivo (en la PC lo lleva Python)
let ambient = null, ambientPlace = null;
const placeKey = () => store.extra('preset', null) || 'casa';
function currentAmbient(classes) {
  if (!store.extra('ambientFilter', true) || !classes) return null;
  if (!ambient || ambientPlace !== placeKey()) {
    saveAmbient();
    ambientPlace = placeKey();
    ambient = new AmbientProfile(classes, protectedLabels(rules, store.settings.priorityOverrides), { saved: store.extra('ambient:' + ambientPlace, null) });
  }
  return ambient;
}
function saveAmbient() { if (ambient && ambientPlace) store.setExtra('ambient:' + ambientPlace, ambient.snapshot()); }
function forgetAmbient() { store.setExtra('ambient:' + placeKey(), null); ambient = null; }

async function importBackup(file) {
  try {
    if (file.size > 8 * 1024 * 1024) throw new Error('El archivo es demasiado grande (máximo 8 MB).');
    const data = JSON.parse(await file.text());
    let r;
    if (state.host) { r = await api('/api/events/import', data); invalidateHistory(); }
    else { r = store.importBundle(data); relearnLocal(); }
    toast(`Importado: ${r.eventos} avisos y ${r.correcciones} correcciones${r.omitidos ? ` (${r.omitidos} repetidos o inválidos omitidos)` : ''}.`, '', 6500);
    if (state.view === 'history') renderView(false);
  } catch (e) { toast(e instanceof SyntaxError ? 'Ese archivo no es un JSON válido.' : e.message, 'err', 6000); }
}
async function setAdaptive(on) {
  if (state.host) { try { state.adaptation = await api('/api/adaptation', { op: 'toggle', on }); } catch (e) { toast(e.message, 'err'); } }
  else { store.setExtra('adaptive', on); relearnLocal(); }
  renderView(false);
}

function simulate(key) {
  if (state.host) { api('/api/host/simulate', { key }).catch(e => toast(e.message, 'err')); return; }
  const r = ruleOf(key);
  deliverAlert({ key: r.key, title: r.label, message: r.message, priority: store.settings.priorityOverrides[r.key] || r.priority,
    confidence: 0.85, icon: r.icon, color: r.color, source: 'simulated', repeats: 1, timestamp: Date.now() }, 0);
}

// ---------------------------------------------------------------- escucha
async function acquireWakeLock() { try { if ('wakeLock' in navigator) wakeLock = await navigator.wakeLock.request('screen'); } catch { /* opcional */ } }
function setStatus(text) { state.status = text; const el = $('#status-line'); if (el) el.textContent = text; }

async function toggleListening() {
  if (state.host) {
    const on = state.listen !== 'listening';
    if (host.status?.simulate) { toast('La PC está en modo simulación (sin micrófono). Usa «Probar alertas».', 'err', 6000); return; }
    state.listen = on ? 'loading' : 'idle'; renderView(false); renderChrome();
    try { const s = await hostCall('monitor', { on }); state.listen = s.monitoring ? 'listening' : 'idle'; if (s.monitoring) questDone('listened');
      setStatus(s.monitoring ? 'Escuchando con el micrófono de la PC…' : 'Escucha detenida.'); }
    catch (e) { state.listen = 'idle'; toast(e.message, 'err', 6000); }
    renderView(false); renderChrome(); return;
  }
  if (nativeMic() && nativeActive) { await nativeMic().stop(); await nativeStatus(); return; }
  if (state.listen === 'listening') { monitor.stop(); return; }
  if (state.listen === 'loading') return;
  if (!window.isSecureContext) { toast('El micrófono necesita una conexión segura (https).', 'err', 6000); return; }
  if (!MicCapture.supported()) { toast('Este navegador no puede usar el micrófono.', 'err', 6000); return; }
  try { if (nativeMic() && (await nativeMic().status()).active) { toast('El servicio Android ya está escuchando. Puedes detenerlo en Dispositivos.'); return; }
    await monitor.start(); if (monitor.running) { acquireWakeLock(); questDone('listened'); } }
  catch (e) { monitor.stop(); state.listen = 'idle'; setStatus(e.message || 'Micrófono interrumpido. Reintenta o prueba una alerta.'); toast(e.message || String(e), 'err', 6500); renderView(); }
}

function onStatus({ state: st, text, top, latencyMs }) {
  const changed = st !== state.listen;
  state.listen = st;
  if (st === 'listening') sessionStorage.setItem(WAS_LISTENING, '1'); else if (st === 'idle') sessionStorage.removeItem(WAS_LISTENING);
  state.latencyMs = Math.round(latencyMs || 0);
  if (st === 'listening') { state.top = top || []; renderTop(); } else if (st === 'idle') { state.top = null; renderTop(); }
  state.status = top && top.length ? 'Te avisaré cuando oiga algo importante.' : text;
  if (changed) { if (st !== 'listening' && wakeLock) { wakeLock.release().catch(() => {}); wakeLock = null; } renderView(false); renderChrome(); }
  else setStatus(state.status);
}
function onLevel(db) { const m = $('#meter'); if (m) m.style.width = Math.max(0, Math.min(100, (db + 70) / 60 * 100)) + '%'; }
function topHtml() {
  const top = state.top;
  if (!top || !top.length) return `<p class="muted small center">${state.listen === 'listening' ? 'Silencio' : 'Cuando escuches, aquí verás lo que suena.'}</p>`;
  const heard = new Map();
  for (const [n, v] of top) { const label = labelOfClass(n); heard.set(label, Math.max(v, heard.get(label) || 0)); }
  return [...heard].map(([label, v]) => `<div class="hear-row"><span>${esc(label)}</span><span class="hear-bar"><i style="width:${Math.round(v * 100)}%"></i></span><b>${Math.round(v * 100)}%</b></div>`).join('');
}
function renderTop() { const el = $('#hear'); if (el) el.innerHTML = topHtml() + latencyHtml(); }
const latencyHtml = () => state.top?.length && state.latencyMs ? `<p class="hint">Detalle técnico: ${state.latencyMs} ms por ventana de análisis.</p>` : '';

// ---------------------------------------------------------------- subtítulos y voz
const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
const CAPTION_ERRORS = {
  'not-allowed': 'Permite el acceso al micrófono y vuelve a iniciar.',
  'audio-capture': 'No se pudo abrir el micrófono. Revisa que esté conectado y disponible.',
  'network': 'Los subtítulos del navegador necesitan conexión. Revisa la red y vuelve a iniciar.',
  'language-not-supported': 'El navegador no reconoce el idioma elegido. Selecciona otro idioma.',
};
let hostCaptionRequest = Promise.resolve();

function captionStatus(status) {
  const c = state.captions;
  c.status = status;
  const button = $('#caption-toggle');
  if (button) {
    button.innerHTML = `${icon(c.on ? 'stop' : 'mic', 18)}${c.on ? 'Detener' : 'Iniciar'}`;
    button.classList.toggle('danger', c.on);
    button.setAttribute('aria-pressed', String(c.on));
  }
  const label = $('#caption-status');
  if (label && label.textContent !== status) label.textContent = status;
  $('#cap-box')?.classList.toggle('idle', !c.on && !c.lines.length);
}

function appendCaption(who, text) {
  if (!text) return;
  const c = state.captions;
  c.lines.push({ id: ++c.lineId, who, text, ts: Date.now() });
  if (c.lines.length > 30) c.lines.shift();
}

async function toggleCaptions() {
  const c = state.captions;
  const on = !c.on;
  c.on = on;
  captionStatus(on ? 'Preparando los subtítulos…' : 'Subtítulos detenidos.');
  if (!on) { c.interim = ''; renderCaptionsOnly(); }
  if (state.host) {
    const request = hostCaptionRequest.catch(() => {}).then(() => hostCall('captions', { on }));
    hostCaptionRequest = request;
    try {
      const status = await request;
      if (c === state.captions && c.on === on) {
        c.on = Boolean(status.captions);
        captionStatus(c.on ? 'Escuchando con el micrófono de la PC.' : on ? 'No se pudieron iniciar los subtítulos de la PC.' : 'Subtítulos detenidos.');
      }
    } catch (e) {
      if (c === state.captions && c.on === on) { c.on = false; captionStatus(e.message); }
    }
    return;
  }
  if (!on) {
    const stopped = recog;
    recog = null;
    try { stopped?.abort(); } catch { /* ya detenido */ }
    return;
  }
  const fail = message => {
    const stopped = recog;
    recog = null; c.on = false; c.interim = '';
    try { stopped?.abort(); } catch { /* ya detenido */ }
    captionStatus(message); renderCaptionsOnly();
  };
  let recognizer;
  try { recognizer = new SR(); }
  catch { fail('No se pudieron preparar los subtítulos en este navegador.'); return; }
  recog = recognizer;
  recognizer.lang = store.settings.captionLang; recognizer.continuous = true; recognizer.interimResults = true;
  recognizer.onstart = () => { if (recog === recognizer) captionStatus('Escuchando…'); };
  recognizer.onresult = e => {
    if (recog !== recognizer) return;
    let interim = '';
    for (let i = e.resultIndex; i < e.results.length; i++) {
      const t = e.results[i][0].transcript.trim();
      if (e.results[i].isFinal) appendCaption('other', t); else interim += t + ' ';
    }
    c.interim = interim.trim(); renderCaptionsOnly();
  };
  recognizer.onerror = e => {
    if (recog !== recognizer) return;
    if (e.error === 'no-speech') captionStatus('Escuchando… Acerca el micrófono a quien habla.');
    else fail(CAPTION_ERRORS[e.error] || 'Se detuvieron los subtítulos. Vuelve a iniciarlos.');
  };
  recognizer.onend = () => {
    if (recog !== recognizer) return;
    try { recognizer.start(); } catch { fail('Se detuvieron los subtítulos. Vuelve a iniciarlos.'); }
  };
  try { recognizer.start(); } catch { fail('No se pudieron iniciar los subtítulos. Revisa el acceso al micrófono.'); }
}
const DEFAULT_QUICK = ['Hola, soy una persona sorda. ¿Puede hablar más despacio?', 'Gracias.', 'Por favor, escríbalo en la pantalla.', '¿Puede repetirlo?', 'Necesito ayuda.'];

// ---------------------------------------------------------------- navegación
const NAV_ALL = [['home', 'Inicio', 'home'], ['captions', 'Conversar', 'captions'], ['rooms', 'Salas', 'users'], ['places', 'Turnos', 'ticket'],
  ['devices', 'Dispositivos', 'smartphone'], ['history', 'Historial', 'history'], ['settings', 'Ajustes', 'sliders'], ['sounds', 'Mis sonidos', 'wave'],
  ['account', 'Cuenta', 'user'], ['admin', 'Admin', 'shield'], ['more', 'Más', 'grid']];
const TABBAR = ['home', 'captions', 'rooms', 'places', 'more'];
const visible = id => (id !== 'admin' || (state.account?.role === 'admin' && (!state.hello?.cloud || state.hello.adminUsers))) && (id !== 'sounds' || state.host);
const railItems = () => NAV_ALL.filter(n => n[0] !== 'more' && visible(n[0]));
// Salas y Turnos necesitan la PC: sin ella ceden su sitio en la barra a Historial y Ajustes, y siguen en «Más».
const tabIds = () => state.mode === 'server' ? TABBAR : ['home', 'captions', 'history', 'settings', 'more'];
const tabItems = () => tabIds().map(id => NAV_ALL.find(n => n[0] === id));

// «Más» queda marcada cuando la vista actual no tiene pestaña propia en la barra inferior.
const isCurrent = b => b.dataset.view === state.view || (b.dataset.view === 'more' && !tabIds().includes(state.view) && b.classList.contains('tab'));
function shell() {
  const tab = ([id, label, ic]) => `<button class="tab" data-action="nav" data-view="${id}" ${state.view === id || (id === 'more' && !tabIds().includes(state.view)) ? 'aria-current="page"' : ''}>
      <span class="pill">${icon(ic, 22)}</span><span>${label}</span></button>`;
  return `<div class="shell">
    <aside class="rail" aria-label="Navegación"><div class="brand"><img src="img/icon-192.png" alt="" width="32" height="32">AlertaSilente</div>${railItems().map(tab).join('')}<div class="spacer"></div>
      <div class="rail-user">${themeButton()}${state.host ? `<span class="chip ok"><span class="dot"></span>Esta PC</span>` : ''}<span class="muted small">${state.user ? esc(state.user) : 'Sin sesión'}</span></div></aside>
    <main class="main"><header class="topbar"><div class="brand"><img src="img/icon-192.png" alt="" width="32" height="32">AlertaSilente</div>
      <div class="grow"></div><span id="chrome-chip"></span>${themeButton()}</header>${state.sharedUnavailable ? '<div class="notice warn" role="status">La conexión compartida no está disponible. Los datos se guardan solo en este dispositivo.</div>' : ''}<div id="view"></div></main>
    <nav class="tabbar" aria-label="Navegación principal">${tabItems().map(tab).join('')}</nav></div>`;
}
function chipHtml() {
  const where = state.host ? ' (PC)' : '';
  if (state.listen === 'listening') return `<span class="chip live"><span class="dot"></span>Escuchando${where}</span>`;
  if (state.listen === 'loading') return `<span class="chip busy"><span class="dot"></span>Preparando</span>`;
  return `<span class="chip"><span class="dot"></span>En pausa</span>`;
}
function renderChrome() { const c = $('#chrome-chip'); if (c) c.innerHTML = chipHtml(); }

// ---------------------------------------------------------------- vistas
const foldAttr = id => `data-fold="${id}" ${state.open[id] ? 'open' : ''}`;
function questCard() {
  const q = quest(), done = QUEST.filter(([k]) => q[k]).length;
  if (done === QUEST.length && Date.now() - Math.max(...Object.values(q)) > 3 * 86400000) return '';
  const pct = Math.round(done / QUEST.length * 100);
  return `<details class="card fold quest" ${foldAttr('quest')}><summary><span class="quest-ring" style="--p:${pct}">${done === QUEST.length ? icon('trophy', 26) : `<b>${done}/${QUEST.length}</b>`}</span>
    <span class="grow"><b>${done === QUEST.length ? '¡Todo preparado!' : 'Prepara AlertaSilente'}</b><span class="muted small">${done === QUEST.length ? 'Ya conoces lo esencial. Este cartel se ocultará en unos días.' : 'Cinco pasos cortos para sacarle provecho.'}</span></span></summary>
    <div class="progress"><i style="width:${pct}%"></i></div>
    <ul class="quest-list">${QUEST.map(([k, label, ic]) => `<li class="${q[k] ? 'done' : ''}"><span class="q-ico">${icon(q[k] ? 'check' : ic, 18)}</span>${label}</li>`).join('')}</ul></details>`;
}
function homeView() {
  const l = state.listen;
  const label = l === 'listening' ? 'Detener' : l === 'loading' ? 'Preparando' : 'Escuchar';
  const title = l === 'listening' ? (state.host ? 'La PC está escuchando' : 'Te estoy escuchando') : l === 'loading' ? 'Preparando la escucha' : 'No estoy escuchando';
  const secure = state.host || (window.isSecureContext && MicCapture.supported());
  const preset = store.extra('preset', null);
  const recent = state.recent.slice(0, 6);
  const fold = (id, ic, name, body) => `<details class="card fold" ${foldAttr(id)}><summary>${icon(ic, 22)}<b class="grow">${name}</b></summary>${body}</details>`;
  return `<div class="stack home">
    ${secure ? '' : `<div class="notice warn">${icon('alert', 22)}<div><strong>El micrófono no está disponible aquí.</strong><br>Abre AlertaSilente con una dirección segura (https) o desde la aplicación instalada. Mientras tanto puedes probar las alertas.</div></div>`}
    ${state.host && host.status?.simulate ? `<div class="notice">${icon('info', 22)}<div>La PC está en <b>modo simulación</b>: no usa el micrófono. Prueba las alertas con los botones de abajo.</div></div>` : ''}
    <section class="card hero" data-state="${l}" aria-label="Escucha">
      <div class="hero-top">
        <button class="listen" data-action="listen" data-state="${l}" aria-pressed="${l === 'listening'}" ${l === 'loading' ? 'aria-busy="true"' : ''}>
          <span class="in">${icon(l === 'listening' ? 'stop' : 'mic', 40)}<span>${label}</span></span></button>
        <div class="hero-text"><h1>${title}</h1><p class="status-line" id="status-line" role="status">${esc(state.status)}</p></div>
      </div>
      <div class="meter" aria-hidden="true"><i id="meter"></i></div>
      <button class="place-chip" data-action="nav" data-view="settings">${icon(preset ? PRESETS[preset]?.icon || 'map-pin' : 'map-pin', 18)}${preset ? 'Perfil: ' + esc(PRESETS[preset]?.label || 'Personalizado') : 'Elegir dónde estás'}</button>
      ${state.host ? '' : `<p class="hint">${icon('info', 16)} Mantén la app abierta: si bloqueas la pantalla o la cierras, puede dejar de escuchar.${nativeMic() ? ' En Android puedes activar la escucha en segundo plano en Dispositivos.' : ''}</p>`}
      <p class="hint">${icon('alert', 16)} ${LIMITS}</p>
    </section>
    <section class="card unseen ${unseenList().length ? 'has' : ''}" id="unseen" aria-label="Avisos sin ver">${unseenHtml()}</section>
    <section class="card"><div class="card-title">${icon('play', 22)}Probar alertas</div>
      <p class="hint" style="margin:6px 0 12px">Mira cómo se ve y se siente cada aviso, sin sonido real.</p>
      <div class="sim-grid">${rules.filter(r => !store.settings.disabled.includes(r.key)).map(r => `<button class="sim" data-action="sim" data-key="${r.key}"><span class="badge" style="background:${esc(r.color)}">${icon(r.icon, 18)}</span><span>${esc(r.label)}</span></button>`).join('')}</div></section>
    <div class="stack-s">
      ${fold('hear', 'wave', 'Lo que oigo ahora', `<div id="hear" class="hear">${topHtml()}${latencyHtml()}</div>`)}
      ${fold('recent', 'history', 'Avisos recientes', recent.length ? `<div class="list">${recent.map(alertRow).join('')}</div>`
        : `<p class="muted small">Todavía no hay alertas. Cuando suene un timbre, una sirena o el llanto de un bebé, aparecerá aquí.</p>`)}
      ${questCard()}
      ${state.host ? '' : fold('check', 'sliders', 'Comprobar la detección con sonidos reales', `<div class="stack-s">
        <button class="btn secondary" data-action="compare">Comparar dos sensibilidades con una grabación</button>
        <label>Prueba doméstica <select id="trial-rule">${rules.map(r => `<option value="${r.key}">${esc(r.label)}</option>`).join('')}</select></label>
        <button class="btn secondary" data-action="trial">Probar un intento de 8 segundos</button><p role="status" id="trial-result">${esc(state.trialText || '')}</p></div>`)}
    </div>
    <p class="hint">${icon('shield', 16)} ${state.host ? 'Escucha el micrófono de esta PC. El audio no se guarda.' : 'El análisis se hace en este dispositivo. El audio no se envía ni se guarda.'}</p>
  </div>`;
}

const quickPhrases = () => store.extra('phrases', DEFAULT_QUICK);
const captionLine = line => `<div class="line ${line.who === 'me' ? 'me' : ''}" data-caption-id="${line.id}">
  <time>${hhmm(line.ts)}${line.who === 'me' ? ' · tú' : ''}</time>${esc(line.text)}</div>`;
function renderCaptionsOnly() {
  const box = $('#cap-box'); if (!box) return;
  const c = state.captions, review = $('#return-live');
  if (c.review) { review.textContent = `Volver al directo · ${c.lineId - c.since} nuevos`; return; }
  review.textContent = 'Pausar desplazamiento para releer';
  const previous = [...box.querySelectorAll('[data-caption-id]')];
  const lastId = Number(previous.at(-1)?.dataset.captionId || 0);
  const firstId = c.lines[0]?.id || 0;
  for (const line of previous) if (Number(line.dataset.captionId) < firstId) line.remove();
  const interim = $('#caption-interim');
  const html = c.lines.filter(line => line.id > lastId).map(captionLine).join('');
  if (html) interim.insertAdjacentHTML('beforebegin', html);
  if (interim.textContent !== c.interim) interim.textContent = c.interim;
  interim.hidden = !c.interim;
  $('#caption-empty').hidden = Boolean(c.lines.length || c.interim);
  box.classList.toggle('idle', !c.on && !c.lines.length);
  box.scrollTop = box.scrollHeight;
}

function sayCaption(text) {
  speak(text).then(ok => { if (!ok) toast('La voz no está disponible en este dispositivo.', 'err'); })
    .catch(() => toast('No se pudo reproducir la respuesta en voz alta.', 'err'));
}

function captionsView() {
  const c = state.captions, can = state.host || SR, voice = canSpeak();
  return `<div class="stack"><section class="card stack"><div class="row spread"><div class="card-title">${icon('captions', 22)}Subtítulos en vivo</div>
      <button class="btn ${c.on ? 'danger' : ''}" id="caption-toggle" data-action="captions" aria-pressed="${c.on}" ${can ? '' : 'disabled'}>${icon(c.on ? 'stop' : 'mic', 18)}${c.on ? 'Detener' : 'Iniciar'}</button></div>
      <p id="caption-status" class="muted small" role="status">${esc(can ? c.status : 'Este navegador no admite subtítulos en vivo. Puedes responder por escrito.')}</p>
      <button class="btn secondary small" id="return-live" data-action="review">${c.review ? `Volver al directo · ${c.lineId - c.since} nuevos` : 'Pausar desplazamiento para releer'}</button>
      <div class="captions ${c.on || c.lines.length ? '' : 'idle'}" id="cap-box" role="log" aria-label="Subtítulos y respuestas" aria-relevant="additions">
        <div id="caption-empty" class="empty" ${c.lines.length || c.interim ? 'hidden' : ''}>${icon('captions', 36)}<p>Aquí aparecerá lo que se diga cerca de ti.</p></div>
        ${c.lines.map(captionLine).join('')}<div id="caption-interim" class="line interim" aria-hidden="true" ${c.interim ? '' : 'hidden'}>${esc(c.interim)}</div></div>
      <p class="hint">${icon('info', 16)} ${state.host ? 'En la PC se usa Whisper, sin internet, con el micrófono de la computadora.' : 'En algunos navegadores el reconocimiento de voz se hace en un servicio en línea.'}</p></section>
    <section class="card stack"><div class="card-title">${icon('volume', 22)}Responder</div>
      <form class="stack-s" data-form="say"><textarea id="say-text" rows="2" class="plain-input" maxlength="600" placeholder="Escribe tu respuesta" aria-label="Tu respuesta">${esc(c.draft)}</textarea>
        <div class="send-row"><button class="btn secondary" type="submit" value="screen">${icon('eye', 20)}Mostrar en pantalla</button><button class="btn say" value="voice" type="submit" ${voice ? '' : 'disabled'}>${icon('volume', 20)}Decirlo en voz alta</button></div></form>
      <div class="chips">${quickPhrases().map((q, i) => `<button class="chip-btn" data-action="quick" data-i="${i}" aria-label="${esc(q)}">${esc(q.length > 34 ? q.slice(0, 33) + '…' : q)}</button>`).join('')}</div>
      <details data-fold="caption-options" ${state.open['caption-options'] ? 'open' : ''}><summary>Idioma y frases personales</summary><div class="stack-s" style="margin-top:10px"><label>Idioma del navegador <select id="caption-language">${[['es-PE', 'Español (Perú)'], ['es-ES', 'Español (España)'], ['es-MX', 'Español (México)'], ['en-US', 'Inglés'], ['pt-BR', 'Portugués'], ['fr-FR', 'Francés']].map(([code, name]) => `<option value="${code}" ${code === store.settings.captionLang ? 'selected' : ''}>${name}</option>`).join('')}</select></label>
        <label>Una frase por línea<textarea id="my-phrases" class="plain-input" rows="5">${esc(quickPhrases().join('\n'))}</textarea></label>
        <label><input type="checkbox" id="quick-voice" ${store.extra('speakQuick', false) ? 'checked' : ''} ${voice ? '' : 'disabled'}> Leer las frases rápidas en voz alta</label><button data-action="phrases" class="btn secondary">Guardar</button></div></details></section>
    <local-signs data-user="${esc(store.prefix)}"></local-signs></div>`;
}

const HISTORY_LIMIT = 300;
const HISTORY_PAGE = 80;
const usesServerHistory = () => state.host || Boolean(state.hello?.cloud);

function updateHistoryResults() {
  const results = $('#history-results');
  if (state.view === 'history' && state.user && results) results.innerHTML = historyResults();
}

function invalidateHistory() {
  if (!state.history) return;
  state.history.dirty = true;
  if (state.view === 'history') void loadHistory();
}

async function loadHistory() {
  const history = state.history;
  const user = state.user;
  if (!usesServerHistory() || !user || !history.dirty || history.loading) return;
  history.dirty = history.error = false;
  history.loading = true;
  updateHistoryResults();
  try {
    const rows = await api(`/api/events?limit=${HISTORY_LIMIT}`);
    if (!Array.isArray(rows)) throw new Error('Historial inválido.');
    history.rows = rows;
  } catch { history.error = true; }
  finally {
    history.loading = false;
    // Una respuesta de la sesión anterior debe quedar aislada de la cuenta actual.
    if (state.history === history && state.user === user && state.view === 'history') {
      updateHistoryResults();
      if (history.dirty && !history.error) void loadHistory();
    }
  }
}

function historyResults() {
  const { text, min } = state.hist;
  const { rows, loading, error, visible } = state.history;
  const shared = usesServerHistory();
  const pending = state.hello?.cloud ? store.extra('pending', []) : [];
  const known = new Set((rows || []).map(event => event.eventId));
  const events = shared ? [
    ...(rows || []).map(event => ({ ...event, ts: event.ts * 1000 })),
    ...pending.filter(event => !known.has(event.eventId)).map(event => ({ ...event, ts: event.timestamp, pending: true })),
  ].sort((a, b) => b.ts - a.ts) : store.search({ text, minPriority: min });
  const terms = text.trim().toLowerCase();
  const matches = shared ? events.filter(e => e.priority >= min &&
    (!terms || e.title.toLowerCase().includes(terms) || e.key.toLowerCase().includes(terms))) : events;
  const rendered = matches.slice(0, visible).map(e => {
    const rule = ruleOf(e.key);
    const meta = [fullDate(e.ts), e.source === 'simulated' ? 'Prueba' : Math.round(e.confidence * 100) + ' %'];
    if (e.source === 'pc' || e.source === 'mobile') meta.push(e.source === 'pc' ? 'PC' : 'Dispositivo');
    if (e.archive) meta.push('Archivo anterior');
    if (e.pending) meta.push('Pendiente de sincronizar');
    return `<div class="item">${badge(rule || { color: '#5B7B86', icon: 'star' })}<div class="grow"><div class="t">${esc(e.title)}${e.repeats > 1 ? ` ×${e.repeats}` : ''}</div><div class="m">${meta.join(' · ')}</div></div>${prioHtml(e.priority)}</div>`;
  }).join('');
  return `${loading ? '<p class="muted" role="status">Cargando el historial…</p>' : ''}
    ${error ? '<div class="row wrap"><p role="alert">No se pudo cargar el historial.</p><button class="btn secondary small" data-action="history-refresh">Reintentar</button></div>' : ''}
    ${rendered ? `<div class="list">${rendered}</div>` : !loading && !error ? `<div class="empty">${icon('history', 36)}<p>${terms || min ? 'No hay eventos que coincidan.' : 'Todavía no hay avisos en el historial.'}</p></div>` : ''}
    ${matches.length > visible ? '<button class="btn secondary small" data-action="history-more">Ver más avisos</button>' : ''}
    ${rows?.length === HISTORY_LIMIT ? `<p class="muted small">La consulta abarca los ${HISTORY_LIMIT} avisos más recientes.</p>` : ''}`;
}

function historyView() {
  const f = state.hist;
  const sharedHistory = usesServerHistory();
  const stats = sharedHistory ? [] : store.stats().slice(0, 4);
  return `<div class="stack"><section class="card stack-s"><div class="row wrap"><input type="text" class="plain grow" id="h-text" value="${esc(f.text)}" placeholder="Buscar (ej. timbre)" aria-label="Buscar en el historial">
      <select id="h-min" aria-label="Prioridad mínima" style="width:auto"><option value="0">Todas</option>${[1, 2, 3, 4].map(p => `<option value="${p}" ${f.min === p ? 'selected' : ''}>${PRIORITY_LABEL[p]} o más</option>`).join('')}</select></div>
      ${sharedHistory ? `<p class="muted small">${icon('desktop', 16)} ${state.hello?.cloud ? 'Historial de tu cuenta en la nube.' : 'Historial guardado en esta PC (incluye lo que enviaron los teléfonos).'}</p>` : ''}
      ${stats.length ? `<div class="chips">${stats.map(s => `<span class="chip">${esc(s.title)} · ${s.total}</span>`).join('')}</div>` : ''}
      <div id="history-results" class="stack-s">${historyResults()}</div>
      ${state.hello?.cloud ? '' : `<div class="row wrap"><button class="btn secondary small" data-action="export" data-fmt="csv">${icon('download', 18)}Exportar CSV</button>
        <button class="btn secondary small" data-action="export" data-fmt="json">${icon('download', 18)}Respaldo completo (JSON)</button>
        <label class="btn secondary small file-btn">${icon('upload', 18)}Importar respaldo<input type="file" id="import-file" accept="application/json,.json" hidden></label>
        ${state.host ? '' : `<button class="btn ghost small" data-action="clear-history">${icon('trash', 18)}Borrar historial</button>`}</div>`}
      ${state.mode === 'server' && !state.host && !state.hello?.cloud ? `<p class="small"><a href="/api/events/export?format=csv" download>Descargar el historial de la PC (CSV)</a></p>` : ''}
      ${state.hello?.cloud ? '' : `<p class="muted small">${icon('shield', 14)} El respaldo guarda la hora, el sonido, la prioridad, la confianza y tus correcciones. Al importarlo, ${state.host ? 'la PC' : 'este dispositivo'} recalcula lo aprendido.</p>`}</section>
    <section class="card stack-s"><h2>Correcciones que hiciste</h2><p class="muted small">Toca «Era ese sonido» o «Falsa alarma» en cada aviso. Si un sonido falla seguido, te sugerimos qué ajustar.</p>
      ${store.extra('feedback', []).slice(-8).reverse().map(f => `<p>${f.value === 'Correcto' ? icon('check', 16) : icon('x', 16)} ${esc(f.label)} · ${esc(f.value === 'Incorrecto' ? 'falsa alarma' : 'correcto')} · ${fullDate(f.ts)}</p>`).join('') || '<p class="muted">Todavía no hay correcciones.</p>'}</section></div>`;
}

function sw(id, checked, name, desc) {
  return `<div class="setting"><div class="txt"><div class="name">${name}</div>${desc ? `<div class="desc">${desc}</div>` : ''}</div>
    <label class="switch"><input type="checkbox" id="${id}" ${checked ? 'checked' : ''} aria-label="${esc(name)}"><span></span></label></div>`;
}
const SENS = [[0.25, 'Menos avisos', 'Solo cuando está muy seguro', 'shield'], [0.5, 'Equilibrado', 'Recomendado', 'check'], [0.75, 'Más avisos', 'Puede dar falsas alarmas', 'bell']];
// A15 · tarjeta «Ruido de fondo del lugar»
function ambientCard() {
  const on = store.extra('ambientFilter', true);
  const st = state.host ? (host.status?.ambient || {}) : { ready: ambient?.ready, top: ambient ? ambient.topFloors(3) : [] };
  const place = PRESETS[placeKey()]?.label || 'Casa';
  const top = (st.top || []).map(([n, v]) => `${esc(labelOfClass(n))} (${Math.round(v * 100)} %)`).join(', ');
  return `<section class="card stack-s"><div class="card-title">${icon('wave', 22)}Ruido de fondo de «${esc(place)}»</div>
    <p class="muted small">Mientras escucha, aprende lo que suena siempre en este lugar (refrigeradora, ventilador, tráfico) y lo descuenta para que no tape ni dispare avisos. Lo nuevo pasa completo. Las alarmas de incendio nunca se descuentan.</p>
    ${sw('ambient-toggle', on, 'Descontar el ruido constante', st.ready ? (top ? 'Ruido aprendido: ' + top + '.' : 'Perfil listo: no hay ruido constante.') : 'Aprende durante el primer minuto de escucha.')}
    <button class="btn ghost small" data-action="ambient-forget">${icon('refresh', 16)}Olvidar el ruido de este lugar</button>
    ${state.host && host.status?.backlog?.catchups ? `<p class="muted small">Ante ráfagas de sonido la PC saltó ${host.status.backlog.catchups} vez(es) audio atrasado para seguir en tiempo real.</p>` : ''}</section>`;
}
// A14 · tarjeta «Aprendizaje»: qué sonidos avisan menos por las correcciones y cómo deshacerlo
function learnCard() {
  let on, items, n;
  if (state.host) {
    if (!state.adaptation) { api('/api/adaptation').then(d => { state.adaptation = d; if (state.view === 'settings') renderView(false); }).catch(() => {}); return ''; }
    ({ adaptive: on, offsets: items, feedback: n } = state.adaptation);
  } else {
    on = store.extra('adaptive', true); n = store.extra('feedback', []).length;
    items = Object.entries(learnedOffsets()).map(([key, offset]) => ({ key, label: ruleOf(key)?.label || key, offset, points: Math.round(offset * 100) }))
      .sort((a, b) => b.offset - a.offset);
  }
  return `<section class="card stack-s"><div class="card-title">${icon('brain', 22)}Aprendizaje de tu casa</div>
    <p class="muted small">Cada «Falsa alarma» hace que ese sonido pida más seguridad antes de avisar; «Era ese sonido» lo devuelve. Las alarmas críticas nunca se vuelven menos sensibles.${state.mode === 'server' && !state.host ? ' Aquí ves lo que aprendió este teléfono; lo que oye la PC se aprende en la PC.' : ''}</p>
    ${sw('adaptive-toggle', on, 'Aprender de mis correcciones', `${n} corrección(es) guardadas${state.host ? ' en la PC' : ' en este dispositivo'}.`)}
    ${items.length ? `<ul class="learn-list">${items.map(i => `<li><b>${esc(i.label)}</b><span class="learn-bar"><i style="width:${Math.round(i.offset / 0.15 * 100)}%"></i></span><span>+${i.points}</span></li>`).join('')}</ul>`
      : '<p class="muted small">Todavía no cambió nada: avisa igual que al principio.</p>'}
    ${n ? `<button class="btn ghost small" data-action="learn-reset">${icon('refresh', 16)}Olvidar lo aprendido</button>` : ''}</section>`;
}
function settingsView() {
  const s = store.settings, preset = store.extra('preset', null), hOnly = store.extra('historyOnly', []);
  const sensNear = SENS.reduce((a, b) => Math.abs(b[0] - s.sensitivity) < Math.abs(a[0] - s.sensitivity) ? b : a)[0];
  return `<div class="stack">
    <section class="card stack-s"><div class="card-title">${icon('map-pin', 22)}¿Dónde estás?</div><p class="muted small">Elige un perfil y activamos solo los sonidos que importan ahí. Menos categorías = menos falsas alarmas.</p>
      <div class="tiles">${Object.entries(PRESETS).map(([k, p]) => `<button class="tile ${preset === k ? 'on' : ''}" data-action="preset" data-p="${k}" aria-pressed="${preset === k}">${icon(p.icon, 30)}<b>${p.label}</b><small>${p.desc}</small></button>`).join('')}</div></section>
    <section class="card stack-s"><div class="card-title">${icon('activity', 22)}¿Cuántos avisos quieres?</div>
      <div class="tiles three">${SENS.map(([v, a, b, ic]) => `<button class="tile ${sensNear === v ? 'on' : ''}" data-action="sens" data-v="${v}" aria-pressed="${sensNear === v}">${icon(ic, 26)}<b>${a}</b><small>${b}</small></button>`).join('')}</div>
      <details><summary>Ajuste fino</summary><input type="range" id="sens" min="0" max="100" value="${Math.round(s.sensitivity * 100)}" aria-label="Sensibilidad"><p class="muted small" id="sens-text">${Math.round(s.sensitivity * 100)} %</p></details></section>
    <details class="card fold" ${foldAttr('sounds')}><summary>${icon('bell', 22)}<b class="grow">Sonidos que avisan</b></summary><p class="muted small" style="margin-top:6px">Toca ${icon('play', 14)} para probar cada uno. Elige la prioridad de cada sonido.</p>
      <div style="margin-top:6px">${rules.map(r => { const on = !s.disabled.includes(r.key), p = s.priorityOverrides[r.key] || r.priority;
        return `<div class="rule-row ${on ? '' : 'off'}"><span class="badge" style="background:${esc(r.color)};width:40px;height:40px;border-radius:12px">${icon(r.icon, 20)}</span>
          <div class="grow"><div style="font-weight:650">${esc(r.label)}</div>${r.defaultOn === false ? '<div class="muted small">Viene apagado: actívalo si lo necesitas</div>' : ''}
            <div class="prio-pick" role="group" aria-label="Prioridad de ${esc(r.label)}">${[1, 2, 3, 4].map(n => `<button class="pp p${n} ${p === n ? 'on' : ''}" data-action="rule-prio" data-key="${r.key}" data-v="${n}" aria-pressed="${p === n}" title="${PRIORITY_LABEL[n]}">${PRIORITY_LABEL[n]}</button>`).join('')}</div>
            <label class="small"><input type="checkbox" data-history-only="${r.key}" ${hOnly.includes(r.key) ? 'checked' : ''}> Solo guardar en el historial</label></div>
          <button class="icon-btn" data-action="sim" data-key="${r.key}" aria-label="Probar ${esc(r.label)}">${icon('play', 18)}</button>
          <label class="switch"><input type="checkbox" data-rule-on="${r.key}" ${on ? 'checked' : ''} aria-label="Avisar ${esc(r.label)}"><span></span></label></div>`; }).join('')}</div></details>
    <section class="card"><div class="card-title">${icon('vibrate', 22)}Cómo te avisamos</div>
      ${sw('s-vib', s.vibration, 'Vibración', navigator.vibrate ? 'Un patrón distinto según la prioridad.' : 'Este dispositivo no admite vibración desde el navegador. Usa la pantalla y las notificaciones.')}
      ${sw('s-flash', s.flash, 'Destello en pantalla', 'Un pulso por segundo como máximo.')}
      ${state.host ? '' : sw('s-notif', s.notifications, 'Notificaciones del sistema', 'Necesita permiso del navegador.')}
      <div style="margin-top:8px" class="row wrap"><label>Prioridad <select id="vib-priority" style="width:auto"><option value="1">Baja</option><option value="2">Normal</option><option value="3" selected>Alta</option><option value="4">Crítica</option></select></label> <button class="btn secondary small" data-action="test-vib">${icon('vibrate', 18)}Probar vibración</button></div></section>
    <section class="card"><div class="card-title">${icon('sun', 22)}Apariencia</div>
      <div class="setting wrap"><div class="txt"><div class="name">Tema</div></div><div class="seg" role="group" aria-label="Tema">
        ${[['auto', 'Auto', 'sliders'], ['light', 'Claro', 'sun'], ['dark', 'Oscuro', 'moon']].map(([v, l, i]) => `<button data-action="theme" data-v="${v}" aria-pressed="${s.theme === v}">${icon(i, 16)}${l}</button>`).join('')}</div></div>
      ${sw('s-contrast', s.highContrast, 'Alto contraste', 'Negro y amarillo, con bordes marcados.')}
      <div class="setting"><div class="txt"><div class="name">Tamaño de letra</div><input type="range" id="s-font" min="8" max="20" value="${Math.round(s.fontScale * 10)}" aria-label="Tamaño de letra"></div></div></section>
    ${learnCard()}
    ${ambientCard()}
    ${state.host ? `<section class="card stack-s"><div class="card-title">${icon('link', 22)}Avisos fuera de casa (opcional)</div><p class="muted small">ntfy envía la alerta a tu teléfono por internet; el foco inteligente se enciende con cada aviso.</p>
      <p class="muted small">Se configuran una vez en la PC con <code>python backend/main.py config</code> (pregunta por el tema de ntfy y la dirección del foco).</p></section>` : ''}
    <details class="card"><summary><b>Avanzado: confirmación de sonidos</b></summary><div class="setting"><div class="txt"><div class="desc">Cuántas veces debe oírse un sonido antes de avisar (las alarmas de incendio avisan de inmediato).</div></div>
      <div class="row"><select id="conf-k" aria-label="Aciertos necesarios" style="width:72px">${[1, 2, 3, 4].map(k => `<option ${s.confirmK === k ? 'selected' : ''}>${k}</option>`).join('')}</select><span class="muted">de</span>
      <select id="conf-n" aria-label="Ventanas recordadas" style="width:72px">${[1, 2, 3, 4, 5, 6].map(k => `<option ${s.confirmN === k ? 'selected' : ''}>${k}</option>`).join('')}</select></div></div></details>
    <section class="card"><div class="card-title">${icon('shield', 22)}Privacidad y datos</div>
      <p class="muted small" style="margin:8px 0">El audio se analiza en el equipo y nunca se guarda. Solo se conservan tus ajustes y un historial de alertas (hora, tipo y confianza).</p>
      <div class="setting"><div class="txt"><div class="name">Guardar historial</div></div><select id="s-ret" aria-label="Días de historial" style="width:auto">${[[0, 'No guardar'], [7, '7 días'], [30, '30 días'], [90, '90 días'], [365, '1 año']].map(([d, l]) => `<option value="${d}" ${s.retentionDays === d ? 'selected' : ''}>${l}</option>`).join('')}</select></div>
      <div class="row wrap" style="margin-top:8px">${state.host ? '' : `<button class="btn secondary small" data-action="offline" id="btn-offline">${icon('download', 18)}Guardar para usar sin internet</button>`}
      <button class="btn danger small" data-action="wipe">${icon('trash', 18)}Borrar todos mis datos</button></div></section></div>`;
}

// ---------------------------------------------------------------- dispositivos
const nativeMic = () => window.Capacitor?.isNativePlatform?.() && window.Capacitor.Plugins?.MonitorAmbiental;
let nativeActive = false, nativeSyncBusy = false;
async function nativeStatus() {
  const plugin = nativeMic(), line = $('#native-status');
  if (!plugin || !state.user || nativeSyncBusy) return;
  nativeSyncBusy = true;
  try {
    const user = state.user, s = await plugin.status(); if (user !== state.user) return;
    if (line) line.textContent = s.error || (s.active ? 'Escucha Android activa incluso al bloquear la pantalla.' : 'Servicio Android en pausa.');
    const text = s.active ? 'Escucha Android activa · puedes bloquear la pantalla.' : 'Servicio Android detenido.';
    if (s.active !== nativeActive) { nativeActive = s.active; onStatus({ state: s.active ? 'listening' : 'idle', text: s.error || text }); }
    if (s.last && s.last.timestamp >= Number(store.extra('nativeSince', Number.MAX_SAFE_INTEGER)) && store.extra('lastNative', 0) < s.last.timestamp) {
      store.setExtra('lastNative', s.last.timestamp);
      const rule = rules.find(r => r.label === s.last.title);
      if (rule) deliverAlert({ ...s.last, key: rule.key, priority: engine.priorityFor(rule), repeats: 1, icon: rule.icon, color: rule.color, source: 'native', eventId: 'android-' + s.last.timestamp }, 0);
    }
  } catch (e) { if (line) line.textContent = e.message || 'Servicio Android no disponible.'; }
  finally { nativeSyncBusy = false; }
}
function stepCard(n, title, body, statusCls, actions = '') {
  return `<section class="dev-card ${statusCls}"><span class="step-n">${n}</span><div class="grow"><b>${title}</b><p class="muted small">${body}</p>${actions}</div></section>`;
}
// Edición 5 · conectar teléfonos que NO están en el mismo Wi-Fi (datos móviles, otra casa, el colegio)
function remoteCard(st) {
  const r = st.remote || { state: 'off', overlay: [] };
  const on = ['starting', 'downloading', 'on'].includes(r.state);
  let body = '';
  if (r.state === 'downloading') body = `<div class="dev-card blue">${icon('download', 24)}<div class="grow"><b>Descargando el conector de Cloudflare (solo la primera vez)…</b>
      <div class="progress"><i style="width:${Math.round((r.progress || 0.05) * 100)}%"></i></div></div></div>`;
  else if (r.state === 'starting') body = `<div class="dev-card blue">${icon('refresh', 24)}<div class="grow"><b>Creando el enlace seguro…</b><p class="muted small">Tarda unos segundos.</p></div></div>`;
  else if (r.state === 'on' && r.url) body = `<div class="qr-box"><img alt="Código QR del enlace por internet" src="/api/host/qr?target=remote&t=${encodeURIComponent(r.url)}">
      <div class="stack-s">${stepCard(1, 'Escanea el código desde cualquier red', 'Con datos móviles o en otro Wi-Fi. No aparece ningún aviso de certificado.', 'ok')}
        ${stepCard(2, 'Entra con tu cuenta', 'Solo entran personas con usuario y contraseña de esta PC.', 'blue')}
        <p class="small">Enlace: <code id="remote-url">${esc(r.url)}</code></p>
        <div class="row wrap"><button class="btn secondary small" data-action="copy-remote">${icon('copy', 16)}Copiar enlace</button>
          ${navigator.share ? `<button class="btn secondary small" data-action="share-remote">${icon('link', 16)}Compartir</button>` : ''}</div>
        <p class="muted small">${icon('info', 14)} El enlace cambia cada vez que lo activas y deja de funcionar al apagarlo o cerrar AlertaSilente. Por este enlace los avisos llegan cada 2-3 segundos.</p></div></div>`;
  else if (r.state === 'error') body = `<div class="notice warn">${icon('alert', 22)}<div>${esc(r.error || 'No se pudo crear el enlace.')}</div></div>`;
  const overlay = (r.overlay || []).map(o => `<div class="dev-card ok">${icon('shield', 24)}<div class="grow"><b>${esc(o.kind)}: ${esc(o.ip)}</b>
      ${o.url ? `<p class="muted small">Desde cualquier red, en teléfonos con ${esc(o.kind)} y la misma cuenta.</p><img class="qr" alt="QR de ${esc(o.kind)}" src="/api/host/qr?target=ip:${encodeURIComponent(o.ip)}"><p class="small"><code>${esc(o.url)}</code></p>`
        : '<p class="muted small">Activa arriba «Permitir que los teléfonos se conecten» para ver su QR.</p>'}</div></div>`).join('');
  return `<section class="card stack"><div class="card-title">${icon('wifi', 22)}Conectar desde otras redes</div>
    <p class="muted">Para teléfonos con datos móviles o en otro Wi-Fi: sin tocar el router ni escribir direcciones.</p>
    <div class="setting"><div class="txt"><div class="name">Enlace seguro por internet</div><div class="desc">Gratis con Cloudflare. La PC necesita internet; los teléfonos solo abren el enlace.</div></div>
      <label class="switch"><input type="checkbox" id="remote-toggle" ${on ? 'checked' : ''} aria-label="Enlace por internet"><span></span></label></div>
    ${body}
    <details ${overlay ? 'open' : ''}><summary><b>Red privada con Tailscale (opcional, en tiempo real)</b></summary><div class="stack-s" style="margin-top:8px">
      ${overlay || `<p class="small">Instala <b>Tailscale</b> (gratis) en la PC y en cada teléfono, y entra con la misma cuenta. La dirección 100.x de la PC aparecerá aquí con su QR y funcionará desde cualquier red, cifrada y sin enlace público.</p>`}</div></details></section>`;
}
function cloudSyncMessage() {
  const pending = store.extra('pending', []).length;
  const rejected = store.extra('syncRejected', 0);
  const messages = {
    idle: 'Listo para sincronizar avisos de este equipo.',
    syncing: 'Comprobando la sincronización…',
    online: 'La nube respondió correctamente.',
    error: 'No se pudo conectar con la nube. Puedes volver a intentar.',
    session: 'Vuelve a iniciar sesión para enviar tus avisos pendientes.',
    storage: 'El navegador no pudo guardar un aviso pendiente.',
    paused: 'El guardado de nuevos avisos está desactivado en Ajustes.',
  };
  const status = store.settings.retentionDays === 0 ? 'paused' : state.cloudSync;
  return `${messages[status]} ${pending} ${pending === 1 ? 'aviso pendiente' : 'avisos pendientes'}.${rejected ? ` La nube rechazó ${rejected} ${rejected === 1 ? 'aviso' : 'avisos'} de este equipo.` : ''}`;
}

function devicesView() {
  if (state.hello?.cloud) return `<div class="stack"><section class="card stack">
    <h2 class="card-title">${icon('smartphone', 22)}Sincronización de este dispositivo</h2>
    <p>Inicia sesión con la misma cuenta en tus otros equipos para consultar el historial sincronizado.</p>
    <p class="muted" id="cloud-sync-status" role="status">${cloudSyncMessage()}</p>
    <div class="row wrap"><button class="btn secondary" data-action="cloud-retry" ${state.cloudSync === 'syncing' || store.settings.retentionDays === 0 ? 'disabled' : ''}>${icon('refresh', 20)}Comprobar sincronización</button>
      <button class="btn secondary" data-action="nav" data-view="history">${icon('history', 20)}Abrir historial</button></div>
  </section></div>`;
  if (state.host) {
    const st = host.status || {};
    return `<div class="stack"><section class="card stack"><div class="card-title">${icon('smartphone', 22)}Conectar teléfonos a esta PC</div>
      <p class="muted">Los teléfonos de tu casa o de tu grupo entran escaneando un código, sin escribir direcciones.</p>
      <div class="setting"><div class="txt"><div class="name">Permitir que los teléfonos se conecten</div><div class="desc">Solo dentro de tu red Wi-Fi. Cada persona entra con su cuenta.</div></div>
        <label class="switch"><input type="checkbox" id="lan-toggle" ${st.lan ? 'checked' : ''} aria-label="Permitir teléfonos"><span></span></label></div>
      ${st.lan ? `<div class="qr-box"><img alt="Código QR para abrir AlertaSilente en el teléfono" src="/api/host/qr?t=${Date.now()}"><div class="stack-s">
        ${stepCard(1, 'Escanea el código', 'Con la cámara del teléfono.', 'blue')}${stepCard(2, 'Confía en esta PC', 'La primera vez el navegador avisa del certificado: elige «Avanzado» y «Continuar». Es el de tu propia computadora.', 'amber')}
        ${stepCard(3, 'Entra con tu cuenta', 'Y pulsa «Instalar» para tenerla como app.', 'ok')}<p class="muted small">Dirección: <code>${esc(st.lan)}</code></p>
        ${(st.lanAlternatives || []).length ? `<details><summary class="small">¿El teléfono no abre la página?</summary><p class="small">Prueba con otra dirección de esta PC (misma red Wi-Fi):</p>
          <ul class="small">${st.lanAlternatives.map(u => `<li><code>${esc(u)}</code></li>`).join('')}</ul>
          <p class="muted small">Si nada abre: permite Python en el Firewall de Windows (redes privadas) y revisa que el router no aísle a los clientes Wi-Fi.</p></details>` : ''}</div></div>` : ''}</section>
      ${remoteCard(st)}
      <section class="dev-card ${st.monitoring ? 'ok' : ''}">${icon('mic', 26)}<div class="grow"><b>Micrófono de la PC</b><p class="muted small">${st.monitoring ? 'Escuchando. Las alertas llegan a los teléfonos conectados.' : st.simulate ? 'Modo simulación: sin micrófono.' : 'En pausa. Actívalo desde Inicio.'}</p></div></section>
      <section class="dev-card">${icon('captions', 26)}<div class="grow"><b>Subtítulos con Whisper</b><p class="muted small">${st.captions ? 'Activos.' : 'Se activan en Conversar. Funcionan sin internet.'}</p></div></section></div>`;
  }
  if (state.mode !== 'server') {
    return `<div class="stack"><section class="card stack"><div class="card-title">${icon('desktop', 22)}Vincular con tu PC</div>
      <p class="muted">Así recibes en el teléfono lo que oye la PC, y puedes usar salas y turnos con tu grupo.</p>
      ${stepCard(1, 'En la PC abre AlertaSilente', 'Ve a Dispositivos y activa «Permitir que los teléfonos se conecten» (mismo Wi-Fi) o «Enlace seguro por internet» (desde cualquier red).', 'blue')}
      ${stepCard(2, 'Escanea el código que aparece', 'Con la cámara del teléfono o con este botón.', 'amber', `<button class="btn" data-action="scan-pc" style="margin-top:8px">${icon('camera', 20)}Escanear el QR de la PC</button>`)}
      ${stepCard(3, 'Entra con tu cuenta de la PC', 'Listo: verás «PC conectada» en esta pantalla.', 'ok')}</section>
      ${nativeMic() ? `<section class="dev-card">${icon('lock', 26)}<div class="grow"><b>Escuchar con la pantalla bloqueada</b><p class="muted small" id="native-status">Consultando servicio Android…</p>
        <div class="row wrap"><button class="btn" data-action="native-start">Activar</button><button class="btn secondary" data-action="native-stop">Detener</button></div></div></section>` : ''}
      <section class="card stack-s"><div class="card-title">${icon('camera', 22)}Seguir un número en una pantalla</div><board-reader></board-reader></section></div>`;
  }
  const list = store.extra('devices', []), me = list.find(d => d.id === stream?.device);
  return `<div class="stack">
    <section class="dev-card ${state.serverOnline ? 'ok' : 'amber'}">${icon('desktop', 26)}<div class="grow"><b>${state.serverOnline ? 'PC conectada' : 'Reconectando con la PC…'}</b>
      <p class="muted small">${store.extra('pending', []).length} eventos pendientes de enviar · las alertas de la PC llegan aquí.</p>
      <button class="btn small secondary" data-action="device-test">${icon('refresh', 16)}Probar conexión</button></div></section>
    <section class="card stack-s"><div class="card-title">${icon('smartphone', 22)}Este teléfono</div>
      <label class="field"><span class="field-label">Nombre</span><input id="device-name" class="plain-input" maxlength="60" value="${esc(me?.name || 'Mi teléfono')}"></label>
      ${sw('device-receive', store.extra('receive', true), 'Recibir avisos de la PC', 'Vibra cuando la PC oye algo importante.')}
      <div class="row wrap"><button class="btn" data-action="device-save">${icon('check', 18)}Guardar</button><button class="btn secondary" data-action="device-push">${icon('bell', 18)}Avisos con la app cerrada</button></div></section>
    ${nativeMic() ? `<section class="dev-card">${icon('lock', 26)}<div class="grow"><b>Escuchar con la pantalla bloqueada</b><p class="muted small" id="native-status">Consultando servicio Android…</p>
      <div class="row wrap"><button class="btn" data-action="native-start">Activar</button><button class="btn secondary" data-action="native-stop">Detener</button></div></div></section>` : ''}
    <details class="card"><summary><b>Equipos vinculados y confirmaciones</b></summary><ul>${list.map(d => `<li>${esc(d.name)} · ${esc(fullDate(d.seen * 1000))}</li>`).join('')}</ul>
      ${store.extra('receipts', []).slice(0, 8).map(r => `<p class="small">${esc(store.events.find(e => e.eventId === r.event)?.title || 'Aviso de la PC')} · visto ${fullDate(r.seen * 1000)}</p>`).join('')}
      <button class="btn ghost small" data-action="device-unlink">${icon('logout', 16)}Desvincular y salir</button></details></div>`;
}

// ---------------------------------------------------------------- sonidos propios (solo en la PC)
function soundsView() {
  const st = host.status?.custom || { names: [], counts: {}, consent: false };
  const step = state.soundStep || 1, name = state.soundName || '';
  const n = st.counts[name] || 0, bg = st.counts.__fondo__ || st.counts['fondo'] || 0;
  return `<div class="stack"><section class="card stack"><div class="card-title">${icon('wave', 22)}Enseña un sonido de tu casa</div>
    <p class="muted">Por ejemplo tu timbre o el pitido de tu lavadora. Necesitas 3 grabaciones del sonido y 3 del ambiente normal.</p>
    <div class="steps-bar">${[1, 2, 3, 4].map(i => `<span class="${i < step ? 'done' : i === step ? 'now' : ''}"></span>`).join('')}</div>
    ${step === 1 ? `${sw('consent', st.consent, 'Autorizo guardar números que describen mis sonidos', 'Nunca se guarda el audio.')}
      <label class="field"><span class="field-label">Nombre del sonido</span><input id="sound-name" class="plain-input" maxlength="40" value="${esc(name)}" placeholder="timbre_casa"></label>
      <button class="chunky ok" data-action="sound-next">${icon('chevron-right', 26)}<span><b>Siguiente</b></span></button>` : ''}
    ${step === 2 ? `<p><b>Haz sonar «${esc(name)}»</b> y pulsa grabar (3 s). Grabaciones: <b>${n}</b>/3</p><div class="progress"><i style="width:${Math.min(100, n / 3 * 100)}%"></i></div>
      <button class="chunky amber" data-action="sound-rec">${icon('record', 26)}<span><b>Grabar 3 segundos</b></span></button>${n >= 3 ? `<button class="btn" data-action="sound-step" data-s="3">Siguiente</button>` : ''}` : ''}
    ${step === 3 ? `<p><b>Ahora el ambiente normal</b>, sin ese sonido. Grabaciones: <b>${bg}</b>/3</p><div class="progress"><i style="width:${Math.min(100, bg / 3 * 100)}%"></i></div>
      <button class="chunky blue" data-action="sound-bg">${icon('record', 26)}<span><b>Grabar el ambiente</b></span></button>${bg >= 3 ? `<button class="btn" data-action="sound-step" data-s="4">Siguiente</button>` : ''}` : ''}
    ${step === 4 ? `<p>Listo para aprender. Elige qué tan importante es:</p><div class="prio-pick">${[1, 2, 3, 4].map(p => `<button class="pp p${p} ${(state.soundPrio || 2) === p ? 'on' : ''}" data-action="sound-prio" data-v="${p}">${PRIORITY_LABEL[p]}</button>`).join('')}</div>
      <button class="chunky ok" data-action="sound-train">${icon('sparkle', 26)}<span><b>Aprender este sonido</b></span></button>` : ''}
    <p role="status" id="sound-status" class="muted">${esc(state.soundMsg || '')}</p></section>
    <section class="card stack-s"><h2>Sonidos que ya conoce</h2>${st.names.filter(x => x !== '__fondo__').map(x => `<div class="item">${icon('star', 22)}<div class="grow"><b>${esc(x)}</b><div class="m">${st.counts[x] || 0} ejemplos</div></div>
      <button class="btn ghost small" data-action="sound-remove" data-name="${esc(x)}">${icon('trash', 16)}Olvidar</button></div>`).join('') || '<p class="muted">Todavía ninguno.</p>'}</section></div>`;
}

function moreView() {
  const tiles = [['devices', 'Dispositivos', 'smartphone', state.hello?.cloud ? 'Sincronización de este equipo' : 'Conectar PC y teléfonos'], ['history', 'Historial', 'history', 'Alertas anteriores'], ['settings', 'Ajustes', 'sliders', 'Perfiles, sonidos y avisos'],
    ['sounds', 'Mis sonidos', 'wave', 'Enseña sonidos de tu casa'], ['account', 'Cuenta', 'user', 'Contraseña, rostro, instalar'], ['admin', 'Administración', 'shield', 'Usuarios y permisos']].filter(t => visible(t[0]));
  if (state.mode !== 'server') tiles.push(['rooms', 'Salas', 'users', 'Necesita la PC'], ['places', 'Turnos', 'ticket', 'Necesita la PC']);
  return `<div class="stack"><div class="tiles">${tiles.map(([id, l, ic, d]) => `<button class="tile" data-action="nav" data-view="${id}">${icon(ic, 30)}<b>${l}</b><small>${d}</small></button>`).join('')}</div></div>`;
}

function accountView() {
  const body = ui.accountCards();
  const iosHint = /iphone|ipad/i.test(navigator.userAgent) && !navigator.standalone;
  return `<div class="stack">${body}<section class="card stack"><h2>Datos de este dispositivo</h2><p>${state.hello?.cloud ? 'La nube sincroniza el historial de tu cuenta. Los videos personales de señas y las correcciones se guardan en este equipo.' : 'El historial y los videos personales de esta cuenta se guardan aquí. Los mensajes y las huellas de voz de las salas se guardan en la PC.'}</p><button class="btn secondary" data-action="clear-signs">Borrar mis videos de señas de este equipo</button></section>
    ${state.host ? '' : `<section class="card stack"><div class="card-title">${icon('smartphone', 22)}Instalar como aplicación</div>
      ${state.installEvt ? `<button class="btn" data-action="install">${icon('download', 20)}Instalar AlertaSilente</button>`
      : `<p class="muted small">${iosHint ? 'En iPhone: toca el botón Compartir y elige «Añadir a pantalla de inicio».' : matchMedia('(display-mode: standalone)').matches ? 'La aplicación ya está instalada.' : 'En Chrome: menú \u22ee \u2192 «Instalar aplicación» (o «Añadir a pantalla de inicio»).'}</p>`}</section>`}
    <section class="card stack"><div class="card-title">${icon('info', 22)}Acerca de</div><p class="muted small">AlertaSilente es una herramienta complementaria de accesibilidad. No reemplaza alarmas de incendio certificadas ni dispositivos médicos, y no es infalible.</p>
      <button class="btn ghost small" data-action="onboarding">${icon('sparkle', 16)}Ver la bienvenida otra vez</button></section></div>`;
}

// ---------------------------------------------------------------- bienvenida (primer uso)
function onboarding(step = 0) {
  const o = $('#onboard');
  const steps = [
    `${icon('wave', 64)}<h2>Bienvenida a AlertaSilente</h2><p>Escuchamos los sonidos importantes por ti y te avisamos con pantalla, luz y vibración. También puedes conversar con tu grupo leyendo lo que se dice.</p><p><b>${LIMITS}</b></p>`,
    `${icon('map-pin', 56)}<h2>¿Dónde la usarás más?</h2><div class="tiles">${Object.entries(PRESETS).map(([k, p]) => `<button class="tile" data-action="onb-preset" data-p="${k}">${icon(p.icon, 28)}<b>${p.label}</b><small>${p.desc}</small></button>`).join('')}</div>`,
    `${icon('vibrate', 56)}<h2>Así se siente una alerta</h2><p>Toca el botón: verás el aviso a pantalla completa y el teléfono vibrará.</p><button class="chunky amber" data-action="onb-test">${icon('bell', 28)}<span><b>Probar el timbre</b></span></button>`,
    `${icon('trophy', 64)}<h2>¡Todo listo!</h2><p>Pulsa <b>Escuchar</b> en Inicio cuando quieras que estemos atentos. En <b>Salas</b> conversas con tu grupo usando un código de 4 números.</p>`,
  ];
  o.innerHTML = `<div class="onb-card"><div class="steps-bar">${steps.map((_, i) => `<span class="${i < step ? 'done' : i === step ? 'now' : ''}"></span>`).join('')}</div>
    <div class="onb-body">${steps[step]}</div><div class="row spread"><button class="btn ghost" data-action="onb-skip">${step === steps.length - 1 ? 'Cerrar' : 'Saltar'}</button>
    ${step < steps.length - 1 ? `<button class="btn" data-action="onb-next" data-s="${step + 1}">Siguiente ${icon('chevron-right', 18)}</button>` : `<button class="btn" data-action="onb-skip">Empezar</button>`}</div></div>`;
  o.classList.add('show');
}
function applyPreset(k) {
  const p = PRESETS[k]; if (!p) return;
  store.update({ disabled: p.disabled(), priorityOverrides: p.prio, sensitivity: p.sensitivity });
  store.setExtra('preset', k); engine.setSettings(engineSettings(store.settings)); syncSettingsToServer(); questDone('preset');
}

// ---------------------------------------------------------------- acceso: dictado (el resto está en accounts_ui.js)
// Estados visibles junto al campo: escuchando -> procesando -> listo / error. Un segundo toque cancela.
function dictStatus(input, text, kind = '') {
  const field = input?.closest('.field'); if (!field) return;
  let el = field.querySelector('.dict-status');
  if (!el) { el = document.createElement('p'); el.className = 'dict-status small'; el.setAttribute('role', 'status'); el.setAttribute('aria-live', 'polite'); field.append(el); }
  el.textContent = text; el.dataset.kind = kind;
}
async function hostDictate(kind) {
  // En la ventana de la PC el reconocimiento del navegador no tiene servicio: se usa el micrófono de la PC y Whisper.
  const r = await fetch('/api/host/dictate', { method: 'POST', headers: apiHeaders, credentials: 'same-origin', body: JSON.stringify({ kind }) });
  const d = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(d.error || 'No se pudo dictar en la PC.');
  return d;
}
let dictBusy = false;
async function dictateInto(targetId, kind, btn) {
  const input = document.getElementById(targetId);
  if (dictationActive()) { cancelDictation(); return; }
  if (dictBusy) return;                                    // dictado de la PC en curso: no se apila otro
  if (!state.host && !speechSupported()) { toast('Este navegador no admite dictado. Usa el micrófono del teclado del celular.', 'err', 5500); input?.focus(); return; }
  if (kind === 'password' && !state.dictConsent) {
    const ok = await dialog({ title: 'Dictar una contraseña', ok: 'Dictar', checkbox: 'Estoy en un lugar privado y entiendo el aviso.',
      body: state.host ? 'Otras personas podrían oír lo que digas en voz alta. En la PC el audio se procesa en este equipo con Whisper y no se guarda.'
        : 'Otras personas podrían oír lo que digas en voz alta. Además, en este navegador el dictado puede procesarse en un servicio en línea. Si prefieres no enviar tu contraseña, escríbela con el teclado.' });
    if (!ok) return;
    state.dictConsent = true;
  }
  dictBusy = true;
  const resumeMonitor = !state.host && monitor?.running;   // el navegador no comparte bien el micrófono: se pausa la escucha
  if (resumeMonitor) monitor.stop();
  btn.classList.add('on'); btn.setAttribute('aria-pressed', 'true');
  dictStatus(input, kind === 'password' ? 'Escuchando… di tu contraseña. Toca el micrófono otra vez para cancelar.' : 'Escuchando… di tu usuario. Toca el micrófono otra vez para cancelar.', 'listening');
  try {
    let res;
    if (state.host) {
      dictStatus(input, 'Escuchando con el micrófono de la PC… (la primera vez Whisper tarda en cargar)', 'listening');
      res = await hostDictate(kind);
    } else {
      const text = await listenOnce({ lang: store.settings.captionLang, onState: st => dictStatus(input, st === 'processing' ? 'Procesando…' : 'Escuchando…', st) });
      res = normalizeCredential(text, kind);
    }
    if (!res.value) throw new Error('No se entendió. Inténtalo otra vez.');
    if (!input?.isConnected) return;                       // la pantalla cambió mientras se dictaba
    input.value = res.value; input.dispatchEvent(new Event('input', { bubbles: true }));
    const msg = kind === 'password' ? 'Contraseña dictada · ' + describePassword(res.value) + '. Pulsa el ojo para revisarla.'
      : 'Usuario: ' + res.value + (res.notes && res.notes.length ? ' (' + res.notes.join(', ') + ')' : '');
    dictStatus(input, msg, 'ok'); toast(msg);
  } catch (e) {
    const msg = e.message || 'No se pudo dictar.';
    dictStatus(input, msg, 'err'); if (!/cancelado/.test(msg)) toast(msg, 'err', 5000);
  } finally {
    dictBusy = false;
    btn.classList.remove('on'); btn.setAttribute('aria-pressed', 'false');
    if (resumeMonitor && state.user) toggleListening();
  }
}

// ---------------------------------------------------------------- render y eventos
function localSocial(kind) {
  return `<section class="card stack center">${icon(kind === 'rooms' ? 'users' : 'ticket', 48)}<h2>${kind === 'rooms' ? 'Salas con tu grupo' : 'Turnos de atención'}</h2>
    <p class="muted">Funcionan a través de la PC de la casa o del local. Conéctate una vez escaneando el código que muestra la PC.</p>
    <button class="chunky purple" data-action="scan-pc">${icon('qr', 28)}<span><b>Escanear el QR de la PC</b><small>En la PC: Dispositivos \u2192 Permitir teléfonos</small></span></button></section>`;
}
function renderView(scrollTop = true) {
  const v = $('#view'); if (!v) return;
  const server = state.mode === 'server';
  const views = {
    devices: devicesView, home: homeView, captions: captionsView, history: historyView, settings: settingsView, account: accountView, admin: () => ui.adminView(),
    more: moreView, sounds: soundsView,
    rooms: () => server ? `<social-rooms data-user="${esc(state.user)}" data-lang="${esc(store.settings.captionLang)}" data-cloud="${Boolean(state.hello?.cloud)}"></social-rooms>` : localSocial('rooms'),
    places: () => server ? `<turn-desk data-user="${esc(state.user)}"></turn-desk>` : localSocial('places'),
  };
  const keep = window.scrollY;
  if (state.view === 'history') void loadHistory();
  v.innerHTML = (views[state.view] || homeView)();
  if (!scrollTop) window.scrollTo(0, keep);
  document.body.dataset.view = state.view;
  if (state.view === 'home') placeUnseen();
  if (state.view === 'captions' && !state.captions.review) { const b = $('#cap-box'); if (b) b.scrollTop = b.scrollHeight; }
  if (state.view === 'devices') nativeStatus();
  if (state.view === 'admin' && !state.admin) ui.refreshAdmin();
  document.querySelectorAll('[data-action="nav"]').forEach(b => { if (isCurrent(b)) b.setAttribute('aria-current', 'page'); else b.removeAttribute('aria-current'); });
  renderChrome();
}
function selectStore() {
  store = new Store(rules.map(r => r.key), state.mode + '.' + state.user, DEFAULT_OFF());
  state.hist = { text: '', min: 0 };
  state.history = { rows: null, error: false, loading: false, dirty: true, visible: HISTORY_PAGE };
  state.cloudSync = 'idle';
  engine.setSettings(engineSettings(store.settings)); applyAppearance();
}
function startApp() {
  $('#app').innerHTML = shell();
  routeFromHash(false);
  renderView();
  // Bienvenida solo la primera vez en este dispositivo. Los navegadores automatizados (pruebas) la omiten;
  // se puede volver a ver desde Cuenta -> «Ver la bienvenida otra vez».
  if (!store.extra('onboarded', false) && !navigator.webdriver) { store.setExtra('onboarded', true); onboarding(0); }
}
function showAuth() { cancelDictation(); $('#app').innerHTML = ui.authScreen(); ui.bindStrength($('#app')); }
function routeFromHash(render = true) {
  const m = location.hash.match(/^#\/(\w+)(\?.*)?$/) || [];
  const v = m[1], q = new URLSearchParams((m[2] || '').slice(1));
  const code = q.get('code') || '', invite = q.get('join') || '', desk = q.get('desk') || '';
  if (v === 'rooms') {
    if (/^[0-9]{4}$/.test(code)) sessionStorage.setItem('as.joinCode', code);
    else if (/^[A-Za-z0-9_-]{10,64}$/.test(invite)) sessionStorage.setItem('as.invitation', invite);
  }
  if (v === 'places' && /^[0-9]{4}$/.test(desk)) sessionStorage.setItem('as.deskCode', desk);
  if ((v === 'rooms' || v === 'places') && m[2]) history.replaceState(history.state, '', '#/' + v);
  const prev = state.view;
  state.view = NAV_ALL.some(n => n[0] === v && visible(v)) ? v : 'home';
  // Auditoría del micrófono (edición 4): los subtítulos liberan el micrófono al salir de «Conversar»;
  // la escucha de sonidos sigue activa a propósito (es la función principal) y se detiene con su botón.
  if (prev === 'captions' && state.view !== 'captions' && state.captions.on) toggleCaptions();
  if (state.view === 'history' && prev !== state.view && state.history) state.history.dirty = true;
  if (render) renderView();
}

// ---------------------------------------------------------------- cuentas (pantallas en accounts_ui.js)
const ui = createAccountUI({
  state, $, esc, icon, toast, dialog, themeButton: () => themeButton(),
  auth: () => auth,
  showAuth: () => showAuth(),
  rerender: () => renderView(),
  onSignedIn: async () => {
    selectStore();
    if (state.mode === 'server') { await pullServerSettings(); openPcStream(); }
    else sessionStorage.setItem(LOCAL_SESSION, state.user);
    state.admin = null;
    const target = sessionStorage.getItem('as.joinCode') || sessionStorage.getItem('as.invitation') ? '#/rooms' : sessionStorage.getItem('as.deskCode') ? '#/places' : '#/home';
    history.replaceState(history.state, '', target);
    startApp();
  },
  clearOwned: async () => { await clearSigns(store.prefix); for (const k of Object.keys(localStorage)) if (k.startsWith(store.prefix)) localStorage.removeItem(k); },
  onSignedOut: async () => { await afterSignOut(); },
  onRoleLost: async () => { state.admin = null; if (state.view === 'admin') location.hash = '#/account'; startApp(); },
});
async function stopListeningAndStream() {
  if (state.captions.on) await toggleCaptions();
  if (nativeMic()) nativeMic().stop().catch(() => {});
  if (state.host) { hostCall('monitor', { on: false }).catch(() => {}); hostOff?.(); closeHost(); }
  state.captions = initialCaptions();
  state.trial = null; state.trialText = ''; state.recent = []; state.lastAlert = null; state.top = null; state.unseenMem = []; state.open = {};
  pendingAlerts.length = 0; hideOverlay();
  monitor && monitor.stop(); if (stream) { stream.close(); stream = null; }
}
async function afterSignOut() {
  clearTimeout(syncTimer); sessionStorage.removeItem(LOCAL_SESSION); await stopListeningAndStream(); sessionStorage.removeItem(WAS_LISTENING); state.serverOnline = false; state.dictConsent = false;
  state.account = null; state.user = null; state.admin = null; state.authScreen = 'login';
  state.hello = await auth.hello().catch(() => state.hello);
  showAuth();
}
async function signOut() { if (stream?.mutePush) await stream.mutePush().catch(() => {}); if (state.captions.on) await toggleCaptions(); await auth.logout(); await afterSignOut(); }

async function soundCall(body, msg) {
  state.soundMsg = msg; renderView(false);
  try { const r = await hostCall('custom', body); state.soundMsg = r.accuracy != null ? `Aprendido. Acierto en validación: ${Math.round(r.accuracy * 100)} %.` : ''; return r; }
  catch (e) { state.soundMsg = e.message; throw e; } finally { renderView(false); }
}

const actions = {
  nav: el => { if (el.dataset.view === 'admin') state.admin = null; location.hash = '#/' + el.dataset.view; },
  listen: () => toggleListening(),
  sim: el => simulate(el.dataset.key),
  dismiss: () => hideOverlay(true),
  'seen-all': () => { saveUnseen([]); $('.listen')?.focus(); },
  'alert-feedback': el => {
    if (currentAlert?.source === 'simulated') toast('Es una prueba: no se aprende nada. Con un sonido real, esta respuesta ajusta ese aviso.', '', 6000);
    else if (currentAlert) recordFeedback(currentAlert, el.dataset.value);
    hideOverlay(true);
  },
  preset: el => { applyPreset(el.dataset.p); renderView(false); toast(`Perfil «${PRESETS[el.dataset.p].label}» activado.`); },
  sens: el => { store.update({ sensitivity: +el.dataset.v }); engine.setSettings(engineSettings(store.settings)); syncSettingsToServer(); store.setExtra('preset', null); renderView(false); },
  'rule-prio': el => { const o = { ...store.settings.priorityOverrides }; const r = ruleOf(el.dataset.key); +el.dataset.v === r.priority ? delete o[r.key] : (o[r.key] = +el.dataset.v);
    store.update({ priorityOverrides: o }); engine.setSettings(engineSettings(store.settings)); syncSettingsToServer(); renderView(false); },
  'scan-pc': async () => {
    try { const t = await scanQR('Escanea el QR que muestra la PC'); if (!t) return;
      const u = new URL(t); if (!/^https?:$/.test(u.protocol)) throw new Error();
      toast(window.Capacitor?.isNativePlatform?.() ? 'Se abrirá en tu navegador: entra con tu cuenta de la PC.' : 'Abriendo AlertaSilente de la PC…'); location.href = u.href;
    } catch (e) { toast(e.message && e.message.length > 3 ? e.message : 'Ese QR no es de AlertaSilente.', 'err'); }
  },
  onboarding: () => onboarding(0),
  'onb-next': el => onboarding(+el.dataset.s),
  'onb-skip': () => { $('#onboard').classList.remove('show'); $('#onboard').innerHTML = ''; },
  'onb-preset': el => { applyPreset(el.dataset.p); onboarding(2); },
  'onb-test': () => { simulate('doorbell'); setTimeout(() => onboarding(3), 400); },
  compare: async el => {
    el.disabled = true;
    const ctx = new AudioContext();
    try {
      const data = await fetch('samples/knock.wav'); if (!data.ok) throw new Error('Muestra no disponible.');
      const pcm = await ctx.decodeAudioData(await data.arrayBuffer());
      const off = new OfflineAudioContext(1, Math.ceil(pcm.duration * 16000), 16000), src = off.createBufferSource(); src.buffer = pcm; src.connect(off.destination); src.start();
      const audio = (await off.startRendering()).getChannelData(0); const model = new Yamnet(); await model.load();
      try {
        const engines = [0.25, 0.8].map(sensitivity => new AlertEngine(rules, { ...engineSettings(store.settings), sensitivity }));
        const results = [[], []];
        for (let end = 32000; end <= audio.length; end += 8000) {
          const scores = model.resultFrom(await model.analyze(audio.subarray(end - 32000, end)), rules);
          engines.forEach((e, i) => e.process(scores, end / 16000).forEach(a => results[i].push(a.title)));
        }
        state.trialText = 'Muestra grabada · golpes en puerta. Sensibilidad 25 %: ' + (results[0].join(', ') || 'sin aviso') + '. Sensibilidad 80 %: ' + (results[1].join(', ') || 'sin aviso') + '.';
      } finally { model.model?.delete?.(); }
    } catch (e) { state.trialText = e.message; } finally { ctx.close(); el.disabled = false; if ($('#trial-result')) $('#trial-result').textContent = state.trialText; }
  },
  trial: async () => {
    if (!monitor.running && !nativeActive) { toast('Primero inicia la escucha con el micrófono.', 'err'); return; }
    if (state.trial) return;
    const key = $('#trial-rule').value; const session = monitor.session;
    state.trial = { key, hit: false }; state.trialText = 'Haz sonar ' + ruleOf(key).label + ' ahora. Esperando 8 segundos…'; $('#trial-result').textContent = state.trialText;
    setTimeout(() => { if (!state.trial) return; const result = state.trial.hit; state.trial = null;
      if (session !== monitor.session) return; const trials = store.extra('trials', {}); const a = trials[key] || []; a.push(result); trials[key] = a.slice(-3); store.setExtra('trials', trials);
      state.trialText = ruleOf(key).label + ': ' + trials[key].filter(Boolean).length + ' de ' + trials[key].length + ' últimos intentos detectados.'; if ($('#trial-result')) $('#trial-result').textContent = state.trialText;
    }, 8000);
  },
  'ambient-forget': async () => {
    if (state.host) { try { await hostCall('ambient', { op: 'forget' }); } catch (e) { toast(e.message, 'err'); return; } }
    else forgetAmbient();
    toast('Listo: volverá a aprender el ruido de este lugar.'); renderView(false);
  },
  'copy-remote': async () => { const u = host.status?.remote?.url; if (!u) return;
    try { await navigator.clipboard.writeText(u); toast('Enlace copiado.'); } catch { toast('Copia el enlace a mano: ' + u, '', 8000); } },
  'share-remote': async () => { const u = host.status?.remote?.url; if (u) { try { await navigator.share({ title: 'AlertaSilente', text: 'Conéctate a AlertaSilente:', url: u }); } catch { /* cancelado */ } } },
  'learn-reset': async () => {
    if (!(await dialog({ title: 'Olvidar lo aprendido', body: 'Se borran tus correcciones y todos los sonidos vuelven a avisar como al principio.', ok: 'Olvidar', danger: true }))) return;
    if (state.host) { try { state.adaptation = await api('/api/adaptation', { op: 'reset' }); } catch (e) { toast(e.message, 'err'); return; } }
    else { store.setExtra('feedback', []); relearnLocal(); }
    toast('Listo: se olvidó lo aprendido.'); renderView(false);
  },
  'clear-signs': async () => { if (await dialog({ title: 'Borrar mis videos', body: 'Se borrarán los videos en señas de tu cuenta de este equipo.', ok: 'Borrar' })) { await clearSigns(store.prefix); toast('Videos borrados.'); } },
  review: () => { state.captions.review = !state.captions.review; state.captions.since = state.captions.lineId; renderCaptionsOnly(); },
  phrases: async () => {
    const lang = $('#caption-language').value;
    const restart = !state.host && state.captions.on && lang !== store.settings.captionLang;
    store.update({ captionLang: lang }); applyAppearance(); syncSettingsToServer();
    store.setExtra('phrases', $('#my-phrases').value.split('\n').map(t => t.trim().slice(0, 600)).filter(Boolean).slice(0, 30));
    store.setExtra('speakQuick', $('#quick-voice').checked);
    renderView(false);
    if (restart) { await toggleCaptions(); await toggleCaptions(); }
    toast('Preferencias guardadas.');
  },
  'native-start': async () => { try { monitor.stop(); store.setExtra('nativeSince', Date.now()); await nativeMic().start({ ...engineSettings(store.settings), historyOnly: store.extra('historyOnly', []), vibration: store.settings.vibration }); await nativeStatus(); } catch (e) { toast(e.message, 'err'); } },
  'native-stop': async () => { await nativeMic().stop(); await nativeStatus(); },
  'cloud-retry': () => { void stream?.retry?.(); },
  'history-refresh': invalidateHistory,
  'history-more': () => { state.history.visible += HISTORY_PAGE; updateHistoryResults(); },
  'device-save': async () => { try { await stream.configure($('#device-name').value, $('#device-receive').checked); toast('Dispositivo actualizado.'); renderView(false); } catch (e) { toast(e.message, 'err'); } },
  'device-test': async () => { try { await stream.call('poll'); toast('La PC respondió.'); } catch (e) { toast(e.message, 'err'); } },
  'device-push': async () => { try { await stream.subscribe(); toast('Notificaciones vinculadas.'); } catch (e) { toast(e.message, 'err'); } },
  'device-unlink': async () => { try { await stream.unlink(); await signOut(); } catch (e) { toast(e.message, 'err'); } },
  'sound-next': async () => { const n = $('#sound-name').value.trim(); if (!n) { toast('Escribe un nombre para tu sonido.', 'err'); return; }
    if (!$('#consent').checked) { toast('Marca la autorización para continuar.', 'err'); return; } state.soundName = n; state.soundStep = 2; renderView(false); },
  'sound-step': el => { state.soundStep = +el.dataset.s; renderView(false); },
  'sound-rec': () => soundCall({ op: 'record', name: state.soundName }, 'Grabando 3 segundos…').catch(() => {}),
  'sound-bg': () => soundCall({ op: 'record', background: true }, 'Grabando el ambiente…').catch(() => {}),
  'sound-prio': el => { state.soundPrio = +el.dataset.v; renderView(false); },
  'sound-train': () => soundCall({ op: 'train', priority: state.soundPrio || 2 }, 'Aprendiendo…').then(() => { state.soundStep = 1; state.soundName = ''; }).catch(() => {}),
  'sound-remove': el => soundCall({ op: 'remove', name: el.dataset.name }, '').catch(() => {}),
  captions: () => toggleCaptions(),
  quick: el => { const text = quickPhrases()[+el.dataset.i]; appendCaption('me', text); if (canSpeak() && store.extra('speakQuick', false)) sayCaption(text); renderCaptionsOnly(); },
  export: el => {
    const fmt = el.dataset.fmt || 'csv';
    if (state.host) { const a = document.createElement('a'); a.href = '/api/events/export?format=' + fmt; a.download = ''; document.body.append(a); a.click(); a.remove(); toast('Se guardó en la carpeta Descargas de la PC.'); return; }
    const body = fmt === 'json' ? JSON.stringify(store.bundle(), null, 1) : '\ufeff' + store.csv();
    const blob = new Blob([body], { type: fmt === 'json' ? 'application/json' : 'text/csv;charset=utf-8' });
    const a = document.createElement('a'); a.href = URL.createObjectURL(blob);
    a.download = `alertasilente-${fmt === 'json' ? 'respaldo' : 'historial'}-${new Date().toISOString().slice(0, 10)}.${fmt}`;
    document.body.append(a); a.click(); a.remove(); setTimeout(() => URL.revokeObjectURL(a.href), 2000);
  },
  'clear-history': async () => { if (await dialog({ title: 'Borrar historial', body: 'Se eliminarán todas las alertas guardadas en este dispositivo.', ok: 'Borrar', danger: true })) { store.clearEvents(); saveUnseen([]); renderView(); toast('Historial borrado.'); } },
  theme: el => { if (el.dataset.v === 'auto') { try { localStorage.removeItem(DEVICE_THEME); } catch { /* sin almacenamiento */ } }
    store.update({ theme: el.dataset.v }); applyAppearance(); syncSettingsToServer(); renderView(false); },
  'theme-toggle': () => toggleTheme(),
  'test-vib': () => { if (navigator.vibrate) { navigator.vibrate(vibration[$('#vib-priority')?.value || '3']); toast('Vibración enviada.'); } else toast('Este dispositivo no admite vibración desde el navegador.', 'err', 5000); },
  wipe: async () => {
    if (!(await dialog({ title: 'Borrar todos mis datos', body: 'Se eliminarán ajustes, historial, todas las cuentas y los rostros registrados de este dispositivo. No se puede deshacer.', ok: 'Continuar', danger: true }))) return;
    try {
      if (state.account) {
        if (state.mode === 'server') { toast('Los datos de la computadora se borran con «python backend/main.py wipe» o desde la administración.', 'err', 6500); return; }
        if (state.account.role !== 'admin') { toast('Solo un administrador puede borrar todos los datos.', 'err', 5000); return; }
        const pw = await ui.askPassword('Borrar todos mis datos', 'Escribe tu contraseña de administrador para confirmar.');
        if (pw === null) return;
        await auth.wipe(pw);
      }
      await new Promise((resolve, reject) => { const req = indexedDB.deleteDatabase('alertasilente-signs'); req.onsuccess = resolve; req.onerror = () => reject(req.error); });
      store.wipeAll(); state.recent = []; state.lastAlert = null; state.unseenMem = []; applyAppearance(); engine.setSettings(engineSettings(store.settings));
      toast('Datos borrados.');
      await signOut(true);
    } catch (e) { toast(e.message || 'No se pudo borrar.', 'err', 5000); }
  },
  offline: async el => {
    const reg = await navigator.serviceWorker?.ready.catch(() => null);
    if (!reg || !reg.active) { toast('El modo sin conexión necesita una conexión segura (https) o la app instalada.', 'err', 5500); return; }
    el.disabled = true; el.lastChild.textContent = 'Descargando…';
    navigator.serviceWorker.addEventListener('message', function once(e) { if (e.data === 'precache-done' || e.data === 'precache-failed') { navigator.serviceWorker.removeEventListener('message', once); el.disabled = false; el.lastChild.textContent = 'Guardar para usar sin internet'; toast(e.data === 'precache-done' ? 'Listo: ya funciona sin internet.' : 'No se pudo descargar. Revisa tu conexión.', e.data === 'precache-done' ? '' : 'err'); } });
    reg.active.postMessage('precache-heavy');
  },
  install: async () => { const e = state.installEvt; if (!e) return; e.prompt(); await e.userChoice; state.installEvt = null; renderView(); },
  logout: async () => { await signOut(); },
  ...ui.actions,
  dictate: el => dictateInto(el.dataset.target, el.dataset.kind, el),
  'toggle-pass': el => { const i = document.getElementById(el.dataset.target); const show = i.type === 'password'; i.type = show ? 'text' : 'password'; el.setAttribute('aria-pressed', String(show)); el.innerHTML = icon(show ? 'eye-off' : 'eye', 22); },
};

function onChange(e) {
  const t = e.target, s = store.settings;
  const save = patch => { store.update(patch); engine.setSettings(engineSettings(store.settings)); syncSettingsToServer(); };
  if (t.dataset.historyOnly) { const keys = new Set(store.extra('historyOnly', [])); if (t.checked) keys.add(t.dataset.historyOnly); else keys.delete(t.dataset.historyOnly); store.setExtra('historyOnly', [...keys]); return; }
  if (t.dataset.policy) return ui.policyChanged(t);
  if (t.id === 'import-file' && t.files && t.files[0]) { importBackup(t.files[0]).finally(() => { t.value = ''; }); return; }
  if (t.id === 'adaptive-toggle') { setAdaptive(t.checked); return; }
  if (t.id === 'ambient-toggle') { store.setExtra('ambientFilter', t.checked); if (!t.checked) { saveAmbient(); ambient = null; } syncSettingsToServer(); return; }
  if (t.id === 'remote-toggle') {
    if (t.checked && !host.status?.lan) toast('También se activa el acceso de los teléfonos.');
    hostCall('remote', { on: t.checked }).then(() => refreshHost()).catch(err => { toast(err.message, 'err', 6000); t.checked = false; });
    return;
  }
  if (t.id === 'lan-toggle') { hostCall('lan', { on: t.checked }).then(st => { if (st.lan) questDone('linked'); renderView(false); }).catch(err => { toast(err.message, 'err', 6000); t.checked = false; }); return; }
  if (t.id === 'consent') { hostCall('custom', { op: 'consent', value: t.checked }).catch(err => toast(err.message, 'err')); return; }
  if (t.id === 'sens') { save({ sensitivity: t.value / 100 }); $('#sens-text').textContent = t.value + ' %'; store.setExtra('preset', null); }
  else if (t.id === 'conf-k' || t.id === 'conf-n') { const k = +$('#conf-k').value, n = +$('#conf-n').value; save({ confirmN: n, confirmK: Math.min(k, n) }); if (t.id === 'conf-n') renderView(false); }
  else if (t.dataset.ruleOn) { const off = new Set(s.disabled); t.checked ? off.delete(t.dataset.ruleOn) : off.add(t.dataset.ruleOn); save({ disabled: [...off] }); store.setExtra('preset', null); t.closest('.rule-row').classList.toggle('off', !t.checked); }
  else if (t.id === 's-vib') save({ vibration: t.checked });
  else if (t.id === 's-flash') save({ flash: t.checked });
  else if (t.id === 's-notif') {
    if (t.checked && 'Notification' in window) Notification.requestPermission().then(p => { save({ notifications: p === 'granted' }); if (p !== 'granted') { t.checked = false; toast('Permiso de notificaciones denegado.', 'err'); } });
    else save({ notifications: false });
  }
  else if (t.id === 's-contrast') { save({ highContrast: t.checked }); applyAppearance(); }
  else if (t.id === 's-font') { save({ fontScale: t.value / 10 }); applyAppearance(); }
  else if (t.id === 's-ret') { save({ retentionDays: +t.value }); store.purge(); }
  else if (t.id === 'h-text' || t.id === 'h-min') {
    if (t.id === 'h-text') {
      if (e.type !== 'input') return;
      state.hist.text = t.value;
    }
    else state.hist.min = +t.value;
    state.history.visible = HISTORY_PAGE;
    updateHistoryResults();
  }
}

document.addEventListener('click', e => {
  const el = e.target.closest('[data-action]'); if (!el) return;
  const fn = actions[el.dataset.action]; if (fn) fn(el, e);
});
document.addEventListener('change', onChange);
// Lo plegado en Inicio sigue como lo dejó la persona aunque llegue un aviso y la vista se vuelva a pintar.
document.addEventListener('toggle', e => { const id = e.target.dataset?.fold; if (id) state.open[id] = e.target.open; }, true);
document.addEventListener('input', e => {
  if (e.target.id === 'h-text' || e.target.id === 'sens') onChange(e);
  if (e.target.id === 'say-text') state.captions.draft = e.target.value;
});
document.addEventListener('submit', e => {
  const f = e.target.closest('form[data-form]'); if (!f) return;
  e.preventDefault();
  if (f.dataset.form === 'auth') ui.submit(f);
  if (f.dataset.form === 'say') {
    const input = $('#say-text'), text = input.value.trim();
    if (!text) { input.focus(); return; }
    appendCaption('me', text);
    if (e.submitter?.value === 'voice') sayCaption(text);
    input.value = ''; state.captions.draft = ''; renderCaptionsOnly();
  }
});
document.addEventListener('keydown', e => { if (e.key === 'Escape' && currentAlert) hideOverlay(true); });
window.addEventListener('hashchange', () => { if ($('#view')) routeFromHash(); });
window.addEventListener('beforeinstallprompt', e => { e.preventDefault(); state.installEvt = e; if (state.view === 'account') renderView(); });
document.addEventListener('visibilitychange', () => { if (!document.hidden && state.listen === 'listening' && !state.host) acquireWakeLock(); });
matchMedia('(prefers-color-scheme: dark)').addEventListener?.('change', () => store && applyAppearance());

// ---------------------------------------------------------------- arranque
const LOCAL_SESSION = 'as.localSession', WAS_LISTENING = 'as.wasListening';
async function boot() {
  routeFromHash(false);
  try {
    const data = await (await fetch('data/rules.json')).json();
    rules = data.rules; vibration = Object.fromEntries(Object.entries(data.vibration).map(([k, v]) => [k, v[0] === 0 ? v.slice(1) : v]));
  } catch { $('#app').innerHTML = '<p style="padding:24px">No se pudieron cargar los datos de la app. Revisa tu conexión.</p>'; return; }
  store = new Store(rules.map(r => r.key), '', DEFAULT_OFF());
  applyAppearance();
  engine = new AlertEngine(rules, engineSettings(store.settings));
  yamnet = new Yamnet();
  monitor = new Monitor({ yamnet, engine, rules, onAlert: deliverAlert, onStatus, onLevel, ambient: currentAmbient, onStop: saveAmbient });
  const native = Boolean(window.Capacitor && window.Capacitor.isNativePlatform && window.Capacitor.isNativePlatform());
  const server = native ? null : await detectServer();           // la app instalada nunca depende de una computadora
  state.sharedUnavailable = Boolean(server?.unavailable);
  if (server && !server.unavailable) {
    state.mode = 'server'; auth = new ServerAccounts(server);
    await auth.init();
  } else {
    auth = await new LocalAccounts(await openDatabase()).init();
    auth.session = sessionStorage.getItem(LOCAL_SESSION);
    const me = await auth.me();
    if (me && !me.mustChange) { state.account = me; state.user = me.username; selectStore(); }
    else { auth.session = null; sessionStorage.removeItem(LOCAL_SESSION); }
  }
  if (state.user && sessionStorage.getItem(WAS_LISTENING)) state.status = 'La escucha se detuvo al recargar. Toca «Escuchar» para seguir.';
  state.hello = await auth.hello(server);
  state.host = Boolean(state.hello.host);
  document.documentElement.dataset.host = state.host ? 'pc' : '';
  if (state.mode === 'server' && state.hello.user && !state.hello.mustChange) {
    state.account = await auth.me(); state.user = state.account && state.account.username;
    if (state.user) { selectStore(); await pullServerSettings(); openPcStream(); }
  } else if (state.hello.mustChange) { state.authScreen = 'change'; }
  if ('serviceWorker' in navigator && window.isSecureContext && !native && !state.host) navigator.serviceWorker.register('sw.js').catch(() => {});
  if (!state.user) { state.authScreen = state.hello.mustChange ? 'change' : 'login'; showAuth(); } else startApp();
}
setInterval(() => { if (!document.hidden && nativeMic()) nativeStatus(); }, 1800);
setInterval(() => { if (monitor?.running) saveAmbient(); }, 120000);   // el perfil del lugar se guarda cada 2 min
boot();
