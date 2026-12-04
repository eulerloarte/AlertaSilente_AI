// Cuentas de la app. Dos implementaciones con la MISMA interfaz:
//  * LocalAccounts: la base de datos está en el propio celular (IndexedDB). Es la que usa la app instalada (Android).
//  * ServerAccounts: el celular entra a las cuentas del servidor de la PC (api/...). Es la que usa el navegador
//    cuando abre la dirección que muestra la computadora.
// Reglas (copia de alertasilente/accounts.py): la primera cuenta es administradora; roles admin/user; contraseñas con
// PBKDF2-SHA256 y sal (nunca se guarda la contraseña); bloqueo tras 5 fallos; el último administrador activo no se
// puede quitar; el administrador puede crear/desactivar/borrar usuarios, restablecer contraseñas, cambiar reglas y ver
// el registro de actividad, siempre volviendo a escribir su contraseña; el registro nunca guarda contraseñas ni fotos.

import { AuthError, apiHeaders, normalizeUsername, validatePassword, validateUsername } from './auth.js';
import { bestMatch, enrollmentFromObservations, loginFromObservations, observationsPayload, scoreAgainst, FaceError, FACE_THRESHOLD } from './facematch.js';

export { AuthError };
export const ROLES = ['admin', 'user'];
export const ROLE_LABEL = { admin: 'Administrador', user: 'Usuario' };
export const POLICY_DEFAULTS = Object.freeze({ allow_registration: true, face_login: true, face_admin: false });
export const POLICY_LABEL = {
  allow_registration: 'Permitir que cualquiera cree una cuenta nueva (si se apaga, solo el administrador crea cuentas)',
  face_login: 'Permitir entrar con el rostro',
  face_admin: 'Permitir entrar con el rostro a los administradores (menos seguro que la contraseña)',
};
const MAX_FAILURES = 5, BASE_LOCK_S = 30, MAX_LOCK_S = 900, ITER = 150000, MAX_FACE_FAILURES = 5;
const LEGACY_ACCOUNT = 'as.account.v1', LEGACY_LOCK = 'as.lock.v1';

export class PermissionDenied extends AuthError {}
export class AccountLocked extends AuthError {
  constructor(waitMs) { super(`Demasiados intentos. Espera ${Math.ceil(waitMs / 1000)} s.`); this.waitMs = waitMs; }
}

// ------------------------------------------------------------------ almacenamiento
/** Base de datos en memoria (pruebas y respaldo si el navegador no deja usar IndexedDB). */
export class MemoryDB {
  constructor() { this.users = new Map(); this.audit = []; this.meta = new Map(); this.persistent = false; }
  async userGet(u) { const r = this.users.get(u); return r ? structuredClone(r) : null; }
  async userPut(r) { this.users.set(r.username, structuredClone(r)); }
  async userDelete(u) { this.users.delete(u); }
  async userList() { return [...this.users.values()].map(r => structuredClone(r)).sort((a, b) => a.created - b.created); }
  async userClear() { const n = this.users.size; this.users.clear(); return n; }
  async auditAdd(e) { this.audit.push(structuredClone(e)); if (this.audit.length > 5000) this.audit.splice(0, this.audit.length - 5000); }
  async auditList(limit) { return this.audit.slice(-limit).reverse(); }
  async auditClear() { this.audit = []; }
  async metaGet(k, d = null) { return this.meta.has(k) ? this.meta.get(k) : d; }
  async metaSet(k, v) { this.meta.set(k, v); }
  async metaDelete(k) { this.meta.delete(k); }
}

