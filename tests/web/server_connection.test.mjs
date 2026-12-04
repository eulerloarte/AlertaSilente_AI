import assert from 'node:assert/strict';
import test from 'node:test';
import { api } from '../../frontend/web/js/kit.js';

test('las llamadas a la API informan errores de red sin exponer excepciones técnicas', async () => {
  const previous = globalThis.fetch;
  try {
    globalThis.fetch = async () => { throw new TypeError('network unavailable'); };
    await assert.rejects(api('/api/rooms'), /No se pudo conectar con el servidor/);
  } finally { globalThis.fetch = previous; }
});

test('las llamadas a la API conservan la ruta y las credenciales del mismo origen', async () => {
  const previous = globalThis.fetch;
  try {
    globalThis.fetch = async (path, options) => {
      assert.equal(path, '/api/rooms');
      assert.equal(options.credentials, 'same-origin');
      return new Response(JSON.stringify({ ok: true }), { status: 200 });
    };
    assert.deepEqual(await api('/api/rooms'), { ok: true });
  } finally { globalThis.fetch = previous; }
});
