// Turnos de atención (edición 3): dos caminos claros —«Espero mi turno» y «Atiendo un lugar»—, códigos de
// 4 dígitos, numeración automática (A-01, A-02…) y botón grande «Llamar al siguiente».
import { icon } from './icons.js';
import { api, esc, scanQR, codeFromQR, buzz } from './kit.js';

const STATE = { 'En espera': ['blue', 'clock', 'Esperando tu turno'], 'Llamado': ['amber', 'bell', '¡Te llaman!'],
  'Repetir llamado': ['amber', 'refresh', 'Pediste que repitan el llamado'], 'Ya voy': ['ok', 'check', 'Avisaste que vas'] };

class TurnDesk extends HTMLElement {
  connectedCallback() {
    this.mode = 'home'; this.desks = []; this.status = ''; this.pending = false;
    this.windowDrafts = new Map();
    this.refreshForVisibility = () => { clearTimeout(this.timer); if (!document.hidden) this.load(); };
    document.addEventListener('visibilitychange', this.refreshForVisibility);
    this.onclick = e => {
      const b = e.target.closest('[data-cmd]');
      if (b && !b.disabled) this.runCommand(b.dataset.cmd, b);
    };
    this.oninput = e => { if (e.target.dataset.window) this.windowDrafts.set(e.target.dataset.window, e.target.value); };
    this.onsubmit = e => {
      if (!e.target.matches('[data-desk-lookup]')) return;
      e.preventDefault();
      this.runCommand('lookup', e.submitter || e.target.querySelector('button'));
    };
    const pending = sessionStorage.getItem('as.deskCode');
    sessionStorage.removeItem('as.deskCode');
    if (pending) this.mode = 'join';
    this.render();
    if (pending) {
      this.querySelector('[name=desk-code]').value = pending;
      this.runCommand('lookup', this.querySelector('[data-desk-lookup] button'));
    } else this.load();
  }
  disconnectedCallback() {
    clearTimeout(this.timer);
    document.removeEventListener('visibilitychange', this.refreshForVisibility);
  }
  call(op, data = {}) { return api('/api/rooms', { op, ...data }); }
  say(msg, err = false) { this.dispatchEvent(new CustomEvent('as-toast', { bubbles: true, detail: { msg, err } })); }

  async runCommand(cmd, button) {
    if (this.pending) return;
    this.pending = true;
    button.disabled = true;
    try { await this.cmd(cmd, button); }
    catch (e) {
      const error = this.querySelector('[data-desk-error]');
      if (error) error.textContent = e.message;
      else this.say(e.message, true);
    } finally {
      this.pending = false;
      if (button.isConnected) button.disabled = false;
    }
  }

  showStatus(status) {
    this.status = status;
    const region = this.querySelector('[data-desk-status]');
    if (region && region.textContent !== status) region.textContent = status;
  }

  load() {
    clearTimeout(this.timer);
    if (this.loading || !this.isConnected || document.hidden || this.mode !== 'home') return this.loading;
    this.loading = this.call('desks').then(({ desks }) => {
      if (!this.isConnected) return;
      this.showStatus('');
      if (JSON.stringify(this.desks) === JSON.stringify(desks)) return;
      const previous = this.desks;
      this.desks = desks;
      if (this.mode === 'home') this.renderQueues();
      for (const d of desks.filter(desk => !desk.mine)) for (const t of d.tickets) {
        const old = previous.find(x => x.id === d.id)?.tickets.find(x => x.number === t.number);
        if (t.state === 'Llamado' && old && old.state !== 'Llamado') {
          this.querySelector('[data-desk-call-status]').textContent = `Turno ${t.number}. Te llaman a ${t.place}.`;
          buzz([500, 150, 500, 150, 500]);
        }
      }
    }).catch(e => {
      if (this.isConnected) this.showStatus(`Los turnos no se pudieron actualizar. ${e.message}`);
    }).finally(() => {
      this.loading = null;
      if (this.isConnected && !document.hidden && this.mode === 'home') {
        this.timer = setTimeout(() => this.load(), this.desks.length ? 2500 : 10000);
      }
    });
    return this.loading;
  }