/** Base de datos del propio dispositivo: IndexedDB con tres almacenes (users, audit, meta). */
export class IdbDB {
  constructor(db) { this.db = db; this.persistent = true; }
  static open(name = 'alertasilente-cuentas') {
    return new Promise((resolve, reject) => {
      const req = indexedDB.open(name, 1);
      req.onupgradeneeded = () => {
        const db = req.result;
        db.createObjectStore('users', { keyPath: 'username' });
        db.createObjectStore('audit', { keyPath: 'id', autoIncrement: true });
        db.createObjectStore('meta');
      };
      req.onsuccess = () => resolve(new IdbDB(req.result));
      req.onerror = () => reject(req.error);
      req.onblocked = () => reject(new Error('IndexedDB bloqueada'));
    });
  }
  _tx(store, mode, fn) {
    return new Promise((resolve, reject) => {
      const tx = this.db.transaction(store, mode);
      const st = tx.objectStore(store);
      let out;
      const r = fn(st);
      if (r) r.onsuccess = () => { out = r.result; };
      tx.oncomplete = () => resolve(out);
      tx.onerror = tx.onabort = () => reject(tx.error);
    });
  }
  userGet(u) { return this._tx('users', 'readonly', s => s.get(u)).then(r => r || null); }
  userPut(r) { return this._tx('users', 'readwrite', s => s.put(r)); }
  userDelete(u) { return this._tx('users', 'readwrite', s => s.delete(u)); }
  userList() { return this._tx('users', 'readonly', s => s.getAll()).then(a => a.sort((x, y) => x.created - y.created)); }
  async userClear() { const n = (await this.userList()).length; await this._tx('users', 'readwrite', s => s.clear()); return n; }
  async auditAdd(e) { await this._tx('audit', 'readwrite', s => s.add(e)); }
  auditList(limit) { return this._tx('audit', 'readonly', s => s.getAll()).then(a => a.slice(-limit).reverse()); }
  auditClear() { return this._tx('audit', 'readwrite', s => s.clear()); }
  metaGet(k, d = null) { return this._tx('meta', 'readonly', s => s.get(k)).then(v => (v === undefined ? d : v)); }
  metaSet(k, v) { return this._tx('meta', 'readwrite', s => s.put(v, k)); }
  metaDelete(k) { return this._tx('meta', 'readwrite', s => s.delete(k)); }
}

export async function openDatabase() {
  try { if (typeof indexedDB !== 'undefined') return await IdbDB.open(); } catch { /* sin IndexedDB: se usa memoria */ }
  return new MemoryDB();
}

// ------------------------------------------------------------------ utilidades
const b64 = buf => btoa(String.fromCharCode(...new Uint8Array(buf)));
const unb64 = s => Uint8Array.from(atob(s), c => c.charCodeAt(0));
async function pbkdf2(password, salt, iter) {
  const key = await crypto.subtle.importKey('raw', new TextEncoder().encode(password.normalize('NFKC')), 'PBKDF2', false, ['deriveBits']);
  return crypto.subtle.deriveBits({ name: 'PBKDF2', hash: 'SHA-256', salt, iterations: iter }, key, 256);
}
function safeEqual(a, b) {
  if (a.length !== b.length) return false;
  let d = 0; for (let i = 0; i < a.length; i++) d |= a[i] ^ b[i];
  return d === 0;
}
const publicAccount = r => r && ({ username: r.username, role: r.role, active: !!r.active, hasFace: !!(r.face && r.face.length),
  mustChange: !!r.mustChange, lastLogin: r.lastLogin || null, created: r.created });
const isAdmin = r => !!r && r.role === 'admin' && r.active;

// ------------------------------------------------------------------ cuentas en el celular
export class LocalAccounts {
  mode = 'local';
  constructor(db, { clock = Date.now, iterations = ITER } = {}) {
    this.db = db; this.clock = clock; this.iter = iterations; this.session = null;
    this._dummy = null;
  }

  async init() {
    await this._migrateLegacy();
    return this;
  }

