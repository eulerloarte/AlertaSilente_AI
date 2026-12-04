"""Edición 3 · salas sin direcciones IP: códigos de 4 dígitos, pedir la palabra, decir en voz alta, turnos
automáticos, migración de la base de datos y el canal en vivo (SSE) del servidor."""
import json
import random
import sqlite3
import threading
import time
import urllib.request

import pytest

from alertasilente.database import Database
from alertasilente.rooms import CODE_TTL_S, MAX_FAILS, RoomHub, Rooms, color_for


@pytest.fixture
def rooms():
    db = Database()
    from alertasilente.accounts import AccountStore
    st = AccountStore(db)
    for u in ("ana", "luis", "rosa"):
        st.create(u, "Sala-Prueba_89")
    r = Rooms(db, rng=random.Random(7))
    yield r
    db.close()


def call(rooms, who, op, **data):
    return rooms.handle(who, {"op": op, **data})


def events(result, kind=None):
    return [e for _, e in result.get("_events", []) if kind is None or e["type"] == kind]


def test_create_gives_four_digit_code_and_join_by_code(rooms):
    r = call(rooms, "ana", "create", name="Almuerzo")
    assert len(r["code"]) == 4 and r["code"].isdigit()
    joined = call(rooms, "luis", "joinCode", code=r["code"])
    assert joined["id"] == r["id"] and events(joined, "message")[0]["message"]["kind"] == "sistema"
    info = call(rooms, "ana", "read", room=r["id"])
    assert {m["user"] for m in info["members"]} == {"ana", "luis"} and info["code"] == r["code"]
    assert call(rooms, "ana", "create")["id"] != r["id"]                     # nombre automático
    assert call(rooms, "ana", "list")["rooms"][0]["members"]


def test_wrong_codes_are_rate_limited(rooms):
    call(rooms, "ana", "create", name="Sala")
    for _ in range(MAX_FAILS):
        with pytest.raises(ValueError, match="(código|4 números)"):
            call(rooms, "luis", "joinCode", code="0000")
    with pytest.raises(ValueError, match="Demasiados"):
        call(rooms, "luis", "joinCode", code="0000")
    with pytest.raises(ValueError, match="4 números"):
        call(rooms, "rosa", "joinCode", code="12a4")


def test_locked_room_and_expired_code(rooms):
    r = call(rooms, "ana", "create", name="Privada")
    call(rooms, "ana", "settings", room=r["id"], locked=True)
    with pytest.raises(ValueError, match="cerrada"):
        call(rooms, "luis", "joinCode", code=r["code"])
    with pytest.raises(ValueError, match="invitación"):                      # quien no entró no puede abrirla
        call(rooms, "luis", "settings", room=r["id"], locked=False)
    call(rooms, "ana", "settings", room=r["id"], locked=False)
    with rooms.db._lock, rooms.db._conn:                                       # 13 h sin actividad
        rooms.db._conn.execute("UPDATE circle SET active=? WHERE id=?", (time.time() - CODE_TTL_S - 3600, r["id"]))
    with pytest.raises(ValueError, match="No hay ninguna sala"):
        call(rooms, "luis", "joinCode", code=r["code"])


def test_raise_hand_queue_attention_and_floor(rooms):
    r = call(rooms, "ana", "create", name="Mesa")
    call(rooms, "luis", "joinCode", code=r["code"])
    call(rooms, "rosa", "joinCode", code=r["code"])
    call(rooms, "luis", "take", room=r["id"])                                 # Luis habla con su micrófono
    raised = call(rooms, "ana", "raise", room=r["id"])
    att = events(raised, "attention")[0]
    assert att["user"] == "ana" and "quiere hablar" in att["say"] and raised["position"] == 1
    assert call(rooms, "rosa", "raise", room=r["id"])["position"] == 2
    assert call(rooms, "ana", "read", room=r["id"])["hands"] == ["ana", "rosa"]
    floor = call(rooms, "luis", "giveFloor", room=r["id"], user="ana")      # quien habla cede la palabra
    assert events(floor, "floor")[0]["user"] == "ana"
    info = call(rooms, "rosa", "read", room=r["id"])
    assert info["speaker"] == "ana" and info["hands"] == ["rosa"]
    with pytest.raises(ValueError, match="cederla"):
        call(rooms, "rosa", "giveFloor", room=r["id"], user="luis")
    call(rooms, "rosa", "post", room=r["id"], kind="chat", body="Listo")      # al responder baja la mano
    assert call(rooms, "ana", "read", room=r["id"])["hands"] == []


