// Piezas compartidas de la interfaz (edición 3): voz sintética, aviso sonoro, vibración, avatares,
// teclado de 4 dígitos, lector de códigos QR y conexión con la ventana de la PC (modo anfitrión).
import { icon } from './icons.js';
import { apiHeaders } from './auth.js';

export const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));

// ---------------------------------------------------------------- servidor
export async function api(path, body, method) {
  let r;
  try {
    r = await fetch(path, body === undefined && !method ? { credentials: 'same-origin' }
      : { method: method || 'POST', headers: apiHeaders, credentials: 'same-origin', body: JSON.stringify(body ?? {}) });
  } catch { throw new Error('No se pudo conectar con el servidor. Revisa tu conexión.'); }
  let data = {};
  try { data = await r.json(); } catch { /* respuesta vacía */ }
  if (!r.ok) {
    const error = new Error(data.error || 'No se pudo conectar con el servidor.');
    error.status = r.status;
    throw error;
  }
  return data;
}

// ---------------------------------------------------------------- canal en vivo con latido y reconexión (edición 4)
/** EventSource que no se queda «muerto»: el servidor manda `ping` cada 15 s; si pasan 40 s sin noticias o el
 *  navegador cerró el canal (PC reiniciada, Wi-Fi caído, teléfono en ahorro de energía), se reconecta solo con espera
 *  creciente (1, 2, 4… hasta 30 s). `onOpen` se llama en CADA (re)conexión para pedir lo que se perdió mientras tanto.
 *  `onState(true|false)` avisa a la interfaz si hay conexión. */
// El enlace temporal de Cloudflare (trycloudflare.com) no transmite eventos en vivo (SSE): ahí se usa solo el sondeo
// periódico, más frecuente. En la red local y con Tailscale el canal en vivo funciona normal.
export const sseBlocked = typeof location !== 'undefined' && /\.trycloudflare\.com$/i.test(location.hostname);
export const pollMs = sseBlocked ? 2500 : 6000;
export function liveStream(url, handlers = {}, { onOpen = () => {}, onState = () => {}, staleMs = 40000 } = {}) {
  if (sseBlocked) {
    setTimeout(() => { try { onState(true); onOpen(); } catch { /* interfaz */ } }, 0);
    return { get source() { return null; }, get connected() { return false; }, close() {} };
  }
  let es = null, last = Date.now(), wait = 1000, timer = null, closed = false, up = null;
  const setUp = v => { if (v !== up) { up = v; try { onState(v); } catch { /* interfaz */ } } };
  const open = () => {
    if (closed) return;
    es = new EventSource(url);
    last = Date.now();
    es.onopen = () => { last = Date.now(); wait = 1000; setUp(true); try { onOpen(); } catch { /* resincronizar */ } };
    es.addEventListener('ping', () => { last = Date.now(); setUp(true); });
    for (const [name, fn] of Object.entries(handlers)) {
      es.addEventListener(name, e => { last = Date.now(); let d = {}; try { d = JSON.parse(e.data); } catch { /* ignorar */ } fn(d, e); });
    }
    es.onerror = () => { if (es.readyState === 2) reconnect(); else setUp(false); };
  };
  const reconnect = () => {
    if (closed) return;
    setUp(false);
    try { es && es.close(); } catch { /* ya cerrado */ }
    clearTimeout(timer); timer = setTimeout(open, wait); wait = Math.min(30000, wait * 2);
  };
  const watchdog = setInterval(() => { if (!closed && es && (es.readyState === 2 || Date.now() - last > staleMs)) reconnect(); }, 5000);
  const online = () => { if (!up) { wait = 1000; reconnect(); } };
  window.addEventListener('online', online);
  open();
  return {
    get source() { return es; }, get connected() { return Boolean(up); },
    close() { closed = true; clearInterval(watchdog); clearTimeout(timer); window.removeEventListener('online', online); try { es && es.close(); } catch { /* ya cerrado */ } },
  };
}

// ---------------------------------------------------------------- modo anfitrión (ventana de la PC)
export const host = { on: false, status: null, listeners: new Set(), stream: null };
export function enableHost(on) {
  host.on = Boolean(on);
  if (!host.on || host.stream || !window.EventSource) return;
  const handlers = Object.fromEntries(['status', 'caption', 'captionError', 'pcalert', 'error', 'lan', 'remote'].map(name =>
    [name, d => { for (const fn of host.listeners) fn(name, d); }]));
  host.stream = liveStream('/api/host/stream', handlers, { onOpen: () => { for (const fn of host.listeners) fn('reconnected', {}); } });
}
export function onHost(fn) { host.listeners.add(fn); return () => host.listeners.delete(fn); }
export function closeHost() { host.stream?.close(); host.stream = null; host.on = false; host.listeners.clear(); }
export async function hostCall(what, body = {}) { host.status = await api('/api/host/' + what, body); return host.status; }
export async function hostStatus() { host.status = await api('/api/host/status'); return host.status; }

