// Service worker: guarda la app (y, al usarla, el modelo) para que funcione sin conexión.
const VERSION = 'alertasilente-v16';
const SHELL = ['./', 'index.html', 'css/app.css', 'manifest.webmanifest', 'js/app.js', 'js/rooms.js', 'js/devices.js', 'js/places.js', 'js/kit.js', 'js/adaptation.js', 'js/ambient.js', 'vendor/qr/jsQR.js', 'js/media-tools.js', 'js/accounts.js', 'js/accounts_ui.js', 'js/audio.js', 'js/auth.js', 'js/dictation.js', 'js/face.js', 'js/facematch.js',
  'js/engine.js', 'js/icons.js', 'js/monitor.js', 'js/store.js', 'js/yamnet.js', 'data/rules.json', 'data/classes.json',
  'img/favicon.svg', 'img/icon-192.png', 'img/icon-512.png', 'vendor/litert/litert.js', 'vendor/litert/wasm-utils.js'];
const HEAVY = ['model/yamnet.tflite', 'model/face/face_detection_yunet_2023mar.onnx', 'model/face/face_recognition_sface_2021dec_int8.onnx',
  'vendor/ort/ort.wasm.min.mjs', 'vendor/ort/ort-wasm-simd-threaded.mjs', 'vendor/ort/ort-wasm-simd-threaded.wasm', 'vendor/litert/wasm/litert_wasm_internal.js', 'vendor/litert/wasm/litert_wasm_internal.wasm','vendor/litert/wasm/litert_wasm_compat_internal.wasm','vendor/litert/wasm/litert_wasm_compat_internal.js','samples/knock.wav','vendor/ocr/tesseract.min.js','vendor/ocr/worker.min.js','vendor/ocr/core.wasm.js','vendor/ocr/tesseract-core-lstm.wasm','vendor/ocr/eng.traineddata'];

self.addEventListener('install', e => {
  e.waitUntil(caches.open(VERSION).then(c => c.addAll(SHELL)).then(() => self.skipWaiting()));
});
self.addEventListener('activate', e => {
  e.waitUntil(caches.keys().then(keys => Promise.all(keys.filter(k => k !== VERSION).map(k => caches.delete(k)))).then(() => self.clients.claim()));
});
self.addEventListener('message', e => {
  if (e.data === 'precache-heavy') {
    e.waitUntil(caches.open(VERSION).then(c => c.addAll(HEAVY)).then(
      () => e.source && e.source.postMessage('precache-done'), () => e.source && e.source.postMessage('precache-failed')));
  }
});
self.addEventListener('fetch', e => {
  const req = e.request;
  const url = new URL(req.url);
  if (req.method !== 'GET' || url.origin !== location.origin || url.pathname.includes('/api/')) return;   // la API nunca se guarda
  e.respondWith(caches.match(req).then(hit => hit || fetch(req).then(res => {
    if (res.ok) { const copy = res.clone(); caches.open(VERSION).then(c => c.put(req, copy)); }
    return res;
  })));
});
self.addEventListener('notificationclick', e => {
  e.notification.close();
  e.waitUntil(self.clients.matchAll({ type: 'window' }).then(list => (list[0] ? list[0].focus() : self.clients.openWindow('./'))));
});

self.addEventListener('push',e=>{const a=e.data?.json();if(!a)return;e.waitUntil(self.registration.showNotification(a.title,{body:a.message,tag:a.eventId,icon:'img/icon-192.png',data:{event:a.eventId}}));});
