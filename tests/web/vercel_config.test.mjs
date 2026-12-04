import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import test from 'node:test';

const config = JSON.parse(readFileSync(new URL('../../vercel.json', import.meta.url), 'utf8'));
test('Vercel sirve el frontend y enruta la API a la función del proyecto', () => {
  assert.equal(config.outputDirectory, 'dist');
  assert.deepEqual(config.rewrites, [{ source: '/api/:_endpoint*', destination: '/api' }]);
  assert.equal(config.functions['api/index.py'].maxDuration, 60);
  assert.ok(!JSON.stringify(config.rewrites).includes('https://'));
});
test('las respuestas de API no se guardan en caché', () => {
  const headers = config.headers.find(x => x.source === '/api/:path*').headers;
  assert.ok(headers.some(x => x.key.toLowerCase() === 'cache-control' && x.value.includes('no-store')));
});
