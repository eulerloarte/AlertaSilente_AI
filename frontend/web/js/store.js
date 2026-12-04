// Ajustes e historial guardados en el propio dispositivo (localStorage). Nunca se guarda audio.
const KEY_SETTINGS = 'as.settings.v1';
const KEY_EVENTS = 'as.events.v1';
const MAX_EVENTS = 500;

export const DEFAULTS = Object.freeze({
  sensitivity: 0.5, confirmK: 2, confirmN: 3, disabled: [], priorityOverrides: {},
  flash: true, vibration: true, notifications: false,
  theme: 'auto', highContrast: false, fontScale: 1.0, captionLang: 'es-PE', retentionDays: 30,
});

const clamp = (v, lo, hi, d) => { const n = Number(v); return Number.isFinite(n) ? Math.min(hi, Math.max(lo, n)) : d; };

export const RULES_VERSION = 3;   // igual que config.RULES_VERSION: las categorías nuevas experimentales llegan apagadas

export function sanitizeSettings(raw, ruleKeys = [], defaultOff = []) {
  const given = raw && typeof raw === 'object' ? raw : {};
  const s = { ...DEFAULTS, ...given };
  if (!Number.isInteger(given.rulesVersion) || given.rulesVersion < RULES_VERSION)
    s.disabled = [...new Set([...(Array.isArray(s.disabled) ? s.disabled : []), ...defaultOff])];
  const n = Math.round(clamp(s.confirmN, 1, 10, 3));
  return {
    sensitivity: clamp(s.sensitivity, 0, 1, 0.5),
    confirmN: n, confirmK: Math.round(clamp(s.confirmK, 1, n, 2)),
    disabled: (Array.isArray(s.disabled) ? s.disabled : []).filter(k => !ruleKeys.length || ruleKeys.includes(k)),
    priorityOverrides: Object.fromEntries(Object.entries(s.priorityOverrides || {})
      .filter(([k, v]) => (!ruleKeys.length || ruleKeys.includes(k)) && [1, 2, 3, 4].includes(Number(v))).map(([k, v]) => [k, Number(v)])),
    flash: Boolean(s.flash), vibration: Boolean(s.vibration), notifications: Boolean(s.notifications),
    theme: ['auto', 'light', 'dark'].includes(s.theme) ? s.theme : 'auto',
    highContrast: Boolean(s.highContrast), fontScale: clamp(s.fontScale, 0.8, 2.0, 1.0),
    captionLang: typeof s.captionLang === 'string' && /^[a-z]{2}(-[A-Za-z0-9]{2,4})?$/.test(s.captionLang) ? s.captionLang : 'es-PE',
    retentionDays: Math.round(clamp(s.retentionDays, 0, 3650, 30)),
    rulesVersion: RULES_VERSION,
  };
}

function read(key, fallback) {
  try { const t = localStorage.getItem(key); return t ? JSON.parse(t) : fallback; } catch { return fallback; }
}
function write(key, value) {
  try { localStorage.setItem(key, JSON.stringify(value)); return true; } catch { return false; }
}

