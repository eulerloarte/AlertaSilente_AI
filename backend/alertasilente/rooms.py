"""Salas presenciales, amigos y turnos de atención. El servidor asigna autor, turno y hora de cada mensaje.

Edición 3 (sin direcciones IP ni códigos largos):
* cada sala y cada punto de atención tiene un **código de 4 dígitos** que caduca a las 12 h sin actividad;
  unirse por código tiene un límite de intentos fallidos por cuenta (5 por minuto) y la persona dueña puede
  «cerrar la puerta» (`locked`) para que nadie más entre;
* **pedir la palabra** (cola de manos levantadas), **ceder la palabra**, modo «por turnos» o «libre»;
* mensajes «decir en voz alta» (`decir`): se publican en el chat y el servidor emite un evento para que el
  dispositivo de quien escribe (y, si se eligió, el altavoz de la PC) lo lea con voz sintética;
* los turnos de atención numeran solos (A-01, A-02…) y la persona responsable llama «al siguiente».

`Rooms.handle` es lógica pura sobre SQLite (se prueba sin red). Los eventos en vivo que debe repartir el
servidor web se devuelven en la clave `_events` como lista de (sala, evento).

Módulos del curso: bases de datos (SQL, migraciones), validación de entradas, estructuras (deque, dict),
concurrencia (cerrojos), seguridad (límite de intentos, permisos por rol en la sala).
"""
import random
import secrets
import threading
import time
from collections import deque

CODE_TTL_S = 12 * 3600          # un código sin actividad deja de servir a las 12 h
MAX_FAILS, FAIL_WINDOW_S = 5, 60.0
SPEAK_LOCK_S = 25               # el turno de micrófono se renueva mientras la persona habla
FLOOR_S = 90                    # tiempo de «palabra cedida» para responder escribiendo
KINDS = ("chat", "voz", "turno", "atención", "respuesta", "decir", "sistema", "micrófono compartido")
AVATARS = ("user", "home", "paw", "sun", "star", "bell", "cat", "heart", "leaf", "music", "smile", "rocket")
COLORS = ("#1F78B4", "#2E8B57", "#8E44AD", "#C0392B", "#D35400", "#16A085", "#B7950B", "#2C3E50", "#AD1457", "#00838F")

SCHEMA = """
CREATE TABLE IF NOT EXISTS circle(id TEXT PRIMARY KEY, name TEXT NOT NULL, owner TEXT NOT NULL, speaker TEXT, until REAL DEFAULT 0);
CREATE TABLE IF NOT EXISTS circle_member(room TEXT, user TEXT, PRIMARY KEY(room,user));
CREATE TABLE IF NOT EXISTS circle_msg(id INTEGER PRIMARY KEY, room TEXT, author TEXT, kind TEXT, body TEXT, ts REAL);
CREATE INDEX IF NOT EXISTS circle_msg_room ON circle_msg(room,id);
CREATE TABLE IF NOT EXISTS ticket_desk(id TEXT PRIMARY KEY,owner TEXT,name TEXT);
CREATE TABLE IF NOT EXISTS ticket(desk TEXT,user TEXT,number TEXT,state TEXT,place TEXT,PRIMARY KEY(desk,user),UNIQUE(desk,number));
CREATE TABLE IF NOT EXISTS social_profile(user TEXT PRIMARY KEY, avatar TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS room_invite(room TEXT,sender TEXT,target TEXT,PRIMARY KEY(room,target));
CREATE TABLE IF NOT EXISTS social_friend(sender TEXT, target TEXT, accepted INTEGER DEFAULT 0, PRIMARY KEY(sender,target));
CREATE TRIGGER IF NOT EXISTS clean_social_user AFTER DELETE ON users BEGIN
 DELETE FROM circle_msg WHERE author=OLD.username OR room IN (SELECT id FROM circle WHERE owner=OLD.username);
 DELETE FROM circle_member WHERE user=OLD.username OR room IN (SELECT id FROM circle WHERE owner=OLD.username);
 DELETE FROM ticket WHERE user=OLD.username OR desk IN (SELECT id FROM ticket_desk WHERE owner=OLD.username);
 DELETE FROM ticket_desk WHERE owner=OLD.username;
 DELETE FROM room_invite WHERE sender=OLD.username OR target=OLD.username OR room IN (SELECT id FROM circle WHERE owner=OLD.username);
 DELETE FROM circle WHERE owner=OLD.username;
 UPDATE circle SET speaker=NULL WHERE speaker=OLD.username;
 DELETE FROM preferences WHERE key='ui:'||OLD.username;
 DELETE FROM social_profile WHERE user=OLD.username;
 DELETE FROM social_friend WHERE sender=OLD.username OR target=OLD.username;
END;
"""