def test_say_aloud_event_and_free_mode(rooms):
    r = call(rooms, "ana", "create", name="Libre", mode="libre")
    call(rooms, "luis", "joinCode", code=r["code"])
    said = call(rooms, "ana", "post", room=r["id"], kind="decir", body="Propongo el sábado", speaker="host")
    say = events(said, "say")[0]
    assert say["text"] == "Propongo el sábado" and say["speaker"] == "host" and say["user"] == "ana"
    call(rooms, "ana", "take", room=r["id"])
    call(rooms, "luis", "take", room=r["id"])                                 # modo libre: dos micrófonos a la vez
    call(rooms, "luis", "post", room=r["id"], kind="voz", body="Yo también")
    msgs = call(rooms, "ana", "read", room=r["id"])["messages"]
    assert [m["kind"] for m in msgs][-2:] == ["decir", "voz"] and msgs[-1]["color"] == color_for("luis")
    with pytest.raises(ValueError):
        call(rooms, "ana", "post", room=r["id"], kind="sistema", body="no")


def test_kick_leave_and_close(rooms):
    r = call(rooms, "ana", "create", name="Sala")
    call(rooms, "luis", "joinCode", code=r["code"])
    assert events(call(rooms, "ana", "kick", room=r["id"], user="luis"), "kicked")[0]["user"] == "luis"
    with pytest.raises(ValueError, match="invitación"):
        call(rooms, "luis", "read", room=r["id"])
    assert events(call(rooms, "ana", "leave", room=r["id"]), "closed")
    with pytest.raises(ValueError, match="desconocido"):
        call(rooms, "ana", "read", room=r["id"])


def test_avatar_people_and_friend_requests(rooms):
    d = call(rooms, "ana", "list")
    assert {p["user"] for p in d["people"]} == {"luis", "rosa"} and d["avatar"] == "user"
    call(rooms, "ana", "avatar", avatar="cat", color=d["colors"][2])
    assert call(rooms, "ana", "list")["avatar"] == "cat"
    with pytest.raises(ValueError):
        call(rooms, "ana", "avatar", avatar="nope")
    call(rooms, "ana", "friend", user="luis")
    call(rooms, "luis", "friend", user="ana")                                 # solicitud cruzada = amistad
    assert call(rooms, "ana", "list")["friends"][0]["accepted"] == 1


def test_desk_codes_auto_numbers_and_call_next(rooms):
    desk = call(rooms, "ana", "newDesk", name="Recepción")
    assert len(desk["code"]) == 4
    found = call(rooms, "luis", "deskCode", code=desk["code"])
    assert found["id"] == desk["id"]
    assert call(rooms, "luis", "ticket", desk=desk["id"])["number"] == "A-01"
    assert call(rooms, "luis", "ticket", desk=desk["id"])["number"] == "A-01"   # no duplica
    assert call(rooms, "rosa", "ticket", desk=desk["id"])["number"] == "A-02"
    called = call(rooms, "ana", "callNext", desk=desk["id"], place="Ventanilla 3")
    target, notice = called["notice"]
    assert called["number"] == "A-01" and target == "luis" and "Ventanilla 3" in notice["message"]
    call(rooms, "luis", "here", desk=desk["id"])
    mine = call(rooms, "ana", "desks")["desks"][0]
    assert mine["mine"] and mine["waiting"] == 1 and mine["tickets"][0]["state"] == "Ya voy"
    assert call(rooms, "luis", "desks")["desks"][0]["code"] is None            # el código solo lo ve el responsable
    with pytest.raises(ValueError, match="responsable"):
        call(rooms, "luis", "callNext", desk=desk["id"])