  /** Versiones anteriores guardaban UNA cuenta opcional en localStorage: pasa a ser la administradora. */
  async _migrateLegacy() {
    try {
      if (typeof localStorage === 'undefined' || (await this.db.userList()).length) return;
      const raw = JSON.parse(localStorage.getItem(LEGACY_ACCOUNT) || 'null');
      if (!raw || !raw.u || !raw.salt || !raw.hash) return;
      await this.db.userPut({ username: raw.u, role: 'admin', active: 1, created: raw.created || this.clock(), lastLogin: null,
        pw: { salt: raw.salt, hash: raw.hash, iter: raw.iter || ITER }, failed: 0, lockedUntil: 0, face: null, faceUpdated: null, mustChange: 0 });
      await this._audit(raw.u, 'migrar_cuenta', raw.u, 'cuenta anterior convertida en administradora');
      localStorage.removeItem(LEGACY_ACCOUNT); localStorage.removeItem(LEGACY_LOCK);
    } catch { /* sin acceso a localStorage */ }
  }

  async _hash(password) {
    const salt = crypto.getRandomValues(new Uint8Array(16));
    return { salt: b64(salt), hash: b64(await pbkdf2(password, salt, this.iter)), iter: this.iter };
  }
  async _check(password, pw) { return safeEqual(new Uint8Array(await pbkdf2(password || '', unb64(pw.salt), pw.iter)), unb64(pw.hash)); }
  async _audit(actor, action, target = '', detail = '') { await this.db.auditAdd({ ts: this.clock(), actor, action, target, detail }); }

  // ---- lectura
  async hello() {
    const users = await this.db.userList();
    return { accounts: users.length > 0, setup: users.length === 0, registration: users.length > 0 && await this.policy1('allow_registration'),
      faceLogin: await this.policy1('face_login'), anyFace: (await this.policy1('face_login')) && Object.keys(await this._faceCandidates()).length > 0, user: this.session, role: null };
  }
  async me() { const r = this.session ? await this.db.userGet(this.session) : null; return r && r.active ? publicAccount(r) : null; }
  async policy1(key) { const v = await this.db.metaGet('policy:' + key, null); return v === null ? POLICY_DEFAULTS[key] : v === '1'; }
  async policy() { const o = {}; for (const k of Object.keys(POLICY_DEFAULTS)) o[k] = await this.policy1(k); return o; }
  async adminList() { await this._admin(); return (await this.db.userList()).map(publicAccount); }
  async audit(limit = 200) { await this._admin(); return this.db.auditList(limit); }

  async _actor() {
    const r = this.session ? await this.db.userGet(this.session) : null;
    if (!r || !r.active) { this.session = null; throw new AuthError('Inicia sesión.'); }
    return r;
  }
  async _admin() {
    const r = await this._actor();                 // se vuelve a leer: el rol pudo cambiar
    if (!isAdmin(r)) throw new PermissionDenied('Solo un administrador puede hacer esto.');
    return r;
  }
  async _activeAdmins() { return (await this.db.userList()).filter(isAdmin).length; }

