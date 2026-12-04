"""A10 · Registro, búsqueda y estadísticas de eventos con SQLite (biblioteca estándar `sqlite3`).

Privacidad: solo se guardan metadatos de la alerta (hora, categoría, confianza, latencia). NUNCA audio.
Módulos del curso: bases de datos, SQL con parámetros (evita inyección SQL), manejo de recursos,
excepciones, diccionarios, archivos (CSV/JSON).
"""
from __future__ import annotations

import csv
import io
import json
import sqlite3
import threading
import time
from pathlib import Path
from typing import Optional

from .config import Settings
from .models import Alert

SCHEMA = """
CREATE TABLE IF NOT EXISTS preferences (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts REAL NOT NULL,
    key TEXT NOT NULL,
    title TEXT NOT NULL,
    priority INTEGER NOT NULL,
    confidence REAL NOT NULL,
    source TEXT NOT NULL,
    latency_ms REAL,
    repeats INTEGER NOT NULL DEFAULT 1
);
CREATE TABLE IF NOT EXISTS users (
    username TEXT PRIMARY KEY,
    pw_hash TEXT NOT NULL,
    role TEXT NOT NULL DEFAULT 'user',
    active INTEGER NOT NULL DEFAULT 1,
    created REAL NOT NULL,
    last_login REAL,
    failed INTEGER NOT NULL DEFAULT 0,
    locked_until REAL NOT NULL DEFAULT 0,
    face TEXT,
    face_updated REAL,
    must_change INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS audit (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts REAL NOT NULL,
    actor TEXT NOT NULL,
    action TEXT NOT NULL,
    target TEXT NOT NULL DEFAULT '',
    detail TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS feedback (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts REAL NOT NULL,
    key TEXT NOT NULL,
    verdict TEXT NOT NULL CHECK (verdict IN ('falsa', 'ok')),
    username TEXT NOT NULL DEFAULT '',
    event_ts REAL
);
CREATE INDEX IF NOT EXISTS idx_feedback_ts ON feedback(ts DESC);
CREATE INDEX IF NOT EXISTS idx_audit_ts ON audit(ts DESC);
CREATE INDEX IF NOT EXISTS idx_events_ts ON events(ts DESC);
CREATE INDEX IF NOT EXISTS idx_events_key ON events(key);
"""
EXPORT_FIELDS = ("id", "ts", "key", "title", "priority", "confidence", "source", "latency_ms", "repeats")


