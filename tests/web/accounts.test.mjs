import assert from 'node:assert/strict';
import test from 'node:test';
import { LocalAccounts, MemoryDB, ServerAccounts, AuthError, AccountLocked, PermissionDenied } from '../../frontend/web/js/accounts.js';
import { createAccountUI } from '../../frontend/web/js/accounts_ui.js';
import { bestMatch, livenessOk, loginFromObservations, enrollmentFromObservations, yawFromLandmarks, FACE_THRESHOLD } from '../../frontend/web/js/facematch.js';

const PW = 'Hola_2026!';
const make = (clock = () => 1_000_000) => new LocalAccounts(new MemoryDB(), { clock, iterations: 1000 });
const unit = seed => { let s = seed; const r = () => (s = (s * 1664525 + 1013904223) % 4294967296) / 4294967296 - 0.5; const v = Array.from({ length: 128 }, r); const n = Math.hypot(...v); return v.map(x => x / n); };
const noisy = (v, seed, amount) => { const e = unit(seed); const w = v.map((x, i) => x + e[i] * amount); const n = Math.hypot(...w); return w.map(x => x / n); };
const turn = [-0.15, -0.05, 0, 0.08, 0.18];
const obsOf = (base, seed = 1, amount = 0.05, yaws = turn) => yaws.map((yaw, i) => ({ vector: noisy(base, seed + i, amount), yaw }));

test('el administrador ve las cuentas compartidas aunque políticas y auditoría no estén disponibles', async () => {
  const previous = globalThis.fetch;
  const paths = [];
  try {
    globalThis.fetch = async path => {
      paths.push(path);
      if (path === '/api/hello') return Response.json({ cloud: true, adminUsers: true, user: 'jefa' });
      if (path === '/api/admin/users') return Response.json({ users: [{ username: 'cuenta_migrada', role: 'user', active: true }] });
      return Response.json({}, { status: 503 });
    };
    const accounts = new ServerAccounts();
    const state = { hello: await accounts.hello(), account: { role: 'admin' } };
    const ui = createAccountUI({ auth: () => accounts, state, esc: String, icon: () => '' });
    assert.equal(state.hello.adminUsers, true);
    await ui.refreshAdmin();
    assert.match(ui.adminView(), /Usuarios \(1\).*cuenta_migrada/s);
    assert.doesNotMatch(ui.adminView(), /adm-new|Reglas de acceso|Registro de actividad/);
    state.account = { role: 'user' };
    await ui.refreshAdmin();
    assert.doesNotMatch(ui.adminView(), /cuenta_migrada/);
    assert.deepEqual(paths, ['/api/hello', '/api/admin/users']);
  } finally { globalThis.fetch = previous; }
});

test('la primera cuenta es administradora y las demás son usuarias', async () => {
  const a = make();
  assert.equal((await a.hello()).setup, true);
  const boss = await a.register('Jefa', PW);
  assert.equal(boss.role, 'admin');
  await a.logout();
  const ana = await a.register('ana', PW);
  assert.equal(ana.role, 'user');
  assert.equal((await a.hello()).setup, false);
  await assert.rejects(a.register('ana', PW), /ya existe/);
  await assert.rejects(a.register('x', '123'), AuthError);
});

test('las contraseñas no se guardan en claro y se puede volver a entrar (como reabrir la app)', async () => {
  const db = new MemoryDB();
  const a = new LocalAccounts(db, { iterations: 1000 });
  await a.register('maria', PW);
  assert.ok(!JSON.stringify(await db.userList()).includes(PW));
  const again = new LocalAccounts(db, { iterations: 1000 });          // «se abre la app otra vez»: misma base de datos
  assert.equal((await again.login('MARIA', PW)).username, 'maria');
  await assert.rejects(again.login('maria', 'mala'), /incorrectos/);
  await assert.rejects(again.login('nadie', 'mala'), /incorrectos/);
});

