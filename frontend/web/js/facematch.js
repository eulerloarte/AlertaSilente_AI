// Comparación de rostros y prueba de vida. Copia en JavaScript de alertasilente/face_match.py y de las reglas de
// alertasilente/face.py (mismas constantes). Solo trabaja con vectores de 128 números: nunca con fotos.

export const EMBED_DIM = 128;
export const FACE_THRESHOLD = 0.45;      // similitud coseno mínima (SIN calibrar con muchas personas: ver docs)
export const FACE_MARGIN = 0.05;         // en 1:N, el mejor debe superar al segundo por este margen
export const MAX_TEMPLATES = 8;           // 5 posturas + promedio general (+2 de margen)
export const MIN_YAW_RANGE = 0.22;       // giro de cabeza mínimo durante la captura
export const SAME_PERSON_MIN = 0.55;     // todos los cuadros de una captura deben parecerse entre sí
export const MIN_OBSERVATIONS = 4;

export class FaceError extends Error {}

export function normalize(vec) {
  if (!vec || vec.length !== EMBED_DIM) throw new FaceError('El vector debe tener 128 números.');
  let n = 0;
  for (const x of vec) { if (!Number.isFinite(x)) throw new FaceError('El vector debe tener números finitos.'); n += x * x; }
  n = Math.sqrt(n);
  if (n < 1e-8) throw new FaceError('Vector nulo.');
  return Float32Array.from(vec, x => x / n);
}
export function dot(a, b) { let s = 0; for (let i = 0; i < a.length; i++) s += a[i] * b[i]; return s; }
export const cosine = (a, b) => dot(normalize(a), normalize(b));

export function scoreAgainst(vec, templates) {
  if (!templates || !templates.length) return -1;
  const v = normalize(vec);
  return Math.max(...templates.map(t => dot(v, normalize(t))));
}

/** Identificación 1:N: {user|null, best, second}. Hay coincidencia si el mejor pasa el umbral y supera al segundo por el margen. */
export function bestMatch(vec, candidates, threshold = FACE_THRESHOLD, margin = FACE_MARGIN) {
  const scores = Object.entries(candidates).filter(([, t]) => t && t.length)
    .map(([u, t]) => [scoreAgainst(vec, t), u]).sort((a, b) => b[0] - a[0]);
  if (!scores.length) return { user: null, best: -1, second: -1 };
  const [best, user] = scores[0];
  const second = scores.length > 1 ? scores[1][0] : -1;
  if (best >= threshold && (scores.length === 1 || best - second >= margin)) return { user, best, second };
  return { user: null, best, second };
}

/** Giro horizontal aproximado con los 5 puntos de YuNet [ojoDer x,y, ojoIzq x,y, nariz x,y, ...]. 0 = de frente. */
export function yawFromLandmarks(k) {
  const eye = k[2] - k[0];
  if (Math.abs(eye) < 1e-3) return 0;
  return (k[4] - (k[0] + k[2]) / 2) / eye;
}

/** Inclinación vertical: (nariz - ojos) / (boca - ojos) en y. Baja al levantar la barbilla. Igual que face_match.py. */
export function pitchFromLandmarks(k) {
  const eyeY = (k[1] + k[3]) / 2, mouthY = (k[7] + k[9]) / 2, span = mouthY - eyeY;
  return Math.abs(span) < 1e-3 ? 0.5 : (k[5] - eyeY) / span;
}

// ------------------------------------------------------------ registro guiado (edición 4), igual que face_match.py / face.py
export const POSES = ['centro', 'derecha', 'izquierda', 'arriba', 'abajo'];
export const POSE_TARGET = 20, GUIDED_MIN = 20, YAW_STEP = 0.12, PITCH_STEP = 0.05, CENTER_TOL = [0.06, 0.035];
export const OUTLIER_COS = 0.45, MAX_OUTLIER_SHARE = 0.15;
export const MIN_SHARPNESS = 10, MIN_BRIGHTNESS = 40, MAX_BRIGHTNESS = 225, EDGE_MARGIN = 0.02;

/** Postura respecto a la postura de frente de la misma persona; null = intermedia. */
export function poseOf(yaw, pitch, baseYaw = 0, basePitch = 0.55) {
  const dy = yaw - baseYaw, dp = pitch - basePitch;
  if (Math.abs(dy) <= CENTER_TOL[0] && Math.abs(dp) <= CENTER_TOL[1]) return 'centro';
  if (Math.abs(dy) >= YAW_STEP && Math.abs(dy) / YAW_STEP >= Math.abs(dp) / PITCH_STEP) return dy < 0 ? 'derecha' : 'izquierda';
  if (Math.abs(dp) >= PITCH_STEP) return dp < 0 ? 'arriba' : 'abajo';
  return null;
}

/** Mensaje si el cuadro no sirve ("" si sirve). box y size en píxeles. */
export function qualityProblem(sharpness, brightness, box = null, size = null) {
  if (brightness < MIN_BRIGHTNESS) return 'Hay poca luz. Ponte de frente a una ventana o lámpara.';
  if (brightness > MAX_BRIGHTNESS) return 'Hay demasiada luz detrás o sobre la cara.';
  if (sharpness < MIN_SHARPNESS) return 'La imagen está borrosa. Quédate quieto un momento.';
  if (box && size) {
    const [W, H] = size, m = EDGE_MARGIN;
    if (box.x < m * W || box.y < m * H || box.x + box.w > (1 - m) * W || box.y + box.h > (1 - m) * H) return 'Centra la cara: una parte queda fuera de la imagen.';
  }
  return '';
}

