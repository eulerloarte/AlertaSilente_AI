// Salas presenciales en tiempo real (edición 3): sin direcciones IP, con códigos de 4 dígitos, QR,
// avatares, «Quiero hablar» con aviso sonoro y en voz alta para el grupo, y respuesta por texto o en voz alta.
// El servidor de la PC reparte los eventos por un canal SSE por sala (api/room-stream).
import { MicCapture } from './audio.js';
import { icon } from './icons.js';
import { api, esc, avatar, colorFor, keypadHtml, bindKeypad, scanQR, codeFromQR, speak, chime, buzz, host, AVATAR_LABEL, liveStream, pollMs } from './kit.js';

const QUICK = ['Sí', 'No', 'Espera un momento, por favor', '¿Puedes repetirlo?', 'Escríbelo, por favor', 'Gracias'];
const KIND = { voz: ['mic', 'por micrófono'], decir: ['volume', 'leído en voz alta'], 'micrófono compartido': ['mic', 'micrófono de la mesa'], respuesta: ['send', 'respuesta'] };
const time = ts => new Date(ts * 1000).toLocaleTimeString('es', { hour: '2-digit', minute: '2-digit' });

class SocialRooms extends HTMLElement {
  connectedCallback() {
    this.me = this.dataset.user; this.room = null; this.view = 'lobby';
    this.cloud = this.dataset.cloud === 'true';
    this.prefs = JSON.parse(localStorage.getItem('as.room.prefs') || '{"voiceAlerts":true,"sayWhere":"self"}');
    if (this.cloud && this.prefs.sayWhere === 'host') this.prefs.sayWhere = 'self';
    this.onclick = e => {
      const b = e.target.closest('[data-do]');
      if (!b || b.disabled) return;
      b.disabled = true;
      Promise.resolve(this.action(b.dataset.do, b)).catch(err => this.toast(err.message || String(err), true)).finally(() => { if (b.isConnected) b.disabled = false; });
    };
    this.onkeydown = e => { if (e.key === 'Enter' && !e.shiftKey && e.target.id === 'body') { e.preventDefault(); this.action('send'); } };
    const pending = sessionStorage.getItem('as.joinCode'), invite = sessionStorage.getItem('as.invitation');
    sessionStorage.removeItem('as.joinCode'); sessionStorage.removeItem('as.invitation');
    if (pending) this.joinCode(pending).catch(e => { this.toast(e.message, true); this.lobby(); });
    else if (invite) api('/api/rooms', { op: 'join', room: invite }).then(r => this.enter(r.id)).catch(e => { this.toast(e.message, true); this.lobby(); });
    else this.lobby().catch(e => this.toast(e.message, true));
  }
  disconnectedCallback() { this.leaveLive(); }
  rooms(op, data = {}) { return api('/api/rooms', { op, room: this.room, ...data }); }
  toast(msg, err = false) { this.dispatchEvent(new CustomEvent('as-toast', { bubbles: true, detail: { msg, err } })); const s = this.querySelector('[role=status].live'); if (s) s.textContent = msg; }
  savePrefs() { localStorage.setItem('as.room.prefs', JSON.stringify(this.prefs)); }

