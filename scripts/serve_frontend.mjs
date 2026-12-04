// Frontend local. Vercel CLI enruta /api a sus funciones; en ejecución independiente se usa el proxy local.
import { createServer, request as httpRequest } from 'node:http';
import { spawn } from 'node:child_process';
import { createHash } from 'node:crypto';
import { createReadStream, realpathSync, statSync } from 'node:fs';
import { dirname, extname, resolve, sep } from 'node:path';
import { fileURLToPath } from 'node:url';

const root = realpathSync(resolve(dirname(fileURLToPath(import.meta.url)), '..', 'frontend', 'web'));
const host = '127.0.0.1';
const port = Number(process.env.PORT || 3000);
const apiPort = Number(process.env.ALERTASILENTE_DEV_API_PORT || 8001);
const url = `http://localhost:${port}/`;
const frontendHeader = 'x-alertasilente-frontend';
const frontendId = createHash('sha256').update(root).update('\0').update(String(apiPort)).digest('hex');
const types = { '.html':'text/html; charset=utf-8', '.js':'text/javascript; charset=utf-8', '.mjs':'text/javascript; charset=utf-8',
  '.css':'text/css; charset=utf-8', '.json':'application/json; charset=utf-8', '.webmanifest':'application/manifest+json',
  '.svg':'image/svg+xml', '.png':'image/png', '.jpg':'image/jpeg', '.wasm':'application/wasm', '.wav':'audio/wav' };
if (![port, apiPort].every(p => Number.isInteger(p) && p >= 1 && p <= 65535)) throw new Error('Puerto inválido');
const server = createServer((req, res) => {
  if (req.url === '/api' || req.url.startsWith('/api/') || req.url.startsWith('/api?')) {
    const headers = { ...req.headers, host: `${host}:${apiPort}` };
    if (req.url.startsWith('/api/room-qr?')) {
      headers['x-alertasilente-dev-origin'] = req.headers.host === `${host}:${port}` ? `http://${host}:${port}` : url.slice(0, -1);
    }
    const upstream = httpRequest({ hostname: host, port: apiPort, path: req.url, method: req.method,
      headers }, response => {
      res.writeHead(response.statusCode, response.headers);
      response.pipe(res);
    });
    upstream.on('error', () => {
      if (res.headersSent) return res.destroy();
      res.writeHead(503, { 'Content-Type': 'application/json; charset=utf-8', 'Cache-Control': 'no-store' });
      res.end(JSON.stringify({ code: 'PERSISTENCE_REQUIRED', error: 'La API compartida no está disponible. Inicia iniciar_backend.cmd en otra terminal.' }));
    });
    req.pipe(upstream);
    return;
  }
  if (!['GET', 'HEAD'].includes(req.method)) { res.writeHead(405); return res.end(); }
  try {
    const path = decodeURIComponent(new URL(req.url, 'http://localhost').pathname);
    if (path.split('/').some(part => part.startsWith('.'))) { res.writeHead(404); return res.end(); }
    let file = resolve(root, '.' + path);
    if (file !== root && !file.startsWith(root + sep)) { res.writeHead(403); return res.end(); }
    if (statSync(file).isDirectory()) file = resolve(file, 'index.html');
    const stat = statSync(file);
    if (!stat.isFile()) throw new Error('No es un archivo');
    if (path === '/') res.setHeader(frontendHeader, frontendId);
    res.writeHead(200, { 'Content-Type': types[extname(file).toLowerCase()] || 'application/octet-stream',
      'Content-Length': stat.size, 'Cache-Control': 'no-cache', 'X-Content-Type-Options': 'nosniff' });
    if (req.method === 'HEAD') return res.end();
    createReadStream(file).pipe(res);
  } catch { res.writeHead(404); res.end('No encontrado'); }
});

function openBrowser() {
  if (process.platform === 'win32' && process.env.ALERTASILENTE_OPEN_BROWSER === '1') {
    const browser = spawn('rundll32.exe', ['url.dll,FileProtocolHandler', url], { detached: true, stdio: 'ignore' });
    browser.on('error', () => console.log(`Abre manualmente ${url} en tu navegador.`));
    browser.unref();
  }
}

function sameFrontendIsRunning() {
  return new Promise(resolve => {
    const probe = httpRequest({
      hostname: host, port, path: '/', method: 'HEAD', signal: AbortSignal.timeout(1500),
    }, response => {
      response.resume();
      resolve(response.statusCode === 200 && response.headers[frontendHeader] === frontendId);
    });
    probe.once('error', () => resolve(false));
    probe.end();
  });
}

server.on('error', async error => {
  if (error.code === 'EADDRINUSE') {
    if (await sameFrontendIsRunning()) {
      console.log(`El frontend de AlertaSilente ya está abierto en ${url}`);
      openBrowser();
      return;
    }
    console.error(`El puerto ${port} está ocupado por otro servicio o por un frontend con otra configuración. Libera el puerto o inicia con otro valor de PORT.`);
  } else {
    console.error(`No se pudo iniciar el frontend en ${url} (${error.code || error.message}).`);
  }
  process.exitCode = 1;
});

server.listen(port, host, () => {
  console.log(`Frontend disponible en ${url}. API compartida en http://${host}:${apiPort}. Mantén esta terminal abierta.`);
  openBrowser();
});
