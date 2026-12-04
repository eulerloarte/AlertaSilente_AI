// Motor de alertas en JavaScript: misma lógica que alertasilente/alert_engine.py (A4-A7).
//   A4 umbral con sensibilidad · A5 consenso k-de-n · A6 prioridad y orden · A7 enfriamiento ·
//   A11 exclusión por clase rival (edición 3) · A14 ajuste aprendido por sonido (edición 4, ver adaptation.js).
// La equivalencia con Python se comprueba con android/golden/engine_golden.txt (tests/web/engine.test.mjs).
// Sin dependencias del navegador: se puede probar con Node.

export const PRIORITY_LABEL = { 1: 'Baja', 2: 'Normal', 3: 'Alta', 4: 'Crítica' };
export const CRITICAL = 4;

export const DEFAULT_ENGINE_SETTINGS = Object.freeze({
  sensitivity: 0.5, confirmK: 2, confirmN: 3, disabled: [], priorityOverrides: {}, thresholdOffsets: {},
});

/** A4 · umbral = min + (0.5 - sensibilidad) * 0.4 + ajuste aprendido (A14), recortado a [0.05, 0.95]. */
export function thresholdFor(minConfidence, sensitivity, offset = 0) {
  const t = minConfidence + (0.5 - sensitivity) * 0.4 + (Number(offset) || 0);
  return Math.min(0.95, Math.max(0.05, t));
}

export const isHit = (confidence, threshold) => confidence >= threshold;

/** A11 · la ventana no cuenta para la regla si una clase rival suena al menos `ratio` veces lo que la regla. */
export const RIVAL_RATIO = 0.6;
export const rivalBlocks = (confidence, rival, ratio = RIVAL_RATIO) => confidence > 0 && rival > 0 && rival >= ratio * confidence;

/** A5 · se confirma si hubo al menos k aciertos en las últimas n ventanas (cola circular). */
export class TemporalConsensus {
  constructor(n) { this.n = Math.max(1, n); this.hist = []; }
  resize(n) {
    n = Math.max(1, n);
    if (n !== this.n) {
      this.n = n;
      while (this.hist.length > n) this.hist.shift();
    }
  }
  update(hit) {
    this.hist.push(Boolean(hit));
    while (this.hist.length > this.n) this.hist.shift();
    return this.hist.reduce((a, b) => a + (b ? 1 : 0), 0);
  }
  reset() { this.hist = []; }
}

/** A7 · tras avisar, la categoría se silencia `cooldown` segundos y se cuentan los avisos suprimidos. */
export class CooldownGate {
  constructor() { this.last = new Map(); this.suppressed = new Map(); }
  ready(key, now, cooldown) {
    const l = this.last.get(key);
    return l === undefined || (now - l) >= cooldown;
  }
  mark(key, now) {
    this.last.set(key, now);
    const n = this.suppressed.get(key) || 0;
    this.suppressed.delete(key);
    return n;
  }
  suppress(key) { this.suppressed.set(key, (this.suppressed.get(key) || 0) + 1); }
  reset() { this.last.clear(); this.suppressed.clear(); }
}

/** A6 · las críticas avisan de inmediato; las demás exigen k aciertos (o el k propio de la regla). */
export function requiredHits(priority, ruleK, defaultK) {
  if (priority >= CRITICAL) return 1;
  return (ruleK !== null && ruleK !== undefined) ? ruleK : defaultK;
}

/** A6 · prioridad descendente y, a igualdad, confianza descendente (orden estable). */
export function sortAlerts(alerts) {
  return alerts.map((a, i) => [a, i]).sort((x, y) => {
    if (y[0].priority !== x[0].priority) return y[0].priority - x[0].priority;
    if (y[0].confidence !== x[0].confidence) return y[0].confidence - x[0].confidence;
    return x[1] - y[1];
  }).map(p => p[0]);
}

export class AlertEngine {
  /** @param rules lista de reglas {key,label,message,priority,minConfidence,cooldown,color,icon,confirmWindows,rivals} */
  constructor(rules, settings = DEFAULT_ENGINE_SETTINGS) {
    this.rules = rules;
    this.settings = { ...DEFAULT_ENGINE_SETTINGS, ...settings };
    this.consensus = new Map();
    this.gate = new CooldownGate();
    this.emitted = 0;
  }

  setSettings(s) { this.settings = { ...DEFAULT_ENGINE_SETTINGS, ...s }; }
  reset() { this.consensus.clear(); this.gate.reset(); }
  get historyLen() { return Math.max(this.settings.confirmN, this.settings.confirmK); }

  priorityFor(rule) {
    const o = this.settings.priorityOverrides[rule.key];
    return (o >= 1 && o <= 4 && Number.isInteger(o)) ? o : rule.priority;
  }

  /**
   * Procesa una ventana.
   * @param result null (silencio) o { scoreOf(rule) -> confianza máxima de las clases de la regla }
   * @param now tiempo del audio en segundos
   */
  process(result, now) {
    const s = this.settings;
    const observed = new Map();                     // clave -> [regla, confianza, ¿acierto?]
    if (result) {
      for (const rule of this.rules) {
        if (!s.disabled.includes(rule.key)) {
          const conf = result.scoreOf(rule);
          const rival = (rule.rivals && rule.rivals.length && result.rivalOf) ? result.rivalOf(rule) : 0;
          const hit = isHit(conf, thresholdFor(rule.minConfidence, s.sensitivity, (s.thresholdOffsets || {})[rule.key])) && !rivalBlocks(conf, rival);
          observed.set(rule.key, [rule, conf, hit]);
        }
      }
    }
    const extra = [...this.consensus.keys()].filter(k => !observed.has(k)).sort();
    const n = this.historyLen;
    const alerts = [];
    for (const key of [...observed.keys(), ...extra]) {
      const [rule, conf, hit] = observed.get(key) || [null, 0, false];
      if (!this.consensus.has(key)) this.consensus.set(key, new TemporalConsensus(n));
      const cons = this.consensus.get(key);
      cons.resize(n);
      const hitsNow = cons.update(hit);
      if (rule === null || !hit) continue;
      const priority = this.priorityFor(rule);
      const needed = requiredHits(priority, rule.confirmWindows, s.confirmK);
      if (hitsNow < needed) continue;
      if (!this.gate.ready(key, now, rule.cooldown)) { this.gate.suppress(key); continue; }
      const repeats = 1 + this.gate.mark(key, now);
      cons.reset();
      alerts.push({
        key, title: rule.label, message: rule.message, priority, confidence: conf, icon: rule.icon,
        color: rule.color, source: 'builtin', repeats, timestamp: Date.now(),
      });
    }
    this.emitted += alerts.length;
    return sortAlerts(alerts);
  }
}