  // ------------------------------------------------------------ vestíbulo
  async lobby() {
    this.leaveLive(); this.room = null; this.view = 'lobby';
    const d = await this.rooms('list'); this.data = d;
    if (!this.isConnected || this.view !== 'lobby') return;
    const me = { user: this.me, avatar: d.avatar, color: d.color };
    const friendOf = u => d.friends.find(f => f.sender === u || f.target === u);
    this.innerHTML = `<div class="stack">
      <section class="card hello-card"><button class="av-btn" data-do="edit-avatar" aria-label="Cambiar mi avatar">${avatar(me, 64)}<span class="edit-dot">${icon('edit', 14)}</span></button>
        <div class="grow"><h2>Hola, ${esc(this.me)}</h2><p class="muted">Conversa con tu grupo: lo que se dice aparece escrito y tú respondes como prefieras.</p></div></section>
      <div class="big-actions">
        <button class="chunky ok" data-do="quick-create">${icon('plus', 30)}<span><b>Crear sala rápida</b><small>Te damos un código de 4 números</small></span></button>
        <button class="chunky blue" data-do="show-keypad" aria-controls="keypad-card" aria-expanded="false">${icon('hash', 30)}<span><b>Unirme con código</b><small>Escribe los 4 números</small></span></button>
        <button class="chunky purple" data-do="scan">${icon('qr', 30)}<span><b>Escanear QR</b><small>Apunta a la pantalla de la sala</small></span></button>
      </div>
      <section class="card stack-s keypad-card" id="keypad-card" hidden><h2>Escribe el código de la sala</h2>${keypadHtml('join')}<p class="muted small center">Lo ves en la pantalla de quien creó la sala.</p></section>
      ${(d.invites || []).map(i => `<section class="card invite">${icon('users', 26)}<div class="grow"><b>${esc(i.sender)}</b> te invita a <b>${esc(i.name)}</b></div>
        <button class="btn" data-do="accept-invite" data-id="${esc(i.room)}">Entrar</button></section>`).join('')}
      <section class="stack-s"><h2 class="section-title">${icon('users', 22)}Mis salas</h2>
        ${d.rooms.length ? `<div class="room-list">${d.rooms.map(r => `<button class="room-card" data-do="open" data-id="${esc(r.id)}">
          <span class="stack-av">${r.members.slice(0, 4).map(m => avatar(m, 34)).join('')}</span>
          <span class="grow"><b>${esc(r.name)}</b><small>${r.members.length} persona(s)${r.code ? ' · código ' + esc(r.code) : ''}${r.mode === 'libre' ? ' · modo libre' : ''}</small></span>
          ${(r.online || []).length ? `<span class="pill-ok"><i></i>${r.online.length} en línea</span>` : ''}${icon('chevron-right', 22)}</button>`).join('')}</div>`
        : `<div class="empty-card">${icon('sparkle', 34)}<p><b>Todavía no tienes salas.</b></p><p class="small muted">Crea una rápida y comparte su código, o únete con el código de otra persona.</p></div>`}</section>
      <section class="card stack-s"><h2 class="section-title">${icon('heart', 22)}${this.cloud ? 'Personas de AlertaSilente' : 'Personas de esta PC'}</h2><p class="muted small">Agrégalas como amigas para invitarlas directamente a tus salas.</p>
        <div class="people">${(d.people || []).map(p => { const f = friendOf(p.user);
          const state = !f ? `<button class="btn small secondary" data-do="friend" data-user="${esc(p.user)}">${icon('plus', 16)}Agregar</button>`
            : f.accepted ? `<span class="pill-ok"><i></i>Amistad</span>`
            : f.target === this.me ? `<button class="btn small" data-do="accept" data-user="${esc(p.user)}">Aceptar</button>` : `<span class="muted small">Solicitud enviada</span>`;
          return `<div class="person">${avatar(p, 48)}<b>${esc(p.user)}</b>${state}</div>`; }).join('') || '<p class="muted">Aún no hay otras cuentas.</p>'}</div></section>
      <p role="status" class="live sr-only"></p></div>`;
    this.pad = bindKeypad(this, code => this.joinCode(code).catch(e => { this.toast(e.message, true); this.pad.reset?.(); }));
  }

  async joinCode(code) {
    const r = await api('/api/rooms', { op: 'joinCode', code });
    buzz([60]);
    return this.enter(r.id);
  }

  avatarDialog() {
    const d = this.data;
    const dlg = document.createElement('dialog');
    dlg.innerHTML = `<form method="dialog" class="stack"><h2>Tu avatar</h2>
      <div class="pick-grid">${d.avatars.map(a => `<label class="pick"><input type="radio" name="av" value="${a}" ${a === d.avatar ? 'checked' : ''}><span>${icon(a, 28)}<small>${AVATAR_LABEL[a] || a}</small></span></label>`).join('')}</div>
      <div class="color-row">${d.colors.map(c => `<label class="swatch"><input type="radio" name="color" value="${c}" ${c === d.color ? 'checked' : ''}><span style="background:${c}" aria-label="Color ${c}"></span></label>`).join('')}</div>
      <div class="actions"><button class="btn ghost" value="cancel">Cancelar</button><button class="btn" value="ok">Guardar</button></div></form>`;
    document.body.append(dlg);
    dlg.onclose = async () => {
      if (dlg.returnValue === 'ok') {
        const f = new FormData(dlg.querySelector('form'));
        try { await this.rooms('avatar', { avatar: f.get('av'), color: f.get('color') }); this.toast('Avatar guardado.'); await this.lobby(); } catch (e) { this.toast(e.message, true); }
      }
      dlg.remove();
    };
    dlg.showModal();
  }

