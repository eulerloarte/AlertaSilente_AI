import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { dirname, join } from 'node:path';
import assert from 'node:assert/strict';
import test from 'node:test';
import { normalizeCredential, describePassword } from '../../frontend/web/js/dictation.js';

const root = join(dirname(fileURLToPath(import.meta.url)), '..', '..');
const cases = JSON.parse(readFileSync(join(root, 'tests/data/dictation_cases.json'), 'utf8'));
for (const c of cases) {
  test(`${c.kind}: ${c.text}`, () => assert.equal(normalizeCredential(c.text, c.kind).value, c.expected));
}
test('describePassword no revela la clave', () => {
  assert.equal(describePassword('Hola_2026!'), '10 caracteres: minúsculas, mayúsculas, números, símbolos');
  assert.equal(describePassword(''), 'No se escuchó nada.');
});
test('tipo desconocido', () => assert.throws(() => normalizeCredential('x', 'otro')));
