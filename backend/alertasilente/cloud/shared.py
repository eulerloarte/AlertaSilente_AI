"""Cuentas, sesiones e historial compartidos mediante PostgreSQL."""
from __future__ import annotations

import hashlib
import json
import math
import os
import re
import secrets
import time
from http.cookies import CookieError, SimpleCookie
from urllib.parse import parse_qs, urlsplit

from backend.alertasilente.accounts import hash_password, normalize_username, validate_password, validate_username, verify_hash

COOKIE = "as_session"
SESSION_SECONDS = 12 * 3600
_DUMMY = hash_password("contraseña-ficticia-para-tiempos-0")


def connect():
    import psycopg
    from psycopg.rows import dict_row
    url = os.environ.get("DATABASE_URL", "")
    if not url:
        raise RuntimeError("Sin conexión configurada")
    return psycopg.connect(url, connect_timeout=5, row_factory=dict_row)


def token_from_request(req):
    jar = SimpleCookie()
    try:
        jar.load(req.headers.get("Cookie", ""))
        return jar[COOKIE].value if COOKIE in jar else ""
    except CookieError:
        return ""


def token_hash(token):
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def cookie(token, max_age):
    secure = "; Secure" if os.environ.get("VERCEL") or os.environ.get("ALERTASILENTE_SECURE_COOKIES") == "1" else ""
    return f"{COOKIE}={token}; Path=/; HttpOnly; SameSite=Strict; Max-Age={max_age}{secure}"


def current(conn, req):
    token = token_from_request(req)
    if not token or len(token) > 256:
        return None
    return conn.execute("""SELECT u.* FROM alertasilente.sessions s JOIN alertasilente.users u ON u.username=s.username
        WHERE s.token_hash=%s AND s.expires>%s AND u.active=1""", (token_hash(token), time.time())).fetchone()


def account(row):
    return {"username": row["username"], "role": row["role"], "active": bool(row["active"]),
            "hasFace": False, "mustChange": bool(row["must_change"]), "lastLogin": row["last_login"], "created": row["created"]}


def open_session(conn, row):
    token = secrets.token_urlsafe(32)
    conn.execute("DELETE FROM alertasilente.sessions WHERE expires < %s", (time.time(),))
    conn.execute("INSERT INTO alertasilente.sessions(token_hash,username,expires) VALUES(%s,%s,%s)",
                 (token_hash(token), row["username"], time.time() + SESSION_SECONDS))
    return token


def audit(conn, actor, action, target="", detail=""):
    conn.execute("INSERT INTO alertasilente.audit(ts,actor,action,target,detail) VALUES(%s,%s,%s,%s,%s)",
                 (time.time(), actor, action, target[:64], detail[:300]))


def verify_locked(conn, username, password):
    """Bloquea la fila para que fallos concurrentes no pierdan incrementos."""
    username = normalize_username(username)
    now = time.time()
    row = conn.execute("SELECT * FROM alertasilente.users WHERE username=%s FOR UPDATE", (username,)).fetchone()
    if row is None:
        verify_hash(password, _DUMMY)
        audit(conn, "anonimo", "acceso_fallido", username)
        return None, 401, "Usuario o contraseña incorrectos."
    if row["locked_until"] > now:
        return None, 423, f"Demasiados intentos. Espera {int(row['locked_until'] - now) + 1} s."
    if not verify_hash(password, row["pw_hash"]):
        fails = row["failed"] + 1
        delay = min(900, 30 * 2 ** min(5, fails - 5)) if fails >= 5 else 0
        conn.execute("UPDATE alertasilente.users SET failed=%s,locked_until=%s WHERE username=%s", (fails, now + delay if delay else 0, username))
        audit(conn, "anonimo", "acceso_fallido", username)
        return None, 423 if delay else 401, f"Demasiados intentos. Espera {delay} s." if delay else "Usuario o contraseña incorrectos."
    if not row["active"]:
        audit(conn, username, "acceso_cuenta_desactivada", username)
        return None, 401, "Esta cuenta está desactivada. Habla con el administrador."
    conn.execute("UPDATE alertasilente.users SET failed=0,locked_until=0,last_login=%s WHERE username=%s", (now, username))
    audit(conn, username, "acceso_correcto", username, "contraseña")
    return row, 200, ""