  // ------------------------------------------------------------ sala
  async enter(room) {
    this.leaveLive();
    this.room = room; this.view = 'room'; this.msgs = new Map(); this.reply = null; this.partials = new Map(); this.lastId = 0;
    const canDictate = window.SpeechRecognition || window.webkitSpeechRecognition;
    document.dispatchEvent(new CustomEvent('as-quest', { detail: 'room' }));
    this.innerHTML = `<div class="room">
      <header class="room-head"><button class="icon-btn" data-do="back" aria-label="Volver a mis salas">${icon('chevron-left', 24)}</button>
        <div class="grow"><h2 id="room-title">Sala</h2><p class="muted small" id="room-sub"></p></div>
        <button class="code-pill" data-do="invite-panel" id="code-pill" aria-label="Invitar con código o QR">${icon('qr', 18)}<span>—</span></button>
        <button class="icon-btn" data-do="settings-panel" aria-label="Ajustes de la sala">${icon('settings', 22)}</button></header>
      <div class="banner amber" id="conn-banner" hidden role="status">${icon('wifi-off', 22)}<div>${this.cloud ? 'Reconectando con la sala…' : 'Reconectando con la PC…'}<small>Los mensajes que lleguen mientras tanto aparecerán al volver.</small></div></div>
      <div class="members" id="members" aria-label="Personas en la sala"></div>
      <div id="banner" aria-live="assertive"></div>
      <div class="chat" id="messages" role="log" aria-live="polite" aria-label="Conversación"></div>
      <div class="partial" id="partials" aria-live="polite"></div>
      <div class="composer">
        <div id="reply-to"></div>
        <button class="chunky amber hand-btn" data-do="raise" id="hand-btn">${icon('hand', 30)}<span><b>Quiero hablar</b><small>El grupo recibe un aviso en voz alta</small></span></button>
        <label class="sr-only" for="body">Tu mensaje</label>
        <textarea id="body" rows="2" maxlength="1100" placeholder="Escribe aquí lo que quieres decir"></textarea>
        <div class="send-row"><button class="btn send-chat" data-do="send">${icon('send', 20)}Enviar al chat</button>
          <button class="btn say" data-do="say">${icon('volume', 20)}Decirlo en voz alta</button></div>
        <div class="chips">${QUICK.map((q, i) => `<button class="chip-btn" data-do="quick" data-i="${i}">${esc(q)}</button>`).join('')}</div>
        ${canDictate || !this.cloud ? `<div class="mic-row"><button class="btn secondary" data-do="voice" id="voice-btn">${icon('mic', 20)}Hablar con mi micrófono</button>
          <span class="muted small" id="voice-state"></span></div>` : '<p class="muted small">El dictado no está disponible en este navegador.</p>'}
      </div>
      <dialog id="room-dlg"></dialog><p role="status" class="live sr-only"></p></div>`;
    await this.refresh(true);
    this.goLive();
  }

  goLive() {
    if (!window.EventSource || !this.room) return;
    const room = this.room;
    // Canal en vivo con latido: si se corta (Wi-Fi, PC reiniciada) se reconecta solo y, al volver, pide los mensajes
    // que se perdieron (refresh con el último id). Mientras está caído se consulta cada 6 s.
    const es = liveStream('/api/room-stream?room=' + encodeURIComponent(room), { room: d => { if (this.room === room) this.onEvent(d); } },
      { onOpen: () => { if (this.room === room) this.refresh(false).catch(() => {}); },
        onState: up => { const b = this.querySelector('#conn-banner'); if (b) b.hidden = up; } });
    this.es = es;
    this.poll = setInterval(() => { if (!es.connected) this.refresh(false).catch(() => {}); }, pollMs);
  }
  leaveLive() { this.stopVoice(); this.stopShared?.(); this.es?.close(); this.es = null; clearInterval(this.poll); clearInterval(this.tick); clearTimeout(this.stateTimer); }

  async refresh(full) {
    const room = this.room;
    let d;
    try {
      d = await this.rooms('read', full ? {} : { after: this.lastId });
    } catch (error) {
      if (this.cloud && this.isConnected && this.room === room && error.status === 422) {
        this.toast('La sala ya no está disponible.', true);
        return this.lobby();
      }
      throw error;
    }
    if (!this.isConnected || this.room !== room) return;
    this.applyState(d);
    for (const m of d.messages) this.addMessage(m, !full);
  }