def test_printed_number_does_not_block_queue_and_repeat_is_actionable(rooms):
    desk = call(rooms, "ana", "newDesk")["id"]
    call(rooms, "luis", "ticket", desk=desk, number="A-01")
    assert call(rooms, "rosa", "ticket", desk=desk)["number"] == "A-02"
    with pytest.raises(ValueError, match="no está llamado"):
        call(rooms, "rosa", "here", desk=desk)
    assert call(rooms, "ana", "callNext", desk=desk)["number"] == "A-01"
    call(rooms, "luis", "repeat", desk=desk)
    assert call(rooms, "ana", "desks")["desks"][0]["tickets"][0]["state"] == "Repetir llamado"
    call(rooms, "ana", "call", desk=desk, number="A-01", place="Ventanilla 2")
    visitor = call(rooms, "luis", "desks")["desks"][0]
    assert visitor["tickets"] == [{"number": "A-01", "state": "Llamado", "place": "Ventanilla 2"}]
    call(rooms, "luis", "here", desk=desk)
    with pytest.raises(ValueError, match="pendiente"):
        call(rooms, "ana", "call", desk=desk, number="A-01")


def test_old_database_is_migrated(tmp_path):
    path = tmp_path / "vieja.db"
    con = sqlite3.connect(path)
    con.executescript("""CREATE TABLE circle(id TEXT PRIMARY KEY, name TEXT NOT NULL, owner TEXT NOT NULL, speaker TEXT, until REAL DEFAULT 0);
                         CREATE TABLE ticket_desk(id TEXT PRIMARY KEY,owner TEXT,name TEXT);
                         INSERT INTO circle(id,name,owner) VALUES('x','Vieja','ana');""")
    con.commit(); con.close()
    db = Database(path)
    Rooms(db)
    cols = {r[1] for r in db._conn.execute("PRAGMA table_info(circle)")}
    assert {"code", "mode", "locked", "active"} <= cols
    assert db._conn.execute("SELECT name FROM circle").fetchone()[0] == "Vieja"
    db.close()


def test_room_hub_presence_and_exclusion():
    hub = RoomHub()
    qa, ql = hub.subscribe("s", "ana"), hub.subscribe("s", "luis")
    assert hub.online("s") == ["ana", "luis"]
    hub.publish("s", {"type": "partial", "text": "hola"}, exclude_user="ana")
    seen_l = [ql.get_nowait() for _ in range(ql.qsize())]
    seen_a = [qa.get_nowait() for _ in range(qa.qsize())]
    assert any(e.get("type") == "partial" for e in seen_l) and not any(e.get("type") == "partial" for e in seen_a)
    hub.unsubscribe("s", qa)
    assert hub.online("s") == ["luis"]


# ---------------------------------------------------------------- servidor web
H = {"Content-Type": "application/json", "X-Requested-With": "AlertaSilente"}


def http(url, path, body=None, cookie=None, method=None):
    h = dict(H)
    if cookie:
        h["Cookie"] = cookie
    req = urllib.request.Request(url + path.lstrip("/"), data=json.dumps(body).encode() if body is not None else None,
                                 method=method or ("POST" if body is not None else "GET"), headers=h)
    try:
        with urllib.request.urlopen(req, timeout=5) as r:
            return r.status, json.loads(r.read() or b"{}"), r.headers
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read() or b"{}"), e.headers


@pytest.fixture
def host(tmp_path):
    from alertasilente.app import Services
    from alertasilente.webserver import AlertaWebServer
    sv = Services(db_path=tmp_path / "h.db", simulate=True, console=False, custom_path=tmp_path / "c.npz")
    s = AlertaWebServer(sv, port=0, https=False, cert_dir=tmp_path / "cert", host_mode=True)
    s.start()
    yield s
    s.stop()
    sv.close()


