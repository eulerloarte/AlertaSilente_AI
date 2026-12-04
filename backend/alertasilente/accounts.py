"""A11 · Cuentas locales: usuario y contraseña con almacenamiento seguro y bloqueo ante intentos fallidos.

Para qué sirve: registrarse, entrar (con contraseña o con el rostro), proteger los ajustes y el historial en una
PC compartida, administrar usuarios y autenticar al celular que se conecta al servidor local (`webserver.py`).
Todo es local; no hay cuentas en la nube. Las cuentas viven en la tabla `users` de SQLite y se conservan al
cerrar la aplicación.

Decisiones de seguridad (se prueban en tests/test_a11_accounts.py):
* la contraseña NUNCA se guarda: solo un resumen `scrypt` con sal aleatoria de 16 bytes;
* la comparación es de tiempo constante (`hmac.compare_digest`);
* tras 5 fallos seguidos la cuenta se bloquea y el tiempo crece (30 s, 60 s, 120 s ... máx. 15 min);
* el mensaje de error no revela si el usuario existe;
* las contraseñas aceptan cualquier carácter Unicode (se normalizan a NFKC) y frases largas.

Módulos del curso: criptografía básica (hash con sal), expresiones regulares, excepciones propias,
diccionarios, tiempo, validación de entradas.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import re
import secrets
import time
import unicodedata
from dataclasses import dataclass
from typing import Callable, Optional

USERNAME_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{2,31}$")
MIN_PASSWORD = 8
MAX_PASSWORD = 128
MAX_FAILURES = 5
BASE_LOCK_S = 30.0
MAX_LOCK_S = 900.0
SCRYPT_N, SCRYPT_R, SCRYPT_P = 2 ** 14, 8, 1
PREFIX = "user:"

COMMON_PASSWORDS = frozenset({
    "12345678", "123456789", "1234567890", "password", "password1", "contrasena", "contraseña",
    "qwertyui", "qwerty123", "11111111", "abc12345", "iloveyou", "admin123", "letmein1", "alertasilente",
})


class AccountError(ValueError):
    """Datos de cuenta inválidos (usuario repetido, contraseña débil, etc.)."""


class AuthError(PermissionError):
    """Usuario o contraseña incorrectos."""


class AccountLocked(AuthError):
    def __init__(self, wait_s: float):
        self.wait_s = max(0.0, wait_s)
        super().__init__(f"Demasiados intentos. Espera {int(self.wait_s) + 1} s antes de volver a intentarlo.")


def normalize_username(name: str) -> str:
    return unicodedata.normalize("NFKC", (name or "")).strip().lower()


def validate_username(name: str) -> list:
    name = normalize_username(name)
    if not USERNAME_RE.match(name):
        return ["El usuario debe tener de 3 a 32 caracteres: letras, números, punto, guion o guion bajo, "
                "y empezar con letra o número."]
    return []


def validate_password(password: str, username: str = "") -> list:
    """Devuelve la lista de problemas (vacía si la contraseña es aceptable)."""
    problems = []
    pw = unicodedata.normalize("NFKC", password or "")
    if len(pw) < MIN_PASSWORD:
        problems.append(f"La contraseña debe tener al menos {MIN_PASSWORD} caracteres.")
    if len(pw) > MAX_PASSWORD:
        problems.append(f"La contraseña no puede superar {MAX_PASSWORD} caracteres.")
    if pw.lower() in COMMON_PASSWORDS:
        problems.append("Esa contraseña es demasiado común.")
    if username and pw.lower() == normalize_username(username):
        problems.append("La contraseña no puede ser igual al usuario.")
    if len(pw) >= MIN_PASSWORD and len(set(pw)) < 4:
        problems.append("Usa más variedad de caracteres.")
    classes = sum(bool(re.search(p, pw)) for p in (r"[a-záéíóúüñ]", r"[A-ZÁÉÍÓÚÜÑ]", r"\d", r"[^\w\s]"))
    if MIN_PASSWORD <= len(pw) < 14 and classes < 2:
        problems.append("Combina al menos dos tipos de caracteres (letras, números o símbolos) "
                        "o usa una frase de 14 caracteres o más.")
    return problems


def password_strength(password: str) -> tuple:
    """(nivel 0-3, etiqueta) para mostrar una barra de fortaleza. Es orientativo, no una garantía."""
    pw = unicodedata.normalize("NFKC", password or "")
    if not pw:
        return 0, "Vacía"
    classes = sum(bool(re.search(p, pw)) for p in (r"[a-záéíóúüñ]", r"[A-ZÁÉÍÓÚÜÑ]", r"\d", r"[^\w\s]"))
    score = (len(pw) >= 8) + (len(pw) >= 12) + (classes >= 3) + (len(pw) >= 16)
    if validate_password(pw):
        return 1 if len(pw) else 0, "Débil"
    return (2, "Aceptable") if score <= 2 else (3, "Fuerte")


# ----------------------------------------------------------------------------- hash
def hash_password(password: str, salt: Optional[bytes] = None) -> str:
    pw = unicodedata.normalize("NFKC", password).encode("utf-8")
    salt = salt if salt is not None else secrets.token_bytes(16)
    digest = hashlib.scrypt(pw, salt=salt, n=SCRYPT_N, r=SCRYPT_R, p=SCRYPT_P, dklen=32, maxmem=64 * 1024 * 1024)
    b64 = lambda b: base64.b64encode(b).decode("ascii")
    return f"scrypt${SCRYPT_N}${SCRYPT_R}${SCRYPT_P}${b64(salt)}${b64(digest)}"


def verify_hash(password: str, stored: str) -> bool:
    try:
        scheme, n, r, p, salt_b64, dig_b64 = stored.split("$")
        if scheme != "scrypt":
            return False
        salt, expected = base64.b64decode(salt_b64), base64.b64decode(dig_b64)
        pw = unicodedata.normalize("NFKC", password).encode("utf-8")
        got = hashlib.scrypt(pw, salt=salt, n=int(n), r=int(r), p=int(p), dklen=len(expected),
                             maxmem=128 * 1024 * 1024)
    except (ValueError, TypeError):
        return False
    return hmac.compare_digest(got, expected)


ROLES = ("admin", "user")
MAX_FACE_FAILURES = 5
POLICY_DEFAULTS = {"allow_registration": "1", "face_login": "1", "face_admin": "0"}


@dataclass
class Account:
    username: str
    created: float
    role: str = "user"
    active: bool = True
    last_login: Optional[float] = None
    has_face: bool = False
    must_change: bool = False

    @property
    def is_admin(self) -> bool:
        return self.role == "admin" and self.active


def _account(row: dict) -> Account:
    return Account(row["username"], float(row["created"]), row["role"], bool(row["active"]), row["last_login"],
                   bool(row["face"]), bool(row["must_change"]))


class PermissionDenied(PermissionError):
    """Una acción de administrador pedida por alguien que no lo es (o que está desactivado)."""


class AccountStore:
    """Cuentas en la tabla `users` de SQLite: contraseña con scrypt, rol, estado, rostro y bitácora.

    Reglas de negocio que se prueban en tests/test_a11_accounts.py y tests/test_a14_admin.py:
    * la primera cuenta que se crea es la del administrador;
    * el registro propio crea cuentas con rol «user» (el administrador puede cerrarlo);
    * solo un administrador activo puede gestionar cuentas y ajustes;
    * nunca puede quedar el sistema sin un administrador activo;
    * cada acción relevante queda en la bitácora (quién, qué, a quién, cuándo)."""

    def __init__(self, db, clock: Callable[[], float] = time.time):
        self.db = db
        self._clock = clock
        self._dummy = hash_password("dummy-password-for-timing")      # iguala el tiempo si el usuario no existe
        self._migrate_legacy()

    # ---- migración de la versión anterior (cuentas en la tabla de preferencias) ----
    def _migrate_legacy(self) -> None:
        legacy = self.db.list_prefs(PREFIX)
        if not legacy:
            return
        rows = []
        for key, raw in legacy:
            try:
                d = json.loads(raw)
                rows.append((float(d.get("created", 0)), key[len(PREFIX):], d))
            except (ValueError, TypeError):
                continue
        for i, (created, name, d) in enumerate(sorted(rows)):
            if self.db.user_get(name) is None and d.get("hash"):
                self.db.user_insert(name, d["hash"], "admin" if self.db.user_count() == 0 else "user", created)
                self.db.user_update(name, failed=int(d.get("failed", 0)), locked_until=float(d.get("locked_until", 0)))
                self._audit("sistema", "migrar_cuenta", name, "desde la versión anterior")
        self.db.delete_prefs(PREFIX)

    def _audit(self, actor: str, action: str, target: str = "", detail: str = "") -> None:
        self.db.audit_add(self._clock(), actor, action, target, detail)

    # ---- lectura ----
    def get(self, username: str) -> Optional[Account]:
        row = self.db.user_get(normalize_username(username))
        return _account(row) if row else None

    def list_users(self) -> list:
        return [_account(r) for r in self.db.user_list()]

    def has_accounts(self) -> bool:
        return self.db.user_count() > 0

    def needs_setup(self) -> bool:
        """True en el primer uso: todavía no existe ninguna cuenta (la primera será la del administrador)."""
        return self.db.user_count() == 0

    def active_admins(self) -> int:
        return sum(1 for r in self.db.user_list() if r["role"] == "admin" and r["active"])

    # ---- políticas (las cambia el administrador) ----
    def policy(self, key: str) -> str:
        return self.db.get_pref("policy:" + key, POLICY_DEFAULTS[key])

    def policy_bool(self, key: str) -> bool:
        return self.policy(key) == "1"

    def set_policy(self, actor: Account, key: str, value: bool) -> None:
        self._require_admin(actor)
        if key not in POLICY_DEFAULTS:
            raise AccountError("Ajuste desconocido.")
        self.db.set_pref("policy:" + key, "1" if value else "0")
        self._audit(actor.username, "cambiar_ajuste", key, "activado" if value else "desactivado")

    def _require_admin(self, actor: Optional[Account]) -> Account:
        fresh = self.get(actor.username) if actor else None       # se vuelve a leer: el rol pudo cambiar
        if fresh is None or not fresh.is_admin:
            raise PermissionDenied("Solo un administrador puede hacer esto.")
        return fresh

    # ---- altas ----
    def create(self, username: str, password: str, role: Optional[str] = None, must_change: bool = False,
               actor: str = "sistema") -> Account:
        """Crea una cuenta. Si todavía no hay ninguna, será administradora (sea cual sea `role`)."""
        username = normalize_username(username)
        problems = validate_username(username) + validate_password(password, username)
        if problems:
            raise AccountError(" ".join(problems))
        if self.db.user_get(username) is not None:
            raise AccountError("Ese usuario ya existe.")
        first = self.needs_setup()
        role = "admin" if first else (role or "user")
        if role not in ROLES:
            raise AccountError("Rol desconocido.")
        now = self._clock()
        self.db.user_insert(username, hash_password(password), role, now, int(must_change))
        self._audit(actor if actor != "sistema" or not first else username,
                    "crear_cuenta_inicial" if first else "crear_cuenta", username, role)
        return Account(username, now, role, True, None, False, must_change)

    def register(self, username: str, password: str) -> Account:
        """Registro propio (pantalla «Crear cuenta»). Rol «user», salvo la primera cuenta del equipo."""
        if not self.needs_setup() and not self.policy_bool("allow_registration"):
            raise AccountError("El administrador desactivó el registro de cuentas nuevas.")
        return self.create(username, password, role="user", actor="registro")

    def admin_create(self, actor: Account, username: str, password: str, role: str = "user",
                     must_change: bool = True) -> Account:
        actor = self._require_admin(actor)
        return self.create(username, password, role=role, must_change=must_change, actor=actor.username)

    # ---- cambios ----
    def change_password(self, username: str, old: str, new: str) -> None:
        self.verify(username, old)
        problems = validate_password(new, username)
        if problems:
            raise AccountError(" ".join(problems))
        u = normalize_username(username)
        self.db.user_update(u, pw_hash=hash_password(new), must_change=0)
        self._audit(u, "cambiar_contrasena", u)

    def delete(self, username: str, actor: str = "sistema") -> None:
        u = normalize_username(username)
        row = self.db.user_get(u)
        if row is None:
            return
        if row["role"] == "admin" and row["active"] and self.active_admins() <= 1 and self.db.user_count() > 1:
            raise AccountError("No se puede eliminar al único administrador activo.")
        self.db.user_delete(u)
        self._audit(actor, "eliminar_cuenta", u)

    def admin_delete(self, actor: Account, username: str) -> None:
        actor = self._require_admin(actor)
        if normalize_username(username) == actor.username:
            raise AccountError("Para eliminar tu propia cuenta usa la pantalla «Cuenta».")
        if self.db.user_get(normalize_username(username)) is None:
            raise AccountError("Ese usuario no existe.")
        self.delete(username, actor=actor.username)

    def _guard_last_admin(self, row: dict, what: str) -> None:
        if row["role"] == "admin" and row["active"] and self.active_admins() <= 1:
            raise AccountError(f"No se puede {what} al único administrador activo.")

    def admin_set_role(self, actor: Account, username: str, role: str) -> None:
        actor = self._require_admin(actor)
        u = normalize_username(username)
        row = self.db.user_get(u)
        if row is None:
            raise AccountError("Ese usuario no existe.")
        if role not in ROLES:
            raise AccountError("Rol desconocido.")
        if role != "admin":
            self._guard_last_admin(row, "quitar el rol a")
        self.db.user_update(u, role=role)
        self._audit(actor.username, "cambiar_rol", u, f"{row['role']} -> {role}")

    def admin_set_active(self, actor: Account, username: str, active: bool) -> None:
        actor = self._require_admin(actor)
        u = normalize_username(username)
        row = self.db.user_get(u)
        if row is None:
            raise AccountError("Ese usuario no existe.")
        if not active:
            self._guard_last_admin(row, "desactivar")
        self.db.user_update(u, active=int(active))
        self._audit(actor.username, "activar_cuenta" if active else "desactivar_cuenta", u)

    def admin_reset_password(self, actor: Account, username: str, new_password: str) -> None:
        """El administrador fija una contraseña temporal; la persona deberá cambiarla al entrar."""
        actor = self._require_admin(actor)
        u = normalize_username(username)
        if self.db.user_get(u) is None:
            raise AccountError("Ese usuario no existe.")
        problems = validate_password(new_password, u)
        if problems:
            raise AccountError(" ".join(problems))
        self.db.user_update(u, pw_hash=hash_password(new_password), must_change=1, failed=0, locked_until=0)
        self._audit(actor.username, "restablecer_contrasena", u)

    def admin_unlock(self, actor: Account, username: str) -> None:
        actor = self._require_admin(actor)
        u = normalize_username(username)
        if self.db.user_get(u) is None:
            raise AccountError("Ese usuario no existe.")
        self.db.user_update(u, failed=0, locked_until=0)
        self._audit(actor.username, "desbloquear_cuenta", u)

    def audit_log(self, actor: Account, limit: int = 200) -> list:
        self._require_admin(actor)
        return self.db.audit_list(limit)

    def wipe(self) -> int:
        n = self.db.users_wipe()
        self.db.audit_clear()
        for k in POLICY_DEFAULTS:
            self.db.delete_pref("policy:" + k)
        return n

    # ---- autenticación con contraseña ----
    def verify(self, username: str, password: str) -> Account:
        """Comprueba las credenciales. Lanza AccountLocked o AuthError; devuelve la cuenta si son correctas."""
        username = normalize_username(username)
        data = self.db.user_get(username)
        now = self._clock()
        if data is None:
            verify_hash(password or "", self._dummy)           # mismo costo: no revela si el usuario existe
            self._audit("anonimo", "acceso_fallido", username[:32])
            raise AuthError("Usuario o contraseña incorrectos.")
        locked_until = float(data.get("locked_until", 0))
        if locked_until > now:
            raise AccountLocked(locked_until - now)
        if verify_hash(password or "", data.get("pw_hash", "")):
            if not data["active"]:
                self._audit(username, "acceso_cuenta_desactivada", username)
                raise AuthError("Esta cuenta está desactivada. Habla con el administrador.")
            self.db.user_update(username, failed=0, locked_until=0, last_login=now)
            self._audit(username, "acceso_correcto", username, "contraseña")
            return _account(self.db.user_get(username))
        failed = int(data.get("failed", 0)) + 1
        fields = {"failed": failed}
        if failed >= MAX_FAILURES:
            fields["locked_until"] = now + min(MAX_LOCK_S, BASE_LOCK_S * (2 ** (failed - MAX_FAILURES)))
        self.db.user_update(username, **fields)
        self._audit("anonimo", "acceso_fallido", username)
        if failed >= MAX_FAILURES:
            raise AccountLocked(float(fields["locked_until"]) - now)
        raise AuthError("Usuario o contraseña incorrectos.")

    def reauthenticate(self, account: Account, password: str) -> None:
        """Pide la contraseña otra vez antes de una acción delicada. Cuenta como intento (puede bloquear)."""
        got = self.verify(account.username, password)
        if got.username != account.username:                       # pragma: no cover (defensivo)
            raise AuthError("Usuario o contraseña incorrectos.")

    # ---- rostro (ver face_match.py) ----
    def enroll_face(self, username: str, vectors, actor: str = "") -> None:
        from .face_match import encode_templates
        u = normalize_username(username)
        if self.db.user_get(u) is None:
            raise AccountError("Ese usuario no existe.")
        try:
            raw = encode_templates(vectors)
        except ValueError as exc:
            raise AccountError(f"Capturas de rostro no válidas: {exc}") from exc
        self.db.user_update(u, face=raw, face_updated=self._clock())
        self._audit(actor or u, "registrar_rostro", u)

    def remove_face(self, username: str, actor: str = "") -> None:
        u = normalize_username(username)
        self.db.user_update(u, face=None, face_updated=None)
        self._audit(actor or u, "borrar_rostro", u)

    def admin_remove_face(self, actor: Account, username: str) -> None:
        actor = self._require_admin(actor)
        if self.db.user_get(normalize_username(username)) is None:
            raise AccountError("Ese usuario no existe.")
        self.remove_face(username, actor=actor.username)

    def face_templates(self, username: str) -> list:
        from .face_match import decode_templates
        row = self.db.user_get(normalize_username(username))
        return decode_templates(row["face"]) if row else []

    def _face_candidates(self) -> dict:
        from .face_match import decode_templates
        out = {}
        for r in self.db.user_list():
            if not r["face"] or not r["active"] or r["must_change"]:
                continue                                          # con clave temporal hay que entrar con la contraseña
            if r["role"] == "admin" and not self.policy_bool("face_admin"):
                continue                                          # un rostro es más fácil de falsificar que una clave
            out[r["username"]] = decode_templates(r["face"])
        return out

    def face_login_available(self) -> bool:
        """¿Hay alguien que de verdad pueda entrar con el rostro? (Antes se contaban también los administradores sin
        permiso: aparecía el botón, se capturaba la cara y siempre fallaba — edición 4.)"""
        return self.policy_bool("face_login") and any(t for t in self._face_candidates().values())

    def _face_refusal(self, username: str) -> Optional[str]:
        """Motivo claro por el que una cuenta concreta no puede entrar con el rostro (no cuenta como intento fallido)."""
        row = self.db.user_get(normalize_username(username))
        if row is None or not row["face"]:
            return "Esa cuenta no tiene el rostro registrado. Entra con tu contraseña."
        if not row["active"]:
            return "Esa cuenta está desactivada."
        if row["must_change"]:
            return "Tienes una contraseña temporal: entra primero con ella y cámbiala."
        if row["role"] == "admin" and not self.policy_bool("face_admin"):
            return ("Por seguridad, las cuentas de administrador entran con contraseña. "
                    "Puedes permitir el rostro para administradores en Administración → Reglas.")
        return None

    def _face_lock_remaining(self, now: float) -> float:
        return max(0.0, float(self.db.get_pref("face:until", "0")) - now)

    def verify_face(self, vector, username: Optional[str] = None, threshold: Optional[float] = None) -> Account:
        """Entrada con el rostro. Con `username` es 1:1; sin él, 1:N con margen entre candidatos.

        Tras 5 intentos fallidos seguidos se bloquea la entrada por rostro con espera creciente."""
        from .face_match import FACE_THRESHOLD, best_match, score_against
        now = self._clock()
        if not self.policy_bool("face_login"):
            raise AuthError("El administrador desactivó la entrada con el rostro.")
        wait = self._face_lock_remaining(now)
        if wait > 0:
            raise AccountLocked(wait)
        thr = FACE_THRESHOLD if threshold is None else threshold
        cands = self._face_candidates()
        if username:
            refusal = self._face_refusal(username)
            if refusal:
                raise AuthError(refusal)
        elif not cands:
            raise AuthError("Nadie puede entrar con el rostro todavía. Entra con tu contraseña.")
        match = None
        try:
            if username:
                u = normalize_username(username)
                if u in cands and score_against(vector, cands[u]) >= thr:
                    match = u
            else:
                match, best, second = best_match(vector, cands, thr)
                if match is None and best >= thr and second >= thr:
                    # La misma cara está registrada en dos cuentas (pasa en equipos que prueban la app): no es un ataque,
                    # así que no cuenta como intento fallido; se pide el usuario para decidir.
                    raise AuthError("Tu rostro coincide con más de una cuenta. Escribe tu usuario y vuelve a intentarlo.")
        except ValueError:
            match = None
        if match is None:
            fails = int(self.db.get_pref("face:fails", "0")) + 1
            self.db.set_pref("face:fails", str(fails))
            if fails >= MAX_FACE_FAILURES:
                lock = min(MAX_LOCK_S, BASE_LOCK_S * (2 ** (fails - MAX_FACE_FAILURES)))
                self.db.set_pref("face:until", str(now + lock))
            self._audit("anonimo", "rostro_no_reconocido", (username or "")[:32])
            if fails >= MAX_FACE_FAILURES:
                raise AccountLocked(float(self.db.get_pref("face:until")) - now)
            raise AuthError("No se reconoció el rostro. Prueba de nuevo o entra con tu contraseña.")
        self.db.set_pref("face:fails", "0")
        self.db.set_pref("face:until", "0")
        self.db.user_update(match, last_login=now)
        self._audit(match, "acceso_correcto", match, "rostro")
        return _account(self.db.user_get(match))


class SessionManager:
    """Sesiones en memoria para el servidor web: token aleatorio con caducidad. No se guardan en disco."""

    def __init__(self, ttl_s: float = 12 * 3600, clock: Callable[[], float] = time.time):
        self.ttl_s = ttl_s
        self._clock = clock
        self._sessions: dict = {}

    def open(self, username: str) -> str:
        token = secrets.token_urlsafe(32)
        self._sessions[token] = (username, self._clock() + self.ttl_s)
        return token

    def user_for(self, token: Optional[str]) -> Optional[str]:
        if not token:
            return None
        entry = self._sessions.get(token)
        if entry is None:
            return None
        username, expires = entry
        if expires < self._clock():
            self._sessions.pop(token, None)
            return None
        return username

    def close(self, token: Optional[str]) -> None:
        self._sessions.pop(token or "", None)

    def close_user(self, username: str) -> int:
        """Cierra todas las sesiones de una cuenta (al desactivarla, borrarla o cambiarle la contraseña o el rol)."""
        tokens = [t for t, (u, _) in list(self._sessions.items()) if u == username]
        for t in tokens:
            self._sessions.pop(t, None)
        return len(tokens)

    def close_all(self) -> None:
        self._sessions.clear()