  applyState(s) {
    if (s.name !== undefined) { this.info = { ...(this.info || {}), ...s }; }
    const info = this.info;
    this.querySelector('#room-title').textContent = info.name;
    const sub = [info.mode === 'libre' ? 'Modo libre: varios micrófonos a la vez' : 'Por turnos: un micrófono a la vez'];
    if (info.locked) sub.push('puerta cerrada');
    this.querySelector('#room-sub').textContent = sub.join(' · ');
    const pill = this.querySelector('#code-pill span'); pill.textContent = info.code || 'Invitar'; pill.parentElement.setAttribute('aria-label', info.code ? 'Código de la sala ' + info.code.split('').join(' ') + '. Toca para invitar' : 'Invitar');
    if (s.online) this.online = s.online;
    this.renderMembers(); this.renderBanner();
    clearInterval(this.tick);
    if (info.speaker) this.tick = setInterval(() => this.renderBanner(), 1000);
  }

  renderMembers() {
    const info = this.info, online = new Set(this.online || []), hands = info.hands || [];
    this.querySelector('#members').innerHTML = (info.members || []).map(m => {
      const presence = this.cloud ? '' : online.has(m.user) ? 'online' : 'away';
      const cls = [presence, info.speaker === m.user ? 'speaking' : '', hands.includes(m.user) ? 'hand' : ''].join(' ');
      const pos = hands.indexOf(m.user);
      return `<button class="member ${cls}" data-do="member" data-user="${esc(m.user)}" aria-label="${esc(m.user)}${info.speaker === m.user ? ', tiene la palabra' : ''}${pos >= 0 ? ', pidió la palabra' : ''}">
        ${avatar(m, 52)}${pos >= 0 ? `<span class="hand-badge">${icon('hand', 14)}${pos + 1}</span>` : ''}<small>${esc(m.user === this.me ? 'Tú' : m.user)}</small></button>`;
    }).join('');
    const mine = hands.includes(this.me), btn = this.querySelector('#hand-btn');
    btn.classList.toggle('raised', mine);
    btn.querySelector('b').textContent = mine ? `Pediste la palabra (${hands.indexOf(this.me) + 1}º)` : 'Quiero hablar';
    btn.querySelector('small').textContent = mine ? 'Toca para bajar la mano' : 'El grupo recibe un aviso en voz alta';
    btn.dataset.do = mine ? 'lower' : 'raise';
  }

  renderBanner() {
    const info = this.info, hands = info.hands || [], el = this.querySelector('#banner');
    if (!el) return;
    const left = info.speaker && info.until ? Math.max(0, Math.round(info.until - Date.now() / 1000)) : 0;
    let html = '';
    if (info.speaker === this.me && left > 0) html += `<div class="banner blue">${icon('mic', 22)}<div class="grow"><b>Tienes la palabra</b><small>${left} s · escribe o habla</small></div><button class="btn small ghost" data-do="release">Terminar</button></div>`;
    else if (info.speaker && left > 0) html += `<div class="banner blue soft">${icon('mic', 22)}<div class="grow"><b>Habla ${esc(info.speaker)}</b><small>Su voz aparece escrita aquí abajo</small></div></div>`;
    if (hands.length) {
      const canGive = info.speaker === this.me || info.owner === this.me || !info.speaker;
      html += `<div class="banner amber">${icon('hand', 24)}<div class="grow"><b>${esc(hands[0])} quiere hablar</b>${hands.length > 1 ? `<small>Luego: ${hands.slice(1).map(esc).join(', ')}</small>` : '<small>Hagan una pausa y miren su pantalla</small>'}</div>
        ${canGive && hands[0] !== this.me ? `<button class="btn small" data-do="give" data-user="${esc(hands[0])}">Ceder la palabra</button>` : ''}</div>`;
    }
    el.innerHTML = html;
  }

  addMessage(m, live) {
    if (this.msgs.has(m.id)) return;
    this.msgs.set(m.id, m); this.lastId = Math.max(this.lastId, m.id);
    const log = this.querySelector('#messages');
    if (!log) return;
    const atEnd = log.scrollHeight - log.scrollTop - log.clientHeight < 60;
    const div = document.createElement('div');
    if (m.kind === 'sistema' || m.kind === 'turno') {
      div.className = 'sys';
      div.innerHTML = m.kind === 'turno' ? `${icon('hand', 16)}<b>${esc(m.author)}</b> pidió la palabra · ${time(m.ts)}` : `${esc(m.body)} · ${time(m.ts)}`;
    } else {
      const mine = m.author === this.me, kind = KIND[m.kind];
      div.className = 'bubble-row' + (mine ? ' mine' : '');
      div.innerHTML = `${mine ? '' : avatar({ user: m.author, avatar: m.avatar, color: m.color }, 36)}
        <button class="bubble" data-do="reply" data-id="${m.id}" style="--who:${esc(m.color || colorFor(m.author))}" aria-label="Mensaje de ${esc(m.author)}. Toca para responder.">
          <span class="who">${esc(mine ? 'Tú' : m.author)}${kind ? ` <span class="kind">${icon(kind[0], 13)}${kind[1]}</span>` : ''}</span>
          <span class="text">${esc(m.body)}</span><time>${time(m.ts)}</time></button>`;
    }
    log.append(div);
    if (atEnd || !live) log.scrollTop = log.scrollHeight;
    this.partials.delete(m.author); this.renderPartials();
    if (live && m.author !== this.me && ['chat', 'voz', 'respuesta', 'decir', 'micrófono compartido'].includes(m.kind)) buzz([40]);
  }