test('bloqueo tras 5 fallos y desbloqueo por el tiempo', async () => {
  let now = 1_000_000;
  const a = make(() => now);
  await a.register('jefa', PW);
  for (let i = 0; i < 4; i++) await assert.rejects(a.login('jefa', 'mala'), AuthError);
  await assert.rejects(a.login('jefa', 'mala'), AccountLocked);
  await assert.rejects(a.login('jefa', PW), AccountLocked);            // ni con la clave buena mientras dura
  now += 31_000;
  assert.equal((await a.login('jefa', PW)).username, 'jefa');
});

test('solo el administrador gestiona usuarios, siempre con su contraseña', async () => {
  const a = make();
  await a.register('jefa', PW); await a.logout();
  await a.register('ana', PW);
  await assert.rejects(a.adminList(), PermissionDenied);
  await assert.rejects(a.adminCreate({ username: 'pedro', password: 'Temporal-77x' }, PW), PermissionDenied);
  await a.logout(); await a.login('jefa', PW);
  assert.equal((await a.adminList()).length, 2);
  await assert.rejects(a.adminSetRole('ana', 'admin', 'mala'), AuthError);
  assert.equal((await a.adminList()).find(u => u.username === 'ana').role, 'user');
  await a.adminSetRole('ana', 'admin', PW);
  await a.adminSetRole('ana', 'user', PW);
  await a.adminCreate({ username: 'pedro', password: 'Temporal-clave-77' }, PW);
  assert.equal((await a.adminList()).find(u => u.username === 'pedro').mustChange, true);
  await a.adminSetActive('ana', false, PW);
  await a.logout();
  await assert.rejects(a.login('ana', PW), /desactivada/);
  await a.login('jefa', PW);
  await a.adminSetActive('ana', true, PW);
  await a.adminReset('ana', 'Otra-temporal-88', PW);
  await a.adminUnlock('ana', PW);
  await a.adminDelete('pedro', PW);
  assert.equal((await a.adminList()).length, 2);
  const log = await a.audit();
  assert.ok(['cambiar_rol', 'crear_cuenta', 'restablecer_contrasena', 'eliminar_cuenta'].every(x => log.some(e => e.action === x)));
  assert.ok(!JSON.stringify(log).includes(PW) && !JSON.stringify(log).includes('Temporal'));
});

test('no se puede quitar, desactivar ni borrar al único administrador', async () => {
  const a = make();
  await a.register('jefa', PW);
  await assert.rejects(a.adminSetRole('jefa', 'user', PW), /único administrador/);
  await assert.rejects(a.adminSetActive('jefa', false, PW), /único administrador/);
  await a.logout(); await a.register('ana', PW);
  await a.logout(); await a.login('jefa', PW);
  await assert.rejects(a.deleteSelf(PW), /único administrador/);
  await assert.rejects(a.adminDelete('jefa', PW), /propia cuenta/);
});

test('reglas de acceso: registro apagado, rostro apagado', async () => {
  const a = make();
  await a.register('jefa', PW);
  await a.setPolicy('allow_registration', false, PW);
  await a.logout();
  await assert.rejects(a.register('ana', PW), /desactivó el registro/);
  assert.equal((await a.hello()).registration, false);
  await assert.rejects(a.setPolicy('otra', true, PW), AuthError);
});

test('cambio de contraseña y borrado propio piden la contraseña actual', async () => {
  const a = make();
  await a.register('jefa', PW); await a.logout();
  await a.register('ana', PW);
  await assert.rejects(a.changePassword('mala', 'Nueva-clave-77x'), AuthError);
  await assert.rejects(a.changePassword(PW, '123'), AuthError);
  await a.changePassword(PW, 'Nueva-clave-77x');
  await a.logout();
  assert.equal((await a.login('ana', 'Nueva-clave-77x')).username, 'ana');
  await assert.rejects(a.deleteSelf('mala'), AuthError);
  await a.deleteSelf('Nueva-clave-77x');
  await assert.rejects(a.login('ana', 'Nueva-clave-77x'), /incorrectos/);
});

