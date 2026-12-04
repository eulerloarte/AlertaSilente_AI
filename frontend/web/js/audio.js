// Captura del micrófono, conversión a 16 kHz y ventanas deslizantes (equivale a audio_io.py + pipeline.py).
export const SAMPLE_RATE = 16000;
export const WINDOW = 32000;          // 2,0 s
export const HOP = 8000;              // 0,5 s
export const SILENCE_DBFS = -65;

export function rmsDbfs(x) {
  if (!x.length) return -120;
  let s = 0;
  for (let i = 0; i < x.length; i++) s += x[i] * x[i];
  return 20 * Math.log10(Math.max(Math.sqrt(s / x.length), 1e-10));
}

/** NaN/Inf -> 0 y recorte a [-1, 1] (como sanitize_waveform de Python). */
export function sanitize(x) {
  const y = new Float32Array(x.length);
  for (let i = 0; i < x.length; i++) {
    const v = x[i];
    y[i] = Number.isFinite(v) ? Math.max(-1, Math.min(1, v)) : 0;
  }
  return y;
}

/** Remuestreo continuo por promedio de área (anti-alias simple). Entrada y salida en Float32Array. */
export class Resampler {
  constructor(inRate, outRate = SAMPLE_RATE) {
    this.passthrough = inRate === outRate;
    this.step = inRate / outRate;
    this.buf = new Float32Array(0);
    this.pos = 0;
  }
  push(chunk) {
    if (this.passthrough) return chunk;
    const all = new Float32Array(this.buf.length + chunk.length);
    all.set(this.buf);
    all.set(chunk, this.buf.length);
    const out = [];
    let pos = this.pos;
    while (pos + this.step <= all.length) {
      const a = pos, b = pos + this.step;
      let sum = 0;
      for (let i = Math.floor(a); i < Math.ceil(b); i++) {
        const lo = Math.max(a, i), hi = Math.min(b, i + 1);
        sum += all[i] * (hi - lo);
      }
      out.push(sum / this.step);
      pos = b;
    }
    const drop = Math.floor(pos);
    this.buf = all.slice(drop);
    this.pos = pos - drop;
    return Float32Array.from(out);
  }
}

/** Buffer circular de 2 s que avisa cada 0,5 s de audio nuevo. Lógica pura (se prueba con Node). */
export class WindowBuffer {
  constructor(onWindow, size = WINDOW, hop = HOP) {
    this.size = size; this.hop = hop; this.onWindow = onWindow;
    this.buf = new Float32Array(size); this.filled = 0; this.fresh = 0; this.total = 0;
  }
  push(samples) {
    const n = samples.length;
    if (n >= this.size) { this.buf.set(samples.subarray(n - this.size)); }
    else { this.buf.copyWithin(0, n); this.buf.set(samples, this.size - n); }
    this.filled = Math.min(this.size, this.filled + n);
    this.fresh += n; this.total += n;
    while (this.fresh >= this.hop) {
      this.fresh -= this.hop;
      if (this.filled >= this.size) this.onWindow(this.buf.slice(), this.total / SAMPLE_RATE);
    }
  }
}

const WORKLET = `
class Tap extends AudioWorkletProcessor {
  constructor() { super(); this.acc = new Float32Array(2048); this.n = 0; }
  process(inputs) {
    const ch = inputs[0] && inputs[0][0];
    if (ch) {
      for (let i = 0; i < ch.length; i++) {
        this.acc[this.n++] = ch[i];
        if (this.n === this.acc.length) { this.port.postMessage(this.acc.slice(0)); this.n = 0; }
      }
    }
    return true;
  }
}
registerProcessor('tap', Tap);`;

/** Mensaje claro para cada error de getUserMedia (también lo usa el diagnóstico de la app). */
export function micErrorMessage(e) {
  const name = e && e.name;
  if (name === 'NotAllowedError' || name === 'SecurityError') return 'Permiso de micrófono denegado. Actívalo en el candado de la barra de direcciones (o en Ajustes del teléfono \u2192 Apps \u2192 navegador \u2192 Micrófono).';
  if (name === 'NotFoundError' || name === 'OverconstrainedError') return 'No hay ningún micrófono conectado o activado en este equipo.';
  if (name === 'NotReadableError' || name === 'AbortError') return 'Otra aplicación está usando el micrófono (Zoom, WhatsApp, otra pestaña). Ciérrala y vuelve a intentarlo.';
  return 'No se pudo abrir el micrófono (' + (name || 'error desconocido') + ').';
}

export class MicCapture {
  constructor() { this.ctx = null; this.stream = null; this.node = null; }

  static supported() {
    return Boolean(navigator.mediaDevices && navigator.mediaDevices.getUserMedia && (window.AudioContext || window.webkitAudioContext));
  }

  /** Abre el micrófono y llama a onSamples(Float32Array a 16 kHz). Lanza un Error con mensaje en español.
   *  Si algo falla DESPUÉS de abrirlo, lo cierra antes de lanzar el error (así no queda «ocupado»). */
  async start(onSamples) {
    if (!window.isSecureContext) throw new Error(`El micrófono solo funciona en una conexión segura. Abriste ${location.protocol}//${location.host}: usa la dirección https:// del QR de la PC o abre la app en esta misma computadora.`);
    if (!MicCapture.supported()) throw new Error('Este navegador no puede usar el micrófono.');
    this.stop();                                                        // nunca dos capturas a la vez
    try {
      this.stream = await navigator.mediaDevices.getUserMedia({
        audio: { channelCount: 1, echoCancellation: false, noiseSuppression: false, autoGainControl: false } });
    } catch (e) {
      throw new Error(micErrorMessage(e));
    }
    try {
      const AC = window.AudioContext || window.webkitAudioContext;
      try { this.ctx = new AC({ sampleRate: SAMPLE_RATE }); } catch { this.ctx = new AC(); }
      if (this.ctx.state === 'suspended') await this.ctx.resume();
      const resampler = new Resampler(this.ctx.sampleRate, SAMPLE_RATE);
      const source = this.ctx.createMediaStreamSource(this.stream);
      const url = URL.createObjectURL(new Blob([WORKLET], { type: 'text/javascript' }));
      await this.ctx.audioWorklet.addModule(url);
      URL.revokeObjectURL(url);
      this.node = new AudioWorkletNode(this.ctx, 'tap');
      this.node.port.onmessage = e => onSamples(resampler.push(e.data));
      const mute = this.ctx.createGain(); mute.gain.value = 0;          // el nodo debe estar conectado para procesar
      source.connect(this.node); this.node.connect(mute); mute.connect(this.ctx.destination);
      this.stream.getAudioTracks()[0].addEventListener('ended', () => { this.onEnded && this.onEnded(); });
    } catch (e) {
      this.stop();
      throw new Error('No se pudo preparar el audio en este navegador (' + ((e && e.message) || e) + ').');
    }
  }

  stop() {
    try { this.node && this.node.disconnect(); } catch { /* ya desconectado */ }
    if (this.stream) this.stream.getTracks().forEach(t => t.stop());
    if (this.ctx) this.ctx.close().catch(() => {});
    this.ctx = this.stream = this.node = null;
  }
}
