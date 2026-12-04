"""Edición 4 · ruido de fondo (A15), no bloqueo ante ráfagas, red local (IP, certificado, latido), dictado en la PC
y diagnóstico del micrófono."""
import json
import queue
import threading
import time
import urllib.request

import numpy as np
import pytest

from alertasilente.alert_engine import AlertEngine
from alertasilente.ambient import AmbientProfile, protected_labels
from alertasilente.audio_io import BacklogStats, put_latest, windows_from_queue
from alertasilente.config import Settings
from alertasilente.models import AnalysisResult

NAMES = ["Doorbell", "Mechanisms", "Smoke detector, smoke alarm", "Water tap, faucet", "Speech"]


def scores(**kw):
    return np.array([kw.get(n.split(",")[0].replace(" ", "_").lower(), 0.0) for n in NAMES], dtype=np.float32)


# ------------------------------------------------------------------ A15 · perfil del ruido de fondo
def test_constant_noise_is_removed_but_new_sounds_pass():
    amb = AmbientProfile(NAMES, protected_labels(), tau_s=30, warmup_s=5)
    for _ in range(200):                                     # 100 s de una refrigeradora constante
        out = amb.apply_scores(scores(mechanisms=0.4))
    assert out[1] < 0.03                                     # el zumbido ya casi no llega al motor
    out = amb.apply_scores(scores(mechanisms=0.4, doorbell=0.7))
    assert out[0] == pytest.approx(0.7, abs=0.01)            # el timbre nuevo pasa completo


def test_critical_alarm_is_never_filtered():
    amb = AmbientProfile(NAMES, protected_labels(), tau_s=30, warmup_s=5)
    for _ in range(400):                                     # una alarma de humo sonando 200 s seguidos
        out = amb.apply_scores(scores(smoke_detector=0.8))
    assert out[2] == pytest.approx(0.8)


def test_no_subtraction_during_warmup_and_profile_persists_per_place():
    amb = AmbientProfile(NAMES, (), tau_s=30, warmup_s=60)
    for _ in range(100):
        out = amb.apply_scores(scores(water_tap=0.5))
    assert out[3] == pytest.approx(0.5)                      # primer minuto: nada se resta
    for _ in range(30):
        amb.apply_scores(scores(water_tap=0.5))
    saved = json.loads(amb.to_json())
    again = AmbientProfile(NAMES, (), tau_s=30, warmup_s=60, floors=saved)
    assert again.ready and again.apply_scores(scores(water_tap=0.5))[3] < 0.5
    lazy = AmbientProfile(protected=(), floors={"floors": {"Speech": 2.0, "Nada": 0.3}, "windows": 999})
    res = lazy.apply(AnalysisResult(NAMES, scores(speech=0.6)))
    assert res.scores[4] == pytest.approx(0.6)               # valores fuera de rango se ignoran al cargar


def test_running_water_still_alerts_before_the_floor_catches_up():
    """Un sonido largo NUEVO (agua corriendo) se avisa en segundos, aunque luego pase a ser «fondo»."""
    s = Settings(disabled=[])
    eng = AlertEngine(s)
    amb = AmbientProfile(NAMES, protected_labels())
    amb.windows = amb.warmup_windows                          # perfil ya calentado y en silencio
    fired_at = None
    for i in range(20):
        r = amb.apply(AnalysisResult(NAMES, scores(water_tap=0.6)))
        if any(a.key == "water" for a in eng.process(r, now=i * 0.5)):
            fired_at = i * 0.5
            break
    assert fired_at is not None and fired_at <= 1.5


# ------------------------------------------------------------------ cola acotada y control de atraso
def test_full_queue_drops_oldest_not_newest():
    q = queue.Queue(maxsize=3)
    for i in range(5):
        put_latest(q, i)
    assert [q.get_nowait() for _ in range(3)] == [2, 3, 4]


def test_windows_skip_backlog_and_never_block():
    q = queue.Queue(maxsize=200)
    for i in range(150):                                      # 15 s de audio atrasado (equipo muy lento)
        q.put(np.full(1600, i, dtype=np.float32))
    stop, stats = threading.Event(), BacklogStats()
    gen = windows_from_queue(q, 32000, 8000, stop, max_backlog_s=1.0, stats=stats)
    t0 = time.perf_counter()
    first = next(gen)
    assert time.perf_counter() - t0 < 1.0
    assert first[-1] >= 140                                   # analiza lo de AHORA, no lo de hace 15 s
    assert stats.catchups >= 1 and stats.dropped_blocks > 100
    stop.set()


