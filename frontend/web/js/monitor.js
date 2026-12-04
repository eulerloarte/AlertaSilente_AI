// Tubería de monitoreo en el teléfono: micrófono -> ventana de 2 s cada 0,5 s -> YAMNet -> motor de alertas.
import { MicCapture, WindowBuffer, sanitize, rmsDbfs, SILENCE_DBFS } from './audio.js';

export class Monitor {
  /** @param o { yamnet, engine, rules, onAlert(a), onStatus({state,text,top,latencyMs}), onLevel(db),
   *             ambient?: () => AmbientProfile|null  (A15, ruido de fondo del lugar) } */
  constructor(o) {
    Object.assign(this, o);
    this.mic = new MicCapture();
    this.running = false; this.busy = false; this.session = 0;
    this.mic.onEnded = () => this.stop('El micrófono se desconectó.');
  }

  async start() {
    if (this.running) return;
    const session = ++this.session;
    this.onStatus({ state: 'loading', text: 'Preparando la escucha…' });
    if (!this.yamnet.ready) await this.yamnet.load(t => this.onStatus({ state: 'loading', text: t }));
    if (session !== this.session) return;
    this.engine.reset();
    this.buffer = new WindowBuffer((w, now) => this._window(w, now));
    await this.mic.start(samples => {
      if (!this.running) return;
      this.lastSample=performance.now();
      this.onLevel && this.onLevel(rmsDbfs(samples));
      this.buffer.push(samples);
    });
    if (session !== this.session) { this.mic.stop(); return; }
    this.running = true;this.lastSample=performance.now();
    this.watchdog=setInterval(()=>{if(this.running && performance.now()-this.lastSample>4500)this.stop('Escucha interrumpida: dejaron de llegar muestras. Pulsa Escuchar para reintentar.');},1500);
    this.onStatus({ state: 'listening', text: 'Escuchando…' });
  }

  stop(reason) {
    clearInterval(this.watchdog);
    this.onStop && this.onStop();                          // guarda el perfil del ruido de fondo
    ++this.session;
    this.running = false;
    this.mic.stop();
    this.onLevel && this.onLevel(-120);
    this.onStatus({ state: 'idle', text: reason || 'Escucha detenida.' });
  }

  async _window(w, now) {
    if (!this.running || this.busy) return;               // si el teléfono va lento se omite la ventana (no se acumula retraso)
    const session = this.session;
    this.busy = true;
    const t0 = performance.now();
    try {
      const clean = sanitize(w);
      let result = null;
      if (rmsDbfs(clean) >= SILENCE_DBFS) {
        let scores = await this.yamnet.analyze(clean);
        const amb = this.ambient && this.ambient(this.yamnet.classes);
        if (amb) scores = amb.apply(scores);               // A15: lo constante del lugar no llega al motor
        result = this.yamnet.resultFrom(scores, this.rules);
      }
      if (session !== this.session || !this.running) return;
      const alerts = this.engine.process(result, now);
      const latencyMs = performance.now() - t0;
      this.onStatus({ state: 'listening', text: result ? 'Escuchando…' : 'Escuchando… (silencio)',
        top: result ? result.top(3) : null, latencyMs });
      for (const a of alerts) this.onAlert(a, latencyMs);
    } catch (e) {
      if (session === this.session) this.stop('Error al analizar el audio: ' + (e && e.message ? e.message : e));
    } finally {
      this.busy = false;
    }
  }
}
