"""A8 · Aprendizaje de sonidos personalizados (pocos ejemplos) con algoritmos propios en NumPy.

La persona graba pocos ejemplos de SU sonido (timbre, horno, etc.) y de ruido de fondo. Cada ejemplo se
convierte en vectores de características con YAMNet (por fragmento de 0,975 s: los 521 puntajes del modelo TFLite
o el embedding de 1024 números del modelo de TF Hub) y se entrena
un clasificador pequeño. Se implementan desde cero:

* `Standardizer`         : normalización z (media 0, desviación 1) por dimensión,
* `SoftmaxRegression`    : regresión logística multiclase por descenso del gradiente (con L2 y pesos de clase),
* `NearestCentroid`      : clasificador de prototipos (línea base),
* `group_k_fold`         : validación cruzada agrupada por ejemplo (evita fuga de información entre fragmentos).

scikit-learn queda como método OPCIONAL (`method="sklearn"`) solo para comparar resultados.
Privacidad: el audio grabado NO se guarda; solo se conservan las características numéricas.

Módulos del curso: clases, arreglos NumPy, bucles, funciones, diccionarios, archivos (npz), excepciones.
"""
from __future__ import annotations

from pathlib import Path
from typing import Optional

import numpy as np

BACKGROUND = "__fondo__"
MIN_EXAMPLES = 3            # mínimo de ejemplos por clase para entrenar
METHODS = ("softmax", "centroid", "sklearn")


# --------------------------------------------------------------------------- piezas del algoritmo
def sigmoid_logit(p: np.ndarray, eps: float = 1e-4) -> np.ndarray:
    """logit(p) = ln(p/(1-p)) con p recortado a [eps, 1-eps]. Solo para entradas que sean probabilidades
    (p. ej. los 521 puntajes de YAMNet); NO se aplica a los embeddings (transform="identity")."""
    p = np.clip(np.asarray(p, dtype=np.float64), eps, 1.0 - eps)
    return np.log(p / (1.0 - p))


class Standardizer:
    """z = (x - media) / desviación, con un piso en la desviación para no amplificar ruido."""

    def __init__(self, std_floor: float = 1e-3):
        self.std_floor = std_floor
        self.mean = None
        self.std = None

    def fit(self, X: np.ndarray) -> "Standardizer":
        self.mean = X.mean(axis=0)
        self.std = np.maximum(X.std(axis=0), self.std_floor)
        return self

    def transform(self, X: np.ndarray) -> np.ndarray:
        return (X - self.mean) / self.std


def softmax(Z: np.ndarray) -> np.ndarray:
    Z = Z - Z.max(axis=1, keepdims=True)           # estabilidad numérica
    E = np.exp(Z)
    return E / E.sum(axis=1, keepdims=True)


class SoftmaxRegression:
    """Regresión logística multiclase entrenada con descenso del gradiente por lotes.

    Pérdida: entropía cruzada ponderada + (l2/2)·||W||². Gradiente: Xᵀ(P - Y)/n + l2·W.
    Complejidad por época: O(n·d·K) (n filas, d dimensiones, K clases)."""

    def __init__(self, lr: float = 0.3, epochs: int = 400, l2: float = 1e-2, balanced: bool = True,
                 tol: float = 1e-6):
        self.lr, self.epochs, self.l2, self.balanced, self.tol = lr, epochs, l2, balanced, tol
        self.W = None
        self.b = None
        self.loss_history: list = []

    def fit(self, X: np.ndarray, y: np.ndarray, n_classes: int) -> "SoftmaxRegression":
        n, d = X.shape
        self.W, self.b = np.zeros((d, n_classes)), np.zeros(n_classes)
        Y = np.eye(n_classes)[y]
        weights = np.ones(n)
        if self.balanced:
            counts = np.bincount(y, minlength=n_classes).astype(float)
            per_class = np.where(counts > 0, n / (n_classes * np.maximum(counts, 1)), 0.0)
            weights = per_class[y]
            weights = weights / weights.mean()
        self.loss_history = []
        for _ in range(self.epochs):
            P = softmax(X @ self.W + self.b)
            loss = -np.mean(weights * np.log(np.maximum(P[np.arange(n), y], 1e-12))) + 0.5 * self.l2 * np.sum(self.W ** 2)
            self.loss_history.append(float(loss))
            G = (P - Y) * weights[:, None] / n
            grad_W = X.T @ G + self.l2 * self.W
            self.W -= self.lr * grad_W
            self.b -= self.lr * G.sum(axis=0)
            if np.max(np.abs(grad_W)) < self.tol:
                break
        return self

    def predict_proba(self, X: np.ndarray) -> np.ndarray:
        return softmax(X @ self.W + self.b)


