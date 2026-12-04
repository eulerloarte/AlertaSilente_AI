"""Endpoints Vercel; PostgreSQL conserva el estado compartido fuera del proceso."""
from __future__ import annotations

import json
import math
from http.server import BaseHTTPRequestHandler
from urllib.parse import parse_qs, urlsplit

from backend.alertasilente.cloud.database import database_status
from backend.alertasilente.cloud import shared
from backend.alertasilente.config import Settings
from backend.alertasilente.wer import edit_operations, normalize_text

MAX_BODY = 64 * 1024
MAX_WORDS = 200
PERSISTENCE_MESSAGE = "Esta función aún no está disponible en la versión compartida."
SHARED_ROUTES = frozenset({
    "/api/hello", "/api/me", "/api/login", "/api/logout", "/api/register", "/api/change-password",
    "/api/delete-account", "/api/profile-settings", "/api/settings", "/api/events", "/api/events/export",
    "/api/events/import", "/api/feedback", "/api/adaptation", "/api/devices", "/api/stream", "/api/room-stream",
    "/api/room-qr", "/api/room-live", "/api/voice", "/api/rooms",
})


class handler(BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        pass  # No registrar cuerpos, credenciales ni parámetros de usuario.

    def _route(self):
        url = urlsplit(self.path)
        if url.path in ("/api", "/api/index"):
            query = parse_qs(url.query)
            endpoint = (query.get("_endpoint") or query.get("path") or [""])[0]
            return "/api/" + endpoint.lstrip("/") if endpoint else "/api"
        return url.path.rstrip("/") or "/"

    def _headers(self, status, content_type, length=None, extra_headers=()):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Cache-Control", "no-store, no-transform")
        self.send_header("X-Content-Type-Options", "nosniff")
        if content_type.startswith("text/event-stream"):
            self.send_header("X-Accel-Buffering", "no")
        if length is not None:
            self.send_header("Content-Length", str(length))
        for key, value in extra_headers:
            self.send_header(key, value)
        self.end_headers()

    def _json(self, status, data, extra_headers=()):
        body = json.dumps(data, ensure_ascii=False, allow_nan=False).encode("utf-8")
        self._headers(status, "application/json; charset=utf-8", len(body), extra_headers)
        self.wfile.write(body)

    def _unavailable(self, route):
        if route.startswith("/api/host/"):
            return self._json(503, {"code": "HOST_ONLY", "error": "Esta función requiere la aplicación de escritorio local."})
        if route in SHARED_ROUTES or route.startswith(("/api/admin/", "/api/face/")):
            return self._json(503, {"code": "PERSISTENCE_REQUIRED", "error": PERSISTENCE_MESSAGE})
        return self._json(404, {"error": "No encontrado."})

    def _discard_body(self):
        """Consume cuerpos pequeños antes de responder, evitando cortes de conexión en clientes HTTP."""
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except (TypeError, ValueError):
            self._json(400, {"error": "Longitud de petición inválida."})
            return False
        if length < 0 or length > MAX_BODY:
            self.close_connection = True
            self._json(413, {"error": "Petición demasiado grande."})
            return False
        if length:
            self.rfile.read(length)
        return True

    def _read_json(self):
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except (TypeError, ValueError):
            self._json(400, {"error": "Longitud de petición inválida."})
            return None
        if length < 0 or length > MAX_BODY:
            self._json(413, {"error": "Petición demasiado grande."})
            return None
        if self.headers.get("Content-Type", "").split(";", 1)[0].strip().lower() != "application/json":
            self._json(415, {"error": "Se requiere JSON."})
            return None
        try:
            data = json.loads(self.rfile.read(length).decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            self._json(400, {"error": "JSON inválido."})
            return None
        if not isinstance(data, dict):
            self._json(400, {"error": "Se esperaba un objeto JSON."})
            return None
        return data

    def do_GET(self):
        route = self._route()
        if route == "/api/health":
            db = database_status()
            return self._json(200, {"app": "AlertaSilente", "status": "ok", "runtime": "serverless", "sharedPersistence": db == "connected", "database": db, "features": ["accounts", "sessions", "events", "profile", "rooms"] if db == "connected" else []})
        if route == "/api/room-stream" and shared.room_stream(self):
            return
        if route == "/api/room-qr" and shared.room_qr(self):
            return
        if shared.handle(self, route):
            return
        return self._unavailable(route)

    def do_POST(self):
        route = self._route()
        if route in ("/api/login", "/api/register", "/api/logout", "/api/change-password", "/api/events", "/api/rooms"):
            return self._shared_write(route)
        if route not in ("/api/algorithms/wer", "/api/algorithms/threshold"):
            return self._unavailable(route) if self._discard_body() else None
        data = self._read_json()
        if data is None:
            return
        if route.endswith("/threshold"):
            return self._threshold(data)
        return self._wer(data)

    def do_PUT(self):
        if self._route() == "/api/profile-settings":
            return self._shared_write(self._route())
        return self._unavailable(self._route()) if self._discard_body() else None

    def _shared_write(self, route):
        import os
        if not os.environ.get("DATABASE_URL"):
            return self._unavailable(route) if self._discard_body() else None
        if self.headers.get("X-Requested-With") != "AlertaSilente":
            if self._discard_body():
                return self._json(403, {"error": "Petición no permitida."})
            return
        data = self._read_json()
        if data is not None and not shared.handle(self, route, data):
            return self._unavailable(route)

    def do_DELETE(self):
        return self._unavailable(self._route()) if self._discard_body() else None

    def _threshold(self, data):
        minimum, sensitivity = data.get("minConfidence"), data.get("sensitivity", 0.5)
        values = (minimum, sensitivity)
        if any(isinstance(v, bool) or not isinstance(v, (int, float)) or not 0 <= v <= 1 or not math.isfinite(v) for v in values):
            return self._json(422, {"error": "La confianza y la sensibilidad deben estar entre 0 y 1."})
        value = Settings(sensitivity=float(sensitivity)).threshold_for(float(minimum))
        return self._json(200, {"threshold": value})

    def _wer(self, data):
        reference, hypothesis = data.get("reference"), data.get("hypothesis")
        if not isinstance(reference, str) or not isinstance(hypothesis, str) or len(reference) > 4096 or len(hypothesis) > 4096:
            return self._json(422, {"error": "Las frases deben ser textos de hasta 4096 caracteres."})
        ref, hyp = normalize_text(reference), normalize_text(hypothesis)
        if not ref or max(len(ref), len(hyp)) > MAX_WORDS:
            return self._json(422, {"error": "Se requiere una referencia y un máximo de 200 palabras por frase."})
        streaming = "text/event-stream" in self.headers.get("Accept", "")
        if streaming:
            self._headers(200, "text/event-stream; charset=utf-8")
            self.wfile.write(b'event: progress\ndata: {"status":"calculando"}\n\n')
            self.wfile.flush()
        result = edit_operations(ref, hyp)
        result["wer"] = result["distance"] / len(ref)
        if streaming:
            payload = json.dumps(result, ensure_ascii=False).encode("utf-8")
            self.wfile.write(b"event: result\ndata: " + payload + b"\n\n")
            self.wfile.flush()
            return
        return self._json(200, result)
