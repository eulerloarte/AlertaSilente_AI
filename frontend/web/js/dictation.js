// Dictado de usuario y contraseña. Copia en JavaScript de alertasilente/dictation.py:
// ambas usan los mismos casos de prueba (tests/data/dictation_cases.json).

const SYMBOLS = new Map([
  ['arroba', '@'], ['punto', '.'], ['coma', ','], ['guion bajo', '_'], ['guion medio', '-'], ['guion', '-'],
  ['menos', '-'], ['subrayado', '_'], ['barra baja', '_'], ['barra', '/'], ['barra invertida', '\\'],
  ['numeral', '#'], ['almohadilla', '#'], ['dolar', '$'], ['signo de dolar', '$'], ['porcentaje', '%'],
  ['asterisco', '*'], ['mas', '+'], ['exclamacion', '!'], ['signo de exclamacion', '!'], ['interrogacion', '?'],
  ['ampersand', '&'], ['y comercial', '&'], ['igual', '='], ['dos puntos', ':'], ['punto y coma', ';'],
  ['abre parentesis', '('], ['cierra parentesis', ')'], ['espacio', ' '],
]);
const DIGITS = { cero: '0', uno: '1', un: '1', dos: '2', tres: '3', cuatro: '4', cinco: '5', seis: '6', siete: '7', ocho: '8', nueve: '9' };
const LETTERS = { a: 'a', be: 'b', ce: 'c', de: 'd', e: 'e', efe: 'f', ge: 'g', hache: 'h', i: 'i', jota: 'j', ka: 'k', ele: 'l',
  eme: 'm', ene: 'n', enie: 'ñ', o: 'o', pe: 'p', cu: 'q', erre: 'r', ese: 's', te: 't', u: 'u', uve: 'v', ve: 'v',
  equis: 'x', ye: 'y', zeta: 'z', doble: 'w' };