  render() {
    let html = '';
    if (this.mode === 'join') {
      html = `<section class="card stack-s"><button class="btn ghost small back" data-cmd="home">${icon('chevron-left', 18)}Volver</button>
        <h2>Escribe el código del lugar</h2><p class="muted">Está en el cartel o en la pantalla de la ventanilla.</p>
        <form class="stack-s" data-desk-lookup novalidate>
          <label class="field"><span class="field-label">Código de 4 dígitos</span><input class="plain-input big-input" name="desk-code" maxlength="4" inputmode="numeric" autocomplete="off" aria-describedby="desk-code-error"></label>
          <p id="desk-code-error" class="error-text" role="alert" data-desk-error></p>
          <button class="btn block" type="submit">${icon('check', 20)}Entrar</button>
        </form>
        <button class="btn secondary block" data-cmd="scan">${icon('qr', 20)}Escanear el QR del lugar</button></section>`;
    } else if (this.mode === 'ticket') {
      html = `<section class="card stack"><button class="btn ghost small back" data-cmd="home">${icon('chevron-left', 18)}Volver</button>
        <h2>${esc(this.pick.name)}</h2><p class="muted">¿Ya tienes un número impreso?</p>
        <button class="chunky ok" data-cmd="auto-ticket">${icon('ticket', 30)}<span><b>Dame un número</b><small>Te asignamos el siguiente</small></span></button>
        <div class="or">o</div>
        <label class="field"><span class="field-label">Tengo este número</span><input id="num" class="plain-input big-input" maxlength="12" placeholder="Por ejemplo B-24" autocomplete="off"></label>
        <button class="btn block" data-cmd="own-ticket">${icon('check', 20)}Seguir mi número</button></section>`;
    } else if (this.mode === 'open') {
      html = `<section class="card stack"><button class="btn ghost small back" data-cmd="home">${icon('chevron-left', 18)}Volver</button>
        <h2>Abrir un punto de atención</h2><label class="field"><span class="field-label">Nombre (opcional)</span><input id="place" class="plain-input" maxlength="60" placeholder="Recepción"></label>
        <label class="field"><span class="field-label">Letra de los turnos</span><input id="prefix" class="plain-input" maxlength="1" value="A"></label>
        <button class="chunky ok" data-cmd="newDesk">${icon('plus', 28)}<span><b>Abrir ahora</b><small>Recibirás un código de 4 números</small></span></button></section>`;
    } else {
      html = `<div class="stack" data-desk-tickets></div>
        <div class="big-actions two">
          <button class="chunky blue" data-cmd="join">${icon('ticket', 30)}<span><b>Espero mi turno</b><small>Banco, clínica, municipalidad…</small></span></button>
          <button class="chunky purple" data-cmd="open">${icon('desktop', 30)}<span><b>Atiendo un lugar</b><small>Llamo a las personas por su número</small></span></button>
        </div>
        <div class="stack" data-desk-list></div>
        <board-reader class="card"></board-reader>`;
    }
    this.innerHTML = `<div class="stack"><div class="muted small" role="status" data-desk-status>${esc(this.status)}</div><div class="sr-only" role="alert" data-desk-call-status></div>${html}</div>`;
    if (this.mode === 'home') this.renderQueues();
  }

  renderQueues() {
    const mine = this.desks.filter(d => d.mine), waiting = this.desks.filter(d => !d.mine);
    const tickets = this.querySelector('[data-desk-tickets]');
    const list = this.querySelector('[data-desk-list]');
    tickets.innerHTML = waiting.map(d => d.tickets.map(t => { const [cls, ic, label] = STATE[t.state] || STATE['En espera'];
          return `<section class="ticket-card ${cls}"><div class="ticket-top">${icon(ic, 26)}<b>${label}</b><span class="muted small">${esc(d.name)}</span></div>
            <div class="ticket-number" aria-label="Tu número ${esc(t.number)}">${esc(t.number)}</div>
            ${t.place ? `<div class="ticket-place">${icon('door-open', 22)}${esc(t.place)}</div>` : ''}
            ${t.state === 'Llamado' || t.state === 'Repetir llamado' ? `<div class="row wrap"><button class="chunky ok" data-cmd="here" data-desk="${esc(d.id)}">${icon('check', 26)}<span><b>Ya voy</b></span></button>
              ${t.state === 'Llamado' ? `<button class="btn secondary" data-cmd="repeat" data-desk="${esc(d.id)}">${icon('refresh', 18)}Pedir que repitan</button>` : ''}</div>` : ''}</section>`; }).join('')).join('');
    const field = document.activeElement?.dataset.window ? document.activeElement : null;
    const selection = field && [field.selectionStart, field.selectionEnd];
    list.innerHTML = mine.map(d => `<section class="card stack desk-card"><div class="row spread"><h2>${esc(d.name)}</h2>${d.code ? `<span class="code-pill static">${icon('hash', 16)}<span>Código ${esc(d.code)}</span></span>` : ''}</div>
          <p class="muted small">Muestra el código para que las personas sigan su turno en su teléfono. ${d.waiting} en espera.</p>
          ${d.code && !['localhost', '127.0.0.1', '[::1]'].includes(location.hostname) ? `<button class="btn secondary small" data-cmd="copy" data-code="${esc(d.code)}">${icon('copy', 16)}Copiar enlace del punto</button>` : ''}
          <label class="field"><span class="field-label">¿Dónde atiendes?</span><input class="plain-input" data-window="${esc(d.id)}" value="${esc(this.windowDrafts.get(d.id) ?? (localStorage.getItem('as.window.' + d.id) || 'Ventanilla 1'))}" maxlength="64"></label>
          <button class="chunky amber" data-cmd="callNext" data-desk="${esc(d.id)}" ${d.waiting ? '' : 'disabled'}>${icon('megaphone', 30)}<span><b>Llamar al siguiente</b><small>${d.waiting ? 'Verá dónde ir al consultar su turno' : 'Nadie espera por ahora'}</small></span></button>
          <ul class="queue">${d.tickets.map(t => { const [cls, ic] = STATE[t.state] || STATE['En espera'];
            return `<li class="${cls}">${icon(ic, 18)}<b>${esc(t.number)}</b><span class="grow">${esc(t.state)}${t.place ? ' · ' + esc(t.place) : ''}</span>
              ${['En espera', 'Repetir llamado'].includes(t.state) ? `<button class="btn small secondary" data-cmd="call" data-desk="${esc(d.id)}" data-num="${esc(t.number)}" aria-label="${t.state === 'En espera' ? 'Llamar turno' : 'Repetir llamado del turno'} ${esc(t.number)}">${t.state === 'En espera' ? 'Llamar' : 'Repetir llamado'}</button>` : ''}</li>`; }).join('') || '<li class="muted">Todavía no hay turnos.</li>'}</ul>
          <button class="btn ghost small" data-cmd="closeDesk" data-desk="${esc(d.id)}">${icon('trash', 16)}Cerrar este punto</button></section>`).join('');
    const replacement = field && list.querySelector(`[data-window="${CSS.escape(field.dataset.window)}"]`);
    if (replacement) { replacement.focus({ preventScroll: true }); replacement.setSelectionRange(...selection); }
  }