# Columnas agregadas en la edición 3 (las bases de datos anteriores se migran sin perder datos).
MIGRATIONS = (
    ("circle", "code", "TEXT"), ("circle", "mode", "TEXT DEFAULT 'turnos'"), ("circle", "locked", "INTEGER DEFAULT 0"),
    ("circle", "active", "REAL DEFAULT 0"), ("ticket_desk", "code", "TEXT"), ("ticket_desk", "active", "REAL DEFAULT 0"),
    ("ticket_desk", "seq", "INTEGER DEFAULT 0"), ("ticket_desk", "prefix", "TEXT DEFAULT 'A'"),
    ("ticket", "ts", "REAL DEFAULT 0"), ("social_profile", "color", "TEXT"),
)


def field(data, key, limit):
    value = data.get(key)
    if not isinstance(value, str) or not value.strip() or len(value) > limit:
        raise ValueError("Revisa el campo " + key + ".")
    return value.strip()


def color_for(user: str) -> str:
    """Color estable por persona (mismo cálculo en rooms.js) cuando no eligió uno."""
    h = 0
    for ch in user:
        h = (h * 31 + ord(ch)) & 0xFFFFFFFF
    return COLORS[h % len(COLORS)]


def valid_code(code) -> bool:
    return isinstance(code, str) and len(code) == 4 and code.isdigit()


def invitation_code(con, room, user, now):
    row = con.execute("""SELECT c.code,c.locked,c.active FROM circle c JOIN circle_member m ON m.room=c.id
                         WHERE c.id=? AND m.user=?""", (room, user)).fetchone()
    if row is None:
        raise PermissionError("Sala no disponible.")
    if row["locked"] or not valid_code(row["code"]) or (row["active"] or 0) <= now - CODE_TTL_S:
        raise ValueError("La sala no tiene un código de acceso disponible.")
    return row["code"]


