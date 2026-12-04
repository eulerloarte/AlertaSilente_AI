import assert from 'node:assert/strict';
import test from 'node:test';
import { validatePassword, validateUsername, passwordStrength, detectServer } from '../../frontend/web/js/auth.js';

test('reglas de usuario iguales a Python', () => {
  for (const [n, ok] of [['dylan', true], ['ma.ria_2', true], ['ab', false], ['Con Espacio', false], ['_inicio', false], ['a'.repeat(33), false], ['', false]])
    assert.equal(validateUsername(n).length === 0, ok, n);
});
test('reglas de contraseña iguales a Python', () => {
  for (const [p, ok] of [['Hola_2026!', true], ['corto1', false], ['12345678', false], ['aaaaaaaaaa', false], ['solo letras ok', true],
    ['una frase larga de contrasena', true], ['x'.repeat(200), false]])
    assert.equal(validatePassword(p, 'dylan').length === 0, ok, p);
  assert.ok(validatePassword('dylan1234', 'dylan1234').length);
});
test('fortaleza', () => {
  assert.equal(passwordStrength('')[0], 0);
  assert.equal(passwordStrength('abc')[1], 'Débil');
  assert.equal(passwordStrength('Hola_2026!Segura')[0], 3);
});


test('el servidor sin persistencia indica modo local de forma explícita', async () => {
  const original = globalThis.fetch;
  try {
    globalThis.fetch = async (url, options) => {
      assert.equal(url, '/api/hello');
      assert.equal(options.credentials, 'same-origin');
      return new Response(JSON.stringify({ code: 'PERSISTENCE_REQUIRED' }), { status: 503 });
    };
    assert.deepEqual(await detectServer(), { unavailable: true });
  } finally { globalThis.fetch = original; }
});


test('el fallo de conexión no se presenta como una sesión compartida', async () => {
  const original = globalThis.fetch;
  try {
    globalThis.fetch = async () => { throw new TypeError('sin red'); };
    assert.deepEqual(await detectServer(), { unavailable: true });
  } finally { globalThis.fetch = original; }
});
