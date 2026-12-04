"""Contrato HTTP de la función serverless, sin archivos persistentes ni servicios externos."""
import json
import sqlite3
import threading
import time
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer

import pytest

from api.index import handler
from backend.alertasilente.cloud import shared


@pytest.fixture
def api_server():
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    worker = threading.Thread(target=server.serve_forever, daemon=True)
    worker.start()
    yield f"http://127.0.0.1:{server.server_port}"
    server.shutdown()
    server.server_close()
    worker.join(timeout=2)


def request(base, path, body=None, headers=None, method=None):
    data = json.dumps(body).encode() if body is not None else None
    request_headers = {"Content-Type": "application/json", **(headers or {})}
    req = urllib.request.Request(base + path, data=data, headers=request_headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=5) as res:
            return res.status, res.headers, res.read()
    except urllib.error.HTTPError as exc:
        return exc.code, exc.headers, exc.read()


def test_health_and_unavailable_shared_state(api_server, monkeypatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    status, headers, body = request(api_server, "/api/health")
    assert status == 200 and json.loads(body)["sharedPersistence"] is False
    assert request(api_server, "/api?_endpoint=health")[0] == 200
    assert "no-store" in headers["Cache-Control"]
    for path in ("/api/hello", "/api?_endpoint=hello", "/api/room-stream?room=x", "/api/admin/users", "/api/room-qr?room=x"):
        status, _, body = request(api_server, path)
        assert status == 503 and json.loads(body)["code"] == "PERSISTENCE_REQUIRED"
    assert request(api_server, "/api/no-existe")[0] == 404
    status, _, body = request(api_server, "/api/host/status")
    assert status == 503 and json.loads(body)["code"] == "HOST_ONLY"
    for _ in range(5):
        status, _, body = request(api_server, "/api/login", {"username": "a", "password": "b"})
        assert status == 503 and json.loads(body)["code"] == "PERSISTENCE_REQUIRED"


def test_shared_admin_users_returns_only_public_data(api_server, monkeypatch):
    class ReadConnection:
        def execute(self, sql, params=()):
            return db.execute(sql.replace("%s", "?"), params)

        def __enter__(self):
            return self

        def __exit__(self, *_):
            pass

    def get(path, token=None):
        headers = {"Cookie": f"as_session={token}"} if token else {}
        status, _, body = request(api_server, path, headers=headers)
        return status, json.loads(body)

    monkeypatch.setenv("DATABASE_URL", "configured")
    db = sqlite3.connect(":memory:", check_same_thread=False)
    try:
        db.row_factory = sqlite3.Row
        db.executescript("""
            ATTACH DATABASE ':memory:' AS alertasilente;
            CREATE TABLE alertasilente.preferences (key TEXT, value TEXT);
            CREATE TABLE alertasilente.users (
                username TEXT, role TEXT, active INTEGER, must_change INTEGER, created REAL,
                last_login REAL, pw_hash TEXT, face TEXT
            );
            CREATE TABLE alertasilente.sessions (token_hash TEXT, username TEXT, expires REAL);
            INSERT INTO alertasilente.users VALUES
                ('zoe', 'user', 0, 0, 1, NULL, 'hash', 'template'),
                ('ana', 'admin', 1, 0, 2, 5, 'hash', 'template'),
                ('bruno', 'user', 1, 0, 3, NULL, 'hash', 'template'),
                ('carmen', 'admin', 1, 1, 4, NULL, 'hash', 'template');
        """)
        db.executemany("INSERT INTO alertasilente.sessions VALUES (?, ?, ?)", [
            (shared.token_hash(username), username, time.time() + 60)
            for username in ("ana", "bruno", "carmen", "zoe")
        ])
        monkeypatch.setattr(shared, "connect", ReadConnection)

        assert get("/api/hello")[1]["adminUsers"] is True
        path = "/api/admin/users"
        assert get(path)[0] == 401
        assert get(path, "zoe")[0] == 401
        assert get(path, "bruno")[0] == 403
        status, body = get(path, "carmen")
        assert status == 403 and body["mustChange"] is True
        status, body = get(path, "ana")
        assert status == 200
        assert [user["username"] for user in body["users"]] == ["ana", "bruno", "carmen", "zoe"]
        assert body["users"][0] == {"username": "ana", "role": "admin", "active": True, "hasFace": False,
                                    "mustChange": False, "lastLogin": 5, "created": 2}
        assert body["users"][-1]["active"] is False
    finally:
        db.close()


def test_wer_reuses_domain_logic_and_supports_sse(api_server):
    data = {"reference": "hola mundo feliz", "hypothesis": "hola mundo"}
    status, _, body = request(api_server, "/api/algorithms/wer", data)
    result = json.loads(body)
    assert status == 200 and result["distance"] == 1 and result["wer"] == pytest.approx(1 / 3)
    status, headers, body = request(api_server, "/api?_endpoint=algorithms/wer", data,
                                    headers={"Accept": "text/event-stream"})
    assert status == 200 and headers["Content-Type"].startswith("text/event-stream")
    assert headers["X-Accel-Buffering"] == "no" and "no-store" in headers["Cache-Control"]
    assert b"event: progress" in body and b"event: result" in body


def test_algorithm_validation_and_no_state(api_server):
    status, _, body = request(api_server, "/api/algorithms/threshold", {"minConfidence": 0.35, "sensitivity": 0.5})
    assert status == 200 and json.loads(body)["threshold"] == pytest.approx(0.35)
    assert request(api_server, "/api/algorithms/threshold", {"minConfidence": True})[0] == 422
    assert request(api_server, "/api/algorithms/threshold", {"minConfidence": 10 ** 1000})[0] == 422
    assert request(api_server, "/api/algorithms/wer", {"reference": "", "hypothesis": ""})[0] == 422
    assert request(api_server, "/api/algorithms/wer", {"reference": "a " * 201, "hypothesis": "a"})[0] == 422