class Rooms:
    def __init__(self, db, rng=None):
        self.db = db
        self._rng = rng or random.SystemRandom()
        self._fails: dict = {}            # usuario -> deque de instantes de intentos fallidos
        self._hands: dict = {}            # sala -> lista ordenada de personas que pidieron la palabra
        self._mem = threading.Lock()
        with db._lock, db._conn:
            db._conn.executescript(SCHEMA)
            for table, col, decl in MIGRATIONS:
                cols = {r[1] for r in db._conn.execute(f"PRAGMA table_info({table})")}
                if col not in cols:
                    db._conn.execute(f"ALTER TABLE {table} ADD COLUMN {col} {decl}")
            db._conn.execute("CREATE INDEX IF NOT EXISTS circle_code ON circle(code)")
            db._conn.execute("CREATE INDEX IF NOT EXISTS desk_code ON ticket_desk(code)")

    # ------------------------------------------------------------------ utilidades
    def handle(self, user, data):
        db = self.db
        with db._lock, db._conn:
            return self._run(db._conn, user, data)

    def invitation_code(self, room, user):
        with self.db._lock, self.db._conn:
            return invitation_code(self.db._conn, room, user, time.time())

    def hands(self, room) -> list:
        with self._mem:
            return list(self._hands.get(room, []))

    def _new_code(self, con, table, now) -> str:
        for _ in range(200):
            code = f"{self._rng.randint(1000, 9999)}"
            if not con.execute(f"SELECT 1 FROM {table} WHERE code=? AND active>?", (code, now - CODE_TTL_S)).fetchone():
                return code
        raise ValueError("No hay códigos libres. Cierra alguna sala antigua.")

    def _check_fails(self, user, now):
        with self._mem:
            q = self._fails.setdefault(user, deque())
            while q and now - q[0] > FAIL_WINDOW_S:
                q.popleft()
            if len(q) >= MAX_FAILS:
                raise ValueError("Demasiados códigos incorrectos. Espera un minuto e inténtalo de nuevo.")

    def _fail(self, user, now, message):
        with self._mem:
            self._fails.setdefault(user, deque()).append(now)
        raise ValueError(message)

    @staticmethod
    def _profile(con, user):
        row = con.execute("SELECT avatar,color FROM social_profile WHERE user=?", (user,)).fetchone()
        avatar, color = (row[0], row[1]) if row else (None, None)
        return {"user": user, **Rooms._profile_style(user, avatar, color)}

    @staticmethod
    def _profile_style(user, avatar, color):
        return {"avatar": avatar if avatar in AVATARS else "user",
                "color": color if color in COLORS else color_for(user)}

    def _post(self, con, room, author, kind, body, now):
        cur = con.execute("INSERT INTO circle_msg(room,author,kind,body,ts) VALUES(?,?,?,?,?)",
                          (room, author, kind, body, now))
        con.execute("UPDATE circle SET active=? WHERE id=?", (now, room))
        msg = {"id": cur.lastrowid, "author": author, "kind": kind, "body": body, "ts": now}
        msg.update({k: v for k, v in self._profile(con, author).items() if k != "user"})
        return msg

    # ------------------------------------------------------------------ operaciones
    def _run(self, con, user, data):
        op = data.get("op", "list")
        now = time.time()
        if op in ("desks", "newDesk", "deskCode", "ticket", "call", "callNext", "here", "repeat", "closeDesk"):
            return self._desk_op(con, user, op, data, now)
        if op == "list":
            groups = con.execute("""SELECT id,name,owner,code,mode,locked,active FROM circle JOIN circle_member m ON m.room=id
                                    WHERE m.user=? ORDER BY active DESC, name""", (user,))
            rooms = []
            for g in groups:
                d = dict(g)
                d["members"] = [self._profile(con, r[0]) for r in
                                con.execute("SELECT user FROM circle_member WHERE room=? ORDER BY user", (g["id"],))]
                d["code"] = d["code"] if d["code"] and (d["active"] or 0) > now - CODE_TTL_S else None
                rooms.append(d)
            friends = [dict(r) for r in con.execute("SELECT sender,target,accepted FROM social_friend WHERE sender=? OR target=?", (user, user))]
            invitations = con.execute("SELECT i.room,i.sender,c.name FROM room_invite i JOIN circle c ON c.id=i.room WHERE i.target=?", (user,))
            people = [self._profile(con, r[0]) for r in
                      con.execute("SELECT username FROM users WHERE active=1 AND username<>? ORDER BY username LIMIT 200", (user,))]
            me = self._profile(con, user)
            return {"invites": list(map(dict, invitations)), "rooms": rooms, "friends": friends, "people": people,
                    "avatar": me["avatar"], "color": me["color"], "avatars": list(AVATARS), "colors": list(COLORS)}
        if op == "avatar":
            avatar = field(data, "avatar", 12)
            color = data.get("color") or color_for(user)
            if avatar not in AVATARS or color not in COLORS:
                raise ValueError("Elige un avatar y un color de la lista.")
            con.execute("INSERT OR REPLACE INTO social_profile(user,avatar,color) VALUES(?,?,?)", (user, avatar, color))
            return {"ok": True}
        if op in ("friend", "accept", "removeFriend"):
            target = field(data, "user", 32).casefold()
            if target == user or not con.execute("SELECT 1 FROM users WHERE username=? AND active=1", (target,)).fetchone():
                raise ValueError("Cuenta no disponible.")
            if op == "accept":
                con.execute("UPDATE social_friend SET accepted=1 WHERE sender=? AND target=?", (target, user))
            elif op == "removeFriend":
                con.execute("DELETE FROM social_friend WHERE (sender=? AND target=?) OR (sender=? AND target=?)", (user, target, target, user))
            else:
                if con.execute("SELECT 1 FROM social_friend WHERE sender=? AND target=?", (target, user)).fetchone():
                    con.execute("UPDATE social_friend SET accepted=1 WHERE sender=? AND target=?", (target, user))  # solicitud cruzada: amistad
                else:
                    con.execute("INSERT OR IGNORE INTO social_friend(sender,target) VALUES(?,?)", (user, target))
            return {"ok": True}
        if op == "create":
            name = data.get("name")
            name = name.strip()[:64] if isinstance(name, str) and name.strip() else f"Sala de {user}"
            code = secrets.token_urlsafe(12)
            short = self._new_code(con, "circle", now)
            mode = data.get("mode") if data.get("mode") in ("turnos", "libre") else "turnos"
            con.execute("INSERT INTO circle(id,name,owner,code,mode,locked,active) VALUES(?,?,?,?,?,0,?)",
                        (code, name, user, short, mode, now))
            con.execute("INSERT INTO circle_member VALUES(?,?)", (code, user))
            self._post(con, code, user, "sistema", f"{user} creó la sala. Código para entrar: {short}", now)
            return {"id": code, "code": short, "name": name}
        if op == "joinCode":
            self._check_fails(user, now)
            short = str(data.get("code", "")).strip()
            if not valid_code(short):
                self._fail(user, now, "El código tiene 4 números.")
            row = con.execute("SELECT id,locked FROM circle WHERE code=? AND active>?", (short, now - CODE_TTL_S)).fetchone()
            if not row:
                self._fail(user, now, "No hay ninguna sala abierta con ese código.")
            member = con.execute("SELECT 1 FROM circle_member WHERE room=? AND user=?", (row["id"], user)).fetchone()
            if row["locked"] and not member:
                raise ValueError("La sala está cerrada: pide a quien la creó que abra la puerta.")
            return self._join(con, row["id"], user, now)
        code = field(data, "room", 64)
        group = con.execute("SELECT * FROM circle WHERE id=?", (code,)).fetchone()
        if not group:
            raise ValueError("Código de sala desconocido.")
        member = con.execute("SELECT 1 FROM circle_member WHERE room=? AND user=?", (code, user)).fetchone()
        if op == "join":
            invited = con.execute("SELECT 1 FROM room_invite WHERE room=? AND target=?", (code, user)).fetchone()
            if group["locked"] and not member and not invited:
                raise ValueError("La sala está cerrada: pide una invitación.")
            return self._join(con, code, user, now)
        if not member:
            raise ValueError("Necesitas una invitación.")
        speaker = group["speaker"] if (group["until"] or 0) > now else None
        owner = group["owner"] == user
        mode = group["mode"] or "turnos"
        if op == "invite":
            target = field(data, "user", 32).casefold()
            if not con.execute("SELECT 1 FROM social_friend WHERE accepted=1 AND ((sender=? AND target=?) OR (sender=? AND target=?))",
                               (user, target, target, user)).fetchone():
                raise ValueError("Se requiere una amistad confirmada.")
            con.execute("INSERT OR REPLACE INTO room_invite VALUES(?,?,?)", (code, user, target))
            return {"ok": True}
        if op == "read":
            after = data.get("after") if isinstance(data.get("after"), int) else 0
            rows = con.execute("""SELECT recent.*, p.avatar, p.color
                                  FROM (SELECT id,author,body,kind,ts FROM circle_msg
                                        WHERE room=? AND id>? ORDER BY id DESC LIMIT 150) recent
                                  LEFT JOIN social_profile p ON p.user=recent.author ORDER BY recent.id""", (code, after))
            messages = []
            for r in rows:
                m = dict(r)
                m.update(self._profile_style(m["author"], m["avatar"], m["color"]))
                messages.append(m)
            members = [{"user": r["user"], **self._profile_style(r["user"], r["avatar"], r["color"])}
                       for r in con.execute("""SELECT m.user,p.avatar,p.color FROM circle_member m
                                               LEFT JOIN social_profile p ON p.user=m.user
                                               WHERE m.room=? ORDER BY m.user""", (code,))]
            short = group["code"] if group["code"] and (group["active"] or 0) > now - CODE_TTL_S else None
            return {"name": group["name"], "owner": group["owner"], "code": short, "mode": mode,
                    "locked": bool(group["locked"]), "messages": messages, "speaker": speaker,
                    "until": group["until"] if speaker else 0, "members": members, "hands": self.hands(code)}
        events = []
        result = {"ok": True}
        if op == "take":
            if mode == "turnos" and speaker and speaker != user:
                raise ValueError("Ahora habla " + speaker + ". Pide la palabra y espera tu turno.")
            con.execute("UPDATE circle SET speaker=?,until=?,active=? WHERE id=?", (user, now + SPEAK_LOCK_S, now, code))
            self._lower(code, user)
            events.append({"type": "state"})
        elif op == "release":
            con.execute("UPDATE circle SET speaker=NULL WHERE id=? AND speaker=?", (code, user))
            events.append({"type": "state"})
        elif op == "raise":
            with self._mem:
                queue = self._hands.setdefault(code, [])
                if user not in queue:
                    queue.append(user)
                position = queue.index(user) + 1
            msg = self._post(con, code, user, "turno", "Pide la palabra", now)
            events += [{"type": "message", "message": msg},
                       {"type": "attention", "user": user, "position": position,
                        "say": f"Atención, {user} quiere hablar."},
                       {"type": "state"}]
            result["position"] = position
        elif op == "lower":
            target = data.get("user") or user
            if target != user and not owner and speaker != user:
                raise ValueError("Solo quien creó la sala o quien tiene la palabra puede bajar otras manos.")
            self._lower(code, target)
            events.append({"type": "state"})
        elif op == "giveFloor":
            target = field(data, "user", 32).casefold()
            if not (owner or speaker in (None, user) or user == target):
                raise ValueError("Solo quien tiene la palabra o quien creó la sala puede cederla.")
            if not con.execute("SELECT 1 FROM circle_member WHERE room=? AND user=?", (code, target)).fetchone():
                raise ValueError("Esa persona no está en la sala.")
            self._lower(code, target)
            con.execute("UPDATE circle SET speaker=?,until=?,active=? WHERE id=?", (target, now + FLOOR_S, now, code))
            msg = self._post(con, code, user, "sistema", f"{user} cedió la palabra a {target}.", now)
            events += [{"type": "message", "message": msg}, {"type": "floor", "user": target, "by": user,
                                                            "say": f"{target} tiene la palabra."}, {"type": "state"}]
        elif op == "post":
            kind = data.get("kind", "chat")
            if kind not in KINDS or kind == "sistema":
                raise ValueError("Tipo de mensaje desconocido.")
            if kind == "voz" and mode == "turnos" and speaker != user:
                raise ValueError("El turno de voz terminó.")
            body = field(data, "body", 1200)
            msg = self._post(con, code, user, kind, body, now)
            events.append({"type": "message", "message": msg})
            if kind == "decir":
                events.append({"type": "say", "user": user, "text": body, "id": msg["id"],
                               "speaker": data.get("speaker") if data.get("speaker") in ("self", "host", "all") else "self"})
            if kind in ("chat", "respuesta", "decir"):
                self._lower(code, user)              # quien pidió la palabra y ya respondió baja la mano
                events.append({"type": "state"})
            result["id"] = msg["id"]
        elif op == "settings":
            if not owner:
                raise ValueError("Solo quien creó la sala puede cambiar sus ajustes.")
            if data.get("mode") in ("turnos", "libre"):
                con.execute("UPDATE circle SET mode=? WHERE id=?", (data["mode"], code))
            if isinstance(data.get("locked"), bool):
                con.execute("UPDATE circle SET locked=? WHERE id=?", (int(data["locked"]), code))
            if isinstance(data.get("name"), str) and data["name"].strip():
                con.execute("UPDATE circle SET name=? WHERE id=?", (data["name"].strip()[:64], code))
            if data.get("newCode"):
                con.execute("UPDATE circle SET code=?,active=? WHERE id=?", (self._new_code(con, "circle", now), now, code))
            events.append({"type": "state"})
        elif op == "kick":
            target = field(data, "user", 32).casefold()
            if not owner or target == user:
                raise ValueError("Solo quien creó la sala puede retirar a otra persona.")
            con.execute("DELETE FROM circle_member WHERE room=? AND user=?", (code, target))
            self._lower(code, target)
            events += [{"type": "kicked", "user": target}, {"type": "state"}]
        elif op == "leave":
            if owner:
                con.execute("DELETE FROM circle_msg WHERE room=?", (code,))
                con.execute("DELETE FROM circle_member WHERE room=?", (code,))
                con.execute("DELETE FROM room_invite WHERE room=?", (code,))
                con.execute("DELETE FROM circle WHERE id=?", (code,))
                events.append({"type": "closed"})
            else:
                con.execute("DELETE FROM circle_member WHERE room=? AND user=?", (code, user))
                self._lower(code, user)
                events.append({"type": "state"})
        else:
            raise ValueError("Operación desconocida.")
        if events:
            result["_events"] = [(code, e) for e in events]
        return result

    def _join(self, con, code, user, now):
        new = not con.execute("SELECT 1 FROM circle_member WHERE room=? AND user=?", (code, user)).fetchone()
        con.execute("INSERT OR IGNORE INTO circle_member VALUES(?,?)", (code, user))
        con.execute("DELETE FROM room_invite WHERE room=? AND target=?", (code, user))
        result = {"id": code}
        if new:
            msg = self._post(con, code, user, "sistema", f"{user} entró a la sala.", now)
            result["_events"] = [(code, {"type": "message", "message": msg}), (code, {"type": "state"})]
        return result

    def _lower(self, room, user):
        with self._mem:
            queue = self._hands.get(room)
            if queue and user in queue:
                queue.remove(user)

    # ------------------------------------------------------------------ turnos de atención
    @staticmethod
    def desks(con, user, now):
        rows = con.execute("""WITH visible_desks AS (
                SELECT id,name,owner,code,active FROM ticket_desk
                WHERE owner=? OR id IN (SELECT desk FROM ticket WHERE user=?)
            ), waiting AS (
                SELECT t.desk, COUNT(*) AS total FROM ticket t JOIN visible_desks d ON d.id=t.desk
                WHERE t.state='En espera' GROUP BY t.desk
            )
            SELECT d.*,COALESCE(w.total,0) AS waiting,t.number,t.state,t.place,t.user
            FROM visible_desks d LEFT JOIN waiting w ON w.desk=d.id
            LEFT JOIN ticket t ON t.desk=d.id AND (d.owner=? OR t.user=?) ORDER BY d.id,t.ts,t.number""",
                           (user, user, user, user))
        desks = {}
        for row in rows:
            desk = desks.get(row["id"])
            if desk is None:
                mine = row["owner"] == user
                code = row["code"] if mine and (row["active"] or 0) > now - CODE_TTL_S else None
                desk = desks[row["id"]] = {"id": row["id"], "name": row["name"], "owner": row["owner"],
                                           "code": code, "mine": mine, "waiting": row["waiting"], "tickets": []}
            if row["number"] is not None:
                ticket = {key: row[key] for key in ("number", "state", "place")}
                if desk["mine"]:
                    ticket["user"] = row["user"]
                desk["tickets"].append(ticket)
        return {"desks": list(desks.values())}

    def _desk_op(self, con, user, op, data, now):
        if op == "desks":
            return self.desks(con, user, now)
        if op == "newDesk":
            name = data.get("name")
            name = name.strip()[:60] if isinstance(name, str) and name.strip() else f"Atención de {user}"
            prefix = data.get("prefix") if isinstance(data.get("prefix"), str) and data["prefix"].isalpha() and len(data["prefix"]) == 1 else "A"
            ident = secrets.token_urlsafe(8)
            short = self._new_code(con, "ticket_desk", now)
            con.execute("INSERT INTO ticket_desk(id,owner,name,code,active,seq,prefix) VALUES(?,?,?,?,?,0,?)",
                        (ident, user, name, short, now, prefix.upper()))
            return {"id": ident, "code": short, "name": name}
        if op == "deskCode":
            self._check_fails(user, now)
            short = str(data.get("code", "")).strip()
            if not valid_code(short):
                self._fail(user, now, "El código tiene 4 números.")
            row = con.execute("SELECT id,name FROM ticket_desk WHERE code=? AND active>?", (short, now - CODE_TTL_S)).fetchone()
            if not row:
                self._fail(user, now, "No hay ningún punto de atención con ese código.")
            return {"id": row["id"], "name": row["name"]}
        desk = field(data, "desk", 64)
        row = con.execute("SELECT * FROM ticket_desk WHERE id=?", (desk,)).fetchone()
        if not row:
            raise ValueError("Código de lugar desconocido.")
        owner = row["owner"] == user
        if op == "ticket":
            raw = data.get("number")
            if isinstance(raw, str) and raw.strip():
                number = field(data, "number", 24).upper()
                if con.execute("SELECT 1 FROM ticket WHERE desk=? AND number=? AND user<>?", (desk, number, user)).fetchone():
                    raise ValueError("Ese turno ya está asignado.")
            else:                                      # numeración automática: A-01, A-02...
                existing = con.execute("SELECT number FROM ticket WHERE desk=? AND user=?", (desk, user)).fetchone()
                if existing:
                    return {"ok": True, "number": existing[0]}
                prefix = row["prefix"] or "A"
                occupied = {ticket[0] for ticket in con.execute("SELECT number FROM ticket WHERE desk=?", (desk,))}
                seq = (row["seq"] or 0) + 1
                while f"{prefix}-{seq:02d}" in occupied:
                    seq += 1
                number = f"{prefix}-{seq:02d}"
                con.execute("UPDATE ticket_desk SET seq=? WHERE id=?", (seq, desk))
            con.execute("INSERT OR REPLACE INTO ticket(desk,user,number,state,place,ts) VALUES(?,?,?,'En espera','',?)",
                        (desk, user, number, now))
            con.execute("UPDATE ticket_desk SET active=? WHERE id=?", (now, desk))
            return {"ok": True, "number": number}
        if op in ("call", "callNext"):
            if not owner:
                raise ValueError("Solo el responsable puede llamar turnos.")
            place = data.get("place") if isinstance(data.get("place"), str) and data["place"].strip() else "Ventanilla 1"
            place = place.strip()[:64]
            if op == "callNext":
                nxt = con.execute("SELECT number FROM ticket WHERE desk=? AND state='En espera' ORDER BY ts, number LIMIT 1", (desk,)).fetchone()
                if not nxt:
                    raise ValueError("No hay nadie esperando.")
                number = nxt[0]
            else:
                number = field(data, "number", 24).upper()
            cur = con.execute("""UPDATE ticket SET state='Llamado',place=?
                                 WHERE desk=? AND number=? AND state IN ('En espera','Repetir llamado')""", (place, desk, number))
            if not cur.rowcount:
                raise ValueError("Ese turno ya no está pendiente de llamado.")
            con.execute("UPDATE ticket_desk SET active=? WHERE id=?", (now, desk))
            target = con.execute("SELECT user FROM ticket WHERE desk=? AND number=?", (desk, number)).fetchone()[0]
            return {"ok": True, "number": number,
                    "notice": (target, {"key": "ticket", "title": "Turno " + number, "message": "Te llaman: " + place,
                                        "priority": 3, "confidence": 1.0, "icon": "ticket", "color": "#0B5563",
                                        "source": "ticket", "timestamp": int(now * 1000)})}
        if op == "closeDesk":
            if not owner:
                raise ValueError("Solo el responsable puede cerrar el punto de atención.")
            con.execute("DELETE FROM ticket WHERE desk=?", (desk,))
            con.execute("DELETE FROM ticket_desk WHERE id=?", (desk,))
            return {"ok": True}
        new_state = "Ya voy" if op == "here" else "Repetir llamado"
        response = con.execute("UPDATE ticket SET state=? WHERE desk=? AND user=? AND state IN ('Llamado','Repetir llamado',?)",
                               (new_state, desk, user, new_state))
        if not response.rowcount:
            raise ValueError("Este turno todavía no está llamado.")
        return {"ok": True}


