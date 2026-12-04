// Genera únicamente el contenido público de la PWA para Vercel.
import { cpSync, existsSync, mkdirSync, rmSync, writeFileSync } from 'node:fs';
import { dirname, resolve, sep } from 'node:path';
import { fileURLToPath } from 'node:url';

const root = resolve(dirname(fileURLToPath(import.meta.url)), '..');
const source = resolve(root, 'frontend', 'web');
const output = resolve(root, 'dist');
const marker = resolve(output, '.alertasilente-build');
if (!source.startsWith(root + sep) || !output.startsWith(root + sep) || !existsSync(resolve(source, 'index.html'))) {
  throw new Error('No se encontró el frontend o la ruta de salida no es válida.');
}
if (existsSync(output)) {
  if (!existsSync(marker)) throw new Error('dist/ existe y no fue creado por este script; no se sobrescribirá.');
  rmSync(output, { recursive: true, force: true });
}
mkdirSync(output, { recursive: true });
cpSync(source, output, { recursive: true, filter: path => {
  const name = path.split(/[\\/]/).pop();
  return !name.startsWith('.env') && name !== 'vercel.mjs' && name !== 'vercel.json';
} });
writeFileSync(marker, 'Archivos generados de AlertaSilente.\n');
console.log('Frontend preparado en dist/.');