def require(conn, req, *, allow_change=False):
    row = current(conn, req)
    if row is None:
        req._json(401, {"error": "Inicia sesión."})
        return None
    if row["must_change"] and not allow_change:
        req._json(403, {"error": "Debes elegir una contraseña nueva antes de continuar.", "mustChange": True})
        return None
    return row


def hello(conn, req):
    count = conn.execute("SELECT count(*) AS n FROM alertasilente.users").fetchone()["n"]
    policy = conn.execute("SELECT value FROM alertasilente.preferences WHERE key='policy:allow_registration'").fetchone()
    row = current(conn, req)
    req._json(200, {"app": "AlertaSilente", "server": True, "accounts": count > 0, "setup": count == 0,
                    "registration": count > 0 and (not policy or policy["value"] == "1"), "faceLogin": False,
                    "anyFace": False, "cloud": True, "adminUsers": True, "user": row["username"] if row else None,
                    "role": row["role"] if row else None, "mustChange": bool(row and row["must_change"]), "host": False, "lan": False})


def credentials(data):
    username, password = data.get("username", ""), data.get("password", "")
    if not isinstance(username, str) or len(username) > 64 or not isinstance(password, str) or len(password) > 1024:
        return None
    return normalize_username(username), password


def login(conn, req, data):
    pair = credentials(data)
    if pair is None:
        return req._json(400, {"error": "Datos inválidos."})
    row, status, error = verify_locked(conn, *pair)
    if row is None:
        conn.commit()
        return req._json(status, {"error": error})
    token = open_session(conn, row)
    conn.commit()
    return req._json(200, {"ok": True, "user": row["username"], "role": row["role"], "mustChange": bool(row["must_change"])},
                     [("Set-Cookie", cookie(token, SESSION_SECONDS))])


def register(conn, req, data):
    pair = credentials(data)
    if pair is None:
        return req._json(400, {"error": "Datos inválidos."})
    username, password = pair
    problems = validate_username(username) + validate_password(password, username)
    if problems:
        return req._json(422, {"error": " ".join(problems)})
    conn.execute("SELECT pg_advisory_xact_lock(1396852049)")
    if not conn.execute("SELECT 1 FROM alertasilente.users WHERE role='admin' AND active=1 LIMIT 1").fetchone():
        return req._json(403, {"error": "La primera cuenta administradora debe configurarse desde la aplicación local."})
    policy = conn.execute("SELECT value FROM alertasilente.preferences WHERE key='policy:allow_registration'").fetchone()
    if policy and policy["value"] != "1":
        return req._json(403, {"error": "El administrador desactivó el registro de cuentas nuevas."})
    now = time.time()
    conn.execute("DELETE FROM alertasilente.registration_attempts WHERE ts < %s", (now - 3600,))
    if conn.execute("SELECT count(*) AS n FROM alertasilente.registration_attempts").fetchone()["n"] >= 10:
        return req._json(429, {"error": "Demasiados registros seguidos. Prueba más tarde."})
    hashed = hash_password(password)
    row = conn.execute("""INSERT INTO alertasilente.users(username,pw_hash,role,created) VALUES(%s,%s,'user',%s)
        ON CONFLICT(username) DO NOTHING RETURNING *""", (username, hashed, now)).fetchone()
    if row is None:
        return req._json(422, {"error": "Ese usuario ya existe."})
    conn.execute("INSERT INTO alertasilente.registration_attempts(ts) VALUES(%s)", (now,))
    audit(conn, "registro", "crear_cuenta", username, "user")
    token = open_session(conn, row)
    conn.commit()
    return req._json(200, {"ok": True, "user": username, "role": "user", "mustChange": False},
                     [("Set-Cookie", cookie(token, SESSION_SECONDS))])