const MAX_SEQ = Math.max(...[...SYMBOLS.keys()].map(k => k.split(' ').length));
const PUNCT = /[.,;:!?¡¿"'“”«»()\[\]{}…]/g;

/** minúsculas y sin tildes (conserva la ñ). */
function fold(word) {
  const lower = word.toLowerCase().replace(/ñ/g, '\u0000');
  return lower.normalize('NFD').replace(/[\u0300-\u036f]/g, '').replace(/\u0000/g, 'ñ');
}

export function normalizeCredential(text, kind = 'username') {
  if (!['username', 'password', 'text'].includes(kind)) throw new Error('tipo desconocido: ' + kind);
  const words = (text || '').normalize('NFKC').replace(PUNCT, ' ').split(/\s+/).filter(Boolean);
  const folded = words.map(fold);
  const out = [], notes = [];
  let upperNext = false, upperRun = false, i = 0;
  while (i < words.length) {
    let hit = null;
    for (let size = Math.min(MAX_SEQ, words.length - i); size > 0; size--) {
      const sym = SYMBOLS.get(folded.slice(i, i + size).join(' '));
      if (sym !== undefined) { hit = [size, sym]; break; }
    }
    if (hit) {
      const [size, sym] = hit;
      out.push(sym);
      notes.push(`${words.slice(i, i + size).join(' ').toLowerCase()} \u2192 ${sym.trim() || 'espacio'}`);
      i += size;
      continue;
    }
    const w = words[i], f = folded[i];
    if (f === 'mayuscula' || f === 'mayusc') upperNext = true;
    else if (f === 'mayusculas') upperRun = true;
    else if (f === 'minusculas') upperRun = false;
    else if (f === 'minuscula') upperNext = false;
    else if (f === 'letra' && i + 1 < words.length && Object.hasOwn(LETTERS, folded[i + 1])) {
      let ch = LETTERS[folded[i + 1]];
      if (folded[i + 1] === 'doble' && i + 2 < words.length && ['ve', 'uve'].includes(folded[i + 2])) { ch = 'w'; i += 1; }
      out.push(upperNext || upperRun ? ch.toUpperCase() : ch);
      upperNext = false;
      i += 1;
    } else if (Object.hasOwn(DIGITS, f)) out.push(DIGITS[f]);
    else {
      let token = w.toLowerCase();
      if (upperNext || upperRun) {
        token = upperRun ? token.toUpperCase() : token.charAt(0).toUpperCase() + token.slice(1);
        upperNext = false;
      }
      out.push(token);
    }
    i += 1;
  }
  let value = out.join('');
  if (kind === 'username') value = value.toLowerCase();
  return { value, kind, rawWords: words.length, notes };
}

export function describePassword(value) {
  if (!value) return 'No se escuchó nada.';
  const kinds = [];
  if (/[a-zñáéíóúü]/.test(value)) kinds.push('minúsculas');
  if (/[A-ZÑÁÉÍÓÚÜ]/.test(value)) kinds.push('mayúsculas');
  if (/\d/.test(value)) kinds.push('números');
  if (/[^\w\s]|_/.test(value)) kinds.push('símbolos');
  return `${[...value].length} caracteres: ${kinds.join(', ')}`;
}

// ------------------------------------------------------------------ reconocimiento de voz del navegador
const SR = typeof window !== 'undefined' ? (window.SpeechRecognition || window.webkitSpeechRecognition) : undefined;
export const speechSupported = () => Boolean(SR);

const ERRORS = {
  'not-allowed': 'Permiso de micrófono denegado. Actívalo en el candado de la barra de direcciones.',
  'service-not-allowed': 'El dictado no está permitido en este navegador.',
  'no-speech': 'No se escuchó nada. Inténtalo otra vez.',
  'network': 'El dictado de este navegador necesita internet. Escribe con el teclado o usa la ventana de la PC.',
  'audio-capture': 'No se encontró micrófono o lo está usando otra aplicación.',
  'aborted': 'Dictado cancelado.',
  'language-not-supported': 'El idioma elegido no está disponible para el dictado.',
};

// Un solo dictado a la vez en toda la app: un segundo toque mientras escucha lo CANCELA (no abre otro reconocedor,
// que en Chrome dejaba el primero colgado y bloqueaba el micrófono).
let active = null;
export const dictationActive = () => Boolean(active);
export function cancelDictation() { if (active) active.cancel(); }

/** Escucha UNA frase y devuelve el texto. `onState('listening'|'processing')` informa a la interfaz.
 *  Siempre termina (resuelve o rechaza con un Error en español) y siempre libera el micrófono. */
export function listenOnce({ lang = 'es-PE', timeoutMs = 9000, onState = () => {} } = {}) {
  if (active) return Promise.reject(new Error('Ya hay un dictado en curso.'));
  return new Promise((resolve, reject) => {
    if (!SR) return reject(new Error('Este navegador no admite dictado por voz. Usa el botón de micrófono del teclado del celular.'));
    let rec;
    try { rec = new SR(); } catch { return reject(new Error('No se pudo preparar el dictado en este navegador.')); }
    rec.lang = lang; rec.interimResults = false; rec.maxAlternatives = 1; rec.continuous = false;
    let done = false, heard = false;
    const finish = (fn, v) => {
      if (done) return;
      done = true; active = null; clearTimeout(timer);
      rec.onresult = rec.onerror = rec.onend = rec.onspeechend = rec.onaudiostart = null;
      try { rec.abort(); } catch { /* ya detenido */ }       // abort() libera el micrófono al instante
      fn(v);
    };
    active = { cancel: () => finish(reject, new Error(ERRORS.aborted)) };
    const timer = setTimeout(() => finish(reject, new Error(heard ? 'No se entendió. Inténtalo otra vez.' : ERRORS['no-speech'])), timeoutMs);
    rec.onaudiostart = () => onState('listening');
    rec.onspeechend = () => { heard = true; onState('processing'); };
    rec.onresult = e => finish(resolve, (e.results[0] && e.results[0][0] && e.results[0][0].transcript) || '');
    rec.onerror = e => finish(reject, new Error(ERRORS[e.error] || 'No se pudo dictar (' + e.error + ').'));
    rec.onend = () => finish(reject, new Error(heard ? 'No se entendió. Inténtalo otra vez.' : ERRORS['no-speech']));
    try { rec.start(); onState('listening'); } catch { finish(reject, new Error('No se pudo iniciar el dictado. Cierra otras pestañas que usen el micrófono.')); }
  });
}
