import assert from 'node:assert/strict';
import test from 'node:test';
import { Resampler, WindowBuffer, sanitize, rmsDbfs } from '../../frontend/web/js/audio.js';
import { subframeStarts } from '../../frontend/web/js/yamnet.js';

test('subframeStarts coincide con Python (32000 -> 0, 7680, 15360)', () => {
  assert.deepEqual(subframeStarts(32000), [0, 7680, 15360]);
  assert.deepEqual(subframeStarts(15600), [0]);
});

test('WindowBuffer entrega una ventana de 2 s cada 0,5 s una vez lleno', () => {
  const seen = [];
  const wb = new WindowBuffer((w, t) => seen.push([w.length, t]));
  for (let i = 0; i < 12; i++) wb.push(new Float32Array(4000));      // 3 s de audio en bloques de 0,25 s
  assert.deepEqual(seen.map(s => s[1]), [2, 2.5, 3]);
  assert.ok(seen.every(s => s[0] === 32000));
});

test('WindowBuffer conserva el audio más reciente', () => {
  const out = [];
  const wb = new WindowBuffer(w => out.push(w), 8, 4);
  wb.push(Float32Array.from([1, 2, 3, 4, 5, 6, 7, 8]));
  wb.push(Float32Array.from([9, 10, 11, 12]));
  assert.deepEqual(Array.from(out.at(-1)), [5, 6, 7, 8, 9, 10, 11, 12]);
});

test('Resampler 48k -> 16k conserva la frecuencia de un tono de 440 Hz', () => {
  const r = new Resampler(48000, 16000);
  const n = 48000;
  const x = Float32Array.from({ length: n }, (_, i) => Math.sin(2 * Math.PI * 440 * i / 48000));
  const y = Float32Array.from([...r.push(x.subarray(0, 20000)), ...r.push(x.subarray(20000))]);
  assert.ok(Math.abs(y.length - 16000) <= 2);
  let crossings = 0;
  for (let i = 1; i < y.length; i++) if (y[i - 1] < 0 && y[i] >= 0) crossings++;
  assert.ok(Math.abs(crossings - 440) <= 2, `cruces: ${crossings}`);
  assert.ok(rmsDbfs(y) > -6 && rmsDbfs(y) < -2);
});

test('Resampler 44,1k -> 16k mantiene la duración', () => {
  const r = new Resampler(44100, 16000);
  const y = r.push(new Float32Array(44100));
  assert.ok(Math.abs(y.length - 16000) <= 2);
});

test('sanitize limpia NaN, Inf y recorta', () => {
  assert.deepEqual(Array.from(sanitize(Float32Array.from([NaN, Infinity, 3, -3, 0.5]))), [0, 0, 1, -1, 0.5]);
});