// ---------------------------------------------------------------- voz, sonido y vibración
let voiceLang = 'es-PE';
export function setVoiceLang(lang) { voiceLang = lang || 'es-PE'; }
export const canSpeak = () => host.on || 'speechSynthesis' in window;

/** Lee un texto en voz alta. En la ventana de la PC usa la voz del sistema (pyttsx3); en el teléfono, la del navegador. */
export async function speak(text, { lang } = {}) {
  if (!text) return false;
  if (host.on) { try { await api('/api/host/speak', { text }); return true; } catch { /* sigue con la del navegador */ } }
  if (!('speechSynthesis' in window)) return false;
  const u = new SpeechSynthesisUtterance(text);
  u.lang = lang || voiceLang; u.rate = 1; u.pitch = 1;
  speechSynthesis.cancel(); speechSynthesis.speak(u);
  return true;
}

let audioCtx = null;
/** Tres tonos breves para que las personas oyentes miren la pantalla (no se usa para avisar a la persona sorda). */
export function chime(kind = 'attention') {
  try {
    audioCtx ||= new (window.AudioContext || window.webkitAudioContext)();
    const notes = kind === 'attention' ? [880, 1175, 1568] : kind === 'floor' ? [660, 880] : [523];
    notes.forEach((f, i) => {
      const o = audioCtx.createOscillator(), g = audioCtx.createGain(), t = audioCtx.currentTime + i * 0.16;
      o.type = 'sine'; o.frequency.value = f;
      g.gain.setValueAtTime(0.0001, t); g.gain.exponentialRampToValueAtTime(0.25, t + 0.02); g.gain.exponentialRampToValueAtTime(0.0001, t + 0.15);
      o.connect(g).connect(audioCtx.destination); o.start(t); o.stop(t + 0.16);
    });
  } catch { /* sin audio */ }
}
export function buzz(pattern = [120, 60, 120]) { try { navigator.vibrate?.(pattern); } catch { /* sin vibración */ } }

// ---------------------------------------------------------------- avatares
export const AVATAR_LABEL = { user: 'Persona', home: 'Casa', paw: 'Huella', sun: 'Sol', star: 'Estrella', bell: 'Campana',
  cat: 'Gato', heart: 'Corazón', leaf: 'Hoja', music: 'Música', smile: 'Sonrisa', rocket: 'Cohete' };
const COLORS = ['#1F78B4', '#2E8B57', '#8E44AD', '#C0392B', '#D35400', '#16A085', '#B7950B', '#2C3E50', '#AD1457', '#00838F'];
/** Mismo color estable que rooms.color_for de Python. */
export function colorFor(user) {
  let h = 0;
  for (const ch of String(user)) h = (Math.imul(h, 31) + ch.codePointAt(0)) >>> 0;
  return COLORS[h % COLORS.length];
}
export function avatar(p, size = 44, extra = '') {
  const color = p.color || colorFor(p.user || '');
  const name = AVATAR_LABEL[p.avatar] ? p.avatar : 'user';
  return `<span class="av ${extra}" style="--av:${esc(color)};width:${size}px;height:${size}px" aria-hidden="true">${icon(name, Math.round(size * 0.5))}</span>`;
}

// ---------------------------------------------------------------- teclado de 4 dígitos
/** Devuelve el HTML de un teclado numérico grande. `id` identifica el grupo; las teclas usan data-key. */
export function keypadHtml(id, label = 'Código de 4 números') {
  const keys = ['1', '2', '3', '4', '5', '6', '7', '8', '9', 'borrar', '0', 'ok'];
  return `<div class="keypad" data-keypad="${esc(id)}" role="group" aria-label="${esc(label)}">
    <div class="code-boxes" aria-live="polite">${[0, 1, 2, 3].map(i => `<span class="code-box" data-i="${i}"></span>`).join('')}</div>
    <div class="keys">${keys.map(k => `<button type="button" class="key ${k === 'ok' ? 'go' : ''}" data-key="${k}"
      aria-label="${k === 'borrar' ? 'Borrar' : k === 'ok' ? 'Entrar' : k}">${k === 'borrar' ? icon('chevron-left', 26) : k === 'ok' ? icon('check', 26) : k}</button>`).join('')}</div>
    <input class="sr-only" inputmode="numeric" maxlength="4" aria-label="${esc(label)}" data-code-input></div>`;
}
/** Conecta el teclado: llama a onDone(código) al completar 4 dígitos. Acepta también el teclado físico. */
export function bindKeypad(root, onDone) {
  const pad = root.querySelector('[data-keypad]');
  if (!pad) return () => {};
  let code = '', pending = false;
  const input = pad.querySelector('[data-code-input]');
  const paint = () => {
    if (input.value !== code) input.value = code;
    pad.querySelectorAll('.code-box').forEach((b, i) => { b.textContent = code[i] || ''; b.classList.toggle('filled', i < code.length); b.classList.toggle('next', i === code.length); });
  };
  const submit = async () => {
    if (pending || code.length !== 4) return;
    pending = true;
    try { await onDone(code); } finally { pending = false; }
  };
  const push = k => {
    if (pending) return;
    if (k === 'ok') { submit(); return; }
    if (k === 'borrar') code = code.slice(0, -1);
    else if (/^\d$/.test(k) && code.length < 4) code += k;
    else return;
    paint();
    if (code.length === 4) submit();
  };
  pad.addEventListener('click', e => { const b = e.target.closest('[data-key]'); if (b) push(b.dataset.key); });
  pad.addEventListener('keydown', e => {
    if (e.target === input) {
      if (e.key === 'Enter') { e.preventDefault(); submit(); }
      return;
    }
    if (/^\d$/.test(e.key) || e.key === 'Backspace') {
      e.preventDefault(); push(e.key === 'Backspace' ? 'borrar' : e.key);
    }
  });
  input.addEventListener('input', () => {
    if (!pending) code = input.value.replace(/\D/g, '').slice(0, 4);
    paint();
    if (code.length === 4) submit();
  });
  paint();
  return { reset() { code = ''; input.value = ''; paint(); pad.classList.remove('shake'); void pad.offsetWidth; pad.classList.add('shake'); } };
}