class NearestCentroid:
    """Prototipos: la probabilidad de cada clase es softmax(-distancia² al centroide / temperatura)."""

    def __init__(self, temperature: float = None):
        self.temperature = temperature
        self.centroids = None

    def fit(self, X: np.ndarray, y: np.ndarray, n_classes: int) -> "NearestCentroid":
        self.centroids = np.stack([X[y == k].mean(axis=0) if np.any(y == k) else np.zeros(X.shape[1])
                                   for k in range(n_classes)])
        if self.temperature is None:                       # escala = distancia² media entre centroides / 4
            diff = self.centroids[:, None, :] - self.centroids[None, :, :]
            d2 = (diff ** 2).sum(axis=2)
            self.temperature = max(float(d2[d2 > 0].mean()) / 4.0, 1e-6) if np.any(d2 > 0) else 1.0
        return self

    def predict_proba(self, X: np.ndarray) -> np.ndarray:
        d2 = ((X[:, None, :] - self.centroids[None, :, :]) ** 2).sum(axis=2)
        return softmax(-d2 / self.temperature)


class _SklearnLogReg:
    """Adaptador opcional (solo para comparar con la implementación propia)."""

    def __init__(self):
        self.model = None

    def fit(self, X, y, n_classes):
        from sklearn.linear_model import LogisticRegression
        self.model = LogisticRegression(max_iter=2000, class_weight="balanced", C=0.5).fit(X, y)
        self.n_classes = n_classes
        return self

    def predict_proba(self, X):
        P = np.zeros((len(X), self.n_classes))
        P[:, self.model.classes_] = self.model.predict_proba(X)
        return P


def make_classifier(method: str):
    if method == "softmax":
        return SoftmaxRegression()
    if method == "centroid":
        return NearestCentroid()
    if method == "sklearn":
        return _SklearnLogReg()
    raise ValueError(f"Método desconocido: {method!r}. Opciones: {', '.join(METHODS)}.")


def group_k_fold(groups, n_splits: int) -> list:
    """Divide los índices en `n_splits` pliegues sin separar elementos del mismo grupo.

    Asigna los grupos, de mayor a menor tamaño, al pliegue con menos elementos (algoritmo voraz)."""
    groups = np.asarray(groups)
    unique, counts = np.unique(groups, return_counts=True)
    folds = [[] for _ in range(n_splits)]
    sizes = [0] * n_splits
    for g, c in sorted(zip(unique, counts), key=lambda t: (-t[1], t[0])):
        target = int(np.argmin(sizes))
        folds[target].extend(np.where(groups == g)[0].tolist())
        sizes[target] += int(c)
    return [np.array(sorted(f)) for f in folds if f]