class RoomHub:
    """Reparte los eventos de cada sala a las personas conectadas (un `queue.Queue` por conexión SSE)
    y sabe quién está presente. Patrón Observer, sin dependencias de red: se prueba directamente."""

    def __init__(self):
        import queue as _queue
        self._queue_cls = _queue.Queue
        self._subs: dict = {}            # sala -> lista de (usuario, cola)
        self._lock = threading.Lock()

    def subscribe(self, room, user):
        q = self._queue_cls(maxsize=200)
        with self._lock:
            self._subs.setdefault(room, []).append((user, q))
        self.publish(room, {"type": "presence", "online": self.online(room)})
        return q

    def unsubscribe(self, room, q):
        with self._lock:
            subs = self._subs.get(room, [])
            self._subs[room] = [(u, x) for u, x in subs if x is not q]
            if not self._subs[room]:
                del self._subs[room]
        self.publish(room, {"type": "presence", "online": self.online(room)})

    def online(self, room) -> list:
        with self._lock:
            return sorted({u for u, _ in self._subs.get(room, [])})

    def publish(self, room, event, exclude_user=None):
        with self._lock:
            subs = list(self._subs.get(room, []))
        for user, q in subs:
            if exclude_user and user == exclude_user:
                continue
            try:
                q.put_nowait(event)
            except Exception:
                pass
