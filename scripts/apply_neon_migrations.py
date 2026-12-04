"""Aplica migraciones pendientes, de forma transaccional y con conexión directa."""
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts.serve_api import load_local_database_url  # noqa: E402
from scripts.postgres_url import direct_url  # noqa: E402

import psycopg  # noqa: E402


def main():
    load_local_database_url()
    url = direct_url(os.environ.get("DATABASE_URL", ""))
    if not url:
        raise SystemExit("Falta DATABASE_URL.")
    try:
        with psycopg.connect(url, connect_timeout=15) as conn:
            conn.execute("SELECT pg_advisory_xact_lock(1396852050)")
            versions = {r[0] for r in conn.execute("SELECT version FROM alertasilente.schema_migrations")}
            if 1 not in versions:
                raise RuntimeError("Se requiere la migración inicial de SQLite.")
            if 2 not in versions:
                conn.execute((ROOT / "backend/migrations/002_rooms.sql").read_text(encoding="utf-8"))
                print("Migración 2 aplicada.")
            else:
                print("El esquema ya está actualizado.")
    except Exception as exc:
        raise SystemExit(f"No se pudo actualizar el esquema ({type(exc).__name__}); transacción revertida.") from None


if __name__ == "__main__":
    main()
