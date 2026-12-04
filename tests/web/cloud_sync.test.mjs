import test from 'node:test';
import assert from 'node:assert/strict';
import { connectCloud } from '../../frontend/web/js/devices.js';

test('la cola conserva eventos si falla la red y los elimina al confirmarse', async () => {
  const originalFetch = globalThis.fetch, originalSet = globalThis.setInterval, originalClear = globalThis.clearInterval;
  let tick, attempts = 0, synced = 0;
  const data = new Map();
  const store = { extra: (key, fallback) => data.get(key) ?? fallback, setExtra: (key, value) => data.set(key, value) };
  globalThis.setInterval = fn => { tick = fn; return 1; };
  globalThis.clearInterval = () => {};
  globalThis.fetch = async () => ({ ok: ++attempts > 1 });
  try {
    const cloud = connectCloud(store, { onSync: () => synced++ });
    cloud.queue({ eventId: 'evento-1', key: 'door' });
    await new Promise(resolve => setImmediate(resolve));
    assert.equal(store.extra('pending', []).length, 1);
    await tick();
    assert.equal(store.extra('pending', []).length, 0);
    assert.equal(synced, 1);
    cloud.close();
  } finally {
    globalThis.fetch = originalFetch; globalThis.setInterval = originalSet; globalThis.clearInterval = originalClear;
  }
});

test('una cola vacía comprueba la sesión solo bajo demanda; un evento rechazado no bloquea los siguientes', async () => {
  const originalFetch = globalThis.fetch;
  const data = new Map();
  const store = { extra: (key, fallback) => data.get(key) ?? fallback, setExtra: (key, value) => data.set(key, value) };
  const calls = [], states = [];
  let synced = 0;
  globalThis.fetch = async (path, options) => {
    const event = options.body ? JSON.parse(options.body).eventId : null;
    calls.push([path, event]);
    return event === 'invalido' ? { ok: false, status: 422 } : { ok: true, status: 200 };
  };
  const cloud = connectCloud(store, { onState: status => states.push(status), onSync: () => synced++ });
  try {
    assert.deepEqual(calls, []);
    assert.deepEqual(states, ['idle']);
    assert.equal(await cloud.retry(), 'online');
    assert.deepEqual(calls, [['/api/me', null]]);

    store.setExtra('pending', [{ eventId: 'invalido' }, { eventId: 'valido' }]);
    assert.equal(await cloud.retry(), 'online');
    assert.deepEqual(calls.slice(1), [['/api/events', 'invalido'], ['/api/events', 'valido']]);
    assert.deepEqual(store.extra('pending', []), []);
    assert.equal(store.extra('syncRejected', 0), 1);
    assert.equal(synced, 1);
  } finally {
    cloud.close();
    globalThis.fetch = originalFetch;
  }
});