test('rostro: registrar, entrar, rechazar a otra persona, foto sin giro y bloqueo', async () => {
  const a = make();
  await a.register('jefa', PW); await a.logout();
  await a.register('ana', PW);
  const ana = unit(7), otra = unit(99);
  await a.enrollFace(obsOf(ana), PW);
  assert.equal((await a.me()).hasFace, true);
  await a.logout();
  assert.equal((await a.loginFace(obsOf(ana, 50, 0.08))).username, 'ana');
  await a.logout();
  await assert.rejects(a.loginFace(obsOf(otra, 3)), /No se reconoció/);
  const foto = obsOf(ana, 50, 0.05, [0.01, 0.02, 0.0, 0.01, 0.02]);
  await assert.rejects(a.loginFace(foto), /giro/);
  await assert.rejects(a.loginFace(obsOf(ana).slice(0, 2)), AuthError);
  // bloqueo global tras fallos seguidos
  for (let i = 0; i < 3; i++) await assert.rejects(a.loginFace(obsOf(otra, 3)), AuthError);
  await assert.rejects(a.loginFace(obsOf(otra, 3)), AccountLocked);
  await assert.rejects(a.loginFace(obsOf(ana, 50, 0.08)), AccountLocked);
});

test('rostro: el administrador no entra con rostro por defecto, y la regla se puede apagar', async () => {
  const a = make();
  await a.register('jefa', PW);
  await a.enrollFace(obsOf(unit(5)), PW);
  await a.logout();
  // edición 4: el mensaje explica el motivo y no cuenta como intento fallido
  assert.equal((await a.hello()).anyFace, false, 'sin rostros utilizables no se ofrece el botón');
  await assert.rejects(a.loginFace(obsOf(unit(5), 20)), /Nadie puede entrar/);
  await assert.rejects(a.loginFace(obsOf(unit(5), 20), 'jefa'), /administrador entran con contraseña/);
  await a.login('jefa', PW);
  await a.setPolicy('face_admin', true, PW);
  await a.logout();
  assert.equal((await a.loginFace(obsOf(unit(5), 20))).username, 'jefa');
  await a.setPolicy('face_login', false, PW);
  await a.logout();
  await assert.rejects(a.loginFace(obsOf(unit(5), 20)), /desactivó/);
});

test('rostro: con contraseña temporal no se entra con el rostro', async () => {
  const a = make();
  await a.register('jefa', PW);
  await a.adminCreate({ username: 'ana', password: 'Temporal-clave-77' }, PW);
  await a.logout();
  await a.login('ana', 'Temporal-clave-77');
  await a.changePassword('Temporal-clave-77', 'Mi-clave-propia-5');
  await a.enrollFace(obsOf(unit(8)), 'Mi-clave-propia-5');
  await a.logout(); await a.login('jefa', PW);
  await a.adminReset('ana', 'Otra-temporal-88', PW);
  await a.logout();
  await assert.rejects(a.loginFace(obsOf(unit(8), 30)), /Nadie puede entrar/);
  await assert.rejects(a.loginFace(obsOf(unit(8), 30), 'ana'), /contraseña temporal/);
});

test('rostro: la misma cara en dos cuentas pide el usuario en vez de fallar', async () => {
  const a = make();
  await a.register('jefa', PW);
  for (const u of ['ana', 'ana2']) {
    await a.adminCreate({ username: u, password: 'Temporal-clave-77' }, PW);
  }
  for (const u of ['ana', 'ana2']) {
    await a.logout(); await a.login(u, 'Temporal-clave-77'); await a.changePassword('Temporal-clave-77', 'Mi-clave-propia-5');
    await a.enrollFace(obsOf(unit(8)), 'Mi-clave-propia-5');
  }
  await a.logout();
  await assert.rejects(a.loginFace(obsOf(unit(8), 30)), /más de una cuenta/);
  assert.equal((await a.loginFace(obsOf(unit(8), 30), 'ana2')).username, 'ana2');
});