export function robustMean(vectors, minCos = OUTLIER_COS) {
  const vs = vectors.map(normalize);
  if (!vs.length) return null;
  const avg = list => { const m = new Float32Array(EMBED_DIM); for (const v of list) for (let i = 0; i < EMBED_DIM; i++) m[i] += v[i] / list.length; return m; };
  // se parte del medoide (la muestra más parecida a las demás), igual que en Python
  let bestI = 0, bestS = -Infinity;
  for (let i = 0; i < vs.length; i++) { let t = 0; for (let j = 0; j < vs.length; j++) t += dot(vs[i], vs[j]); if (t > bestS) { bestS = t; bestI = i; } }
  let mean = vs[bestI];
  for (let pass = 0; pass < 2; pass++) {
    const unit = normalize(mean), keep = vs.filter(v => dot(v, unit) >= minCos);
    if (!keep.length) return null;
    mean = avg(keep);
  }
  return normalize(mean);
}

export function consolidate(byPose) {
  const out = [], all = [];
  for (const p of POSES) {
    const vecs = byPose[p] || []; all.push(...vecs);
    const m = vecs.length >= 3 ? robustMean(vecs) : null;
    if (m) out.push(m);
  }
  const g = all.length ? robustMean(all) : null;
  if (g) out.push(g);
  return out.slice(0, MAX_TEMPLATES);
}

export function guidedEnrollment(obs) {
  const center = robustMean(obs.map(o => o.vector));
  if (!center) throw new FaceError('No se pudo formar la plantilla del rostro. Intenta de nuevo con más luz.');
  const good = obs.filter(o => dot(center, normalize(o.vector)) >= OUTLIER_COS);
  if (obs.length - good.length > MAX_OUTLIER_SHARE * obs.length) throw new FaceError('Se vieron rostros distintos durante la captura. Intenta de nuevo, solo tú frente a la cámara.');
  const byPose = Object.fromEntries(POSES.map(p => [p, good.filter(o => o.pose === p).map(o => o.vector)]));
  if (POSES.filter(p => byPose[p].length >= 3).length < 3) throw new FaceError('Faltan posturas: sigue las flechas (de frente, a un lado, al otro, arriba y abajo).');
  if (!livenessOk(good.map(o => o.yaw)) || !byPose.derecha.length || !byPose.izquierda.length) throw new FaceError('Gira la cabeza a un lado y al otro durante la captura.');
  return consolidate(byPose);
}

export function livenessOk(yaws, minRange = MIN_YAW_RANGE) {
  const ys = yaws.filter(Number.isFinite);
  return ys.length >= 3 && (Math.max(...ys) - Math.min(...ys)) >= minRange;
}

function consistent(obs) {
  const ref = normalize(obs[0].vector);
  return obs.slice(1).every(o => dot(ref, normalize(o.vector)) >= SAME_PERSON_MIN);
}

export function pickVectors(obs, k = MAX_TEMPLATES) {
  const ordered = [...obs].sort((a, b) => a.yaw - b.yaw);
  if (ordered.length <= k) return ordered.map(o => normalize(o.vector));
  return Array.from({ length: k }, (_, i) => normalize(ordered[Math.round(i * (ordered.length - 1) / (k - 1))].vector));
}

/** Vectores para guardar (misma validación que el servidor). */
export function enrollmentFromObservations(obs, last = '') {
  if (obs.length >= GUIDED_MIN && obs.some(o => o.pose)) return guidedEnrollment(obs);
  if (obs.length < MIN_OBSERVATIONS) throw new FaceError(last || 'Se necesitan más cuadros con el rostro visible.');
  if (!consistent(obs)) throw new FaceError('Se vieron rostros distintos durante la captura. Intenta de nuevo, solo tú frente a la cámara.');
  if (!livenessOk(obs.map(o => o.yaw))) throw new FaceError('Gira lentamente la cabeza a un lado y al otro mientras se captura.');
  return pickVectors(obs);
}

/** Un solo vector para comparar: promedio de los 3 cuadros más de frente. Exige el giro de cabeza. */
export function loginFromObservations(obs, last = '') {
  if (obs.length < MIN_OBSERVATIONS) throw new FaceError(last || 'Se necesitan más cuadros con el rostro visible.');
  if (!consistent(obs)) throw new FaceError('Se vieron rostros distintos durante la captura.');
  if (!livenessOk(obs.map(o => o.yaw))) throw new FaceError('No se detectó el giro de cabeza. Gira lentamente a un lado y al otro.');
  const frontal = [...obs].sort((a, b) => Math.abs(a.yaw) - Math.abs(b.yaw)).slice(0, 3);
  const mean = new Float32Array(EMBED_DIM);
  for (const o of frontal) { const v = normalize(o.vector); for (let i = 0; i < EMBED_DIM; i++) mean[i] += v[i] / frontal.length; }
  return normalize(mean);
}

/** Lo que viaja al servidor: solo vectores y giro, nunca imágenes. */
export const observationsPayload = obs => obs.map(o => {
  const item = { vector: Array.from(o.vector, x => Math.round(x * 1e4) / 1e4), yaw: Math.round(o.yaw * 1e4) / 1e4 };
  if (o.pose) { item.pose = o.pose; item.pitch = Math.round((o.pitch ?? 0.55) * 1e4) / 1e4; }
  return item;
});
