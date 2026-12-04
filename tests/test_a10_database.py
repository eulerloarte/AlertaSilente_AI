"""A10 · Registro, búsqueda, estadísticas, retención y exportación (SQLite)."""
import csv
import io
import json
import sqlite3

import pytest

from alertasilente.config import Priority, Settings
from alertasilente.database import Database
from alertasilente.models import Alert

BASE = 1_700_000_000.0


def ev(key, title, prio, conf, off=0.0, repeats=1):
    return Alert(key, title, "", Priority(prio), conf, timestamp=BASE + off, repeats=repeats)


@pytest.fixture
def db():
    d = Database()
    for a in [ev("doorbell", "Timbre", 2, 0.8, 0), ev("doorbell", "Timbre", 2, 0.7, 40, repeats=5),
              ev("siren", "Sirena", 3, 0.9, 90), ev("fire_alarm", "Alarma de incendio", 4, 0.5, 3600 * 30),
              ev("dog_bark", "Ladrido", 1, 0.6, 3600 * 31)]:
        d.add_event(a, latency_ms=10.0)
    yield d
    d.close()


def test_settings_persist_and_garbage_falls_back():
    d = Database()
    assert d.load_settings().sensitivity == 0.5
    d.save_settings(Settings(sensitivity=0.9, ntfy_url="https://ntfy.sh/x"))
    assert d.load_settings().ntfy_url == "https://ntfy.sh/x"
    d.set_pref("settings", "{no es json")
    assert d.load_settings().sensitivity == 0.5
    assert d.get_pref("nada", "x") == "x"


def test_add_and_count(db):
    assert db.count_events() == 5 and db.recent_events(2)[0]["title"] == "Ladrido"


def test_search_filters_combine(db):
    assert [e["title"] for e in db.search_events(text="tim")] == ["Timbre", "Timbre"]
    assert {e["title"] for e in db.search_events(min_priority=3)} == {"Sirena", "Alarma de incendio"}
    assert len(db.search_events(since=BASE + 50, until=BASE + 100)) == 1
    assert db.search_events(source="custom") == []
    assert len(db.search_events(limit=2, offset=1)) == 2


def test_search_is_safe_against_sql_injection(db):
    assert db.search_events(text="'; DROP TABLE events; --") == []
    assert db.count_events() == 5


def test_search_validates_limits(db):
    with pytest.raises(ValueError):
        db.search_events(limit=0)
    with pytest.raises(ValueError):
        db.search_events(offset=-1)


def test_stats_group_by_category(db):
    stats = {s["title"]: s for s in db.event_stats()}
    assert stats["Timbre"]["total"] == 2 and stats["Timbre"]["detections"] == 6
    assert stats["Timbre"]["avg_conf"] == pytest.approx(0.75) and stats["Sirena"]["avg_latency"] == 10.0
    assert [s["title"] for s in db.event_stats(since=BASE + 3600)] == ["Alarma de incendio", "Ladrido"]


def test_hourly_histogram_sums_to_total(db):
    h = db.hourly_histogram()
    assert len(h) == 24 and sum(h) == 5


def test_retention_purge(db):
    assert db.purge_older_than(0) == 0
    assert db.purge_older_than(1, now=BASE + 3600 * 31 + 60) == 3
    assert db.count_events() == 2
    assert db.clear_history() == 2 and db.count_events() == 0


def test_export_csv_and_json(db):
    rows = list(csv.DictReader(io.StringIO(db.export("csv"))))
    assert len(rows) == 5 and set(rows[0]) >= {"ts", "title", "priority", "repeats"}
    assert len(json.loads(db.export("json"))) == 5
    with pytest.raises(ValueError):
        db.export("xml")


def test_stores_no_audio_columns():
    cols = {r[1] for r in Database()._conn.execute("PRAGMA table_info(events)")}
    assert not any("audio" in c or "wave" in c or "pcm" in c for c in cols)


def test_migration_adds_repeats_column(tmp_path):
    path = tmp_path / "old.db"
    con = sqlite3.connect(path)
    con.execute("CREATE TABLE events (id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL NOT NULL, key TEXT NOT NULL, "
                "title TEXT NOT NULL, priority INTEGER NOT NULL, confidence REAL NOT NULL, source TEXT NOT NULL, "
                "latency_ms REAL)")
    con.execute("INSERT INTO events(ts,key,title,priority,confidence,source) VALUES(1,'a','A',2,.5,'builtin')")
    con.commit(); con.close()
    d = Database(path)
    assert d.recent_events()[0]["repeats"] == 1
    d.add_event(ev("x", "X", 2, .5, repeats=3))
    assert d.recent_events()[0]["repeats"] == 3
    d.close()


def test_file_database_persists_between_sessions(tmp_path):
    d = Database(tmp_path / "sub" / "a.db")
    d.add_event(ev("siren", "Sirena", 3, 0.9))
    d.close()
    d2 = Database(tmp_path / "sub" / "a.db")
    assert d2.count_events() == 1
    d2.close()
