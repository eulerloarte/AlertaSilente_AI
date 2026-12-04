// YAMNet (TFLite) ejecutado en el propio dispositivo con LiteRT.js: el audio no sale del teléfono.
// Misma estrategia que classifier.py::YamnetTFLiteModel: sub-fragmentos de 0,975 s con avance de 0,48 s y máximo por clase.
import { loadLiteRt, loadAndCompile, Tensor } from '../vendor/litert/litert.js';

export const FRAME = 15600;
export const SUB_HOP = 7680;

export function subframeStarts(n, frame = FRAME, hop = SUB_HOP) {
  const out = [];
  for (let s = 0; s <= Math.max(n - frame, 0); s += hop) out.push(s);
  return out;
}

const here = new URL('.', import.meta.url);
const abs = rel => new URL(rel, here).href;

export class Yamnet {
  constructor() { this.model = null; this.classes = null; this.ready = false; }

  async load(onProgress = () => {}) {
    onProgress('Cargando nombres de sonidos…');
    this.classes = await (await fetch(abs('../data/classes.json'))).json();
    onProgress('Preparando el motor de inteligencia artificial…');
    await loadLiteRt(abs('../vendor/litert/wasm/'));
    onProgress('Cargando el modelo YAMNet…');
    this.model = await loadAndCompile(abs('../model/yamnet.tflite'), { accelerator: 'wasm' });
    this.ready = true;
  }

  async _scores(frame) {
    const input = new Tensor(frame, [FRAME]);
    let results;
    try { results = await this.model.run(input); } finally { try { input.delete(); } catch { /* ya liberado */ } }
    const first = Array.isArray(results) ? results[0] : Object.values(results)[0];
    const moved = await first.moveTo('wasm');
    const arr = Float32Array.from(moved.toTypedArray());
    try { moved.delete(); } catch { /* ya liberado */ }
    if (Array.isArray(results)) for (const t of results) { try { t.delete(); } catch { /* ya liberado */ } }
    return arr;
  }

  /** Puntajes de 521 clases para una ventana (máximo entre sus sub-fragmentos). */
  async analyze(window) {
    let wav = window;
    if (wav.length < FRAME) { wav = new Float32Array(FRAME); wav.set(window); }
    const best = new Float32Array(this.classes.length);
    for (const s of subframeStarts(wav.length)) {
      const sc = await this._scores(wav.subarray(s, s + FRAME));
      for (let i = 0; i < best.length; i++) if (sc[i] > best[i]) best[i] = sc[i];
    }
    return best;
  }

  /** Objeto con scoreOf(regla) y top(k) para el motor de alertas. */
  resultFrom(scores, rules) {
    const index = new Map(this.classes.map((n, i) => [n.toLowerCase(), i]));
    const byRule = new Map(), rivals = new Map();
    const ids = list => (list || []).map(p => index.get(p.toLowerCase())).filter(i => i !== undefined);
    for (const r of rules) { byRule.set(r.key, ids(r.patterns)); rivals.set(r.key, ids(r.rivals)); }
    return {
      scores,
      scoreOf: r => byRule.get(r.key).reduce((m, i) => Math.max(m, scores[i]), 0),
      rivalOf: r => (rivals.get(r.key) || []).reduce((m, i) => Math.max(m, scores[i]), 0),
      top: (k = 3) => [...scores.keys()].sort((a, b) => scores[b] - scores[a]).slice(0, k).map(i => [this.classes[i], scores[i]]),
    };
  }
}