def change_password(conn, req, data):
    row = require(conn, req, allow_change=True)
    if row is None:
        return
    old, new = data.get("old"), data.get("new")
    if not isinstance(old, str) or not isinstance(new, str) or len(old) > 1024 or len(new) > 1024:
        return req._json(400, {"error": "Datos inválidos."})
    verified, status, error = verify_locked(conn, row["username"], old)
    if verified is None:
        conn.commit()
        return req._json(status, {"error": error})
    problems = validate_password(new, row["username"])
    if problems:
        return req._json(422, {"error": " ".join(problems)})
    conn.execute("UPDATE alertasilente.users SET pw_hash=%s,must_change=0 WHERE username=%s", (hash_password(new), row["username"]))
    conn.execute("DELETE FROM alertasilente.sessions WHERE username=%s AND token_hash<>%s", (row["username"], token_hash(token_from_request(req))))
    audit(conn, row["username"], "cambiar_contrasena", row["username"])
    conn.commit()
    return req._json(200, {"ok": True})


def event_insert(conn, req, user, data):
    try:
        key, title = data["key"], data["title"]
        priority, confidence = int(data["priority"]), float(data["confidence"])
        repeats = max(1, min(999, int(data.get("repeats", 1))))
        if (not isinstance(key, str) or not key or "\x00" in key or not isinstance(title, str) or not title or "\x00" in title
                or priority not in range(1, 5) or not math.isfinite(confidence)):
            raise ValueError()
        confidence = max(0.0, min(1.0, confidence))
        latency = data.get("latencyMs")
        latency = float(latency) if isinstance(latency, (int, float)) and not isinstance(latency, bool) and math.isfinite(latency) else None
    except (KeyError, TypeError, ValueError, OverflowError):
        return req._json(422, {"error": "Evento inválido."})
    now = time.time()
    capture = data.get("timestamp")
    ts = capture / 1000 if type(capture) in (int, float) and 0 < capture <= (now + 300) * 1000 else now
    event_id = data.get("eventId")
    if event_id is not None and (not isinstance(event_id, str) or not 0 < len(event_id) <= 100 or "\x00" in event_id):
        return req._json(422, {"error": "Identificador de aviso inválido."})
    owner = user["username"]
    event_id = f"{owner}:{event_id or secrets.token_hex(16)}"
    source = "simulated" if data.get("source") == "simulated" else "mobile"
    key, title = key[:40], title[:80]
    payload = json.dumps({"key": key, "title": title, "priority": priority, "confidence": confidence,
                          "source": source, "timestamp": ts * 1000, "repeats": repeats, "latency_ms": latency}, ensure_ascii=False)
    created = conn.execute(
        "INSERT INTO alertasilente.delivery(event,owner,ts,payload) VALUES(%s,%s,%s,%s) "
        "ON CONFLICT(event) DO NOTHING RETURNING id", (event_id, owner, ts, payload),
    ).fetchone()
    if not created:
        return req._json(200, {"ok": True})
    conn.execute(
        "INSERT INTO alertasilente.events(ts,key,title,priority,confidence,source,latency_ms,repeats) "
        "VALUES(%s,%s,%s,%s,%s,'mobile',%s,%s)", (ts, key, title, priority, confidence, latency, repeats),
    )
    conn.commit()
    return req._json(200, {"ok": True})


def event_history(conn, user, limit):
    owner = user["username"]
    rows = conn.execute(
        "SELECT id,event,ts,payload::jsonb AS metadata FROM alertasilente.delivery "
        "WHERE owner=%s AND CASE WHEN payload IS JSON OBJECT THEN payload::jsonb->>'source' END IN ('mobile','simulated') "
        "ORDER BY ts DESC,id DESC LIMIT %s", (owner, limit),
    ).fetchall()
    events = [
        {"id": row["id"], "eventId": row["event"].removeprefix(f"{owner}:"), "ts": row["ts"],
         **{key: row["metadata"].get(key) for key in ("key", "title", "priority", "confidence", "source", "latency_ms", "repeats")}}
        for row in rows
        if isinstance(row["metadata"].get("title"), str) and isinstance(row["metadata"].get("key"), str)
    ]
    if user["role"] == "admin":
        # SQLite guardaba alertas de la PC sin dueño. Las filas móviles sin entrega atribuible se preservan en la base.
        archive = conn.execute(
            "SELECT id,ts,key,title,priority,confidence,source,latency_ms,repeats,TRUE AS archive "
            "FROM alertasilente.events WHERE source<>'mobile' ORDER BY ts DESC,id DESC LIMIT %s", (limit,),
        ).fetchall()
        events = sorted(events + archive, key=lambda event: (event["ts"], event["id"]), reverse=True)[:limit]
    return events