  // ---- altas y entrada
  async _create(username, password, role, mustChange, actor) {
    const u = normalizeUsername(username);
    const problems = [...validateUsername(u), ...validatePassword(password, u)];
    if (problems.length) throw new AuthError(problems.join(' '));
    if (await this.db.userGet(u)) throw new AuthError('Ese usuario ya existe.');
    const first = (await this.db.userList()).length === 0;
    role = first ? 'admin' : (role || 'user');
    if (!ROLES.includes(role)) throw new AuthError('Rol desconocido.');
    const rec = { username: u, role, active: 1, created: this.clock(), lastLogin: null, pw: await this._hash(password), failed: 0,
      lockedUntil: 0, face: null, faceUpdated: null, mustChange: mustChange ? 1 : 0 };
    await this.db.userPut(rec);
    await this._audit(first ? u : actor, first ? 'crear_cuenta_inicial' : 'crear_cuenta', u, role);
    return rec;
  }
  /** Registro propio. Rol «user», salvo la primera cuenta del dispositivo (administradora). Abre la sesión. */
  async register(username, password) {
    const first = (await this.db.userList()).length === 0;
    if (!first && !(await this.policy1('allow_registration'))) throw new AuthError('El administrador desactivó el registro de cuentas nuevas.');
    const rec = await this._create(username, password, 'user', false, 'registro');
    this.session = rec.username;
    return publicAccount(rec);
  }
  async login(username, password) {
    const u = normalizeUsername(username), now = this.clock();
    const rec = await this.db.userGet(u);
    if (!rec) {
      this._dummy ||= await this._hash('contraseña-ficticia-0');
      await this._check(password, this._dummy);                       // mismo costo: no revela si el usuario existe
      await this._audit('anonimo', 'acceso_fallido', u.slice(0, 32));
      throw new AuthError('Usuario o contraseña incorrectos.');
    }
    if ((rec.lockedUntil || 0) > now) throw new AccountLocked(rec.lockedUntil - now);
    if (await this._check(password, rec.pw)) {
      if (!rec.active) { await this._audit(u, 'acceso_cuenta_desactivada', u); throw new AuthError('Esta cuenta está desactivada. Habla con el administrador.'); }
      rec.failed = 0; rec.lockedUntil = 0; rec.lastLogin = now;
      await this.db.userPut(rec); await this._audit(u, 'acceso_correcto', u, 'contraseña');
      this.session = u;
      return publicAccount(rec);
    }
    rec.failed = (rec.failed || 0) + 1;
    if (rec.failed >= MAX_FAILURES) rec.lockedUntil = now + Math.min(MAX_LOCK_S, BASE_LOCK_S * 2 ** (rec.failed - MAX_FAILURES)) * 1000;
    await this.db.userPut(rec); await this._audit('anonimo', 'acceso_fallido', u);
    if (rec.failed >= MAX_FAILURES) throw new AccountLocked(rec.lockedUntil - now);
    throw new AuthError('Usuario o contraseña incorrectos.');
  }
  async logout() { this.session = null; }
  async reauth(password) {
    const r = await this._actor();
    await this.login(r.username, password);        // cuenta como intento: puede bloquear
    this.session = r.username;
  }

  // ---- cambios propios
  async changePassword(oldPassword, newPassword) {
    const r = await this._actor();
    const keep = this.session;
    await this.login(r.username, oldPassword); this.session = keep;
    const problems = validatePassword(newPassword, r.username);
    if (problems.length) throw new AuthError(problems.join(' '));
    const fresh = await this.db.userGet(r.username);
    fresh.pw = await this._hash(newPassword); fresh.mustChange = 0;
    await this.db.userPut(fresh); await this._audit(r.username, 'cambiar_contrasena', r.username);
  }
  async deleteSelf(password) {
    await this.reauth(password);
    const r = await this._actor();
    if (isAdmin(r) && await this._activeAdmins() <= 1 && (await this.db.userList()).length > 1) {
      throw new AuthError('No se puede eliminar al único administrador activo.');
    }
    await this.db.userDelete(r.username); await this._audit(r.username, 'eliminar_cuenta', r.username);
    this.session = null;
  }