class Database:
    def __init__(self, path=":memory:"):
        if str(path) != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(str(path), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._lock = threading.Lock()
        with self._lock, self._conn:
            self._conn.executescript(SCHEMA)
            cols = {r["name"] for r in self._conn.execute("PRAGMA table_info(events)")}
            if "repeats" not in cols:            # migración de bases creadas con la versión anterior
                self._conn.execute("ALTER TABLE events ADD COLUMN repeats INTEGER NOT NULL DEFAULT 1")

    # --- preferencias ---
    def set_pref(self, key: str, value: str) -> None:
        with self._lock, self._conn:
            self._conn.execute(
                "INSERT INTO preferences(key, value) VALUES(?, ?) "
                "ON CONFLICT(key) DO UPDATE SET value=excluded.value", (key, value))

    def get_pref(self, key: str, default=None):
        with self._lock:
            row = self._conn.execute("SELECT value FROM preferences WHERE key=?", (key,)).fetchone()
        return row["value"] if row else default

    def list_prefs(self, prefix: str) -> list:
        """Pares (clave, valor) cuya clave empieza por `prefix` (se escapan % y _ del LIKE)."""
        like = prefix.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
        with self._lock:
            rows = self._conn.execute(
                "SELECT key, value FROM preferences WHERE key LIKE ? ESCAPE '\\' ORDER BY key", (like,)).fetchall()
        return [(r["key"], r["value"]) for r in rows]

    def delete_pref(self, key: str) -> int:
        with self._lock, self._conn:
            return self._conn.execute("DELETE FROM preferences WHERE key=?", (key,)).rowcount

    def delete_prefs(self, prefix: str) -> int:
        n = 0
        for key, _ in self.list_prefs(prefix):
            n += self.delete_pref(key)
        return n

    # --- usuarios y auditoría (A11) ---
    USER_COLUMNS = ("pw_hash", "role", "active", "last_login", "failed", "locked_until", "face", "face_updated",
                    "must_change")

    def user_get(self, username: str) -> Optional[dict]:
        with self._lock:
            row = self._conn.execute("SELECT * FROM users WHERE username=?", (username,)).fetchone()
        return dict(row) if row else None

    def user_list(self) -> list:
        with self._lock:
            rows = self._conn.execute("SELECT * FROM users ORDER BY username").fetchall()
        return [dict(r) for r in rows]

    def user_count(self) -> int:
        with self._lock:
            return int(self._conn.execute("SELECT COUNT(*) FROM users").fetchone()[0])

    def user_insert(self, username: str, pw_hash: str, role: str, created: float, must_change: int = 0) -> None:
        with self._lock, self._conn:
            self._conn.execute(
                "INSERT INTO users(username, pw_hash, role, created, must_change) VALUES(?,?,?,?,?)",
                (username, pw_hash, role, created, int(must_change)))

    def user_update(self, username: str, **fields) -> int:
        """Actualiza solo columnas conocidas (la lista blanca evita construir SQL con texto externo)."""
        bad = set(fields) - set(self.USER_COLUMNS)
        if bad:
            raise ValueError(f"Columnas no permitidas: {sorted(bad)}")
        if not fields:
            return 0
        sets = ", ".join(f"{k}=?" for k in fields)
        with self._lock, self._conn:
            return self._conn.execute(f"UPDATE users SET {sets} WHERE username=?",
                                      (*fields.values(), username)).rowcount

    def user_delete(self, username: str) -> int:
        with self._lock, self._conn:
            return self._conn.execute("DELETE FROM users WHERE username=?", (username,)).rowcount

    def users_wipe(self) -> int:
        with self._lock, self._conn:
            return self._conn.execute("DELETE FROM users").rowcount

    def audit_add(self, ts: float, actor: str, action: str, target: str = "", detail: str = "") -> None:
        with self._lock, self._conn:
            self._conn.execute("INSERT INTO audit(ts, actor, action, target, detail) VALUES(?,?,?,?,?)",
                               (ts, actor, action, target, detail[:300]))

    def audit_list(self, limit: int = 200, offset: int = 0) -> list:
        if limit < 1 or limit > 10_000 or offset < 0:
            raise ValueError("limit debe estar entre 1 y 10000 y offset no puede ser negativo.")
        with self._lock:
            rows = self._conn.execute("SELECT * FROM audit ORDER BY ts DESC, id DESC LIMIT ? OFFSET ?",
                                      (int(limit), int(offset))).fetchall()
        return [dict(r) for r in rows]

    def audit_clear(self) -> int:
        with self._lock, self._conn:
            return self._conn.execute("DELETE FROM audit").rowcount

    def load_settings(self) -> Settings:
        return Settings.from_json(self.get_pref("settings"))

    def save_settings(self, settings: Settings) -> None:
        self.set_pref("settings", settings.to_json())

    # --- historial ---
    def add_event(self, alert: Alert, latency_ms: Optional[float] = None) -> int:
        with self._lock, self._conn:
            cur = self._conn.execute(
                "INSERT INTO events(ts, key, title, priority, confidence, source, latency_ms, repeats) "
                "VALUES(?,?,?,?,?,?,?,?)",
                (alert.timestamp, alert.key, alert.title, int(alert.priority),
                 alert.confidence, alert.source, latency_ms, int(alert.repeats)))
        return int(cur.lastrowid)

    def recent_events(self, limit: int = 100) -> list:
        return self.search_events(limit=limit)

    def search_events(self, text: str = "", min_priority: int = 0, since: Optional[float] = None,
                      until: Optional[float] = None, source: Optional[str] = None,
                      limit: int = 100, offset: int = 0) -> list:
        """Búsqueda con filtros combinables. Construye el WHERE con una lista de condiciones y
        parámetros enlazados (`?`): nunca concatena texto del usuario dentro del SQL."""
        if limit < 1 or limit > 10_000 or offset < 0:
            raise ValueError("limit debe estar entre 1 y 10000 y offset no puede ser negativo.")
        conds, params = [], []
        if text.strip():
            like = f"%{text.strip().lower()}%"
            conds.append("(LOWER(title) LIKE ? OR LOWER(key) LIKE ?)")
            params += [like, like]
        if min_priority:
            conds.append("priority >= ?")
            params.append(int(min_priority))
        if since is not None:
            conds.append("ts >= ?")
            params.append(float(since))
        if until is not None:
            conds.append("ts <= ?")
            params.append(float(until))
        if source:
            conds.append("source = ?")
            params.append(source)
        where = ("WHERE " + " AND ".join(conds)) if conds else ""
        sql = f"SELECT * FROM events {where} ORDER BY ts DESC, id DESC LIMIT ? OFFSET ?"
        with self._lock:
            rows = self._conn.execute(sql, (*params, int(limit), int(offset))).fetchall()
        return [dict(r) for r in rows]

    def count_events(self) -> int:
        with self._lock:
            return int(self._conn.execute("SELECT COUNT(*) FROM events").fetchone()[0])

    def event_stats(self, since: Optional[float] = None) -> list:
        """Por categoría: total de avisos, detecciones agrupadas (suma de `repeats`), confianza y latencia medias."""
        where, params = ("WHERE ts >= ?", (float(since),)) if since is not None else ("", ())
        with self._lock:
            rows = self._conn.execute(
                f"SELECT title, COUNT(*) AS total, SUM(repeats) AS detections, AVG(confidence) AS avg_conf, "
                f"AVG(latency_ms) AS avg_latency FROM events {where} GROUP BY title ORDER BY total DESC, title",
                params).fetchall()
        return [dict(r) for r in rows]

    def hourly_histogram(self) -> list:
        """Eventos por hora local del día (24 posiciones)."""
        counts = [0] * 24
        with self._lock:
            rows = self._conn.execute("SELECT ts FROM events").fetchall()
        for r in rows:
            counts[time.localtime(r["ts"]).tm_hour] += 1
        return counts

    def purge_older_than(self, days: int, now: Optional[float] = None) -> int:
        """Borra eventos más antiguos que `days` días (0 = no borrar). Devuelve cuántos borró."""
        if days <= 0:
            return 0
        cutoff = (time.time() if now is None else now) - days * 86400.0
        with self._lock, self._conn:
            return self._conn.execute("DELETE FROM events WHERE ts < ?", (cutoff,)).rowcount

    def clear_history(self) -> int:
        with self._lock, self._conn:
            if self._conn.execute("SELECT 1 FROM sqlite_master WHERE name='delivery'").fetchone():
                self._conn.execute("DELETE FROM receipt")
                self._conn.execute("DELETE FROM delivery")
            return self._conn.execute("DELETE FROM events").rowcount

    # --- correcciones de la persona (A14) ---
    def add_feedback(self, key: str, verdict: str, ts: float, username: str = "", event_ts: Optional[float] = None) -> int:
        if verdict not in ("falsa", "ok") or not isinstance(key, str) or not key or len(key) > 80:
            raise ValueError("Corrección inválida.")
        with self._lock, self._conn:
            cur = self._conn.execute("INSERT INTO feedback(ts, key, verdict, username, event_ts) VALUES(?,?,?,?,?)",
                                     (float(ts), key, verdict, username[:64], event_ts))
        return int(cur.lastrowid)

    def feedback_list(self, since: Optional[float] = None, limit: int = 5000) -> list:
        where, params = ("WHERE ts >= ?", (float(since),)) if since is not None else ("", ())
        with self._lock:
            rows = self._conn.execute(f"SELECT ts, key, verdict, username, event_ts FROM feedback {where} "
                                      f"ORDER BY ts DESC LIMIT ?", (*params, int(limit))).fetchall()
        return [dict(r) for r in rows]

    def clear_feedback(self) -> int:
        with self._lock, self._conn:
            return self._conn.execute("DELETE FROM feedback").rowcount

    # --- respaldo completo (sin audio) ---
    def export_bundle(self, now: Optional[float] = None) -> dict:
        """Historial + correcciones en un solo JSON. Nunca contiene audio: solo hora, sonido, prioridad y confianza."""
        events = [{k: r[k] for k in EXPORT_FIELDS if k != "id"} for r in self.search_events(limit=10_000)]
        return {"formato": "alertasilente-historial", "version": 1, "exportado": time.time() if now is None else now,
                "eventos": events, "correcciones": self.feedback_list(limit=10_000),
                "nota": "No incluye audio. Solo metadatos de cada aviso y las correcciones de la persona."}

    def import_bundle(self, data: dict) -> dict:
        """Importa un respaldo (de otra PC o del teléfono). Ignora duplicados (misma hora y sonido) y datos inválidos."""
        if not isinstance(data, dict) or data.get("formato") != "alertasilente-historial":
            raise ValueError("Ese archivo no es un respaldo de AlertaSilente.")
        added = {"eventos": 0, "correcciones": 0, "omitidos": 0}
        with self._lock:
            have_ev = {(round(r[0], 3), r[1]) for r in self._conn.execute("SELECT ts, key FROM events")}
            have_fb = {(round(r[0], 3), r[1], r[2]) for r in self._conn.execute("SELECT ts, key, verdict FROM feedback")}
        rows_ev, rows_fb = [], []
        for e in (data.get("eventos") or [])[:20_000]:
            try:
                row = (float(e["ts"]), str(e["key"])[:80], str(e["title"])[:120], int(e["priority"]),
                       float(e["confidence"]), str(e.get("source") or "importado")[:20],
                       None if e.get("latency_ms") is None else float(e["latency_ms"]), int(e.get("repeats") or 1))
                if not (1 <= row[3] <= 4 and 0.0 <= row[4] <= 1.0) or (round(row[0], 3), row[1]) in have_ev:
                    raise ValueError
            except (KeyError, TypeError, ValueError):
                added["omitidos"] += 1
                continue
            have_ev.add((round(row[0], 3), row[1]))
            rows_ev.append(row)
        for f in (data.get("correcciones") or [])[:20_000]:
            try:
                row = (float(f["ts"]), str(f["key"])[:80], f["verdict"], str(f.get("username") or "")[:64],
                       None if f.get("event_ts") is None else float(f["event_ts"]))
                if row[2] not in ("falsa", "ok") or (round(row[0], 3), row[1], row[2]) in have_fb:
                    raise ValueError
            except (KeyError, TypeError, ValueError):
                added["omitidos"] += 1
                continue
            have_fb.add((round(row[0], 3), row[1], row[2]))
            rows_fb.append(row)
        with self._lock, self._conn:
            self._conn.executemany("INSERT INTO events(ts, key, title, priority, confidence, source, latency_ms, repeats) "
                                   "VALUES(?,?,?,?,?,?,?,?)", rows_ev)
            self._conn.executemany("INSERT INTO feedback(ts, key, verdict, username, event_ts) VALUES(?,?,?,?,?)", rows_fb)
        added["eventos"], added["correcciones"] = len(rows_ev), len(rows_fb)
        return added

    def export(self, fmt: str = "csv") -> str:
        rows = self.search_events(limit=10_000)
        if fmt == "json":
            return json.dumps(rows, ensure_ascii=False, indent=2)
        if fmt != "csv":
            raise ValueError("Formato no soportado: usa 'csv' o 'json'.")
        buf = io.StringIO()
        writer = csv.DictWriter(buf, fieldnames=EXPORT_FIELDS, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)
        return buf.getvalue()

    def close(self) -> None:
        with self._lock:
            self._conn.close()
