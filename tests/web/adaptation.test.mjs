// A14 en JavaScript: mismas reglas y cifras que tests/test_edicion4_learning.py (Python).
import assert from 'node:assert/strict';
import test from 'node:test';
import { computeOffsets, normalizeFeedback, STEP_FALSE, STEP_OK, HABIT_STEP, MAX_OFFSET } from '../../frontend/web/js/adaptation.js';
import { AlertEngine } from '../../frontend/web/js/engine.js';

const DAY = 86400000, NOW = 1_800_000_000_000;
const fb = (key, verdict, daysAgo = 0) => ({ ts: NOW - daysAgo * DAY, key, verdict });
const rules = [{ key: 'fire_alarm', priority: 4 }, { key: 'baby_cry', priority: 3 }, { key: 'dog_bark', priority: 2 }];

test('falsas alarmas suben, confirmaciones bajan, nunca negativo, tope 0,15', () => {
  assert.deepEqual(computeOffsets([fb('dog_bark', 'falsa')], NOW), { dog_bark: STEP_FALSE });
  assert.ok(Math.abs(computeOffsets([fb('dog_bark', 'falsa'), fb('dog_bark', 'falsa'), fb('dog_bark', 'ok')], NOW).dog_bark - (2 * STEP_FALSE - STEP_OK)) < 1e-4);
  assert.deepEqual(computeOffsets([fb('dog_bark', 'falsa'), fb('dog_bark', 'ok'), fb('dog_bark', 'ok')], NOW), {});
  assert.equal(computeOffsets(Array(30).fill(fb('water', 'falsa')), NOW).water, MAX_OFFSET);
  assert.ok(Math.abs(computeOffsets([fb('knock', 'falsa', 14)], NOW).knock - STEP_FALSE / 2) < 1e-4);
  assert.deepEqual(computeOffsets([fb('knock', 'falsa', 61)], NOW), {});
});

test('lo crítico nunca se ajusta y los sonidos habituales suben un poco', () => {
  assert.deepEqual(computeOffsets(Array(10).fill(fb('fire_alarm', 'falsa')), NOW, [], rules), {});
  assert.deepEqual(computeOffsets(Array(5).fill(fb('baby_cry', 'falsa')), NOW, [], rules, { baby_cry: 4 }), {});
  const events = Array.from({ length: 210 }, (_, i) => ({ ts: NOW - i * 3000000, key: 'water', source: 'builtin' }));
  assert.deepEqual(computeOffsets([], NOW, events), { water: HABIT_STEP });
  assert.deepEqual(normalizeFeedback([{ key: 'x', value: 'Incorrecto', ts: 1 }, { key: 'y', value: '?', ts: 2 }]), [{ key: 'x', verdict: 'falsa', ts: 1 }]);
});

test('el motor usa el ajuste solo en esa categoría', () => {
  const eng = new AlertEngine([{ key: 'doorbell', label: 'Timbre', patterns: ['Doorbell'], priority: 2, minConfidence: 0.35, cooldown: 20, confirmWindows: null },
    { key: 'knock', label: 'Puerta', patterns: ['Knock'], priority: 2, minConfidence: 0.25, cooldown: 20, confirmWindows: null }],
  { thresholdOffsets: { doorbell: 0.1 } });
  const r = { scoreOf: rule => ({ doorbell: 0.4, knock: 0.3 })[rule.key] };
  eng.process(r, 0); const fired = eng.process(r, 0.5).map(a => a.key);
  assert.deepEqual(fired, ['knock']);
});