  // ---- rostro
  async enrollFace(observations, password, { allowAdminFace = false } = {}) {
    await this.reauth(password);
    const r = await this._actor();
    let vectors;
    try { vectors = enrollmentFromObservations(observations); } catch (e) { throw e instanceof FaceError ? new AuthError(e.message) : e; }
    r.face = vectors.map(v => Array.from(v, x => Math.round(x * 1e5) / 1e5)); r.faceUpdated = this.clock();
    await this.db.userPut(r); await this._audit(r.username, 'registrar_rostro', r.username);
    if (r.role === 'admin' && allowAdminFace) await this.setPolicy('face_admin', true, password);
    const note = r.role === 'admin' && !(await this.policy1('face_admin'))
      ? 'Por seguridad, las cuentas de administrador entran con contraseña. Puedes permitir el rostro en Administración \u2192 Reglas.' : '';
    return { templates: vectors.length, note };
  }
  /** Motivo claro por el que una cuenta no puede entrar con el rostro (no cuenta como intento fallido). */
  async _faceRefusal(username) {
    const r = await this.db.userGet(normalizeUsername(username));
    if (!r || !r.face || !r.face.length) return 'Esa cuenta no tiene el rostro registrado. Entra con tu contraseña.';
    if (!r.active) return 'Esa cuenta está desactivada.';
    if (r.mustChange) return 'Tienes una contraseña temporal: entra primero con ella y cámbiala.';
    if (r.role === 'admin' && !(await this.policy1('face_admin'))) return 'Por seguridad, las cuentas de administrador entran con contraseña. Puedes permitir el rostro para administradores en Administración \u2192 Reglas.';
    return null;
  }
  async removeFace() {
    const r = await this._actor();
    r.face = null; r.faceUpdated = null; await this.db.userPut(r); await this._audit(r.username, 'borrar_rostro', r.username);
  }
  async _faceCandidates() {
    const adminsOk = await this.policy1('face_admin'), out = {};
    for (const r of await this.db.userList()) {
      if (!r.face || !r.face.length || !r.active || r.mustChange) continue;
      if (r.role === 'admin' && !adminsOk) continue;      // un rostro es más fácil de falsificar que una clave
      out[r.username] = r.face;
    }
    return out;
  }
  async loginFace(observations, username = null) {
    const now = this.clock();
    if (!(await this.policy1('face_login'))) throw new AuthError('El administrador desactivó la entrada con el rostro.');
    const until = Number(await this.db.metaGet('face:until', 0));
    if (until > now) throw new AccountLocked(until - now);
    let vector;
    try { vector = loginFromObservations(observations); } catch (e) { throw e instanceof FaceError ? new AuthError(e.message) : e; }
    const cands = await this._faceCandidates();
    if (username) { const why = await this._faceRefusal(username); if (why) throw new AuthError(why); }
    else if (!Object.keys(cands).length) throw new AuthError('Nadie puede entrar con el rostro todavía. Entra con tu contraseña.');
    let match = null;
    if (username) { const u = normalizeUsername(username); if (cands[u] && scoreAgainst(vector, cands[u]) >= FACE_THRESHOLD) match = u; }
    else {
      const m = bestMatch(vector, cands); match = m.user;
      if (!match && m.best >= FACE_THRESHOLD && m.second >= FACE_THRESHOLD) throw new AuthError('Tu rostro coincide con más de una cuenta. Escribe tu usuario y vuelve a intentarlo.');
    }
    if (!match) {
      const fails = Number(await this.db.metaGet('face:fails', 0)) + 1;
      await this.db.metaSet('face:fails', fails);
      if (fails >= MAX_FACE_FAILURES) await this.db.metaSet('face:until', now + Math.min(MAX_LOCK_S, BASE_LOCK_S * 2 ** (fails - MAX_FACE_FAILURES)) * 1000);
      await this._audit('anonimo', 'rostro_no_reconocido', (username || '').slice(0, 32));
      if (fails >= MAX_FACE_FAILURES) throw new AccountLocked(Number(await this.db.metaGet('face:until', 0)) - now);
      throw new AuthError('No se reconoció el rostro. Prueba de nuevo o entra con tu contraseña.');
    }
    await this.db.metaSet('face:fails', 0); await this.db.metaSet('face:until', 0);
    const rec = await this.db.userGet(match);
    rec.lastLogin = now; await this.db.userPut(rec); await this._audit(match, 'acceso_correcto', match, 'rostro');
    this.session = match;
    return publicAccount(rec);
  }

