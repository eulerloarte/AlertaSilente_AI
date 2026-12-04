"""Mide lecturas de salas contra un esquema temporal en PostgreSQL local."""
from __future__ import annotations

import argparse
import re
import secrets
import statistics
import sys
import time
from pathlib import Path
from urllib.parse import urlsplit

import psycopg
from psycopg import sql
from psycopg.rows import dict_row

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from backend.alertasilente.cloud.rooms import run  # noqa: E402


class MeasuredConnection:
    def __init__(self, conn, schema):
        self.conn = conn
        self.schema = schema
        self.queries = 0

    def execute(self, statement, params=()):
        self.queries += 1
        return self.conn.execute(statement.replace("alertasilente.", self.schema + "."), params)

    def commit(self):
        self.conn.commit()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("database_url", help="URL de un PostgreSQL local de pruebas")
    args = parser.parse_args()
    if urlsplit(args.database_url).hostname not in {"localhost", "127.0.0.1", "::1"}:
        parser.error("Se requiere un PostgreSQL local de pruebas.")

    schema = "alertasilente_bench_" + secrets.token_hex(6)
    users = [f"persona{i}" for i in range(4)]
    with psycopg.connect(args.database_url, row_factory=dict_row) as conn:
        db = MeasuredConnection(conn, schema)
        with conn.transaction():
            for filename in ("001_postgres.sql", "002_rooms.sql"):
                ddl = (ROOT / "backend" / "migrations" / filename).read_text(encoding="utf-8")
                conn.execute(re.sub(r"\balertasilente\b", schema, ddl))
        try:
            for user in users:
                db.execute("INSERT INTO alertasilente.users(username,pw_hash,role,created) VALUES(%s,'','user',1)", (user,))
            room = run(db, users[0], {"op": "create", "name": "Sala de prueba"})
            for user in users[1:]:
                run(db, user, {"op": "joinCode", "code": room["code"]})
            for i in range(120):
                db.execute("INSERT INTO alertasilente.circle_msg(room,author,kind,body,ts) VALUES(%s,%s,'chat',%s,%s)",
                           (room["id"], users[i % len(users)], f"Mensaje {i}", i + 10))
            conn.commit()

            request = {"op": "read", "room": room["id"]}
            for _ in range(5):
                run(db, users[0], request)
            milliseconds, calls = [], []
            for _ in range(30):
                db.queries = 0
                start = time.perf_counter()
                result = run(db, users[0], request)
                milliseconds.append((time.perf_counter() - start) * 1000)
                calls.append(db.queries)
                assert len(result["members"]) == 4 and len(result["messages"]) >= 120
            p95 = statistics.quantiles(milliseconds, n=20, method="inclusive")[-1]
            print(f"30 lecturas | consultas por lectura {min(calls)}–{max(calls)} | "
                  f"p50 {statistics.median(milliseconds):.2f} ms | p95 {p95:.2f} ms")
        finally:
            conn.rollback()
            conn.execute(sql.SQL("DROP SCHEMA {} CASCADE").format(sql.Identifier(schema)))
            conn.commit()


if __name__ == "__main__":
    main()