def room_qr(req):
    """QR para miembros de salas abiertas, sujeto a la vigencia del código."""
    if not os.environ.get("DATABASE_URL"):
        return False
    room = parse_qs(urlsplit(req.path).query).get("room", [""])[0]
    if not room or len(room) > 64:
        req._json(400, {"error": "Sala inválida."})
        return True
    from backend.alertasilente.cloud.rooms import Compat
    from backend.alertasilente.room_qr import room_qr_svg
    from backend.alertasilente.rooms import invitation_code

    try:
        with connect() as conn:
            user = require(conn, req)
            if not user:
                return True
            code = invitation_code(Compat(conn), room, user["username"], time.time())
        data = room_qr_svg(room_qr_origin(req), code)
    except PermissionError as exc:
        req._json(403, {"error": str(exc)})
    except ValueError as exc:
        req._json(409, {"error": str(exc)})
    except Exception:
        req._json(503, {"code": "PERSISTENCE_REQUIRED", "error": "Usa el código de invitación."})
    else:
        req._headers(200, "image/svg+xml", len(data))
        req.wfile.write(data)
    return True


def room_qr_origin(req):
    host = req.headers.get("Host", "").lower()
    local_host = r"(?:localhost|127\.0\.0\.1)(?::\d{1,5})?"
    if re.fullmatch(local_host, host):
        configured = req.headers.get("X-AlertaSilente-Dev-Origin", "")
        if re.fullmatch("http://" + local_host, configured):
            return configured
        return "http://" + host
    dns_label = r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"
    if os.environ.get("VERCEL") and len(host) <= 253 and re.fullmatch(rf"(?:{dns_label}\.)+{dns_label}", host):
        return "https://" + host
    raise ValueError("Usa el código de invitación.")


def room_stream(req):
    """SSE finito; consulta eventos persistidos y vuelve a autorizar en cada iteración."""
    if not os.environ.get("DATABASE_URL"):
        return False
    room = parse_qs(urlsplit(req.path).query).get("room", [""])[0]
    if not room or len(room) > 64:
        req._json(400, {"error": "Sala inválida."}); return True
    try:
        with connect() as conn:
            user = require(conn, req)
            if not user: return True
            member = conn.execute('SELECT 1 FROM alertasilente.circle_member WHERE room=%s AND "user"=%s', (room, user["username"])).fetchone()
            if not member:
                req._json(403, {"error": "Necesitas una invitación."}); return True
            last = req.headers.get("Last-Event-ID", "")
            if last.isascii() and last.isdigit() and len(last) <= 18:
                cursor = int(last)
            else:
                cursor = conn.execute("SELECT COALESCE(MAX(id),0) AS id FROM alertasilente.room_events WHERE room=%s", (room,)).fetchone()["id"]
    except Exception:
        req._json(503, {"code": "PERSISTENCE_REQUIRED", "error": "No se pudo conectar con la base de datos compartida."}); return True
    req._headers(200, "text/event-stream; charset=utf-8")
    try:
        req.wfile.write(b"retry: 3000\nevent: ping\ndata: {}\n\n"); req.wfile.flush()
        deadline = time.monotonic() + 20
        while time.monotonic() < deadline:
            time.sleep(2)
            with connect() as conn:
                user = current(conn, req)
                if not user or user["must_change"]: break
                member = conn.execute('SELECT 1 FROM alertasilente.circle_member WHERE room=%s AND "user"=%s', (room, user["username"])).fetchone()
                if member:
                    events = conn.execute("SELECT id,payload FROM alertasilente.room_events WHERE room=%s AND id>%s ORDER BY id LIMIT 100", (room, cursor)).fetchall()
            if not member:
                req.wfile.write(b'event: room\ndata: {"type":"access-ended"}\n\n')
                req.wfile.flush()
                break
            for event in events:
                cursor = event["id"]
                payload = json.dumps(event["payload"], ensure_ascii=False, separators=(",", ":"))
                req.wfile.write(f"id: {cursor}\nevent: room\ndata: {payload}\n\n".encode("utf-8"))
            if not events:
                req.wfile.write(b"event: ping\ndata: {}\n\n")
            req.wfile.flush()
    except (OSError, ConnectionError):
        pass
    except Exception:
        pass  # Error de base de datos: cerrar; EventSource reintenta sin exponer detalles.
    req.close_connection = True
    return True


