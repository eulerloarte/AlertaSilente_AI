"""Copia verificable de SQLite a un esquema nuevo de PostgreSQL; nunca sobrescribe datos."""
from __future__ import annotations

import argparse
import os
import sqlite3
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

import psycopg
from psycopg import sql

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts.serve_api import load_local_database_url  # noqa: E402
from scripts.postgres_url import direct_url  # noqa: E402

TABLES = ("preferences", "users", "events", "audit", "feedback", "circle", "circle_member", "circle_msg", "ticket_desk", "ticket", "social_profile", "room_invite", "social_friend", "room_voice", "linked_device", "delivery", "receipt")
IDENTITIES = ("events", "audit", "feedback", "circle_msg", "delivery")


def snapshot(source: Path) -> Path:
    target = source.parent / "respaldos" / ("antes-neon-" + datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ") + ".db")
    target.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(source.as_uri() + "?mode=ro", uri=True) as original, sqlite3.connect(target) as dest:
        original.backup(dest)
        if dest.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
            raise RuntimeError("El respaldo SQLite no pasó la comprobación de integridad.")
    return target


def migrate(source: Path, url: str, apply: bool) -> dict:
    backup = snapshot(source)
    direct = direct_url(url)
    counts = {}
    with sqlite3.connect(backup.as_uri() + "?mode=ro", uri=True) as source_db:
        with psycopg.connect(direct, connect_timeout=15) as target:
            exists = target.execute("SELECT EXISTS (SELECT 1 FROM information_schema.schemata WHERE schema_name='alertasilente')").fetchone()[0]
            if exists:
                raise RuntimeError("El esquema alertasilente ya existe; no se sobrescribirá ni se mezclará información.")
            target.execute((ROOT / "backend/migrations/001_postgres.sql").read_text(encoding="utf-8"))
            for table in TABLES:
                columns = [row[1] for row in source_db.execute(f'PRAGMA table_info("{table}")')]
                if not columns:
                    raise RuntimeError(f"No se encontró la tabla de origen {table}.")
                statement = sql.SQL("INSERT INTO {}.{} ({}) VALUES ({})").format(
                    sql.Identifier("alertasilente"), sql.Identifier(table),
                    sql.SQL(",").join(map(sql.Identifier, columns)), sql.SQL(",").join(sql.Placeholder() for _ in columns))
                rows = source_db.execute(f'SELECT * FROM "{table}"').fetchall()
                with target.cursor() as cur:
                    cur.executemany(statement, rows)
                count = target.execute(sql.SQL("SELECT count(*) FROM {}.{}").format(sql.Identifier("alertasilente"), sql.Identifier(table))).fetchone()[0]
                if count != len(rows):
                    raise RuntimeError(f"No coinciden los conteos de {table}.")
                copied = target.execute(sql.SQL("SELECT {} FROM {}.{}").format(
                    sql.SQL(",").join(map(sql.Identifier, columns)), sql.Identifier("alertasilente"), sql.Identifier(table))).fetchall()
                if Counter(rows) != Counter(copied):
                    raise RuntimeError(f"No coinciden los datos de {table}.")
                counts[table] = count
            for table in IDENTITIES:
                target.execute(sql.SQL("SELECT setval(pg_get_serial_sequence(%s, 'id'), COALESCE((SELECT MAX(id) FROM {}.{}), 1), EXISTS (SELECT 1 FROM {}.{}))").format(
                    sql.Identifier("alertasilente"), sql.Identifier(table), sql.Identifier("alertasilente"), sql.Identifier(table)), ("alertasilente." + table,))
            if apply:
                target.commit()
            else:
                target.rollback()
    print("Respaldo local:", backup.relative_to(ROOT))
    return counts


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--apply", action="store_true", help="Confirma la transacción; sin este argumento se revierte.")
    parser.add_argument("--source", type=Path, default=ROOT / "backend/data/alertasilente.db")
    args = parser.parse_args()
    load_local_database_url()
    url = os.environ.get("DATABASE_URL")
    if not url or not args.source.is_file():
        raise SystemExit("Falta DATABASE_URL o la base SQLite de origen.")
    try:
        counts = migrate(args.source.resolve(), url, args.apply)
    except Exception as exc:
        # Evita imprimir URLs y credenciales en los errores del driver.
        raise SystemExit(f"No se completó la migración ({type(exc).__name__}). La transacción se revirtió.") from None
    print("Migración aplicada." if args.apply else "Ensayo completado y revertido.")
    for name, count in counts.items():
        print(f"{name}: {count}")


if __name__ == "__main__":
    main()