// ---------------------------------------------------------------- lector de QR con la cámara
let jsqrLoading = null;
function loadJsQR() {
  if (window.jsQR) return Promise.resolve(window.jsQR);
  jsqrLoading ||= new Promise((ok, fail) => { const s = document.createElement('script'); s.src = 'vendor/qr/jsQR.js';
    s.onload = () => ok(window.jsQR); s.onerror = () => fail(new Error('No se pudo cargar el lector de QR.')); document.head.append(s); });
  return jsqrLoading;
}
/**
 * Abre un diálogo con la cámara y devuelve el texto del primer código QR que vea (o null si se cancela).
 * Usa BarcodeDetector cuando existe (Android) y jsQR en los demás navegadores.
 */
export async function scanQR(title = 'Apunta la cámara al código QR') {
  if (!navigator.mediaDevices?.getUserMedia) throw new Error('Este dispositivo no permite usar la cámara aquí. Usa el código de 4 números.');
  const dlg = document.createElement('dialog');
  dlg.className = 'scan-dlg';
  dlg.innerHTML = `<div class="stack-s"><h2>${esc(title)}</h2><div class="scan-view"><video playsinline muted></video><span class="scan-frame"></span></div>
    <p class="muted small" role="status">Buscando un código…</p><button class="btn ghost block" value="cancel">${icon('x', 20)}Cancelar</button></div>`;
  document.body.append(dlg);
  const video = dlg.querySelector('video');
  let stream = null, done = false;
  const cleanup = () => { done = true; stream?.getTracks().forEach(t => t.stop()); dlg.close(); dlg.remove(); };
  return new Promise(async resolve => {
    dlg.querySelector('button').onclick = () => { cleanup(); resolve(null); };
    dlg.addEventListener('cancel', () => { cleanup(); resolve(null); });
    dlg.showModal();
    try {
      stream = await navigator.mediaDevices.getUserMedia({ video: { facingMode: 'environment' }, audio: false });
      video.srcObject = stream; await video.play();
      const native = 'BarcodeDetector' in window ? new window.BarcodeDetector({ formats: ['qr_code'] }) : null;
      const decode = native ? null : await loadJsQR();
      const canvas = document.createElement('canvas'), ctx = canvas.getContext('2d', { willReadFrequently: true });
      const tick = async () => {
        if (done) return;
        try {
          let text = null;
          if (native) { const found = await native.detect(video); text = found[0]?.rawValue || null; }
          else if (video.videoWidth) {
            const w = 360, h = Math.round(video.videoHeight / video.videoWidth * w);
            canvas.width = w; canvas.height = h; ctx.drawImage(video, 0, 0, w, h);
            text = decode(ctx.getImageData(0, 0, w, h).data, w, h)?.data || null;
          }
          if (text) { buzz([60]); cleanup(); resolve(text); return; }
        } catch { /* fotograma sin código */ }
        setTimeout(tick, 220);
      };
      tick();
    } catch (e) {
      dlg.querySelector('[role=status]').textContent = 'No se pudo abrir la cámara: ' + (e.message || e);
    }
  });
}

/** Extrae el código de 4 dígitos de un QR de AlertaSilente (…#/rooms?code=1234 o …#/places?desk=1234). */
export function codeFromQR(text, kind = 'code') {
  const m = String(text || '').match(new RegExp(`[?&#]${kind}=(\\d{4})`));
  return m ? m[1] : (/^\d{4}$/.test(String(text).trim()) ? String(text).trim() : null);
}
