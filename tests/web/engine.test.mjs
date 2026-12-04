// Paridad Python <-> JavaScript: reproduce los escenarios de android/golden/engine_golden.txt.
import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { dirname, join } from 'node:path';
import assert from 'node:assert/strict';
import test from 'node:test';
import { AlertEngine } from '../../frontend/web/js/engine.js';

const root = join(dirname(fileURLToPath(import.meta.url)), '..', '..');
const rulesFile = JSON.parse(readFileSync(join(root, 'frontend/web/data/rules.json'), 'utf8'));
const lines = readFileSync(join(root, 'frontend/android/golden/engine_golden.txt'), 'utf8').split('\n')
  .filter(l => l && !l.startsWith('#'));

const rules = rulesFile.rules;
// El archivo de vectores y rules.json deben describir las mismas reglas.
const goldenRules = lines.filter(l => l.startsWith('RULE ')).map(l => l.slice(5).split('|'));
test('las reglas de la web coinciden con las de los vectores de referencia', () => {
  assert.equal(goldenRules.length, rules.length);
  goldenRules.forEach(([key, prio, minc, cool, k, labels, rivals], i) => {
    const r = rules[i];
    assert.equal(r.key, key);
    assert.equal(r.priority, Number(prio));
    assert.equal(r.minConfidence, Number(minc));
    assert.equal(r.cooldown, Number(cool));
    assert.equal(r.confirmWindows, k === '-' ? null : Number(k));
    assert.deepEqual(r.patterns, labels.split(';'));
    assert.deepEqual(r.rivals, rivals === '-' ? [] : rivals.split(';'));
  });
  assert.equal(rulesFile.rivalRatio, 0.6);
});

function fmt(x) { return Number.isInteger(x) ? x.toFixed(1) : String(x); }   // como repr(float) de Python

const cases = [];
for (const l of lines) {
  if (l.startsWith('CASE ')) {
    const [name, sens, k, n, dis, over, offs = '-'] = l.slice(5).split('|');
    cases.push({ name, sens: Number(sens), k: Number(k), n: Number(n),
      disabled: dis === '-' ? [] : dis.split(','),
      overrides: over === '-' ? {} : Object.fromEntries(over.split(',').map(p => { const [a, b] = p.split(':'); return [a, Number(b)]; })),
      offsets: offs === '-' ? {} : Object.fromEntries(offs.split(',').map(p => { const [a, b] = p.split(':'); return [a, Number(b)]; })),
      steps: [] });
  } else if (l.startsWith('STEP ')) {
    const [t, scores, out] = l.slice(5).split('|');
    cases.at(-1).steps.push({ t: Number(t), scores: scores === '-' ? {} : Object.fromEntries(scores.split(';').map(p => { const i = p.lastIndexOf('='); return [p.slice(0, i), Number(p.slice(i + 1))]; })), out });
  }
}

for (const c of cases) {
  test(`caso ${c.name}`, () => {
    const engine = new AlertEngine(rules, { sensitivity: c.sens, confirmK: c.k, confirmN: c.n, disabled: c.disabled, priorityOverrides: c.overrides, thresholdOffsets: c.offsets });
    for (const step of c.steps) {
      const lower = Object.fromEntries(Object.entries(step.scores).map(([a, b]) => [a.toLowerCase(), b]));
      const silence = Object.keys(step.scores).length === 0;
      const best = list => Math.max(0, ...(list || []).map(p => lower[p.toLowerCase()] ?? 0));
      const result = { scoreOf: rule => best(rule.patterns), rivalOf: rule => best(rule.rivals) };
      const alerts = engine.process(silence ? { scoreOf: () => 0 } : result, step.t);
      const got = alerts.map(a => `${a.key}@${fmt(a.confidence)}@${a.repeats}@${a.priority}`).join(';') || '-';
      assert.equal(got, step.out, `t=${step.t}`);
    }
  });
}
test('se leyeron todos los casos', () => assert.ok(cases.length >= 20, `casos: ${cases.length}`));

test('los ajustes antiguos reciben las categorías experimentales apagadas una sola vez', async () => {
  const { sanitizeSettings, RULES_VERSION } = await import('../../frontend/web/js/store.js');
  const keys = ['doorbell', 'dog_bark', 'thunder', 'fire'];
  const old = sanitizeSettings({ disabled: ['dog_bark'] }, keys, ['thunder', 'fire']);
  assert.deepEqual([...old.disabled].sort(), ['dog_bark', 'fire', 'thunder']);
  const kept = sanitizeSettings({ ...old, disabled: [] }, keys, ['thunder', 'fire']);
  assert.equal(kept.rulesVersion, RULES_VERSION);
  assert.deepEqual(kept.disabled, []);
});
