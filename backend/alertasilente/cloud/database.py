"""Conexión PostgreSQL; no registra la cadena ni los errores del driver."""
from __future__ import annotations

import os


def database_status() -> str:
    """Comprueba conectividad sin crear tablas ni alterar datos de la aplicación."""
    url = os.environ.get("DATABASE_URL", "").strip()
    if not url:
        return "not_configured"
    try:
        import psycopg
        with psycopg.connect(url, connect_timeout=5) as conn:
            with conn.cursor() as cursor:
                cursor.execute("SELECT 1")
                if cursor.fetchone() != (1,):
                    return "unavailable"
                cursor.execute("SELECT to_regclass('alertasilente.sessions') IS NOT NULL AND to_regclass('alertasilente.room_events') IS NOT NULL")
                if cursor.fetchone() != (True,):
                    return "schema_missing"
        return "connected"
    except Exception:
        # La excepción puede incluir el host o la URL: no exponerla al cliente.
        return "unavailable"