# --------------------------------------------------------------------------- reconocedor
class CustomSoundRecognizer:
    def __init__(self, path: Optional[Path] = None, method: str = "softmax", transform: str = "auto"):
        if method not in METHODS:
            raise ValueError(f"Método desconocido: {method!r}.")
        self.method, self.transform_name = method, transform
        self._frames: dict = {}      # nombre -> lista de (n_frames, dim) por ejemplo
        self._model = None
        self._scaler: Optional[Standardizer] = None
        self._classes: list = []
        self.default_background_added = False
        self.path = Path(path) if path else None
        if self.path and self.path.exists():
            self.load()

    # ---------- estado ----------
    @property
    def is_trained(self) -> bool:
        return self._model is not None

    @property
    def names(self) -> list:
        return [n for n in self._frames if n != BACKGROUND]

    def add_example(self, name: str, frame_embeddings: np.ndarray) -> int:
        arr = np.atleast_2d(np.asarray(frame_embeddings, dtype=np.float32))
        if arr.ndim != 2 or arr.shape[0] == 0 or not np.all(np.isfinite(arr)):
            raise ValueError("Las características del ejemplo no son válidas.")
        self._frames.setdefault(name, []).append(arr)
        return len(self._frames[name])

    def example_count(self, name: str) -> int:
        return len(self._frames.get(name, []))

    def remove(self, name: str) -> None:
        """Olvida un sonido (y su modelo entrenado, que deja de ser válido)."""
        self._frames.pop(name, None)
        self._model = None
        if name == BACKGROUND:
            self.default_background_added = False

    def clear(self) -> None:
        self._frames.clear()
        self._model = None
        self.default_background_added = False

    # ---------- entrenamiento ----------
    def _resolve_transform(self) -> None:
        """"auto": si TODAS las características están en [0, 1] son probabilidades (puntajes de YAMNet TFLite)
        y se aplica logit; si no (embeddings), se usan tal cual. Se decide al entrenar y se guarda."""
        if self.transform_name != "auto":
            return
        allx = np.vstack([ex for exs in self._frames.values() for ex in exs])
        self.transform_name = "logit" if (allx.min() >= 0.0 and allx.max() <= 1.0) else "identity"

    def _features(self, X: np.ndarray) -> np.ndarray:
        X = np.asarray(X, dtype=np.float64)
        return sigmoid_logit(X) if self.transform_name == "logit" else X   # "identity": valores tal cual

    def _dataset(self):
        classes = sorted(self._frames)
        X, y, groups = [], [], []
        gid = 0
        for ci, name in enumerate(classes):
            for ex in self._frames[name]:
                X.append(ex)
                y.extend([ci] * len(ex))
                groups.extend([gid] * len(ex))
                gid += 1
        return classes, self._features(np.vstack(X)), np.array(y), np.array(groups), gid

    def train(self, cv: bool = True) -> dict:
        if BACKGROUND not in self._frames or not self.names:
            raise ValueError("Se necesita al menos un sonido propio y ejemplos de fondo ambiental.")
        for name, ex in self._frames.items():
            if len(ex) < MIN_EXAMPLES:
                label = "el fondo ambiental" if name == BACKGROUND else f"«{name}»"
                raise ValueError(f"Faltan ejemplos de {label}: hay {len(ex)} y se necesitan al menos {MIN_EXAMPLES}.")
        self._resolve_transform()
        classes, X, y, groups, n_groups = self._dataset()
        scaler = Standardizer().fit(X)
        model = make_classifier(self.method).fit(scaler.transform(X), y, len(classes))
        self._scaler, self._model, self._classes = scaler, model, classes

        cv_acc = cv_bal = None
        n_splits = min(5, n_groups)
        if cv and n_splits >= 2:
            accs, per_class_hits = [], {c: [0, 0] for c in range(len(classes))}
            for test_idx in group_k_fold(groups, n_splits):
                train_mask = np.ones(len(y), dtype=bool)
                train_mask[test_idx] = False
                if len(set(y[train_mask])) < len(classes):
                    continue               # el pliegue dejaría una clase sin entrenamiento
                sc = Standardizer().fit(X[train_mask])
                m = make_classifier(self.method).fit(sc.transform(X[train_mask]), y[train_mask], len(classes))
                pred = m.predict_proba(sc.transform(X[test_idx])).argmax(axis=1)
                accs.append(float(np.mean(pred == y[test_idx])))
                for c in range(len(classes)):
                    sel = y[test_idx] == c
                    per_class_hits[c][0] += int(np.sum(pred[sel] == c))
                    per_class_hits[c][1] += int(sel.sum())
            if accs:
                cv_acc = float(np.mean(accs))
                recalls = [h / t for h, t in per_class_hits.values() if t]
                cv_bal = float(np.mean(recalls)) if recalls else None
        if self.path:
            self.save()
        return {"classes": {n: len(e) for n, e in self._frames.items()},
                "samples": int(len(y)), "cv_accuracy": cv_acc, "cv_balanced_accuracy": cv_bal,
                "method": self.method}

    # ---------- inferencia ----------
    def predict(self, result) -> Optional[tuple]:
        """Devuelve (nombre, probabilidad) del mejor sonido propio, o None.

        La probabilidad es el PROMEDIO sobre los fragmentos de la ventana (evita falsas alarmas por un solo fragmento)."""
        if not self.is_trained or result is None:
            return None
        frames = result.frame_embeddings
        if frames is None:
            frames = np.atleast_2d(result.embedding)
        proba = self._model.predict_proba(self._scaler.transform(self._features(frames)))
        best_name, best_p = None, 0.0
        for i, c in enumerate(self._classes):
            if c == BACKGROUND:
                continue
            p = float(proba[:, i].mean())
            if p > best_p:
                best_name, best_p = c, p
        return (best_name, best_p) if best_name else None

    # ---------- persistencia sin pickle (formato .npz) ----------
    def save(self) -> None:
        if not self.path:
            raise ValueError("No se indicó una ruta de guardado.")
        self.path.parent.mkdir(parents=True, exist_ok=True)
        names, lengths, owners, blocks = [], [], [], []
        for name, exs in self._frames.items():
            for ex in exs:
                owners.append(len(names))
                lengths.append(len(ex))
                blocks.append(ex)
            names.append(name)
        payload = {
            "names": np.array(names), "lengths": np.array(lengths, dtype=np.int64),
            "owners": np.array(owners, dtype=np.int64),
            "frames": np.vstack(blocks).astype(np.float32) if blocks else np.zeros((0, 1), np.float32),
            "meta": np.array([self.method, self.transform_name, "1" if self.default_background_added else "0"]),
            "classes": np.array(self._classes), "trained": np.array([1 if self.is_trained else 0]),
        }
        if self.is_trained and self.method != "sklearn":
            payload["mean"], payload["std"] = self._scaler.mean, self._scaler.std
            if isinstance(self._model, SoftmaxRegression):
                payload["W"], payload["b"] = self._model.W, self._model.b
            else:
                payload["centroids"] = self._model.centroids
                payload["temperature"] = np.array([self._model.temperature])
        tmp = self.path.with_suffix(".tmp.npz")
        np.savez_compressed(tmp, **payload)
        tmp.replace(self.path)

    def load(self) -> None:
        with np.load(self.path, allow_pickle=False) as z:
            names = [str(n) for n in z["names"]]
            offsets = np.concatenate([[0], np.cumsum(z["lengths"])])
            self._frames = {n: [] for n in names}
            for i, owner in enumerate(z["owners"]):
                self._frames[names[int(owner)]].append(z["frames"][offsets[i]:offsets[i + 1]])
            self.method, self.transform_name = str(z["meta"][0]), str(z["meta"][1])
            self.default_background_added = str(z["meta"][2]) == "1"
            self._classes = [str(c) for c in z["classes"]]
            self._model = None
            if int(z["trained"][0]) and "mean" in z.files:
                self._scaler = Standardizer()
                self._scaler.mean, self._scaler.std = z["mean"], z["std"]
                if "W" in z.files:
                    m = SoftmaxRegression()
                    m.W, m.b = z["W"], z["b"]
                else:
                    m = NearestCentroid(float(z["temperature"][0]))
                    m.centroids = z["centroids"]
                self._model = m
            elif int(z["trained"][0]):          # modelo sklearn: se reentrena desde los ejemplos
                self.train(cv=False)
