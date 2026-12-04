"""Edición 4 · A14 adaptación al hogar + exportar/importar historial (sin audio)."""
import json
import urllib.request

import numpy as np
import pytest

from alertasilente.adaptation import (HABIT_STEP, STEP_FALSE, STEP_OK, compute_offsets, explain, is_protected)
from alertasilente.alert_engine import AlertEngine
from alertasilente.app import Services
from alertasilente.config import MAX_THRESHOLD_OFFSET, Settings
from alertasilente.database import Database
from alertasilente.models import Alert, AnalysisResult, Priority

DAY = 86400.0
NOW = 1_800_000_000.0


def fb(key, verdict, days_ago=0.0):
    return {"ts": NOW - days_ago * DAY, "key": key, "verdict": verdict}


def test_false_alarms_raise_threshold_and_confirmations_bring_it_back():
    assert compute_offsets([fb("dog_bark", "falsa")], NOW) == {"dog_bark": STEP_FALSE}
    two = compute_offsets([fb("dog_bark", "falsa"), fb("dog_bark", "falsa"), fb("dog_bark", "ok")], NOW)
    assert two["dog_bark"] == pytest.approx(2 * STEP_FALSE - STEP_OK)
    assert compute_offsets([fb("dog_bark", "falsa"), fb("dog_bark", "ok"), fb("dog_bark", "ok")], NOW) == {}   # nunca negativo
    many = compute_offsets([fb("water", "falsa")] * 30, NOW)
    assert many["water"] == MAX_THRESHOLD_OFFSET                                   # tope +0,15


def test_old_corrections_weigh_less_and_expire():
    recent = compute_offsets([fb("knock", "falsa", 0)], NOW)["knock"]
    old = compute_offsets([fb("knock", "falsa", 14)], NOW)["knock"]
    assert old == pytest.approx(recent / 2, abs=1e-4)                             # vida media de 14 días
    assert compute_offsets([fb("knock", "falsa", 61)], NOW) == {}                 # fuera de la ventana de 60 días


def test_critical_sounds_are_never_desensitized():
    assert is_protected("fire_alarm")
    assert compute_offsets([fb("fire_alarm", "falsa")] * 10, NOW) == {}
    s = Settings(priority_overrides={"baby_cry": 4})                               # la persona lo marcó como crítico
    assert compute_offsets([fb("baby_cry", "falsa")] * 5, NOW, settings=s) == {}
    assert compute_offsets([fb("baby_cry", "falsa")] * 5, NOW) != {}


def test_habitual_sounds_of_the_house_get_a_small_raise():
    events = [{"ts": NOW - i * 3000, "key": "water", "source": "builtin"} for i in range(7 * 30)]   # 30 al día
    assert compute_offsets([], NOW, events) == {"water": HABIT_STEP}
    assert compute_offsets([fb("water", "ok")], NOW, events) == {}               # si se confirma, no es ruido
    sims = [{**e, "source": "simulated"} for e in events]
    assert compute_offsets([], NOW, sims) == {}                                  # las pruebas no cuentan


def test_engine_uses_the_learned_offset_only_for_that_rule():
    s = Settings(threshold_offsets={"doorbell": 0.1})
    eng = AlertEngine(s)
    res = AnalysisResult(["Doorbell", "Knock"], np.array([0.4, 0.3]))
    for t in (0.0, 0.5):
        fired = [a.key for a in eng.process(res, now=t)]
    assert "doorbell" not in fired and "knock" in fired                          # 0,4 < 0,35 + 0,1
    assert Settings.from_json(json.dumps({"threshold_offsets": {"doorbell": 9, "x": True}})).threshold_offsets == {"doorbell": 0.15}
    assert Settings(threshold_offsets={"doorbell": 0.5}).validate()