export class Store {
  constructor(ruleKeys, scope = '', defaultOff = []) {
    this.prefix = scope ? 'as.user.'+encodeURIComponent(scope)+'.' : '';
    this.prefKey = this.prefix + KEY_SETTINGS;
    this.eventKey = this.prefix + KEY_EVENTS;
    this.ruleKeys = ruleKeys; this.defaultOff = defaultOff;
    this.settings = sanitizeSettings(read(this.prefKey, {}), ruleKeys, defaultOff);
    this.events = read(this.eventKey, []);
    this.purge();
  }
  update(patch) {
    this.settings = sanitizeSettings({ ...this.settings, ...patch }, this.ruleKeys, this.defaultOff);
    write(this.prefKey, this.settings);
    return this.settings;
  }
  replaceSettings(raw) { this.settings = sanitizeSettings({ rulesVersion: RULES_VERSION, ...raw }, this.ruleKeys, this.defaultOff); write(this.prefKey, this.settings); }
  purge(now = Date.now()) {
    const days = this.settings.retentionDays;
    if (days <= 0) this.events = [];
    else this.events = this.events.filter(e => now - e.ts < days * 86400000);
    write(this.eventKey, this.events);
  }
  addEvent(a, latencyMs = null) {
    if (this.settings.retentionDays <= 0) return;
    if(a.eventId && this.events.some(e=>e.eventId===a.eventId))return;
    this.events.unshift({ eventId:a.eventId || null, ts: a.timestamp || Date.now(), key: a.key, title: a.title, priority: a.priority,
      confidence: a.confidence, repeats: a.repeats || 1, source: a.source || 'builtin', latencyMs });
    this.events.length = Math.min(this.events.length, MAX_EVENTS);
    write(this.eventKey, this.events);
  }
  extra(name, fallback) { return read(this.prefix + name, fallback); }
  setExtra(name, value) { return write(this.prefix + name, value); }
  search({ text = '', minPriority = 0 } = {}) {
    const q = text.trim().toLowerCase();
    return this.events.filter(e => e.priority >= minPriority && (!q || e.title.toLowerCase().includes(q) || e.key.includes(q)));
  }
  stats() {
    const m = new Map();
    for (const e of this.events) {
      const s = m.get(e.title) || { title: e.title, total: 0, detections: 0 };
      s.total += 1; s.detections += e.repeats; m.set(e.title, s);
    }
    return [...m.values()].sort((a, b) => b.total - a.total || a.title.localeCompare(b.title));
  }
  clearEvents() { const n = this.events.length; this.events = []; write(this.eventKey, []); return n; }
  csv() {
    const esc = v => `"${String(v).replaceAll('"', '""')}"`;
    const rows = [['fecha', 'sonido', 'prioridad', 'confianza', 'veces', 'origen']];
    for (const e of this.events) rows.push([new Date(e.ts).toISOString(), e.title, e.priority, e.confidence.toFixed(3), e.repeats, e.source]);
    return rows.map(r => r.map(esc).join(',')).join('\n');
  }
  /** Respaldo en el MISMO formato que la PC (alertasilente/database.py · export_bundle): horas en segundos, sin audio. */
  bundle(now = Date.now()) {
    const fb = this.extra('feedback', []).map(f => ({ ts: f.ts / 1000, key: f.key,
      verdict: f.verdict || (f.value === 'Incorrecto' ? 'falsa' : 'ok'), username: '', event_ts: null }));
    return { formato: 'alertasilente-historial', version: 1, exportado: now / 1000,
      eventos: this.events.map(e => ({ ts: e.ts / 1000, key: e.key, title: e.title, priority: e.priority, confidence: e.confidence,
        source: e.source, latency_ms: e.latencyMs ?? null, repeats: e.repeats || 1 })),
      correcciones: fb, nota: 'No incluye audio. Solo metadatos de cada aviso y las correcciones de la persona.' };
  }
  /** Importa un respaldo (de la PC o de otro teléfono). Ignora duplicados y datos inválidos. */
  importBundle(data) {
    if (!data || data.formato !== 'alertasilente-historial') throw new Error('Ese archivo no es un respaldo de AlertaSilente.');
    const have = new Set(this.events.map(e => Math.round(e.ts) + '|' + e.key));
    const out = { eventos: 0, correcciones: 0, omitidos: 0 };
    for (const e of (data.eventos || []).slice(0, 20000)) {
      const ts = Math.round(Number(e.ts) * 1000), ok = Number.isFinite(ts) && typeof e.key === 'string' && typeof e.title === 'string'
        && [1, 2, 3, 4].includes(Number(e.priority)) && Number(e.confidence) >= 0 && Number(e.confidence) <= 1;
      if (!ok || have.has(ts + '|' + e.key)) { out.omitidos++; continue; }
      have.add(ts + '|' + e.key);
      this.events.push({ eventId: null, ts, key: e.key.slice(0, 80), title: e.title.slice(0, 120), priority: Number(e.priority),
        confidence: Number(e.confidence), repeats: Number(e.repeats) || 1, source: String(e.source || 'importado').slice(0, 20), latencyMs: e.latency_ms ?? null });
      out.eventos++;
    }
    this.events.sort((a, b) => b.ts - a.ts); this.events.length = Math.min(this.events.length, MAX_EVENTS);
    write(this.eventKey, this.events);
    const fb = this.extra('feedback', []), seen = new Set(fb.map(f => Math.round(f.ts) + '|' + f.key));
    for (const f of (data.correcciones || []).slice(0, 20000)) {
      const ts = Math.round(Number(f.ts) * 1000);
      if (!['falsa', 'ok'].includes(f.verdict) || typeof f.key !== 'string' || !Number.isFinite(ts) || seen.has(ts + '|' + f.key)) { out.omitidos++; continue; }
      seen.add(ts + '|' + f.key);
      fb.push({ key: f.key, label: f.key, value: f.verdict === 'falsa' ? 'Incorrecto' : 'Correcto', verdict: f.verdict, ts });
      out.correcciones++;
    }
    this.setExtra('feedback', fb.sort((a, b) => a.ts - b.ts).slice(-2000));
    return out;
  }
  wipeAll() {
    for(const key of Object.keys(localStorage)) if(key.startsWith('as.user.')) localStorage.removeItem(key);
    for (const k of [KEY_SETTINGS, KEY_EVENTS, 'as.account.v1', 'as.lock.v1']) { try { localStorage.removeItem(k); } catch { /* sin acceso */ } }
    this.settings = sanitizeSettings({}, this.ruleKeys, this.defaultOff); this.events = [];
  }
}