  renderPartials() {
    const el = this.querySelector('#partials');
    if (!el) return;
    const now = Date.now();
    for (const [u, p] of this.partials) if (now - p.at > 5000) this.partials.delete(u);
    el.innerHTML = [...this.partials.entries()].map(([u, p]) => `<div class="typing" style="--who:${esc(p.color)}"><b>${esc(u)}</b> está hablando<span class="dots"><i></i><i></i><i></i></span> <span>${esc(p.text)}</span></div>`).join('');
  }

  onEvent(ev) {
    switch (ev.type) {
      case 'message': this.addMessage(ev.message, true); break;
      case 'state':
        if (ev.name !== undefined) this.applyState(ev);
        else {
          clearTimeout(this.stateTimer);
          this.stateTimer = setTimeout(() => this.refresh(false).catch(() => {}), 60);
        }
        break;
      case 'presence': this.online = ev.online; this.renderMembers(); break;
      case 'partial': this.partials.set(ev.user, { text: ev.text, color: ev.color, at: Date.now() }); this.renderPartials(); setTimeout(() => this.renderPartials(), 5200); break;
      case 'attention':
        if (ev.user !== this.me) {
          chime('attention'); buzz([200, 100, 200]);
          if (this.prefs.voiceAlerts) speak(ev.say);
          this.flash(ev.user);
        } else this.toast(`Avisamos al grupo. Eres el ${ev.position}º en hablar.`);
        break;
      case 'floor':
        if (ev.user === this.me) { buzz([300, 100, 300]); chime('floor'); this.toast('Tienes la palabra.'); this.querySelector('#body')?.focus(); }
        else if (this.prefs.voiceAlerts) { chime('floor'); speak(ev.say); }
        break;
      case 'say':
        // «Decirlo en voz alta»: suena en el dispositivo de quien lo escribió, en todos o solo en la PC.
        if ((ev.speaker === 'self' && ev.user === this.me) || ev.speaker === 'all') { if (!(ev.speaker === 'all' && host.on)) speak(ev.text); }
        break;
      case 'kicked': if (ev.user === this.me || !ev.user) { this.toast('Saliste de la sala.', true); this.lobby(); } break;
      case 'closed': this.toast('La sala se cerró.', true); this.lobby(); break;
      case 'access-ended': this.toast('La sala ya no está disponible.', true); this.lobby().catch(e => this.toast(e.message, true)); break;
    }
  }

  flash(user) {
    const el = this.querySelector(`.member[data-user="${CSS.escape(user)}"]`);
    el?.classList.remove('flash'); void el?.offsetWidth; el?.classList.add('flash');
  }