def handle(req, route, data=None):
    """Devuelve False para rutas que aún no se han migrado."""
    get_routes = {"/api/hello", "/api/me", "/api/profile-settings", "/api/events", "/api/admin/users"}
    post_routes = {"/api/login", "/api/register", "/api/logout", "/api/change-password", "/api/events", "/api/rooms"}
    put_routes = {"/api/profile-settings"}
    supported = route in (get_routes if req.command == "GET" else post_routes if req.command == "POST" else put_routes if req.command == "PUT" else set())
    if not supported or not os.environ.get("DATABASE_URL"):
        return False
    try:
        with connect() as conn:
            if route == "/api/hello": hello(conn, req); return True
            if route == "/api/login": login(conn, req, data); return True
            if route == "/api/register": register(conn, req, data); return True
            if route == "/api/logout":
                token = token_from_request(req)
                if token: conn.execute("DELETE FROM alertasilente.sessions WHERE token_hash=%s", (token_hash(token),))
                conn.commit(); req._json(200, {"ok": True}, [("Set-Cookie", cookie("", 0))]); return True
            if route == "/api/change-password": change_password(conn, req, data); return True
            user = require(conn, req, allow_change=route == "/api/me")
            if user is None: return True
            if route == "/api/me": req._json(200, account(user)); return True
            if route == "/api/admin/users":
                if user["role"] != "admin":
                    req._json(403, {"error": "Solo un administrador puede hacer esto."})
                    return True
                rows = conn.execute("""SELECT username, role, active, created, last_login, must_change
                    FROM alertasilente.users ORDER BY username""").fetchall()
                req._json(200, {"users": [account(row) for row in rows]})
                return True
            if route == "/api/rooms":
                from backend.alertasilente.cloud.rooms import run
                try: result = run(conn, user["username"], data)
                except ValueError as exc:
                    req._json(422, {"error": str(exc)}); return True
                req._json(200, result); return True
            if route == "/api/profile-settings":
                key = "ui:" + user["username"]
                if req.command == "GET":
                    row = conn.execute("SELECT value FROM alertasilente.preferences WHERE key=%s", (key,)).fetchone()
                    try: value = json.loads(row["value"]) if row else {}
                    except (ValueError, TypeError): value = {}
                    req._json(200, value if isinstance(value, dict) else {}); return True
                prefs = {k: data[k] for k in ("theme", "captionLang", "fontScale", "highContrast") if k in data}
                conn.execute("INSERT INTO alertasilente.preferences(key,value) VALUES(%s,%s) ON CONFLICT(key) DO UPDATE SET value=excluded.value", (key, json.dumps(prefs)))
                conn.commit(); req._json(200, {"ok": True}); return True
            if route == "/api/events" and req.command == "POST": event_insert(conn, req, user, data); return True
            if route == "/api/events":
                from urllib.parse import parse_qs, urlsplit
                try: limit = max(1, min(500, int(parse_qs(urlsplit(req.path).query).get("limit", ["100"])[0])))
                except (ValueError, TypeError): limit = 100
                req._json(200, event_history(conn, user, limit)); return True
    except Exception:
        req._json(503, {"code": "PERSISTENCE_REQUIRED", "error": "No se pudo conectar con la base de datos compartida."})
        return True
    return False
