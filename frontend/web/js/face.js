// Reconocimiento facial EN EL CELULAR. Mismos modelos que la versión de escritorio (OpenCV Zoo):
//   YuNet  (detecta el rostro y 5 puntos)  +  SFace int8 (vector de 128 números)   -> onnxruntime-web (WASM).
// La imagen vive solo en memoria: de cada cuadro sale un vector y un giro de cabeza; la foto se descarta.
// El preproceso y la decodificación replican a cv2.FaceDetectorYN / cv2.FaceRecognizerSF de alertasilente/face.py.
import { FaceError, yawFromLandmarks, pitchFromLandmarks, qualityProblem, MIN_OBSERVATIONS } from './facematch.js';

export const MIN_FACE_PX = 70;           // ancho mínimo del rostro (en la imagen reducida)
export const MIN_DET_SCORE = 0.85;
export const MAX_SIDE = 640;
const NMS_IOU = 0.3, TOP_K = 50, DET = 640;
const STRIDES = [8, 16, 32];
// puntos de referencia de ArcFace/SFace para el recorte de 112 x 112 (los mismos que usa OpenCV en alignCrop)
const STD = [[38.2946, 51.6963], [73.5318, 51.5014], [56.0252, 71.7366], [41.5493, 92.3655], [70.7299, 92.2041]];

const sizeOf = s => [s.videoWidth || s.naturalWidth || s.width, s.videoHeight || s.naturalHeight || s.height];

function iou(a, b) {
  const x1 = Math.max(a.x, b.x), y1 = Math.max(a.y, b.y), x2 = Math.min(a.x + a.w, b.x + b.w), y2 = Math.min(a.y + a.h, b.y + b.h);
  const inter = Math.max(0, x2 - x1) * Math.max(0, y2 - y1);
  return inter / (a.w * a.h + b.w * b.h - inter + 1e-9);
}
function nms(boxes) {
  const order = [...boxes].sort((a, b) => b.score - a.score), keep = [];
  for (const b of order) { if (keep.every(k => iou(k, b) <= NMS_IOU)) keep.push(b); if (keep.length >= TOP_K) break; }
  return keep;
}

/** Decodifica las 12 salidas de YuNet (cls, obj, bbox, kps por paso 8/16/32) a cajas con 5 puntos. */
export function decodeYunet(out, threshold = MIN_DET_SCORE) {
  const boxes = [];
  for (const s of STRIDES) {
    const cols = DET / s, cls = out[`cls_${s}`].data, obj = out[`obj_${s}`].data, bb = out[`bbox_${s}`].data, kp = out[`kps_${s}`].data;
    for (let i = 0; i < cols * cols; i++) {
      const c = Math.min(1, Math.max(0, cls[i])), o = Math.min(1, Math.max(0, obj[i])), score = Math.sqrt(c * o);
      if (score < threshold) continue;
      const col = i % cols, row = (i / cols) | 0;
      const cx = (col + bb[i * 4]) * s, cy = (row + bb[i * 4 + 1]) * s, w = Math.exp(bb[i * 4 + 2]) * s, h = Math.exp(bb[i * 4 + 3]) * s;
      const kps = [];
      for (let n = 0; n < 5; n++) kps.push((kp[i * 10 + 2 * n] + col) * s, (kp[i * 10 + 2 * n + 1] + row) * s);
      boxes.push({ x: cx - w / 2, y: cy - h / 2, w, h, score, kps });
    }
  }
  return nms(boxes);
}

/** Transformación de semejanza (giro + escala + traslado) por mínimos cuadrados: puntos detectados -> plantilla de 112. */
export function similarity(src, dst) {
  const n = src.length / 2;
  let msx = 0, msy = 0, mdx = 0, mdy = 0;
  for (let i = 0; i < n; i++) { msx += src[2 * i]; msy += src[2 * i + 1]; mdx += dst[2 * i]; mdy += dst[2 * i + 1]; }
  msx /= n; msy /= n; mdx /= n; mdy /= n;
  let re = 0, im = 0, den = 0;
  for (let i = 0; i < n; i++) {
    const sx = src[2 * i] - msx, sy = src[2 * i + 1] - msy, dx = dst[2 * i] - mdx, dy = dst[2 * i + 1] - mdy;
    re += sx * dx + sy * dy; im += sx * dy - sy * dx; den += sx * sx + sy * sy;     // conj(s) * d
  }
  const a = re / den, b = im / den;
  return { a, b, tx: mdx - (a * msx - b * msy), ty: mdy - (b * msx + a * msy) };
}

