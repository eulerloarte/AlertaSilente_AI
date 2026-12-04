// A14 · Adaptación al hogar en el teléfono (sin PC). Misma fórmula que alertasilente/adaptation.py:
//   «Falsa alarma» sube el umbral de ese sonido (+0,03), «Era ese sonido» lo devuelve (-0,015), las correcciones viejas
//   pesan menos (mitad cada 14 días), un sonido que avisa > 25 veces al día sin confirmarse sube +0,02, el total va de
//   0 a +0,15 y los sonidos CRÍTICOS nunca se ajustan. Solo números: nada de audio.

export const STEP_FALSE = 0.03, STEP_OK = 0.015, HALF_LIFE_DAYS = 14, WINDOW_DAYS = 60;
export const HABIT_PER_DAY = 25, HABIT_DAYS = 7, HABIT_STEP = 0.02, MAX_OFFSET = 0.15;
const DAY = 86400000;
const round4 = x => Math.round(x * 1e4) / 1e4;

/** clave -> ajuste. feedback: [{ts(ms), key, verdict:'falsa'|'ok'}]; events: [{ts(ms), key, source}]. */
export function computeOffsets(feedback, now, events = [], rules = [], priorityOverrides = {}) {
  const critical = new Set(rules.filter(r => r.priority >= 4 || (priorityOverrides[r.key] || 0) >= 4).map(r => r.key));
  const score = {};
  for (const f of feedback || []) {
    const age = (now - Number(f.ts)) / DAY;
    if (!['falsa', 'ok'].includes(f.verdict) || !(age >= 0) || age > WINDOW_DAYS || typeof f.key !== 'string') continue;
    (score[f.key] ||= { falsa: 0, ok: 0 })[f.verdict] += 0.5 ** (age / HALF_LIFE_DAYS);
  }
  const counts = {};
  for (const e of events || []) {
    if (e.source === 'simulated' || (now - Number(e.ts)) / DAY > HABIT_DAYS) continue;
    counts[e.key] = (counts[e.key] || 0) + 1;
  }
  const out = {};
  for (const key of new Set([...Object.keys(score), ...Object.keys(counts)])) {
    if (critical.has(key)) continue;
    const s = score[key] || { falsa: 0, ok: 0 };
    let off = STEP_FALSE * s.falsa - STEP_OK * s.ok;
    if ((counts[key] || 0) / HABIT_DAYS > HABIT_PER_DAY && s.ok === 0) off += HABIT_STEP;
    off = round4(Math.min(MAX_OFFSET, Math.max(0, off)));
    if (off > 0) out[key] = off;
  }
  return out;
}

/** Correcciones guardadas por la app («Correcto»/«Incorrecto») -> formato común. */
export const normalizeFeedback = list => (list || []).map(f => ({
  ts: f.ts, key: f.key, verdict: f.verdict || (f.value === 'Incorrecto' ? 'falsa' : f.value === 'Correcto' ? 'ok' : null),
})).filter(f => f.verdict);