test('borrar todos los datos: solo administrador; vuelve al primer uso', async () => {
  const a = make();
  await a.register('jefa', PW); await a.logout();
  await a.register('ana', PW);
  await assert.rejects(a.wipe(PW), PermissionDenied);
  await a.logout(); await a.login('jefa', PW);
  assert.equal(await a.wipe(PW), 2);
  assert.equal((await a.hello()).setup, true);
});

test('comparación de rostros: umbral, margen entre dos personas parecidas y vida', () => {
  const a = unit(1), b = unit(2);
  assert.equal(bestMatch(a, { ana: [a], luis: [b] }).user, 'ana');
  assert.equal(bestMatch(unit(3), { ana: [a], luis: [b] }).user, null);
  const gemela = noisy(a, 9, 0.01);                                    // dos cuentas con el mismo rostro: ambiguo
  assert.equal(bestMatch(a, { ana: [a], gemela: [gemela] }).user, null);
  assert.ok(FACE_THRESHOLD > 0.3 && livenessOk([-0.1, 0, 0.15]) && !livenessOk([0, 0.01, 0.02]));
  assert.ok(Math.abs(yawFromLandmarks([30, 50, 70, 50, 50, 70, 0, 0, 0, 0])) < 1e-9);
  assert.ok(yawFromLandmarks([30, 50, 70, 50, 60, 70, 0, 0, 0, 0]) > 0.2);
  assert.throws(() => enrollmentFromObservations([{ vector: a, yaw: 0 }]), /más cuadros/);
  assert.throws(() => loginFromObservations([...obsOf(a), ...obsOf(b)].slice(3, 9)), /distintos/);
});

test('rostro guiado: posturas, calidad y 100 muestras (igual que Python)', async () => {
  const fm = await import('../../frontend/web/js/facematch.js');
  assert.equal(fm.poseOf(0.03, 0.61, 0.03, 0.61), 'centro');
  assert.equal(fm.poseOf(-0.15, 0.61, 0.03, 0.61), 'derecha');
  assert.equal(fm.poseOf(0.20, 0.61, 0.03, 0.61), 'izquierda');
  assert.equal(fm.poseOf(0.03, 0.54, 0.03, 0.61), 'arriba');
  assert.equal(fm.poseOf(0.03, 0.68, 0.03, 0.61), 'abajo');
  assert.equal(fm.poseOf(0.10, 0.61, 0.03, 0.61), null);
  assert.match(fm.qualityProblem(5, 120), /borrosa/);
  assert.match(fm.qualityProblem(50, 20), /poca luz/);
  assert.match(fm.qualityProblem(50, 120, { x: 1, y: 50, w: 100, h: 100 }, [640, 480]), /Centra/);
  assert.equal(fm.qualityProblem(50, 120, { x: 100, y: 50, w: 100, h: 100 }, [640, 480]), '');
  let seed = 7; const rnd = () => ((seed = (seed * 16807) % 2147483647) / 2147483647) - 0.5;
  const base = Array.from({ length: 128 }, rnd), other = Array.from({ length: 128 }, rnd);
  const angles = { centro: [0, 0.55], derecha: [-0.2, 0.55], izquierda: [0.2, 0.55], arriba: [0, 0.47], abajo: [0, 0.63] };
  const obs = fm.POSES.flatMap(p => Array.from({ length: fm.POSE_TARGET }, () => ({ vector: base.map(x => x + rnd() * 0.1), yaw: angles[p][0], pitch: angles[p][1], pose: p })));
  const tpl = fm.enrollmentFromObservations(obs);
  assert.equal(tpl.length, 6);
  assert.ok(fm.scoreAgainst(base, tpl) > 0.9 && fm.scoreAgainst(other, tpl) < 0.4);
  const mixed = obs.map((o, i) => (i % 3 === 0 ? { ...o, vector: other } : o));
  assert.throws(() => fm.enrollmentFromObservations(mixed), /rostros distintos/);
  const payload = fm.observationsPayload(obs);
  assert.equal(payload.length, 100); assert.equal(payload[25].pose, 'derecha');
  assert.ok(JSON.stringify(payload).length < 768 * 1024, 'cabe en el límite del servidor');
});