def test_pipeline_with_many_simultaneous_sounds_keeps_latency(tmp_path):
    """Ráfaga: todas las categorías a la vez durante 60 ventanas. El motor responde rápido y ordena por prioridad."""
    from alertasilente.config import DEFAULT_RULES
    labels = sorted({p for r in DEFAULT_RULES.values() for p in r.patterns})
    eng = AlertEngine(Settings(disabled=[]))
    worst = 0.0
    for i in range(60):
        res = AnalysisResult(labels, np.full(len(labels), 0.9, dtype=np.float32))
        t0 = time.perf_counter()
        alerts = eng.process(res, now=i * 0.5)
        worst = max(worst, time.perf_counter() - t0)
        if alerts:
            assert [int(a.priority) for a in alerts] == sorted((int(a.priority) for a in alerts), reverse=True)
    assert worst < 0.05                                       # muy por debajo del presupuesto de 2 s


# ------------------------------------------------------------------ red local
def test_candidate_ips_penalize_virtual_adapters(monkeypatch):
    import alertasilente.webserver as ws

    class FakePsutil:
        @staticmethod
        def net_if_addrs():
            class A:
                def __init__(self, ip):
                    self.family, self.address = ws.socket.AF_INET, ip
            return {"vEthernet (WSL)": [A("172.23.40.135")], "Wi-Fi": [A("192.168.1.20")], "lo": [A("127.0.0.1")],
                    "APIPA": [A("169.254.3.4")]}
    import sys
    monkeypatch.setitem(sys.modules, "psutil", FakePsutil)
    monkeypatch.setattr(ws, "_routed_ip", lambda target: "192.168.1.20")
    monkeypatch.setattr(ws.socket, "getaddrinfo", lambda *a, **k: [])
    ranked = ws.candidate_ips()
    assert [c["ip"] for c in ranked] == ["192.168.1.20", "172.23.40.135"]   # sin loopback ni 169.254
    assert ranked[1]["score"] < 0 and ws.lan_ip() == "192.168.1.20"


def test_certificate_regenerates_when_ip_changes(tmp_path):
    from cryptography import x509
    import alertasilente.webserver as ws
    cert, _ = ws.ensure_certificate(tmp_path, ["192.168.1.20", "10.0.0.5"], ["alertasilente-pc.local"])
    first = cert.read_bytes()
    assert ws.ensure_certificate(tmp_path, "192.168.1.20")[0].read_bytes() == first          # misma red: se reutiliza
    assert ws.ensure_certificate(tmp_path, "10.0.0.5")[0].read_bytes() == first              # IP secundaria incluida
    cert, _ = ws.ensure_certificate(tmp_path, "192.168.50.7")                                 # otra red: se rehace
    assert cert.read_bytes() != first
    san = x509.load_pem_x509_certificate(cert.read_bytes()).extensions.get_extension_for_class(x509.SubjectAlternativeName)
    assert "192.168.50.7" in [str(i) for i in san.value.get_values_for_type(x509.IPAddress)]


def test_copied_data_folder_is_detected(tmp_path, monkeypatch):
    import alertasilente.webserver as ws
    (tmp_path / "cert").mkdir()
    (tmp_path / "cert" / "cert.ip").write_text("172.23.40.135")
    monkeypatch.setattr(ws, "candidate_ips", lambda: [{"ip": "192.168.1.20", "adapter": "Wi-Fi", "score": 4}])
    assert ws.certificate_mismatch(tmp_path / "cert") == "172.23.40.135"
    from alertasilente.doctor import environment_checks
    row = [c for c in environment_checks(tmp_path) if c[0] == "Certificado HTTPS"][0]
    assert row[1] is False and "otra red" in row[2]


def test_lan_server_refreshes_certificate_and_tells_the_window(tmp_path, monkeypatch):
    import alertasilente.webserver as ws
    from alertasilente.app import Services
    ips = {"v": [{"ip": "127.0.0.1", "adapter": "", "score": 1}]}
    monkeypatch.setattr(ws, "candidate_ips", lambda: ips["v"])
    sv = Services(db_path=tmp_path / "a.db", simulate=True, console=False, custom_path=tmp_path / "c.npz")
    host = ws.AlertaWebServer(sv, port=0, https=False, cert_dir=tmp_path / "cert", host_mode=True)
    host.start()
    q = host.host_events.subscribe()
    try:
        host.start_lan(port=0)
        lan = host.lan_server
        assert lan.ip == "127.0.0.1" and not lan.refresh_network()
        ips["v"] = [{"ip": "127.0.0.2", "adapter": "", "score": 4}, {"ip": "127.0.0.1", "adapter": "", "score": 1}]
        assert lan.refresh_network() and lan.ip == "127.0.0.2"
        ev = q.get(timeout=2)
        assert ev["_event"] == "lan" and "127.0.0.2" in ev["url"]
        assert "127.0.0.2" in (tmp_path / "cert" / "cert.ip").read_text()
        assert any("127.0.0.1" in u for u in host.lan_alternatives())
    finally:
        host.host_events.unsubscribe(q)
        host.stop()
        sv.close()


