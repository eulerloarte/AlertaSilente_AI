// Copia la carpeta ../web (la app) a ./www, que es lo que Capacitor empaqueta dentro de la app Android.
// El service worker y el manifiesto web no hacen falta dentro de una app instalada: se omiten.
import { cpSync, existsSync, mkdirSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';

const here = dirname(fileURLToPath(import.meta.url));
const SRC = join(here, '..', '..', 'web');
const DST = join(here, '..', 'www');
const SKIP = new Set(['sw.js', 'manifest.webmanifest', 'vercel.mjs']);

if (!existsSync(join(SRC, 'index.html'))) {
  console.error(`No se encontró ${SRC}/index.html. Ejecuta este comando dentro de la carpeta movil/ del proyecto completo.`);
  process.exit(1);
}
rmSync(DST, { recursive: true, force: true });
mkdirSync(DST, { recursive: true });
cpSync(SRC, DST, { recursive: true, filter: src => { const name = src.split(/[\\/]/).pop(); return !SKIP.has(name) && !name.startsWith('.env'); } });
const html = join(DST, 'index.html');
writeFileSync(html, readFileSync(html, 'utf8').replace(/\s*<link rel="manifest"[^>]*>/, ''));   // sin manifiesto: evita una petición 404
console.log(`Aplicación web copiada a ${DST}`);
