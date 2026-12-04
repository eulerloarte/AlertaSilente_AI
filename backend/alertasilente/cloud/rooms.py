"""Adaptador PostgreSQL para la lógica existente de salas, con estado compartido."""
from __future__ import annotations

import json
import random
import re
import threading
import time
from collections import deque

from backend.alertasilente.rooms import Rooms

TABLES = ("circle", "circle_member", "circle_msg", "ticket_desk", "ticket", "social_profile", "room_invite", "social_friend", "users")


class Row(dict):
    def __getitem__(self, key):
        return list(self.values())[key] if isinstance(key, int) else super().__getitem__(key)


class Cursor:
    def __init__(self, cursor, lastrowid=None):
        self.cursor, self.lastrowid = cursor, lastrowid
        self.rowcount = cursor.rowcount
    def fetchone(self):
        row = self.cursor.fetchone()
        return Row(row) if row is not None else None
    def __iter__(self):
        return (Row(row) for row in self.cursor)


class Compat:
    """Convierte el subconjunto SQL fijo de Rooms; los valores siempre van parametrizados."""
    def __init__(self, conn):
        self.conn = conn
    def execute(self, statement, params=()):
        statement = statement.replace("(user=? OR ?)", '(user=? OR ? <> 0)')
        replace = re.match(r"\s*INSERT OR REPLACE INTO\s+(\w+)", statement, re.I)
        ignore = bool(re.match(r"\s*INSERT OR IGNORE INTO", statement, re.I))
        statement = re.sub(r"\bINSERT OR (?:REPLACE|IGNORE) INTO\b", "INSERT INTO", statement, flags=re.I)
        statement = re.sub(r"\buser\b", '"user"', statement, flags=re.I)
        for table in sorted(TABLES, key=len, reverse=True):
            statement = re.sub(r"\b(FROM|JOIN|INTO|UPDATE)\s+" + table + r"\b", r"\1 alertasilente." + table, statement, flags=re.I)
        statement = statement.replace("?", "%s")
        if ignore:
            statement += " ON CONFLICT DO NOTHING"
        if replace:
            clauses = {
                "social_profile": ' ON CONFLICT ("user") DO UPDATE SET avatar=excluded.avatar,color=excluded.color',
                "room_invite": " ON CONFLICT (room,target) DO UPDATE SET sender=excluded.sender",
                "ticket": ' ON CONFLICT (desk,"user") DO UPDATE SET number=excluded.number,state=excluded.state,place=excluded.place,ts=excluded.ts',
            }
            statement += clauses[replace.group(1).lower()]
        message_insert = bool(re.match(r"\s*INSERT INTO alertasilente\.circle_msg\b", statement, re.I))
        if message_insert:
            statement += " RETURNING id"
        cursor = self.conn.execute(statement, params)
        return Cursor(cursor, cursor.fetchone()["id"] if message_insert else None)


def run(conn, user, data):
    """Serializa las operaciones que asignan códigos o turnos entre instancias."""
    if data.get("op") == "desks":
        return Rooms.desks(Compat(conn), user, time.time())
    conn.execute("SELECT pg_advisory_xact_lock(1396852051)")
    service = Rooms.__new__(Rooms)
    service._rng = random.SystemRandom()
    service._mem = threading.Lock()
    service._hands, service._fails = {}, {}
    room = data.get("room") if isinstance(data.get("room"), str) else ""
    if room:
        hands = conn.execute("SELECT username FROM alertasilente.room_hands WHERE room=%s ORDER BY position", (room,)).fetchall()
        service._hands[room] = [row["username"] for row in hands]
    before_hands = list(service._hands.get(room, []))
    now = time.time()
    failures = conn.execute("SELECT ts FROM alertasilente.room_failures WHERE username=%s AND ts>%s ORDER BY ts", (user, now - 60)).fetchall()
    service._fails[user] = deque(row["ts"] for row in failures)
    before_failures = len(service._fails[user])
    try:
        result = service._run(Compat(conn), user, data)
    except ValueError:
        if len(service._fails[user]) > before_failures and data.get("op") in ("joinCode", "deskCode"):
            conn.execute("DELETE FROM alertasilente.room_failures WHERE username=%s", (user,))
            for ts in service._fails[user]:
                conn.execute("INSERT INTO alertasilente.room_failures(username,ts) VALUES(%s,%s)", (user, ts))
            conn.commit()
        raise
    after_hands = service._hands.get(room, [])
    if room and before_hands != after_hands:
        conn.execute("DELETE FROM alertasilente.room_hands WHERE room=%s", (room,))
        for username in after_hands:
            conn.execute("INSERT INTO alertasilente.room_hands(room,username) VALUES(%s,%s)", (room, username))
    if data.get("op") == "leave" and room:
        if not conn.execute("SELECT 1 FROM alertasilente.circle WHERE id=%s", (room,)).fetchone():
            conn.execute("DELETE FROM alertasilente.room_hands WHERE room=%s", (room,))
    for event_room, event in result.pop("_events", []):
        conn.execute("INSERT INTO alertasilente.room_events(room,payload,ts) VALUES(%s,%s::jsonb,%s)", (event_room, json.dumps(event, ensure_ascii=False), now))
    # Las notificaciones push de turnos requieren aún el servicio de dispositivos.
    result.pop("notice", None)
    if data.get("op", "list") == "list":
        for group in result.get("rooms", []): group["online"] = []
    conn.commit()
    return result