/** Recorte alineado de 112 x 112 (bilinear, fuera de la imagen = 0) como tensor planar RGB 0..255. */
export function alignCrop(rgba, w, h, kps) {
  const { a, b, tx, ty } = similarity(kps, STD.flat());
  const det = a * a + b * b, out = new Float32Array(3 * 112 * 112);
  const px = (x, y, c) => (x < 0 || y < 0 || x >= w || y >= h) ? 0 : rgba[(y * w + x) * 4 + c];
  for (let v = 0; v < 112; v++) {
    for (let u = 0; u < 112; u++) {
      const dx = u - tx, dy = v - ty;
      const sx = (a * dx + b * dy) / det, sy = (-b * dx + a * dy) / det;
      const x0 = Math.floor(sx), y0 = Math.floor(sy), fx = sx - x0, fy = sy - y0;
      for (let c = 0; c < 3; c++) {
        out[c * 12544 + v * 112 + u] = px(x0, y0, c) * (1 - fx) * (1 - fy) + px(x0 + 1, y0, c) * fx * (1 - fy)
          + px(x0, y0 + 1, c) * (1 - fx) * fy + px(x0 + 1, y0 + 1, c) * fx * fy;
      }
    }
  }
  return out;
}

/** (nitidez, brillo) del recorte alineado 112x112 (planar RGB). Igual que face.crop_quality en Python:
 *  gris con los pesos de OpenCV, contraste normalizado y varianza del laplaciano (núcleo 4-vecinos). */
export function cropQuality(crop) {
  const P = 12544, g = new Float32Array(P);
  let sum = 0;
  for (let i = 0; i < P; i++) { g[i] = 0.299 * crop[i] + 0.587 * crop[P + i] + 0.114 * crop[2 * P + i]; sum += g[i]; }
  const mean = sum / P;
  let sq = 0; for (let i = 0; i < P; i++) sq += (g[i] - mean) ** 2;
  const k = 40 / (Math.sqrt(sq / P) + 1e-6);
  let n = 0, s1 = 0, s2 = 0;
  for (let y = 1; y < 111; y++) for (let x = 1; x < 111; x++) {
    const i = y * 112 + x, lap = (g[i - 1] + g[i + 1] + g[i - 112] + g[i + 112] - 4 * g[i]) * k;
    n++; s1 += lap; s2 += lap * lap;
  }
  return { sharpness: s2 / n - (s1 / n) ** 2, brightness: mean };
}

export class FaceEngine {
  constructor(ort, detector, recognizer) { this.ort = ort; this.det = detector; this.rec = recognizer; this._busy = Promise.resolve(); }

  /** Carga onnxruntime-web (solo cuando hace falta) y los dos modelos. */
  static async load({ modelBase = new URL('../model/face/', import.meta.url).href, ortBase = new URL('../vendor/ort/', import.meta.url).href } = {}) {
    let ort;
    try {
      ort = await import(/* @vite-ignore */ ortBase + 'ort.wasm.min.mjs');
      ort.env.wasm.wasmPaths = ortBase;
      ort.env.wasm.numThreads = 1;                      // sin aislamiento entre orígenes no hay hilos; 1 es lo estable
      ort.env.wasm.proxy = false;
      ort.env.logLevel = 'error';                      // los modelos de OpenCV Zoo avisan mucho de cosas sin importancia
      const opts = { executionProviders: ['wasm'], graphOptimizationLevel: 'all', logSeverityLevel: 3 };
      const [det, rec] = await Promise.all([
        ort.InferenceSession.create(modelBase + 'face_detection_yunet_2023mar.onnx', opts),
        ort.InferenceSession.create(modelBase + 'face_recognition_sface_2021dec_int8.onnx', opts)]);
      return new FaceEngine(ort, det, rec);
    } catch (e) {
      throw new FaceError('No se pudo cargar el reconocimiento facial en este dispositivo. ' + (e && e.message ? e.message : ''));
    }
  }