def test_services_feedback_relearns_and_persists(tmp_path):
    sv = Services(db_path=tmp_path / "a.db", simulate=True, console=False, custom_path=tmp_path / "c.npz")
    try:
        offsets = sv.record_feedback("dog_bark", "falsa", "ana", now=NOW)
        assert offsets == {"dog_bark": STEP_FALSE} and sv.settings.threshold_offsets == offsets
        assert Database(tmp_path / "a.db").load_settings().threshold_offsets == offsets   # guardado en SQLite
        sv.settings.adaptive = False
        assert sv.relearn(NOW) == {} and sv.settings.threshold_offsets == {}
        assert explain({"dog_bark": 0.06})[0]["points"] == 6
    finally:
        sv.close()


def test_export_bundle_has_no_audio_and_import_skips_duplicates():
    db = Database(":memory:")
    for i, key in enumerate(("doorbell", "dog_bark", "doorbell")):
        db.add_event(Alert(key=key, title=key, message="", priority=Priority.HIGH, confidence=0.7, timestamp=NOW + i))
    db.add_feedback("dog_bark", "falsa", NOW + 5, "ana")
    bundle = db.export_bundle(now=NOW)
    text = json.dumps(bundle)
    assert bundle["formato"] == "alertasilente-historial" and len(bundle["eventos"]) == 3 and len(bundle["correcciones"]) == 1
    assert "audio" not in json.dumps(bundle["eventos"]) and "wav" not in text
    other = Database(":memory:")
    assert other.import_bundle(bundle) == {"eventos": 3, "correcciones": 1, "omitidos": 0}
    assert other.import_bundle(bundle)["omitidos"] == 4                          # importar dos veces no duplica
    bad = {**bundle, "eventos": [{"ts": "x"}, {**bundle["eventos"][0], "ts": NOW + 99, "priority": 9}]}
    assert other.import_bundle(bad)["omitidos"] >= 2
    with pytest.raises(ValueError):
        other.import_bundle({"formato": "otra-cosa"})


@pytest.fixture
def served(tmp_path):
    from alertasilente.webserver import AlertaWebServer
    sv = Services(db_path=tmp_path / "s.db", simulate=True, console=False, custom_path=tmp_path / "c.npz")
    sv.accounts.register("admin", "Hola_2026!")
    sv.accounts.register("ana", "Hola_2026!")
    srv = AlertaWebServer(sv, port=0, https=False, cert_dir=tmp_path / "cert")
    url = srv.start()
    yield sv, url
    srv.stop()
    sv.close()


def _client(url, user):
    opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor())
    h = {"Content-Type": "application/json", "X-Requested-With": "AlertaSilente"}

    def call(path, body=None):
        req = urllib.request.Request(url + path, None if body is None else json.dumps(body).encode(), h,
                                     method="GET" if body is None else "POST")
        try:
            with opener.open(req, timeout=10) as r:
                raw = r.read()
                return r.status, (json.loads(raw) if "json" in r.headers.get("Content-Type", "") else raw.decode("utf-8")), r.headers
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read()), e.headers
    assert call("api/login", {"username": user, "password": "Hola_2026!"})[0] == 200
    return call


def test_http_feedback_export_import_and_permissions(served):
    sv, url = served
    sv.simulate_event("dog_bark")
    ana = _client(url, "ana")
    st, body, _ = ana("api/feedback", {"key": "dog_bark", "verdict": "falsa"})
    assert st == 200 and body["offsets"][0]["key"] == "dog_bark" and sv.settings.threshold_offsets["dog_bark"] > 0
    assert ana("api/feedback", {"key": "dog_bark", "verdict": "quizas"})[0] == 422
    st, csv_text, hdr = ana("api/events/export?format=csv")
    assert st == 200 and "attachment" in hdr["Content-Disposition"] and "dog_bark" in csv_text
    st, bundle, _ = ana("api/events/export?format=json")
    assert st == 200 and bundle["correcciones"][0]["verdict"] == "falsa"
    assert ana("api/events/import", bundle)[0] == 403                             # solo administrador o la PC
    admin = _client(url, "admin")
    st, body, _ = admin("api/events/import", bundle)
    assert st == 200 and body["omitidos"] >= 1                                   # ya estaban
    st, body, _ = admin("api/adaptation", {"op": "reset"})
    assert st == 200 and body["offsets"] == [] and sv.settings.threshold_offsets == {}
    assert ana("api/adaptation")[1]["feedback"] == 0