  // ------------------------------------------------------------ paneles
  dialog(html, onclose) {
    const d = this.querySelector('#room-dlg');
    d.innerHTML = html; d.onclose = () => onclose?.(d.returnValue, d); d.showModal(); return d;
  }
  invitePanel() {
    const info = this.info;
    const canShare = !info.locked && /^[0-9]{4}$/.test(info.code || '');
    const friends = (this.data?.friends || []).filter(f => f.accepted).map(f => f.sender === this.me ? f.target : f.sender)
      .filter(u => !(info.members || []).some(m => m.user === u));
    const dialog = this.dialog(`<form method="dialog" class="stack center"><h2>Invita a tu grupo</h2>
      ${canShare ? `<div class="big-code" aria-label="Código ${esc(info.code.split('').join(' '))}">${esc(info.code)}</div>
        <p class="muted">Pide que toquen <b>Unirme con código</b> y escriban estos 4 números.</p>
        <img class="qr" alt="Código QR para entrar a la sala" hidden>
        <p class="muted small" data-qr-status role="status">Cargando código QR…</p>` :
      `<p class="muted">${info.locked ? 'La sala está cerrada. Puedes invitar a un amigo.' : 'El código no está disponible. Quien creó la sala puede renovarlo en Ajustes.'}</p>`}
      ${friends.length ? `<div class="stack-s"><b>Invitar a un amigo</b>${friends.map(u => `<button type="button" class="btn secondary" data-do="invite" data-user="${esc(u)}">${avatar({ user: u }, 26)} ${esc(u)}</button>`).join('')}</div>` : ''}
      <button class="btn ghost" value="close">Cerrar</button></form>`);
    if (!canShare) return;
    const qr = dialog.querySelector('.qr'), status = dialog.querySelector('[data-qr-status]');
    const loopback = this.cloud && ['localhost', '127.0.0.1', '[::1]'].includes(location.hostname);
    qr.addEventListener('load', () => {
      qr.hidden = false;
      status.textContent = loopback
        ? 'Este QR solo abre en esta computadora. En otro dispositivo, abre la misma instalación desde una dirección HTTPS accesible y escribe el código de la sala.'
        : 'También pueden escanear el QR con la cámara del teléfono.';
    }, { once: true });
    qr.addEventListener('error', () => {
      status.textContent = 'No se pudo cargar el QR. Usa el código de 4 números.';
    }, { once: true });
    qr.src = `/api/room-qr?room=${encodeURIComponent(this.room)}`;
  }
  settingsPanel() {
    const info = this.info, owner = info.owner === this.me;
    const speakers = [['self', 'Mi dispositivo', 'Solo en este dispositivo'], ['all', 'Todos los dispositivos', 'Puede sonar repetido']];
    if (!this.cloud) speakers.splice(1, 0, ['host', 'La PC de la sala', 'Útil si la PC tiene parlantes grandes']);
    this.dialog(`<form method="dialog" class="stack"><h2>Ajustes de la sala</h2>
      <div class="setting"><div class="txt"><div class="name">Avisos en voz alta en este dispositivo</div><div class="desc">Cuando alguien pide la palabra, este equipo suena y lo dice.</div></div>
        <label class="switch"><input type="checkbox" id="pref-voice" ${this.prefs.voiceAlerts ? 'checked' : ''}><span></span></label></div>
      <fieldset class="stack-s"><legend class="name">«Decirlo en voz alta» suena en…</legend>
        ${speakers.map(([v, a, b]) =>
          `<label class="radio-card"><input type="radio" name="where" value="${v}" ${this.prefs.sayWhere === v ? 'checked' : ''}><span><b>${a}</b><small>${b}</small></span></label>`).join('')}</fieldset>
      ${owner ? `<hr><b>Solo para quien creó la sala</b>
        <div class="seg" role="group" aria-label="Modo de micrófonos"><button type="button" data-do="mode" data-v="turnos" aria-pressed="${info.mode !== 'libre'}">Por turnos</button><button type="button" data-do="mode" data-v="libre" aria-pressed="${info.mode === 'libre'}">Libre</button></div>
        <button type="button" class="btn secondary" data-do="lock">${icon('lock', 18)}${info.locked ? 'Permitir entrada por código' : 'Cerrar entrada por código'}</button>
        <button type="button" class="btn secondary" data-do="new-code">${icon('refresh', 18)}Cambiar el código</button>
        <button type="button" class="btn danger" data-do="close-room">${icon('trash', 18)}Cerrar la sala para todos</button>`
        : `<button type="button" class="btn danger" data-do="leave">${icon('logout', 18)}Salir de esta sala</button>`}
      ${this.cloud ? '' : `<details><summary>Micrófono compartido en la mesa (opcional)</summary><p class="small muted">Un solo micrófono (por ejemplo, el de la PC) escucha a todos; la PC sugiere quién habló comparando voces registradas. Puede equivocarse si hablan a la vez.</p>
        <label><input type="checkbox" id="voice-consent"> Acepto registrar mi voz en esta sala</label>
        <div class="row wrap"><button type="button" class="btn small secondary" data-do="enroll-voice">Grabar mi muestra (4 s)</button><button type="button" class="btn small ghost" data-do="forget-voice">Borrar mi muestra</button>
        <button type="button" class="btn small secondary" data-do="shared-voice">Activar o detener</button></div></details>`}
      <button class="btn" value="ok">Listo</button></form>`, (v, d) => {
      this.prefs.voiceAlerts = d.querySelector('#pref-voice').checked;
      this.prefs.sayWhere = d.querySelector('input[name=where]:checked')?.value || 'self';
      this.savePrefs();
    });
  }

