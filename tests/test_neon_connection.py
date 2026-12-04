"""Comportamiento de diagnóstico y carga local sin exponer credenciales."""
import sys
from types import SimpleNamespace

from backend.alertasilente.cloud.database import database_status
from scripts import serve_api
from scripts.postgres_url import direct_url


def test_database_status_without_configuration(monkeypatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    assert database_status() == "not_configured"


def test_direct_endpoint_does_not_change_credentials():
    url = 'postgresql://user:has-pooler.token@host-pooler.example/db?sslmode=require'
    assert direct_url(url) == 'postgresql://user:has-pooler.token@host.example/db?sslmode=require'


def test_database_failures_do_not_escape(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "postgresql://secret")
    def fail(*args, **kwargs):
        raise RuntimeError("secret")
    monkeypatch.setitem(sys.modules, "psycopg", SimpleNamespace(connect=fail))
    assert database_status() == "unavailable"


def test_local_env_preserves_explicit_environment(tmp_path, monkeypatch):
    monkeypatch.setattr(serve_api, "ROOT", tmp_path)
    (tmp_path / ".env.local").write_text("DATABASE_URL=postgresql://local\n", encoding="utf-8")
    monkeypatch.setenv("DATABASE_URL", "postgresql://explicit")
    serve_api.load_local_database_url()
    assert __import__("os").environ["DATABASE_URL"] == "postgresql://explicit"
    monkeypatch.delenv("DATABASE_URL")
    serve_api.load_local_database_url()
    assert __import__("os").environ["DATABASE_URL"] == "postgresql://local"
