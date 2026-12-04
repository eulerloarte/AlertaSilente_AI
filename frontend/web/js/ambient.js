// A15 · Perfil del ruido de fondo de cada lugar en el teléfono. Misma lógica que alertasilente/ambient.py:
//   piso = promedio lento (5 min) del puntaje de cada clase; al motor llega puntaje - piso (nunca negativo);
//   primer minuto sin restar; las clases de las alertas CRÍTICAS nunca se restan. Solo números, nunca audio.
export const TAU_S = 300, WARMUP_S = 60, HOP_S = 0.5, MIN_SAVED = 0.01;

export function protectedLabels(rules, priorityOverrides = {}) {
  const out = new Set();
  for (const r of rules) if (r.priority >= 4 || (priorityOverrides[r.key] || 0) >= 4) for (const p of r.patterns) out.add(p.toLowerCase());
  return out;
}

export class AmbientProfile {
  constructor(classNames, protectedSet = new Set(), { tauS = TAU_S, hopS = HOP_S, warmupS = WARMUP_S, saved = null } = {}) {
    this.names = classNames;
    this.alpha = Math.min(1, hopS / tauS);
    this.warmup = Math.round(warmupS / hopS);
    this.floor = new Float64Array(classNames.length);
    this.mask = classNames.map(n => !protectedSet.has(n.toLowerCase()));
    this.windows = 0;
    if (saved) this.load(saved);
  }
  get ready() { return this.windows >= this.warmup; }
  /** Puntajes sin el piso del lugar (Float32Array) y actualización del piso con esta ventana. */
  apply(scores) {
    const out = Float32Array.from(scores);
    const ready = this.ready;
    for (let i = 0; i < out.length; i++) {
      const s = scores[i];
      if (ready && this.mask[i]) out[i] = Math.max(0, s - this.floor[i]);
      this.floor[i] += this.alpha * (s - this.floor[i]);
    }
    this.windows++;
    return out;
  }
  snapshot() {
    const floors = {};
    this.names.forEach((n, i) => { if (this.floor[i] >= MIN_SAVED) floors[n] = Math.round(this.floor[i] * 1e4) / 1e4; });
    return { floors, windows: this.windows };
  }
  load(data) {
    const floors = (data && data.floors) || {}, idx = new Map(this.names.map((n, i) => [n, i]));
    for (const [n, v] of Object.entries(floors)) if (idx.has(n) && typeof v === 'number' && v >= 0 && v <= 1) this.floor[idx.get(n)] = v;
    if (Number.isInteger(data && data.windows) && data.windows > 0) this.windows = data.windows;
  }
  topFloors(k = 3) {
    return [...this.floor.keys()].sort((a, b) => this.floor[b] - this.floor[a]).slice(0, k)
      .filter(i => this.floor[i] >= MIN_SAVED).map(i => [this.names[i], Math.round(this.floor[i] * 1000) / 1000]);
  }
}