def test_event_streams_send_visible_heartbeat(tmp_path):
    """El latido es un evento `ping` (no un comentario) para que el navegador detecte cortes y reconecte."""
    from alertasilente.app import Services
    from alertasilente.webserver import AlertaWebServer
    sv = Services(db_path=tmp_path / "a.db", simulate=True, console=False, custom_path=tmp_path / "c.npz")
    sv.accounts.register("ana", "Hola_2026!")
    srv = AlertaWebServer(sv, port=0, https=False, cert_dir=tmp_path / "cert")
    url = srv.start()
    try:
        opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor())
        h = {"Content-Type": "application/json", "X-Requested-With": "AlertaSilente"}
        opener.open(urllib.request.Request(url + "api/login", json.dumps({"username": "ana", "password": "Hola_2026!"}).encode(), h))
        with opener.open(url + "api/stream", timeout=5) as r:
            first = [r.readline().decode() for _ in range(3)]
        assert first == ["retry: 3000\n", "event: ping\n", "data: {}\n"]
    finally:
        srv.stop()
        sv.close()


# ------------------------------------------------------------------ dictado en la ventana de la PC
def test_host_dictation_is_loopback_only_and_single(tmp_path, monkeypatch):
    from alertasilente.app import Services
    from alertasilente.dictation import DictationResult, DictationUnavailable
    from alertasilente.webserver import AlertaWebServer
    sv = Services(db_path=tmp_path / "a.db", simulate=True, console=False, custom_path=tmp_path / "c.npz")
    calls = []

    def fake(kind):
        calls.append(kind)
        if kind == "password":
            raise DictationUnavailable("Falta faster-whisper para el dictado.")
        return DictationResult(value="dylan", kind=kind, notes=[])
    monkeypatch.setattr(sv, "dictate", fake)
    plain = AlertaWebServer(sv, port=0, https=False, cert_dir=tmp_path / "c1")
    host = AlertaWebServer(sv, port=0, https=False, cert_dir=tmp_path / "c2", host_mode=True)
    urls = plain.start(), host.start()
    h = {"Content-Type": "application/json", "X-Requested-With": "AlertaSilente"}

    def post(url, body):
        try:
            with urllib.request.urlopen(urllib.request.Request(url + "api/host/dictate", json.dumps(body).encode(), h), timeout=5) as r:
                return r.status, json.loads(r.read())
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read())
    try:
        assert post(urls[0], {"kind": "username"})[0] == 403             # solo la ventana de la PC (modo anfitrión)
        assert post(urls[1], {"kind": "username"}) == (200, {"value": "dylan", "notes": []})   # sin iniciar sesión
        st, body = post(urls[1], {"kind": "password"})
        assert st == 503 and "faster-whisper" in body["error"]
        assert post(urls[1], {"kind": "otro"})[0] == 400
        host._dictation_lock.acquire()
        assert post(urls[1], {"kind": "username"})[0] == 409             # nunca dos dictados a la vez
        host._dictation_lock.release()
        assert calls == ["username", "password"]
    finally:
        plain.stop(); host.stop(); sv.close()


# ------------------------------------------------------------------ diagnóstico del micrófono
def test_mic_test_explains_each_problem():
    from alertasilente.doctor import mic_test
    assert mic_test(recorder=lambda s: np.zeros(32000, np.float32))[1].startswith("Silencio total")
    ok, msg = mic_test(recorder=lambda s: (np.sin(np.arange(32000) / 5) * 0.2).astype(np.float32))
    assert ok and msg.startswith("Funciona")

    def busy(s):
        raise RuntimeError("Error opening InputStream: Unanticipated host error")
    assert "Privacidad" in mic_test(recorder=busy)[1]

    def nodev(s):
        raise RuntimeError("Error querying device -1: invalid device")
    assert "predeterminado" in mic_test(recorder=nodev)[1]


def test_stop_monitoring_releases_microphone(tmp_path, monkeypatch):
    """Al detener la escucha el micrófono se cierra (si nadie más lo usa): evita «dispositivo ocupado»."""
    from alertasilente import app as app_mod
    from alertasilente.app import Services

    class FakeMic:
        opened = closed = 0

        def __init__(self):
            self.q = []

        def start(self):
            FakeMic.opened += 1

        def stop(self):
            FakeMic.closed += 1

        def subscribe(self, maxsize=300):
            return queue.Queue(maxsize=maxsize)

        def unsubscribe(self, q):
            pass
    monkeypatch.setattr(app_mod, "MicrophoneSource", FakeMic)
    sv = Services(db_path=tmp_path / "a.db", simulate=False, console=False, custom_path=tmp_path / "c.npz")
    sv.get_model = lambda: None
    try:
        sv.start_monitoring()
        assert sv.mic_active and FakeMic.opened == 1
        t0 = time.perf_counter()
        sv.stop_monitoring()
        assert not sv.mic_active and FakeMic.closed == 1 and time.perf_counter() - t0 < 2.5
    finally:
        sv.close()
