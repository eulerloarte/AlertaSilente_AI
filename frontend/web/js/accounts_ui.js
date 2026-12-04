// Pantallas de cuentas: entrar, crear cuenta, entrar con el rostro, cambio de contraseña obligatorio, página «Cuenta»
// y página «Administración». Funciona igual con las cuentas del celular (LocalAccounts) o las de la PC (ServerAccounts).
import { passwordStrength, validatePassword, validateUsername, normalizeUsername } from './auth.js';
import { AuthError, ROLE_LABEL, POLICY_LABEL, POLICY_DEFAULTS } from './accounts.js';
import { FaceError, livenessOk, poseOf, POSES, POSE_TARGET } from './facematch.js';

const CAPTURE_SECONDS = 7;

export function createAccountUI(ctx) {
  const { state, $, esc, icon, toast } = ctx;
  const auth = () => ctx.auth();
  let engine = null, engineLoading = null, tempPassword = null;
  const fmtDate = ts => ts ? new Date(ts * (ts < 1e11 ? 1000 : 1)).toLocaleString('es', { day: '2-digit', month: 'short', hour: '2-digit', minute: '2-digit' }) : 'nunca';
  const isAdmin = () => state.account && state.account.role === 'admin';

  // ------------------------------------------------------------ formularios en ventana
  function askForm({ title, body = '', fields = [], ok = 'Aceptar', cancel = 'Cancelar', danger = false }) {
    return new Promise(resolve => {
      const d = $('#dlg');
      const field = f => f.type === 'checkbox'
        ? `<label class="row check-row"><input id="f-${f.name}" name="${f.name}" type="checkbox"> <span class="small">${esc(f.label)}</span></label>`
        : f.options
        ? `<div class="field"><label class="field-label" for="f-${f.name}">${esc(f.label)}</label><select id="f-${f.name}" name="${f.name}" class="select">${f.options.map(([v, l]) => `<option value="${esc(v)}">${esc(l)}</option>`).join('')}</select></div>`
        : `<div class="field"><label class="field-label" for="f-${f.name}">${esc(f.label)}</label><div class="input-row"><input id="f-${f.name}" name="${f.name}" type="${f.type || 'text'}" autocomplete="${f.autocomplete || 'off'}" autocapitalize="none" autocorrect="off" spellcheck="false" ${f.maxlength ? `maxlength="${f.maxlength}"` : ''}></div></div>`;
      d.innerHTML = `<form method="dialog" class="stack-s" id="dlg-form"><h2>${esc(title)}</h2>${body ? `<p class="muted">${esc(body)}</p>` : ''}
        ${fields.map(field).join('')}<p class="error-text" id="dlg-err" role="alert"></p>
        <div class="actions">${cancel ? `<button class="btn ghost" value="cancel" formnovalidate>${esc(cancel)}</button>` : ''}<button class="btn ${danger ? 'danger' : ''}" value="ok" id="dlg-ok">${esc(ok)}</button></div></form>`;
      const first = d.querySelector('input,select'); if (first) setTimeout(() => first.focus(), 30);
      d.querySelector('#dlg-form').addEventListener('submit', e => {
        if (e.submitter && e.submitter.value === 'cancel') return;
        const values = Object.fromEntries(fields.map(f => { const el = d.querySelector(`#f-${f.name}`); return [f.name, f.type === 'checkbox' ? el.checked : el.value]; }));
        const bad = fields.map(f => f.validate && f.validate(values[f.name], values)).find(Boolean);
        if (bad) { e.preventDefault(); $('#dlg-err', d).textContent = bad; return; }
        d._values = values;
      });
      d.onclose = () => { resolve(d.returnValue === 'ok' ? d._values || {} : null); d.returnValue = ''; };
      d.showModal();
    });
  }
  const askPassword = (title, body = 'Escribe tu contraseña para confirmar.') =>
    askForm({ title, body, ok: 'Confirmar', fields: [{ name: 'pw', label: 'Tu contraseña', type: 'password', autocomplete: 'current-password' }] }).then(v => (v ? v.pw : null));

  // ------------------------------------------------------------ cámara y rostro
  async function loadEngine() {
    if (engine) return engine;
    engineLoading ||= import('./face.js').then(m => m.FaceEngine.load()).then(e => { engine = e; return e; }).finally(() => { engineLoading = null; });
    return engineLoading;
  }
  function cameraError(e) {
    if (e && e.name === 'NotAllowedError') return 'No diste permiso para usar la cámara. Actívalo en los permisos del navegador o de la aplicación.';
    if (e && (e.name === 'NotFoundError' || e.name === 'OverconstrainedError')) return 'No se encontró una cámara en este dispositivo.';
    if (e && e.name === 'NotReadableError') return 'La cámara está ocupada por otra aplicación.';
    return e instanceof FaceError || e instanceof AuthError ? e.message : 'No se pudo usar la cámara. ' + ((e && e.message) || '');
  }
  /** Ventana con la cámara. Devuelve las observaciones (vectores + giro) o null si se cancela. Lanza FaceError si falla. */
  async function captureFace({ title, text }) {
    if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) throw new FaceError('Este navegador no permite usar la cámara (hace falta una conexión segura https o la app instalada).');
    const d = $('#dlg');
    d.classList.add('fc-dialog');
    d.innerHTML = `<div class="fc"><div class="fc-head"><b>${esc(title)}</b><span class="fc-step">Comprobación de rostro</span>
        <button class="icon-btn" id="cam-cancel" type="button" aria-label="Cancelar">${icon('x', 22)}</button></div>
      ${STAGE_HTML}
      <div class="fc-instr"><h3 id="cam-text">${esc(text)}</h3><p class="muted small" id="cam-status" role="status" aria-live="polite">Cargando el reconocimiento facial…</p></div>
      <div class="actions"><button class="btn" id="cam-start" type="button" disabled>Empezar</button></div></div>`;
    const st = faceStage(d), video = st.video, status = $('#cam-status', d), startBtn = $('#cam-start', d);
    let stream = null, aborted = false, result = null, capturing = false;
    const ac = new AbortController();
    const stop = () => { if (stream) stream.getTracks().forEach(t => t.stop()); stream = null; };
    return new Promise(resolve => {
      const finish = () => { stop(); ac.abort(); if (d.open) d.close(); };
      d.onclose = () => { aborted = true; ac.abort(); stop(); st.dispose(); d.classList.remove('fc-dialog'); resolve(result); };
      $('#cam-cancel', d).onclick = () => { aborted = true; finish(); };
      d.showModal();
      (async () => {
        try {
          const eng = await loadEngine();
          if (aborted || !d.open) return;
          const media = await navigator.mediaDevices.getUserMedia({ video: { facingMode: 'user', width: { ideal: 640 }, height: { ideal: 480 } }, audio: false });
          if (aborted || !d.open) { media.getTracks().forEach(t => t.stop()); return; }
          stream = media; video.srcObject = media; await video.play();
          const preview = async () => {
            while (!capturing && !aborted && d.open) {
              let hint;
              try { const o = await eng.observe(video); const why = st.fit(o.box); st.track(o.box, why ? 'warn' : 'ok'); st.oval(why ? 'warn' : 'ok');
                hint = why || 'Rostro detectado · pulsa Empezar y gira despacio la cabeza a un lado y al otro.'; }
              catch (e) { st.track(e && e.box, e && e.box ? 'warn' : null); st.oval(''); hint = cameraError(e); }
              if (capturing || aborted || !d.open) break;
              status.textContent = hint;
              await new Promise(r => setTimeout(r, 90));
            }
          };
          preview();
          startBtn.disabled = false; startBtn.focus();
          startBtn.onclick = async () => {
            capturing = true; startBtn.disabled = true; status.textContent = 'Capturando… gira lentamente la cabeza a un lado y al otro.';
            try {
              const { obs, last } = await eng.capture(video, { seconds: CAPTURE_SECONDS, signal: ac.signal, onFrame: p => { if (aborted || !d.open) return;
                const box = p.current?.box; st.track(box, box ? 'ok' : null); st.oval(box ? 'ok' : 'warn');
                status.textContent = !box ? p.last : livenessOk(p.yaws) ? 'Giro completado · comprobando…' : 'Rostro detectado · gira despacio.';
                st.progress(p.elapsed / p.seconds); } });
              if (aborted) return;
              result = { obs, last }; finish();
            } catch (e) { status.textContent = cameraError(e); status.className = 'small error-text'; startBtn.disabled = false; startBtn.textContent = 'Reintentar'; capturing = false; }
          };
        } catch (e) { stop(); if (aborted || !d.open) return; status.textContent = cameraError(e); status.className = 'small error-text'; startBtn.textContent = 'Cerrar'; startBtn.disabled = false; startBtn.onclick = () => { aborted = true; finish(); }; }
      })();
    });
  }

  // ------------------------------------------------------------ cámara estilo banca: óvalo + recuadro que sigue la cara
  /** Escenario común de la cámara: video espejado, máscara oscura con óvalo, arco de progreso y esquinas que siguen el
   *  rostro (como las apps de los bancos). `track(box, kind)` mueve el recuadro; kind = 'ok' | 'warn' | null. */
  function faceStage(root) {
    const stage = root.querySelector('.fc-stage'), video = stage.querySelector('video'), tracker = stage.querySelector('.face-box');
    const arc = stage.querySelector('.fc-arc'), ring = stage.querySelector('.fc-oval');
    const LEN = 1000;                                       // pathLength del óvalo (ver marcado)
    let last = null;
    const paint = () => {
      if (!last || !video.videoWidth) { tracker.hidden = true; return; }
      const W = stage.clientWidth, H = stage.clientHeight;
      const k = Math.max(W / video.videoWidth, H / video.videoHeight), sw = video.videoWidth * k, sh = video.videoHeight * k;
      const pad = 0.12;                                     // un poco más grande que la cara, como en los bancos
      const bw = last.w * (1 + pad * 2), bh = last.h * (1 + pad * 2);
      const bx = 1 - last.x - last.w - last.w * pad, by = last.y - last.h * pad;   // la vista está espejada
      tracker.hidden = false;
      Object.assign(tracker.style, { left: ((W - sw) / 2 + bx * sw) + 'px', top: ((H - sh) / 2 + by * sh) + 'px', width: bw * sw + 'px', height: bh * sh + 'px' });
    };
    const ro = new ResizeObserver(paint); ro.observe(stage);
    return {
      video,
      track(box, kind) { last = box || null; tracker.dataset.kind = kind || ''; paint(); },
      oval(kind) { ring.dataset.kind = kind || ''; },
      progress(f) { arc.style.strokeDashoffset = String(LEN * (1 - Math.max(0, Math.min(1, f)))); },
      /** ¿La cara está dentro del óvalo y a buena distancia? Devuelve "" o un consejo. */
      fit(box) {
        if (!box) return 'Pon tu cara dentro del óvalo';
        const cx = box.x + box.w / 2, cy = box.y + box.h / 2;
        if (box.w < 0.12) return 'Acércate un poco';
        if (box.w > 0.8) return 'Aléjate un poco';
        if (Math.abs(cx - 0.5) > 0.25 || Math.abs(cy - 0.45) > 0.3) return 'Centra tu cara en el óvalo';
        return '';
      },
      dispose() { ro.disconnect(); video.srcObject = null; },
    };
  }
  const STAGE_HTML = `<div class="fc-stage"><video id="cam-video" playsinline muted autoplay aria-label="Vista previa de la cámara"></video>
      <svg class="fc-mask" viewBox="0 0 300 400" preserveAspectRatio="none" aria-hidden="true">
        <path class="fc-shade" fill-rule="evenodd" d="M0 0H300V400H0Z M52 180a98 132 0 1 0 196 0a98 132 0 1 0 -196 0Z"/>
        <ellipse class="fc-oval" cx="150" cy="180" rx="98" ry="132" pathLength="1000"/>
        <ellipse class="fc-arc" cx="150" cy="180" rx="104" ry="138" pathLength="1000" transform="rotate(-90 150 180)"/>
      </svg>
      <span class="face-box" hidden aria-hidden="true"><i></i><i></i><i></i><i></i></span>
      <span class="fc-cue" id="g-arrow" aria-hidden="true"></span>
      <span class="fc-burst" aria-hidden="true">${icon('check', 56)}</span></div>`;

  // ------------------------------------------------------------ registro guiado de 100 muestras (edición 5)
  // Un paso a la vez: primero de frente; al completarlo aparece el siguiente (derecha, izquierda, arriba, abajo).
  const STEPS = [
    { key: 'centro', title: 'Mira de frente', sub: 'Mantén tu cara dentro del óvalo, quieta y con buena luz.', cue: '' },
    { key: 'lado1', title: 'Gira despacio hacia tu derecha', sub: 'Solo un poco, sin salir del óvalo.', cue: '\u2192' },
    { key: 'lado2', title: 'Ahora gira hacia tu izquierda', sub: 'Pasa por el centro y sigue al otro lado.', cue: '\u2190' },
    { key: 'vert1', title: 'Levanta un poco la barbilla', sub: 'Mira un poco hacia arriba.', cue: '\u2191' },
    { key: 'vert2', title: 'Ahora baja un poco la barbilla', sub: 'Mira un poco hacia abajo.', cue: '\u2193' },
  ];
  const BASELINE_FRAMES = 6, GUIDED_TIMEOUT_S = 120;
  /** Registro estilo banca: 5 pasos × 20 muestras válidas = 100. Solo cuentan los cuadros nítidos, con luz, con la cara
   *  dentro del óvalo y en la postura pedida. Los pasos laterales y verticales aceptan el primer lado al que gire la
   *  persona y luego exigen el contrario (así funciona aunque la cámara invierta la imagen). Devuelve {obs, last} o null. */
  async function captureGuided() {
    if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) throw new FaceError('Este navegador no permite usar la cámara (hace falta una conexión segura https o la app instalada).');
    const d = $('#dlg');
    d.classList.add('fc-dialog');
    d.innerHTML = `<div class="fc guided">
      <div class="fc-head"><b>Registrar mi rostro</b><span class="fc-step" id="g-step">Preparando…</span>
        <button class="icon-btn" id="cam-cancel" type="button" aria-label="Cancelar">${icon('x', 22)}</button></div>
      ${STAGE_HTML}
      <div class="fc-instr"><h3 id="g-text" aria-live="assertive">Cargando el reconocimiento facial…</h3><p id="g-sub" class="muted"></p></div>
      <ol class="fc-dots" id="g-dots" aria-label="Pasos" hidden>${STEPS.map((_, i) => `<li data-i="${i}"></li>`).join('')}</ol>
      <p class="small muted center" id="cam-status" role="status">0 de ${STEPS.length * POSE_TARGET} muestras</p>
      <div class="actions"><button class="btn secondary" id="cam-finish" type="button" hidden>Terminar con lo capturado</button>
        <button class="btn" id="cam-start" type="button" disabled>Empezar</button></div></div>`;
    const st = faceStage(d), video = st.video;
    const status = $('#cam-status', d), text = $('#g-text', d), sub = $('#g-sub', d), cue = $('#g-arrow', d), stepEl = $('#g-step', d);
    const startBtn = $('#cam-start', d), finishBtn = $('#cam-finish', d);
    let stream = null, aborted = false, result = null, running = false, last = '', step = 0, base = null;
    const baseline = [], bins = STEPS.map(() => []), sides = {};   // sides: lado1 -> 'derecha'|'izquierda', vert1 -> 'arriba'|'abajo'
    const total = () => bins.reduce((n, b) => n + b.length, 0);
    const all = () => bins.flatMap((b, i) => b.map(o => ({ ...o, pose: o.pose || STEPS[i].key })));
    const showStep = (msg) => {
      const s = STEPS[step];
      stepEl.textContent = s ? `Paso ${step + 1} de ${STEPS.length}` : '¡Listo!';
      if (s) { text.textContent = s.title; sub.textContent = msg || s.sub; cue.textContent = s.cue; cue.dataset.cue = s.key; }
      $('#g-dots', d).hidden = false;
      d.querySelectorAll('#g-dots li').forEach((li, i) => {
        li.hidden = i > step;                       // los pasos aparecen de uno en uno
        li.className = i < step ? 'done' : i === step ? 'now' : '';
        li.innerHTML = i < step ? icon('check', 14) : '';
        li.setAttribute('aria-label', i < step ? `Paso ${i + 1} completado` : i === step ? `Paso ${i + 1} en curso` : `Paso ${i + 1} pendiente`);
      });
      st.progress(s ? bins[step].length / POSE_TARGET : 1);
      status.textContent = `${total()} de ${STEPS.length * POSE_TARGET} muestras válidas`;
    };
    const celebrate = () => new Promise(r => {
      const burst = d.querySelector('.fc-burst'); burst.classList.remove('go'); void burst.offsetWidth; burst.classList.add('go');
      if (navigator.vibrate) navigator.vibrate(60);
      setTimeout(r, 650);
    });
    // ¿El cuadro sirve para el paso actual? Devuelve la etiqueta de postura o null.
    const accept = (o) => {
      const p = poseOf(o.yaw, o.pitch, base.yaw, base.pitch), key = STEPS[step].key;
      if (key === 'centro') return p === 'centro' ? 'centro' : null;
      if (key === 'lado1') return p === 'derecha' || p === 'izquierda' ? (sides.lado1 ||= p) === p ? p : null : null;
      if (key === 'lado2') { const want = sides.lado1 === 'derecha' ? 'izquierda' : 'derecha'; return p === want ? p : null; }
      if (key === 'vert1') return p === 'arriba' || p === 'abajo' ? (sides.vert1 ||= p) === p ? p : null : null;
      if (key === 'vert2') { const want = sides.vert1 === 'arriba' ? 'abajo' : 'arriba'; return p === want ? p : null; }
      return null;
    };
    const stop = () => { if (stream) stream.getTracks().forEach(t => t.stop()); stream = null; };
    return new Promise(resolve => {
      const finish = () => { running = false; stop(); if (d.open) d.close(); };
      d.onclose = () => { aborted = true; running = false; stop(); st.dispose(); d.classList.remove('fc-dialog'); resolve(result); };
      $('#cam-cancel', d).onclick = () => { aborted = true; finish(); };
      finishBtn.onclick = () => { result = { obs: all(), last }; finish(); };
      d.showModal();
      (async () => {
        try {
          const eng = await loadEngine();
          if (aborted || !d.open) return;
          const media = await navigator.mediaDevices.getUserMedia({ video: { facingMode: 'user', width: { ideal: 640 }, height: { ideal: 480 } }, audio: false });
          if (aborted || !d.open) { media.getTracks().forEach(t => t.stop()); return; }
          stream = media; video.srcObject = media; await video.play();
          text.textContent = 'Coloca tu cara dentro del óvalo'; sub.textContent = 'Con buena luz y sin nadie más en la imagen. Cuando estés listo, pulsa Empezar.';
          stepEl.textContent = '100 fotos en 5 pasos';
          // vista previa: el recuadro sigue la cara antes de empezar
          (async () => {
            while (!running && !aborted && d.open) {
              try { const o = await eng.observe(video); const why = st.fit(o.box); st.track(o.box, why ? 'warn' : 'ok'); st.oval(why ? 'warn' : 'ok'); }
              catch (e) { st.track(e && e.box, e && e.box ? 'warn' : null); st.oval(''); }
              await new Promise(r => setTimeout(r, 90));
            }
          })();
          startBtn.disabled = false; startBtn.focus();
          startBtn.onclick = async () => {
            startBtn.hidden = true; running = true;
            const t0 = performance.now();
            showStep();
            while (running && !aborted && d.open && step < STEPS.length) {
              if ((performance.now() - t0) / 1000 > GUIDED_TIMEOUT_S) {
                running = false; text.textContent = 'Se acabó el tiempo';
                sub.textContent = total() >= 60 ? 'Puedes terminar con lo capturado o reintentar con más luz.' : 'Revisa la luz e inténtalo de nuevo.';
                finishBtn.hidden = total() < 60 || !bins[1].length || !bins[2].length; startBtn.hidden = false; startBtn.textContent = 'Seguir'; break;
              }
              let o;
              try { o = await eng.observe(video); }
              catch (e) {
                if (!(e instanceof FaceError)) throw e;
                last = e.message; st.track(e.box, e.box ? 'warn' : null); st.oval('warn'); sub.textContent = e.message;
                await new Promise(r => setTimeout(r, 50)); continue;
              }
              const why = st.fit(o.box);
              if (why) { st.track(o.box, 'warn'); st.oval('warn'); sub.textContent = why; continue; }
              st.track(o.box, 'ok');
              if (!base) {                                   // referencia de la postura de frente de esta persona
                baseline.push(o); st.oval('ok'); sub.textContent = 'Quieto, mirando de frente…';
                if (baseline.length >= BASELINE_FRAMES) {
                  const med = a => [...a].sort((x, y) => x - y)[a.length >> 1];
                  base = { yaw: med(baseline.map(b => b.yaw)), pitch: med(baseline.map(b => b.pitch)) };
                  for (const b of baseline) bins[0].push({ ...b, pose: 'centro' });
                  showStep();
                }
                continue;
              }
              const pose = accept(o);
              st.oval(pose ? 'ok' : '');
              if (pose) {
                bins[step].push({ ...o, pose });
                st.progress(bins[step].length / POSE_TARGET);
                status.textContent = `${total()} de ${STEPS.length * POSE_TARGET} muestras válidas`;
                if (bins[step].length >= POSE_TARGET) {
                  await celebrate();
                  step++;
                  if (step >= STEPS.length) break;
                  showStep();
                } else sub.textContent = STEPS[step].sub;
              } else sub.textContent = STEPS[step].sub;
              await new Promise(r => setTimeout(r, 0));
            }
            if (step >= STEPS.length && !aborted) {
              stepEl.textContent = '¡Listo!'; text.textContent = '¡Rostro capturado!'; sub.textContent = 'Guardando tu huella facial…';
              cue.textContent = ''; st.progress(1); showStep();
              result = { obs: all(), last }; setTimeout(finish, 500);
            }
          };
        } catch (e) { stop(); if (aborted || !d.open) return; text.textContent = 'No se pudo usar la cámara'; sub.textContent = cameraError(e); startBtn.textContent = 'Cerrar'; startBtn.disabled = false; startBtn.onclick = () => { aborted = true; finish(); }; }
      })();
    });
  }

  async function faceObservations(title, text) {
    const r = await captureFace({ title, text });
    return r;          // {obs, last} | null
  }

  // ------------------------------------------------------------ pantalla de acceso
  function authForm(mode) {
    const creating = mode === 'setup' || mode === 'register', changing = mode === 'change';
    const pwField = (id, label, autocomplete, dictate) => `<div class="field"><label class="field-label" for="${id}">${label}</label>
      <div class="input-row">${icon('lock', 20)}<input id="${id}" name="${id}" type="password" autocomplete="${autocomplete}" required aria-describedby="a-err">
        <button type="button" class="icon-btn" data-action="toggle-pass" data-target="${id}" aria-label="Mostrar u ocultar la contraseña" aria-pressed="false">${icon('eye', 22)}</button>
        ${dictate ? `<button type="button" class="icon-btn" data-action="dictate" data-target="${id}" data-kind="password" aria-label="Dictar la contraseña con la voz">${icon('mic', 22)}</button>` : ''}</div></div>`;
    const user = changing ? '' : `<div class="field"><label class="field-label" for="a-user">Usuario</label>
      <div class="input-row">${icon('user', 20)}<input id="a-user" name="username" type="text" autocomplete="username" autocapitalize="none" autocorrect="off" spellcheck="false" required aria-describedby="a-err" maxlength="32">
        <button type="button" class="icon-btn" data-action="dictate" data-target="a-user" data-kind="username" aria-label="Dictar el usuario con la voz">${icon('mic', 22)}</button></div></div>`;
    const label = changing ? 'Contraseña nueva' : 'Contraseña';
    return `<form data-form="auth" data-mode="${mode}" class="stack" novalidate autocomplete="on">${user}
      ${pwField('a-pass', label, creating || changing ? 'new-password' : 'current-password', true)}
      ${creating || changing ? `<div class="strength" id="a-strength" aria-live="polite"><i></i><i></i><i></i><span></span></div><p class="hint">Mínimo 8 caracteres. Una frase larga también sirve.</p>${pwField('a-pass2', 'Repite la contraseña', 'new-password', false)}` : ''}
      ${creating ? '<label><input type="checkbox" id="setup-face"> Registrar mi rostro al terminar (opcional)</label>' : ''}
      <p class="error-text" id="a-err" role="alert"></p>
      <button class="btn block" type="submit">${icon(creating ? 'check' : 'lock', 20)}${{ setup: 'Crear cuenta de administrador', register: 'Crear cuenta', login: 'Entrar', change: 'Guardar contraseña nueva' }[mode]}</button>
      <details class="dict-help"><summary>¿Cómo dicto símbolos y mayúsculas?</summary><table>
        <tr><td>«arroba»</td><td><kbd>@</kbd></td></tr><tr><td>«punto»</td><td><kbd>.</kbd></td></tr><tr><td>«guion» / «guion bajo»</td><td><kbd>-</kbd> <kbd>_</kbd></td></tr>
        <tr><td>«mayúscula hola»</td><td><kbd>Hola</kbd></td></tr><tr><td>«uno dos tres»</td><td><kbd>123</kbd></td></tr>
        <tr><td>«signo de dólar», «exclamación»</td><td><kbd>$</kbd> <kbd>!</kbd></td></tr><tr><td>«letra be»</td><td><kbd>b</kbd></td></tr></table>
        <p class="muted" style="margin-top:6px">Las demás palabras se escriben en minúsculas y sin espacios.</p></details></form>`;
  }

  function authScreen() {
    const h = state.hello || {}, server = auth().mode === 'server';
    const screen = state.authScreen;                           // 'login' | 'register' | 'change'
    let mode, subtitle, body;
    if (screen === 'change') { mode = 'change'; subtitle = 'Elige una contraseña nueva'; }
    else if (h.setup) { mode = 'setup'; subtitle = 'Crea la cuenta del administrador'; }
    else if (screen === 'register' && h.registration) { mode = 'register'; subtitle = 'Crea tu cuenta'; }
    else { mode = 'login'; subtitle = server ? 'Inicia sesión con tu cuenta' : 'Inicia sesión'; }
    if (h.setup && server && !h.host) {
      body = `<div class="notice warn">${icon('alert', 22)}<div>Todavía no hay cuentas. La primera, la del administrador, se crea en la ventana de AlertaSilente de la computadora. Después podrás entrar aquí.</div></div>`;
    } else {
      const tabs = !h.setup && mode !== 'change' && h.registration
        ? `<div class="seg" role="group" aria-label="Elegir acción"><button type="button" data-action="auth-switch" data-to="login" aria-pressed="${mode === 'login'}">Entrar</button><button type="button" data-action="auth-switch" data-to="register" aria-pressed="${mode === 'register'}">Crear cuenta</button></div>` : '';
      const face = mode === 'login' && h.faceLogin && h.anyFace
        ? `<button class="btn secondary block" type="button" data-action="face-login">${icon('face', 20)}Entrar con el rostro</button>` : '';
      const intro = mode === 'setup' ? `<p class="muted small">Es el primer uso. Esta cuenta podrá gestionar a las demás personas. Puedes escribir o dictar tus datos.</p>`
        : mode === 'change' ? `<p class="muted small">Tu contraseña era temporal. Elige una nueva para continuar.</p>` : '';
      body = `${tabs}${intro}${authForm(mode)}${face}`;
    }
    return `<div class="auth"><div class="auth-card"><div class="auth-tools">${ctx.themeButton ? ctx.themeButton() : ''}</div><div class="auth-brand"><img src="img/icon-192.png" alt="" width="64" height="64"><h1>AlertaSilente</h1><p class="muted">${esc(subtitle)}</p></div>
      ${state.sharedUnavailable ? `<div class="notice warn stack"><p role="status">La conexión compartida no está disponible. Las cuentas creadas aquí solo existen en este dispositivo.</p>
        <button class="btn secondary" type="button" data-action="auth-retry">${icon('refresh', 20)}Reintentar conexión</button></div>` : ''}<div class="card stack">${body}</div></div></div>`;
  }

  async function signedIn(result) {
    state.account = (await auth().me().catch(() => null)) || result;
    state.user = state.account.username;
    state.authScreen = 'login';
    tempPassword = null;
    await ctx.onSignedIn();
  }

  async function submit(form) {
    const mode = form.dataset.mode, err = $('#a-err', form), btn = $('button[type="submit"]', form);
    const username = $('#a-user', form) ? $('#a-user', form).value : '', password = $('#a-pass', form).value;
    const confirm = $('#a-pass2', form) ? $('#a-pass2', form).value : null;
    err.textContent = ''; btn.disabled = true;
    try {
      if (mode !== 'login') {
        const problems = [...(mode === 'change' ? [] : validateUsername(username)), ...validatePassword(password, username)];
        if (problems.length) throw new AuthError(problems.join(' '));
        if (confirm !== null && confirm !== password) throw new AuthError('Las dos contraseñas no coinciden.');
      }
      if (mode === 'setup' || mode === 'register') { const r = await auth().register(username, password); ctx.toast(mode === 'setup' ? 'Cuenta de administrador creada.' : 'Cuenta creada.'); await signedIn(r);
        if (form.querySelector('#setup-face')?.checked) await accountActions['face-enroll']();
      }
      else if (mode === 'login') {
        const r = await auth().login(username, password);
        if (r.mustChange) { tempPassword = password; state.authScreen = 'change'; ctx.showAuth(); return; }
        await signedIn(r);
      } else if (mode === 'change') {
        await auth().changePassword(tempPassword || '', password);
        ctx.toast('Contraseña cambiada.');
        const me = await auth().me(); await signedIn(me);
      }
    } catch (e) {
      err.textContent = e instanceof AuthError ? e.message : 'No se pudo completar la acción. ' + (e.message || '');
      for (const id of ['a-pass', 'a-pass2']) { const el = $('#' + id, form); if (el) el.value = ''; }
    } finally { btn.disabled = false; }
  }

  async function faceLogin(el) {
    const err = $('#a-err'); if (err) err.textContent = '';
    const username = ($('#a-user') && $('#a-user').value.trim()) || null;
    el.disabled = true;
    try {
      const cap = await captureFace({ title: 'Entrar con el rostro', text: 'La imagen no se guarda ni sale del dispositivo: solo se compara una huella numérica.' });
      if (!cap) return;
      const r = await auth().loginFace(cap.obs, username);
      if (r.mustChange) { tempPassword = null; state.authScreen = 'login'; ctx.toast('Debes entrar con tu contraseña temporal.', 'err'); return; }
      await signedIn(r); ctx.toast('Identidad verificada.');
    } catch (e) { const msg = cameraError(e); if (err) err.textContent = msg; else ctx.toast(msg, 'err', 5000); }
    finally { el.disabled = false; }
  }

  // ------------------------------------------------------------ página «Cuenta»
  function accountCards() {
    const a = state.account, server = auth().mode === 'server', cloud = Boolean(state.hello?.cloud);
    if (!a) return `<section class="card stack"><div class="card-title">${icon('user', 22)}Cuenta</div><p class="muted">No has iniciado sesión.</p></section>`;
    const faceAllowed = (state.hello || {}).faceLogin !== false;
    return `<section class="card stack"><div class="card-title">${icon('user', 22)}Cuenta</div>
      <div class="row"><span class="badge" style="background:var(--brand)">${icon('user', 24)}</span><div class="grow"><div style="font-weight:700" id="acc-name">${esc(a.username)}</div>
        <div class="muted small">${esc(ROLE_LABEL[a.role] || a.role)} · ${cloud ? 'cuenta compartida en la nube' : server ? 'conectado a la computadora' : 'cuenta guardada en este dispositivo'}</div></div></div>
      <div class="row wrap"><button class="btn secondary" data-action="change-password">${icon('key', 20)}Cambiar contraseña</button>
        <button class="btn secondary" data-action="logout">${icon('logout', 20)}Cerrar sesión</button>
        ${cloud ? '' : `<button class="btn ghost" data-action="delete-account">${icon('trash', 20)}Eliminar mi cuenta</button>`}</div></section>
    ${cloud ? '' : `<section class="card stack"><div class="card-title">${icon('face', 22)}Reconocimiento facial</div>
      <p id="face-status">${a.hasFace ? 'Tu rostro está registrado: puedes entrar mirando a la cámara.' : 'Todavía no registraste tu rostro.'}</p>
      <p class="muted small">Se guarda una huella numérica de tu rostro, no la foto. ${server ? 'Se envía solo esa huella a tu computadora.' : 'Todo se calcula y se guarda en este dispositivo.'} Un video o una máscara podrían engañarlo: para una cuenta importante usa también una contraseña fuerte.${a.role === 'admin' ? ' Los administradores no pueden entrar solo con el rostro, salvo que otro administrador lo permita en Administración.' : ''}</p>
      ${faceAllowed ? '' : `<p class="muted small">El administrador desactivó la entrada con el rostro.</p>`}
      <div class="row wrap"><button class="btn" data-action="face-enroll">${icon('face', 20)}${a.hasFace ? 'Volver a registrar mi rostro' : 'Registrar mi rostro'}</button>
        ${a.hasFace ? `<button class="btn ghost" data-action="face-remove">${icon('trash', 20)}Borrar mi rostro</button>` : ''}</div>
      <p class="error-text" id="acc-err" role="alert"></p></section>`}`;
  }

  const showError = (e, id = 'acc-err') => { const msg = e instanceof AuthError || e instanceof FaceError ? e.message : cameraError(e); const el = $('#' + id); if (el) el.textContent = msg; ctx.toast(msg, 'err', 5000); };

  const accountActions = {
    'change-password': async () => {
      const v = await askForm({ title: 'Cambiar contraseña', ok: 'Cambiar', fields: [
        { name: 'old', label: 'Contraseña actual', type: 'password', autocomplete: 'current-password' },
        { name: 'new', label: 'Contraseña nueva', type: 'password', autocomplete: 'new-password', validate: (p) => validatePassword(p, state.user).join(' ') },
        { name: 'again', label: 'Repite la contraseña nueva', type: 'password', autocomplete: 'new-password', validate: (p, all) => (p !== all.new ? 'Las dos contraseñas no coinciden.' : '') }] });
      if (!v) return;
      try { await auth().changePassword(v.old, v.new); ctx.toast('Contraseña cambiada.'); } catch (e) { showError(e); }
    },
    'delete-account': async () => {
      const pw = await askPassword('Eliminar mi cuenta', 'Se borra tu cuenta y tu rostro registrado. Escribe tu contraseña para confirmar.');
      if (pw === null) return;
      try { await auth().deleteSelf(pw); await ctx.clearOwned(); state.account = null; state.user = null; ctx.toast('Cuenta eliminada.'); await ctx.onSignedOut(); } catch (e) { showError(e); }
    },
    'face-enroll': async () => {
      const ok = await ctx.dialog({ title: 'Registrar mi rostro', ok: 'Continuar', checkbox: 'Entiendo y acepto guardar la huella de mi rostro.',
        body: `Como en la app de tu banco: tomaremos 100 fotos en 5 pasos cortos (de frente, a tu derecha, a tu izquierda, arriba y abajo), uno a la vez. Toma unos 20 segundos. Se guarda una huella numérica (no la foto) ${auth().mode === 'server' ? 'en tu computadora' : 'solo en este dispositivo'}. Podrás borrarla cuando quieras.` });
      if (!ok) return;
      const admin = state.account?.role === 'admin';
      const v = await askForm({ title: 'Confirmar', body: 'Escribe tu contraseña para registrar tu rostro.', ok: 'Confirmar',
        fields: [{ name: 'pw', label: 'Tu contraseña', type: 'password', autocomplete: 'current-password' },
          ...(admin ? [{ name: 'adminFace', label: 'Permitir que los administradores entren con el rostro (por defecto entran con contraseña)', type: 'checkbox' }] : [])] });
      if (!v) return;
      try {
        const cap = await captureGuided();
        if (!cap) return;
        const r = await auth().enrollFace(cap.obs, v.pw, { allowAdminFace: Boolean(v.adminFace) });
        state.account = await auth().me(); state.hello = await auth().hello().catch(() => state.hello);
        ctx.toast(`Rostro registrado (${cap.obs.length} muestras).`);
        if (r && r.note) ctx.toast(r.note, 'err', 9000);
        ctx.rerender();
      } catch (e) { showError(e); }
    },
    'face-remove': async () => {
      if (!(await ctx.dialog({ title: 'Borrar mi rostro', body: 'Se elimina la huella de tu rostro. Podrás volver a registrarla.', ok: 'Borrar', danger: true }))) return;
      try { await auth().removeFace(); state.account = await auth().me(); ctx.toast('Rostro borrado.'); ctx.rerender(); } catch (e) { showError(e); }
    },
    'face-login': (el) => faceLogin(el),
    'auth-switch': (el, ev) => { ev.preventDefault(); state.authScreen = el.dataset.to; ctx.showAuth(); },
    'auth-retry': () => location.reload(),
  };

  // ------------------------------------------------------------ página «Administración»
  async function refreshAdmin() {
    if (!isAdmin()) return;
    const account = state.account;
    let result;
    try {
      if (state.hello?.cloud) {
        result = { users: await auth().adminList() };
      } else {
        const [users, policy, audit] = await Promise.all([auth().adminList(), auth().policy(), auth().audit()]);
        result = { users, policy, audit };
      }
    } catch (e) { result = { users: [], policy: {}, audit: [], error: e.message }; }
    if (state.account !== account) return;
    state.admin = result;
    if (state.view === 'admin') ctx.rerender(false);
  }
  function adminView() {
    if (!isAdmin()) return `<section class="card"><p class="muted">Solo los administradores ven esta página.</p></section>`;
    const adm = state.admin;
    if (!adm) return `<section class="card"><p class="muted">Cargando…</p></section>`;
    const cloud = Boolean(state.hello?.cloud);
    const userCard = u => {
      const me = u.username === state.user;
      return `<div class="user-item" data-user="${esc(u.username)}"><div class="row"><span class="badge" style="background:${u.role === 'admin' ? 'var(--brand)' : 'var(--ink-2)'}">${icon('user', 22)}</span>
        <div class="grow"><div style="font-weight:700">${esc(u.username)}${me ? ' <span class="muted small">(tú)</span>' : ''}</div>
        <div class="chips"><span class="chip">${esc(ROLE_LABEL[u.role] || u.role)}</span><span class="chip ${u.active ? 'ok' : 'live'}">${u.active ? 'Activa' : 'Desactivada'}</span>
        ${u.hasFace ? '<span class="chip">Rostro registrado</span>' : ''}${u.mustChange ? '<span class="chip busy">Contraseña temporal</span>' : ''}</div>
        <div class="muted small">Último acceso: ${fmtDate(u.lastLogin)}</div></div></div>
        ${cloud ? '' : `<div class="row wrap user-actions">
          <button class="btn secondary small" data-action="adm-role" data-u="${esc(u.username)}" data-role="${u.role === 'admin' ? 'user' : 'admin'}">${u.role === 'admin' ? 'Quitar administrador' : 'Hacer administrador'}</button>
          <button class="btn secondary small" data-action="adm-active" data-u="${esc(u.username)}" data-active="${u.active ? '0' : '1'}">${u.active ? 'Desactivar' : 'Activar'}</button>
          <button class="btn secondary small" data-action="adm-reset" data-u="${esc(u.username)}">Restablecer contraseña</button>
          <button class="btn secondary small" data-action="adm-unlock" data-u="${esc(u.username)}">Desbloquear</button>
          ${u.hasFace ? `<button class="btn secondary small" data-action="adm-face" data-u="${esc(u.username)}">Quitar rostro</button>` : ''}
          ${me ? '' : `<button class="btn danger small" data-action="adm-delete" data-u="${esc(u.username)}">Eliminar</button>`}</div>`}</div>`;
    };
    const users = `<section class="card stack"><div class="card-title">${icon('users', 22)}Usuarios${adm.error ? '' : ` (${adm.users.length})`}</div>
        ${adm.error ? `<p class="error-text" role="alert">${esc(adm.error)}</p>` : ''}
        ${cloud ? `<button class="btn secondary" data-action="adm-refresh">${icon('refresh', 20)}Actualizar</button>` : `<button class="btn" data-action="adm-new">${icon('plus', 20)}Nuevo usuario</button>`}
        <div class="stack" id="user-list">${adm.users.map(userCard).join('')}</div><p class="error-text" id="adm-err" role="alert"></p></section>`;
    if (cloud) return users;
    const sw = (key) => `<div class="setting"><div class="txt"><div class="name">${esc(POLICY_LABEL[key])}</div></div>
      <label class="switch"><input type="checkbox" id="p-${key}" data-policy="${key}" ${adm.policy[key] ?? POLICY_DEFAULTS[key] ? 'checked' : ''} aria-label="${esc(POLICY_LABEL[key])}"><span></span></label></div>`;
    const logRows = adm.audit.slice(0, 60).map(e => `<tr><td>${fmtDate(e.ts)}</td><td>${esc(e.actor)}</td><td>${esc(e.action)}</td><td>${esc(e.target || '')}</td><td>${esc(e.detail || '')}</td></tr>`).join('');
    return `<div class="stack">${users}
      <section class="card stack"><div class="card-title">${icon('sliders', 22)}Reglas de acceso</div>${Object.keys(POLICY_DEFAULTS).map(sw).join('')}</section>
      <section class="card stack"><div class="card-title">${icon('history', 22)}Registro de actividad</div>
        <p class="muted small">Quién hizo qué y cuándo. Nunca guarda contraseñas ni imágenes.</p>
        <div class="table-wrap"><table class="log"><thead><tr><th>Fecha</th><th>Quién</th><th>Acción</th><th>Sobre</th><th>Detalle</th></tr></thead><tbody>${logRows}</tbody></table></div>
        <div class="row wrap"><button class="btn secondary" data-action="adm-refresh">${icon('refresh', 20)}Actualizar</button><button class="btn secondary" data-action="adm-export">${icon('download', 20)}Exportar CSV</button></div></section></div>`;
  }

  /** Pide la contraseña del administrador, ejecuta la acción, y recarga la lista. */
  async function adminDo(title, fn, okMsg, body) {
    const pw = await askPassword(title, body);
    if (pw === null) return;
    try { await fn(pw); ctx.toast(okMsg); } catch (e) { showError(e, 'adm-err'); return; }
    await refreshAdmin();
    state.account = (await auth().me().catch(() => null)) || state.account;
    if (!isAdmin()) await ctx.onRoleLost();
  }
  const adminActions = {
    'adm-new': async () => {
      const v = await askForm({ title: 'Nuevo usuario', body: 'La persona elegirá su propia contraseña la primera vez que entre.', ok: 'Crear', fields: [
        { name: 'username', label: 'Usuario', maxlength: 32, autocomplete: 'off', validate: (u) => validateUsername(u).join(' ') },
        { name: 'password', label: 'Contraseña temporal', type: 'password', autocomplete: 'new-password', validate: (p, all) => validatePassword(p, all.username).join(' ') },
        { name: 'role', label: 'Rol', options: [['user', 'Usuario'], ['admin', 'Administrador']] }] });
      if (!v) return;
      await adminDo('Confirmar', pw => auth().adminCreate({ username: normalizeUsername(v.username), password: v.password, role: v.role }, pw), 'Usuario creado.');
    },
    'adm-role': el => adminDo('Cambiar rol', pw => auth().adminSetRole(el.dataset.u, el.dataset.role, pw), 'Rol actualizado.'),
    'adm-active': el => adminDo(el.dataset.active === '1' ? 'Activar cuenta' : 'Desactivar cuenta', pw => auth().adminSetActive(el.dataset.u, el.dataset.active === '1', pw), 'Cuenta actualizada.'),
    'adm-reset': async el => {
      const v = await askForm({ title: 'Restablecer contraseña', body: `Contraseña temporal para «${el.dataset.u}». La persona deberá cambiarla al entrar.`, ok: 'Siguiente', fields: [
        { name: 'password', label: 'Contraseña temporal', type: 'password', autocomplete: 'new-password', validate: (p) => validatePassword(p, el.dataset.u).join(' ') }] });
      if (v) await adminDo('Confirmar', pw => auth().adminReset(el.dataset.u, v.password, pw), 'Contraseña temporal fijada.');
    },
    'adm-unlock': el => adminDo('Desbloquear cuenta', pw => auth().adminUnlock(el.dataset.u, pw), 'Cuenta desbloqueada.'),
    'adm-face': el => adminDo('Quitar rostro', pw => auth().adminRemoveFace(el.dataset.u, pw), 'Rostro borrado.'),
    'adm-delete': async el => {
      if (!(await ctx.dialog({ title: 'Eliminar usuario', body: `Se elimina a «${el.dataset.u}». No se puede deshacer.`, ok: 'Eliminar', danger: true }))) return;
      await adminDo('Eliminar usuario', pw => auth().adminDelete(el.dataset.u, pw), 'Usuario eliminado.');
    },
    'adm-refresh': () => refreshAdmin(),
    'adm-export': () => {
      const rows = [['fecha', 'quien', 'accion', 'sobre', 'detalle'], ...(state.admin ? state.admin.audit : []).map(e => [new Date(e.ts * (e.ts < 1e11 ? 1000 : 1)).toISOString(), e.actor, e.action, e.target || '', e.detail || ''])];
      const csv = rows.map(r => r.map(c => `"${String(c).replace(/"/g, '""')}"`).join(',')).join('\n');
      const a = document.createElement('a'); a.href = URL.createObjectURL(new Blob(['\ufeff' + csv], { type: 'text/csv;charset=utf-8' })); a.download = 'registro-actividad.csv'; a.click(); setTimeout(() => URL.revokeObjectURL(a.href), 2000);
    },
  };
  async function policyChanged(input) {
    const key = input.dataset.policy, value = input.checked;
    const pw = await askPassword('Cambiar regla de acceso');
    if (pw === null) { input.checked = !value; return; }
    try { await auth().setPolicy(key, value, pw); ctx.toast('Regla actualizada.'); if (state.hello) { state.hello = await auth().hello().catch(() => state.hello); } } catch (e) { input.checked = !value; showError(e, 'adm-err'); return; }
    await refreshAdmin();
  }

  /** Dónde está la cuenta que se está usando en el motor de rostro (para las pruebas). */
  return {
    authScreen, accountCards, adminView, submit, refreshAdmin, policyChanged, askPassword, askForm,
    actions: { ...accountActions, ...adminActions },
    bindStrength(root = document) {
      for (const meter of root.querySelectorAll('#a-strength')) {
        const p = $('#a-pass', root); if (!p) continue;
        p.addEventListener('input', () => { const [lvl, label] = passwordStrength(p.value); meter.className = 'strength s' + lvl; $('span', meter).textContent = p.value ? label : ''; });
      }
    },
  };
}