  async joinDesk(code) {
    const d = await this.call('deskCode', { code });
    this.pick = d; this.mode = 'ticket'; this.render();
  }
  windowOf(desk) {
    const el = this.querySelector(`[data-window="${CSS.escape(desk)}"]`);
    const v = el?.value.trim() || 'Ventanilla 1';
    localStorage.setItem('as.window.' + desk, v);
    return v;
  }

  async cmd(cmd, b) {
    const desk = b.dataset.desk;
    const previousMode = this.mode;
    switch (cmd) {
      case 'home': this.mode = 'home'; this.render(); return this.load();
      case 'join': this.mode = 'join'; this.render(); return;
      case 'open': this.mode = 'open'; this.render(); return;
      case 'lookup': {
        const code = this.querySelector('[name=desk-code]').value.trim();
        if (!/^\d{4}$/.test(code)) throw new Error('Escribe los cuatro dígitos del código.');
        this.querySelector('[data-desk-error]').textContent = '';
        return this.joinDesk(code);
      }
      case 'scan': { const t = await scanQR('Escanea el QR del lugar'); if (!t) return; const c = codeFromQR(t, 'desk');
        if (!c) throw new Error('Ese QR no es de un punto de atención.'); return this.joinDesk(c); }
      case 'copy': {
        const url = new URL(location.href);
        url.hash = `#/places?desk=${b.dataset.code}`;
        try { await navigator.clipboard.writeText(url.href); this.say('Enlace copiado.'); }
        catch { window.prompt('Copia el enlace del punto de atención', url.href); }
        return;
      }
      case 'auto-ticket': { const r = await this.call('ticket', { desk: this.pick.id }); this.say(`Tu número es ${r.number}.`); this.mode = 'home'; break; }
      case 'own-ticket': { const n = this.querySelector('#num').value.trim(); if (!n) throw new Error('Escribe tu número.');
        await this.call('ticket', { desk: this.pick.id, number: n }); this.mode = 'home'; break; }
      case 'newDesk': { const r = await this.call('newDesk', { name: this.querySelector('#place').value, prefix: this.querySelector('#prefix').value || 'A' });
        this.say(`Punto abierto. Código ${r.code}.`); this.mode = 'home'; break; }
      case 'callNext': { const r = await this.call('callNext', { desk, place: this.windowOf(desk) }); this.say(`Llamaste a ${r.number}.`); break; }
      case 'call': await this.call('call', { desk, number: b.dataset.num, place: this.windowOf(desk) }); break;
      case 'here': await this.call('here', { desk }); buzz([60]); break;
      case 'repeat': await this.call('repeat', { desk }); break;
      case 'closeDesk': if (!confirm('¿Cerrar este punto de atención? Se borran sus turnos.')) return; await this.call('closeDesk', { desk }); break;
    }
    if (this.mode !== previousMode) this.render();
    await this.loading;
    await this.load();
  }
}
customElements.define('turn-desk', TurnDesk);