  // ---- administración (siempre con la contraseña del administrador)
  async adminCreate({ username, password, role = 'user' }, adminPassword) {
    await this._admin(); await this.reauth(adminPassword);
    const actor = await this._admin();
    await this._create(username, password, role, true, actor.username);
  }
  async _target(username) {
    const r = await this.db.userGet(normalizeUsername(username));
    if (!r) throw new AuthError('Ese usuario no existe.');
    return r;
  }
  async adminSetRole(username, role, adminPassword) {
    await this._admin(); await this.reauth(adminPassword);
    const actor = await this._admin(), r = await this._target(username);
    if (!ROLES.includes(role)) throw new AuthError('Rol desconocido.');
    if (role !== 'admin' && isAdmin(r) && await this._activeAdmins() <= 1) throw new AuthError('No se puede quitar el rol al único administrador activo.');
    const before = r.role; r.role = role; await this.db.userPut(r); await this._audit(actor.username, 'cambiar_rol', r.username, `${before} -> ${role}`);
  }
  async adminSetActive(username, active, adminPassword) {
    await this._admin(); await this.reauth(adminPassword);
    const actor = await this._admin(), r = await this._target(username);
    if (!active && isAdmin(r) && await this._activeAdmins() <= 1) throw new AuthError('No se puede desactivar al único administrador activo.');
    r.active = active ? 1 : 0; await this.db.userPut(r); await this._audit(actor.username, active ? 'activar_cuenta' : 'desactivar_cuenta', r.username);
  }
  async adminReset(username, newPassword, adminPassword) {
    await this._admin(); await this.reauth(adminPassword);
    const actor = await this._admin(), r = await this._target(username);
    const problems = validatePassword(newPassword, r.username);
    if (problems.length) throw new AuthError(problems.join(' '));
    r.pw = await this._hash(newPassword); r.mustChange = 1; r.failed = 0; r.lockedUntil = 0;
    await this.db.userPut(r); await this._audit(actor.username, 'restablecer_contrasena', r.username);
  }
  async adminUnlock(username, adminPassword) {
    await this._admin(); await this.reauth(adminPassword);
    const actor = await this._admin(), r = await this._target(username);
    r.failed = 0; r.lockedUntil = 0; await this.db.userPut(r); await this._audit(actor.username, 'desbloquear_cuenta', r.username);
  }
  async adminRemoveFace(username, adminPassword) {
    await this._admin(); await this.reauth(adminPassword);
    const actor = await this._admin(), r = await this._target(username);
    r.face = null; r.faceUpdated = null; await this.db.userPut(r); await this._audit(actor.username, 'borrar_rostro', r.username);
  }
  async adminDelete(username, adminPassword) {
    await this._admin(); await this.reauth(adminPassword);
    const actor = await this._admin(), r = await this._target(username);
    if (r.username === actor.username) throw new AuthError('Para eliminar tu propia cuenta usa la pantalla «Cuenta».');
    await this.db.userDelete(r.username); await this._audit(actor.username, 'eliminar_cuenta', r.username);
  }
  async setPolicy(key, value, adminPassword) {
    await this._admin(); await this.reauth(adminPassword);
    const actor = await this._admin();
    if (!(key in POLICY_DEFAULTS)) throw new AuthError('Ajuste desconocido.');
    await this.db.metaSet('policy:' + key, value ? '1' : '0'); await this._audit(actor.username, 'cambiar_ajuste', key, value ? 'activado' : 'desactivado');
  }
  /** Borra TODAS las cuentas, el registro y las reglas (botón «Borrar todos mis datos»). Solo un administrador. */
  async wipe(adminPassword) {
    await this._admin(); await this.reauth(adminPassword);
    const n = await this.db.userClear();
    await this.db.auditClear();
    for (const k of Object.keys(POLICY_DEFAULTS)) await this.db.metaDelete('policy:' + k);
    await this.db.metaDelete('face:fails'); await this.db.metaDelete('face:until');
    this.session = null;
    return n;
  }
}

