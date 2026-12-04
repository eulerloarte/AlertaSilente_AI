// Reglas de usuario y contraseña (las mismas que en alertasilente/accounts.py) y detección del servidor de la PC.
// Las cuentas en sí están en accounts.js: locales (en el celular) o contra el servidor de la PC.

const USERNAME_RE = /^[a-z0-9][a-z0-9._-]{2,31}$/;
const COMMON = new Set(['12345678', '123456789', '1234567890', 'password', 'password1', 'contrasena', 'contraseña',
  'qwertyui', 'qwerty123', '11111111', 'abc12345', 'iloveyou', 'admin123', 'letmein1', 'alertasilente']);

export const normalizeUsername = s => (s || '').normalize('NFKC').trim().toLowerCase();

export function validateUsername(name) {
  return USERNAME_RE.test(normalizeUsername(name)) ? []
    : ['El usuario debe tener de 3 a 32 caracteres: letras, números, punto, guion o guion bajo, y empezar con letra o número.'];
}

export function validatePassword(password, username = '') {
  const pw = (password || '').normalize('NFKC');
  const p = [];
  if (pw.length < 8) p.push('La contraseña debe tener al menos 8 caracteres.');
  if (pw.length > 128) p.push('La contraseña no puede superar 128 caracteres.');
  if (COMMON.has(pw.toLowerCase())) p.push('Esa contraseña es demasiado común.');
  if (username && pw.toLowerCase() === normalizeUsername(username)) p.push('La contraseña no puede ser igual al usuario.');
  if (pw.length >= 8 && new Set(pw).size < 4) p.push('Usa más variedad de caracteres.');
  const classes = [/[a-záéíóúüñ]/, /[A-ZÁÉÍÓÚÜÑ]/, /\d/, /[^\w\s]/].filter(r => r.test(pw)).length;
  if (pw.length >= 8 && pw.length < 14 && classes < 2) p.push('Combina al menos dos tipos de caracteres (letras, números o símbolos) o usa una frase de 14 caracteres o más.');
  return p;
}

/** [nivel 0-3, etiqueta] para la barra de fortaleza (orientativa). */
export function passwordStrength(password) {
  const pw = (password || '').normalize('NFKC');
  if (!pw) return [0, 'Vacía'];
  if (validatePassword(pw).length) return [1, 'Débil'];
  const classes = [/[a-záéíóúüñ]/, /[A-ZÁÉÍÓÚÜÑ]/, /\d/, /[^\w\s]/].filter(r => r.test(pw)).length;
  const score = (pw.length >= 8) + (pw.length >= 12) + (classes >= 3) + (pw.length >= 16);
  return score <= 2 ? [2, 'Aceptable'] : [3, 'Fuerte'];
}

export class AuthError extends Error {}

const HEADERS = { 'Content-Type': 'application/json', 'X-Requested-With': 'AlertaSilente' };

/** Pregunta al servidor local si existe. Si no responde (sitio estático o archivo), se usa el modo local. */
export async function detectServer() {
  const controller = new AbortController();
  const timeout = setTimeout(() => controller.abort(), 8000);
  try {
    const r = await fetch('/api/hello', { credentials: 'same-origin', cache: 'no-store', signal: controller.signal });
    if (r.status === 503) {
      const detail = await r.json().catch(() => ({}));
      if (detail.code === 'PERSISTENCE_REQUIRED') return { unavailable: true };
    }
    if (!r.ok) return r.status >= 500 ? { unavailable: true } : null;
    const data = await r.json();
    return data && data.app === 'AlertaSilente' ? data : null;
  } catch { return { unavailable: true }; }
  finally { clearTimeout(timeout); }
}

export const apiHeaders = HEADERS;