  _frame(source) {
    const [sw, sh] = sizeOf(source);
    if (!sw || !sh || Math.min(sw, sh) < 32) throw new FaceError('La cámara todavía no entrega imagen.');
    const scale = Math.min(1, MAX_SIDE / Math.max(sw, sh)), w = Math.max(1, Math.round(sw * scale)), h = Math.max(1, Math.round(sh * scale));
    this._cv ||= document.createElement('canvas');
    this._cv.width = w; this._cv.height = h;
    const ctx = this._cv.getContext('2d', { willReadFrequently: true });
    ctx.drawImage(source, 0, 0, w, h);
    return { w, h, rgba: ctx.getImageData(0, 0, w, h).data };
  }

  /** Analiza un cuadro: {vector (128, norma 1), yaw, score, width}. Lanza FaceError con un mensaje para la persona. */
  observe(source) {
    const run = this._busy.then(() => this._observe(source));
    this._busy = run.catch(() => {});                // un solo análisis a la vez
    return run;
  }

  async _observe(source) {
    const { w, h, rgba } = this._frame(source);
    const N = DET * DET, input = new Float32Array(3 * N);          // BGR 0..255, imagen arriba a la izquierda, resto en 0
    for (let y = 0; y < h; y++) for (let x = 0; x < w; x++) {
      const i = (y * w + x) * 4, j = y * DET + x;
      input[j] = rgba[i + 2]; input[N + j] = rgba[i + 1]; input[2 * N + j] = rgba[i];
    }
    const out = await this.det.run({ [this.det.inputNames[0]]: new this.ort.Tensor('float32', input, [1, 3, DET, DET]) });
    const found = decodeYunet(out).filter(f => f.x + f.w / 2 < w + 1 && f.y + f.h / 2 < h + 1);
    if (!found.length) throw new FaceError('No se ve ningún rostro. Mira a la cámara con buena luz.');
    found.sort((a, b) => b.w * b.h - a.w * a.h);
    const main = found[0];
    if (found.length > 1 && found[1].w * found[1].h > 0.35 * main.w * main.h) throw new FaceError('Hay más de un rostro en la imagen. Debe verse solo uno.');
    if (main.w < MIN_FACE_PX) throw new FaceError('Acércate un poco a la cámara.');
    const crop = alignCrop(rgba, w, h, main.kps);
    const { sharpness, brightness } = cropQuality(crop);
    const box = { x: main.x / w, y: main.y / h, w: main.w / w, h: main.h / h };
    const problem = qualityProblem(sharpness, brightness, main, [w, h]);
    if (problem) { const err = new FaceError(problem); err.box = box; throw err; }
    const res = await this.rec.run({ [this.rec.inputNames[0]]: new this.ort.Tensor('float32', crop, [1, 3, 112, 112]) });
    const vec = Float32Array.from(res[this.rec.outputNames[0]].data);
    const n = Math.hypot(...vec);
    if (!Number.isFinite(n) || n < 1e-6) throw new FaceError('No se pudo describir el rostro. Prueba con más luz.');
    return { vector: vec.map(x => x / n), yaw: yawFromLandmarks(main.kps), pitch: pitchFromLandmarks(main.kps), score: main.score,
      width: main.w, sharpness, brightness, box };
  }

  /** Mira la cámara `seconds` segundos y devuelve {obs, last}. Los cuadros sin rostro se omiten (queda su mensaje). */
  async capture(video, { seconds = 5, maxFrames = 40, onFrame = null, signal = null } = {}) {
    const obs = []; let last = '';
    const t0 = performance.now();
    while (performance.now() - t0 < seconds * 1000 && obs.length < maxFrames && !(signal && signal.aborted)) {
      let current = null;
      try { current = await this.observe(video); obs.push(current); last = ''; } catch (e) { if (!(e instanceof FaceError)) throw e; last = e.message; }
      if (onFrame) onFrame({ current, yaws: obs.map(o => o.yaw), count: obs.length, elapsed: (performance.now() - t0) / 1000, seconds, last, yaw: obs.length ? obs[obs.length - 1].yaw : null });
      await new Promise(r => setTimeout(r, 0));          // deja respirar a la interfaz
    }
    return { obs, last };
  }
}

export { MIN_OBSERVATIONS };