def test_first_admin_is_created_from_the_host_window(host):
    st, hello, _ = http(host.url, "/api/hello")
    assert hello["setup"] and hello["host"]
    st, body, hdr = http(host.url, "/api/register", {"username": "jefa", "password": "Sala-Prueba_89"})
    assert st == 200 and body["role"] == "admin"
    cookie = hdr.get("Set-Cookie").split(";")[0]
    st, status, _ = http(host.url, "/api/host/status", cookie=cookie)
    assert st == 200 and status["simulate"] and status["lan"] is None and "custom" in status


def test_host_endpoints_refuse_non_host_servers(tmp_path):
    from alertasilente.app import Services
    from alertasilente.webserver import AlertaWebServer
    sv = Services(db_path=tmp_path / "n.db", simulate=True, console=False, custom_path=tmp_path / "c.npz")
    sv.accounts.create("ana", "Sala-Prueba_89")
    s = AlertaWebServer(sv, port=0, https=False, cert_dir=tmp_path / "cert")
    s.start()
    try:
        st, body, hdr = http(s.url, "/api/login", {"username": "ana", "password": "Sala-Prueba_89"})
        cookie = hdr.get("Set-Cookie").split(";")[0]
        assert http(s.url, "/api/host/status", cookie=cookie)[0] == 403
        assert http(s.url, "/api/host/monitor", {"on": True}, cookie=cookie)[0] == 403
        st, hello, _ = http(s.url, "/api/hello")
        assert hello["host"] is False
    finally:
        s.stop(); sv.close()


def test_room_stream_delivers_messages_attention_and_presence(host):
    sv = host.sv
    sv.accounts.create("ana", "Sala-Prueba_89"); sv.accounts.create("luis", "Sala-Prueba_89")
    cookies = {}
    for u in ("ana", "luis"):
        _, _, hdr = http(host.url, "/api/login", {"username": u, "password": "Sala-Prueba_89"})
        cookies[u] = hdr.get("Set-Cookie").split(";")[0]
    st, room, _ = http(host.url, "/api/rooms", {"op": "create", "name": "Mesa"}, cookie=cookies["ana"])
    http(host.url, "/api/rooms", {"op": "joinCode", "code": room["code"]}, cookie=cookies["luis"])
    got, ready = [], threading.Event()

    def listen():
        req = urllib.request.Request(host.url + "api/room-stream?room=" + room["id"], headers={"Cookie": cookies["luis"]})
        with urllib.request.urlopen(req, timeout=10) as r:
            ready.set()
            for raw in r:
                line = raw.decode().strip()
                if line.startswith("data:") and json.loads(line[5:]).get("type"):    # el latido `ping` no tiene tipo
                    got.append(json.loads(line[5:]))
                    if any(e.get("type") == "say" for e in got):
                        return
    t = threading.Thread(target=listen, daemon=True); t.start()
    assert ready.wait(5)
    time.sleep(0.3)
    http(host.url, "/api/rooms", {"op": "raise", "room": room["id"]}, cookie=cookies["ana"])
    http(host.url, "/api/room-live", {"room": room["id"], "text": "estoy escribi"}, cookie=cookies["ana"])
    http(host.url, "/api/rooms", {"op": "post", "room": room["id"], "kind": "decir", "body": "Hola a todos"},
         cookie=cookies["ana"])
    t.join(6)
    kinds = [e["type"] for e in got]
    assert "presence" in kinds and "attention" in kinds and "partial" in kinds and "say" in kinds and "state" in kinds
    state = [e for e in got if e["type"] == "state"][-1]
    assert state["code"] == room["code"] and "luis" in state["online"]
    st, _, _ = http(host.url, "/api/room-stream?room=nada", cookie=cookies["luis"])
    assert st == 403