  // ------------------------------------------------------------ voz propia (dictado del navegador)
  stopVoice() {
    clearInterval(this.renew); clearTimeout(this.partialTimer);
    const rec = this.rec; this.rec = null;
    if (rec) { rec.onend = null; try { rec.abort(); } catch { /* ya detenido */ } if (this.room) this.rooms('release').catch(() => {}); }
    const b = this.querySelector('#voice-btn');
    if (b) { b.classList.remove('on'); b.lastChild.textContent = 'Hablar con mi micrófono'; }
    const s = this.querySelector('#voice-state'); if (s) s.textContent = '';
  }
  async voice() {
    if (this.rec) { this.stopVoice(); return; }
    const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
    if (!SR) throw new Error(host.on ? 'En la PC usa el micrófono compartido (Ajustes de la sala) o escribe.' : 'Este navegador no puede transcribir tu voz. Usa Chrome o escribe tu mensaje.');
    const room = this.room;
    await this.rooms('take');
    const rec = new SR(); this.rec = rec;
    rec.continuous = true; rec.interimResults = !this.cloud; rec.lang = this.dataset.lang || 'es-PE';
    let lastPartial = 0;
    rec.onresult = e => {
      let interim = '';
      for (let i = e.resultIndex; i < e.results.length; i++) {
        const t = e.results[i][0].transcript.trim();
        if (e.results[i].isFinal) { if (t) this.rooms('post', { kind: 'voz', body: t }).catch(err => this.toast(err.message, true)); }
        else interim += t + ' ';
      }
      if (!this.cloud && interim && Date.now() - lastPartial > 700) { lastPartial = Date.now(); api('/api/room-live', { room, text: interim.slice(-300) }).catch(() => {}); }
    };
    rec.onerror = e => { if (e.error !== 'no-speech') this.toast('Micrófono: ' + e.error, true); };
    rec.onend = () => { if (this.rec === rec) { try { rec.start(); } catch { this.stopVoice(); } } };
    rec.start();
    this.renew = setInterval(() => this.rooms('take').catch(err => { this.stopVoice(); this.toast(err.message, true); }), 10000);
    const b = this.querySelector('#voice-btn'); b.classList.add('on'); b.lastChild.textContent = 'Detener micrófono';
    this.querySelector('#voice-state').textContent = this.cloud
      ? 'Las frases transcritas aparecen al terminar de decirlas.'
      : 'Te escuchamos: lo que digas aparecerá escrito para todos.';
  }

  // ------------------------------------------------------------ micrófono compartido (CAM++ + Whisper en la PC)
  stopShared() { this.sharedToken = (this.sharedToken || 0) + 1; this.sharedMic?.stop(); this.sharedMic = null; }
  async shared(op) {
    const room = this.room;
    const consent = this.querySelector('#voice-consent');
    if (op === 'enroll' && !consent?.checked) throw new Error('Marca primero que aceptas registrar tu voz.');
    if (op === 'forget') { await api('/api/voice', { room, op }); this.toast('Huella de voz eliminada.'); return; }
    if (this.sharedMic) { this.stopShared(); this.toast('Micrófono compartido detenido.'); return; }
    this.stopVoice(); this.stopShared();
    const token = this.sharedToken, mic = new MicCapture(); this.sharedMic = mic;
    let parts = [], size = 0, busy = false;
    this.toast(op === 'enroll' ? 'Habla durante cuatro segundos.' : 'Micrófono compartido activo. Hablen de uno en uno.');
    await mic.start(async chunk => {
      if (token !== this.sharedToken || busy) return;
      parts.push(chunk); size += chunk.length;
      if (size < 64000) return;
      const pcm = new Int16Array(size); let pos = 0;
      for (const p of parts) for (const v of p) pcm[pos++] = Math.round(Math.min(1, Math.max(-1, v)) * 32767);
      parts = []; size = 0; busy = true;
      if (op === 'enroll') mic.stop();
      try {
        let str = ''; const bytes = new Uint8Array(pcm.buffer);
        for (let i = 0; i < bytes.length; i += 4096) str += String.fromCharCode(...bytes.subarray(i, i + 4096));
        const d = await api('/api/voice', { room, op, pcm: btoa(str), consent: op === 'enroll' });
        if (token === this.sharedToken) this.toast(op === 'enroll' ? 'Muestra registrada.' : (d.text ? d.label : 'Sin frase reconocida.'));
      } catch (e) { if (token === this.sharedToken) { this.toast(e.message, true); this.stopShared(); } }
      finally { busy = false; if (op === 'enroll') this.stopShared(); }
    });
  }