// ------------------------------------------------------------------ cuentas en el servidor de la PC
export class ServerAccounts {
  mode = 'server';
  constructor(hello) { this.session = hello?.user || null; }
  async _call(path, method = 'GET', body = null) {
    let r;
    try {
      r = await fetch(path, { method, headers: apiHeaders, credentials: 'same-origin', body: body ? JSON.stringify(body) : undefined, cache: 'no-store' });
    } catch { throw new AuthError('No se pudo conectar con el servidor. Revisa tu conexión e inténtalo de nuevo.'); }
    const data = await r.json().catch(() => ({}));
    if (!r.ok) {
      if (r.status === 423) throw new AccountLocked((parseInt((data.error || '').replace(/\D+/g, ' ').trim().split(' ')[0], 10) || 30) * 1000);
      throw new (r.status === 403 ? PermissionDenied : AuthError)(data.error || 'No se pudo completar la acción.');
    }
    return data;
  }
  async init() { return this; }
  async hello(initial) {
    const d = initial ?? await this._call('/api/hello');
    this.session = d.user || null;
    return { accounts: d.accounts, setup: d.setup, registration: d.registration, faceLogin: d.faceLogin, anyFace: d.anyFace !== false, user: d.user, role: d.role, mustChange: d.mustChange, host: Boolean(d.host), cloud: Boolean(d.cloud), adminUsers: Boolean(d.adminUsers), lan: d.lan || null };
  }
  async me() { try { return await this._call('/api/me'); } catch { return null; } }
  async register(username, password) { const d = await this._call('/api/register', 'POST', { username, password }); this.session = d.user; return { username: d.user, role: d.role, mustChange: d.mustChange }; }
  async login(username, password) { const d = await this._call('/api/login', 'POST', { username, password }); this.session = d.user; return { username: d.user, role: d.role, mustChange: d.mustChange }; }
  async loginFace(observations, username = null) {
    try { loginFromObservations(observations); } catch (e) { throw e instanceof FaceError ? new AuthError(e.message) : e; }   // mismo aviso que sin red
    const d = await this._call('/api/face/login', 'POST', { observations: observationsPayload(observations), username: username || undefined });
    this.session = d.user; return { username: d.user, role: d.role, mustChange: d.mustChange };
  }
  async logout() { await this._call('/api/logout', 'POST', {}); this.session = null; }
  async changePassword(oldPassword, newPassword) { await this._call('/api/change-password', 'POST', { old: oldPassword, new: newPassword }); }
  async enrollFace(observations, password, { allowAdminFace = false } = {}) {
    try { enrollmentFromObservations(observations); } catch (e) { throw e instanceof FaceError ? new AuthError(e.message) : e; }
    return this._call('/api/face/enroll', 'POST', { observations: observationsPayload(observations), password, allowAdminFace: Boolean(allowAdminFace) });
  }
  async removeFace() { await this._call('/api/face/remove', 'POST', {}); }
  async deleteSelf(password) { await this._call('/api/delete-account', 'POST', { password }); this.session = null; }
  async adminList() { return (await this._call('/api/admin/users')).users; }
  async audit() { return (await this._call('/api/admin/audit')).entries; }
  async policy() { return this._call('/api/admin/policy'); }
  adminCreate({ username, password, role = 'user' }, pw) { return this._call('/api/admin/users', 'POST', { username, newPassword: password, role, password: pw }); }
  adminSetRole(username, role, pw) { return this._call('/api/admin/role', 'POST', { username, role, password: pw }); }
  adminSetActive(username, active, pw) { return this._call('/api/admin/active', 'POST', { username, active, password: pw }); }
  adminReset(username, newPassword, pw) { return this._call('/api/admin/reset', 'POST', { username, newPassword, password: pw }); }
  adminUnlock(username, pw) { return this._call('/api/admin/unlock', 'POST', { username, password: pw }); }
  adminRemoveFace(username, pw) { return this._call('/api/admin/remove-face', 'POST', { username, password: pw }); }
  adminDelete(username, pw) { return this._call('/api/admin/delete', 'POST', { username, password: pw }); }
  setPolicy(key, value, pw) { return this._call('/api/admin/policy', 'POST', { key, value, password: pw }); }
  async wipe() { throw new PermissionDenied('Los datos de la computadora se borran desde la aplicación de la computadora.'); }
}