  // ------------------------------------------------------------ acciones
  async post(kind) {
    const box = this.querySelector('#body');
    const text = box.value.trim();
    if (!text) { box.focus(); throw new Error('Escribe primero tu mensaje.'); }
    const body = (this.reply ? `\u21aa ${this.reply.author}: «${this.reply.body.slice(0, 50)}» — ` : '') + text;
    await this.rooms('post', { kind: kind === 'decir' ? 'decir' : (this.reply ? 'respuesta' : 'chat'), body, speaker: this.prefs.sayWhere });
    box.value = ''; this.reply = null; this.querySelector('#reply-to').innerHTML = '';
    if (kind === 'decir' && this.prefs.sayWhere === 'self' && !this.es) speak(text);   // sin canal en vivo: lo dice igual
  }

  async action(op, b) {
    switch (op) {
      case 'quick-create': { const r = await this.rooms('create', {}); buzz([60]); await this.enter(r.id); this.toast(`Sala creada. Código: ${r.code}`); this.invitePanel(); return; }
      case 'show-keypad': {
        const card = this.querySelector('#keypad-card');
        card.hidden = !card.hidden;
        b.setAttribute('aria-expanded', String(!card.hidden));
        if (!card.hidden) {
          card.scrollIntoView({ behavior: 'smooth', block: 'center' });
          card.querySelector('.key')?.focus({ preventScroll: true });
        }
        return;
      }
      case 'scan': { const text = await scanQR('Escanea el QR de la sala'); if (!text) return; const code = codeFromQR(text, 'code');
        if (!code) throw new Error('Ese QR no es de una sala de AlertaSilente.'); return this.joinCode(code); }
      case 'edit-avatar': return this.avatarDialog();
      case 'friend': case 'accept': await this.rooms(op, { user: b.dataset.user }); this.toast(op === 'accept' ? 'Ahora son amigos.' : 'Solicitud enviada.'); return this.lobby();
      case 'accept-invite': { const r = await api('/api/rooms', { op: 'join', room: b.dataset.id }); return this.enter(r.id); }
      case 'open': return this.enter(b.dataset.id);
      case 'back': return this.lobby();
      case 'raise': await this.rooms('raise'); buzz([80]); return;
      case 'lower': await this.rooms('lower'); return;
      case 'give': await this.rooms('giveFloor', { user: b.dataset.user }); return;
      case 'release': await this.rooms('release'); return;
      case 'send': return this.post('chat');
      case 'say': return this.post('decir');
      case 'quick': this.querySelector('#body').value = QUICK[+b.dataset.i]; return this.post(this.prefs.quickAloud ? 'decir' : 'chat');
      case 'reply': { const m = this.msgs.get(+b.dataset.id); if (!m) return; this.reply = m;
        this.querySelector('#reply-to').innerHTML = `<div class="reply-chip">${icon('send', 14)}Respondes a <b>${esc(m.author)}</b>: ${esc(m.body.slice(0, 60))}<button class="icon-btn" data-do="cancel-reply" aria-label="Cancelar respuesta">${icon('x', 16)}</button></div>`;
        this.querySelector('#body').focus(); return; }
      case 'cancel-reply': this.reply = null; this.querySelector('#reply-to').innerHTML = ''; return;
      case 'member': { const u = b.dataset.user; if (u === this.me) return;
        await this.rooms('post', { kind: 'atención', body: `${u}, ¿puedes mirarme un momento?` }); this.toast(`Le pedimos atención a ${u}.`); return; }
      case 'voice': return this.voice();
      case 'invite-panel': return this.invitePanel();
      case 'settings-panel': return this.settingsPanel();
      case 'invite': await this.rooms('invite', { user: b.dataset.user }); this.toast('Invitación enviada.'); return;
      case 'mode': await this.rooms('settings', { mode: b.dataset.v }); this.querySelector('#room-dlg').close(); return;
      case 'lock': await this.rooms('settings', { locked: !this.info.locked }); await this.refresh(false); this.querySelector('#room-dlg').close(); return;
      case 'new-code': await this.rooms('settings', { newCode: true }); await this.refresh(false); this.querySelector('#room-dlg').close(); this.invitePanel(); return;
      case 'close-room': case 'leave': {
        if (!confirm(op === 'leave' ? '¿Salir de esta sala?' : '¿Cerrar la sala para todos? Se borran sus mensajes.')) return;
        this.querySelector('#room-dlg').close(); await this.rooms('leave'); return this.lobby(); }
      case 'enroll-voice': return this.shared('enroll');
      case 'forget-voice': return this.shared('forget');
      case 'shared-voice': return this.shared('phrase');
    }
  }
}
customElements.define('social-rooms', SocialRooms);
