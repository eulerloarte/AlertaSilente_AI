"""Edición 5: conexión desde otras redes (túnel de Cloudflare, Tailscale) y reempaquetado/firma del APK."""
import io
import json
import os
import struct
import sys
import textwrap
import time
import urllib.request
import zipfile
from pathlib import Path

import pytest

from alertasilente import remote
from alertasilente.app import Services
from alertasilente.webserver import AlertaWebServer

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import reempaquetar_apk as rp  # noqa: E402


# ----------------------------------------------------------------------------- remote.py
def test_asset_name_per_platform():
    assert remote.asset_name("Windows", "AMD64") == "cloudflared-windows-amd64.exe"
    assert remote.asset_name("Linux", "aarch64") == "cloudflared-linux-arm64"
    assert remote.asset_name("Darwin", "arm64") == "cloudflared-darwin-arm64.tgz"
    assert remote.asset_name("Plan9", "x") is None


def _fake_cloudflared(tmp_path, body):
    script = tmp_path / "fake_cloudflared.py"
    script.write_text(textwrap.dedent(body))
    return script


def _popen_python(script):
    import subprocess

    def popen(args, **kw):
        kw.pop("creationflags", None)
        return subprocess.Popen([sys.executable, str(script), *args[1:]], **kw)
    return popen


def test_quick_tunnel_reports_public_url_and_stops(tmp_path):
    script = _fake_cloudflared(tmp_path, """
        import sys, time
        assert "--no-tls-verify" in sys.argv and "--url" in sys.argv
        print("INF Requesting new quick Tunnel on trycloudflare.com...", flush=True)
        print("INF |  https://feria-uni-alerta.trycloudflare.com  |", flush=True)
        time.sleep(60)
    """)
    events = []
    t = remote.QuickTunnel("cloudflared", "https://127.0.0.1:8443", on_change=events.append, popen=_popen_python(script))
    st = t.start(wait_s=15)
    assert st == {"state": "on", "url": "https://feria-uni-alerta.trycloudflare.com", "error": ""}
    assert events[0]["state"] == "starting"
    t.stop()
    assert t.status()["state"] == "off" and t.url is None


def test_quick_tunnel_timeout_and_crash_give_clear_error(tmp_path):
    slow = _fake_cloudflared(tmp_path, "import time; time.sleep(60)")
    t = remote.QuickTunnel("cloudflared", "https://127.0.0.1:1", popen=_popen_python(slow))
    st = t.start(wait_s=0.5)
    assert st["state"] == "error" and "internet" in st["error"]
    crash = tmp_path / "crash.py"
    crash.write_text("import sys; print('ERR failed to connect'); sys.exit(3)")
    t2 = remote.QuickTunnel("cloudflared", "https://127.0.0.1:1", popen=_popen_python(crash))
    st2 = t2.start(wait_s=10)
    assert st2["state"] == "error"


def test_quick_tunnel_missing_binary():
    def popen(*a, **k):
        raise FileNotFoundError("no existe")
    st = remote.QuickTunnel("cloudflared", "https://127.0.0.1:1", popen=popen).start(wait_s=1)
    assert st["state"] == "error" and "cloudflared" in st["error"]


def test_download_rejects_truncated_file(tmp_path):
    class Resp(io.BytesIO):
        headers = {"Content-Length": "10"}
        def __enter__(self): return self
        def __exit__(self, *a): return False
    with pytest.raises(RuntimeError, match="incompleta"):
        remote.download_cloudflared(tmp_path, opener=lambda url, timeout: Resp(b"x" * 10))
    assert not any(tmp_path.iterdir())


def test_download_writes_executable_and_reports_progress(tmp_path, monkeypatch):
    monkeypatch.setattr(remote.platform, "system", lambda: "Linux")
    monkeypatch.setattr(remote.platform, "machine", lambda: "x86_64")
    payload = b"\x7fELF" + b"\x00" * 1_500_000
    seen, urls = [], []

    class Resp(io.BytesIO):
        headers = {"Content-Length": str(len(payload))}
        def __enter__(self): return self
        def __exit__(self, *a): return False

    def opener(url, timeout):
        urls.append(url)
        return Resp(payload)
    path = remote.download_cloudflared(tmp_path, opener=opener, progress=lambda d, t: seen.append((d, t)))
    assert urls == [remote.RELEASES + "cloudflared-linux-amd64"]
    assert Path(path).read_bytes() == payload
    if os.name != "nt":  # Windows no implementa bits POSIX de ejecución.
        assert Path(path).stat().st_mode & 0o100
    assert seen[-1] == (len(payload), len(payload))
    assert remote.find_cloudflared(tmp_path) in (path, __import__("shutil").which("cloudflared"))


def test_overlay_ips_detects_tailscale_and_zerotier():
    found = remote.overlay_ips([{"ip": "192.168.1.5", "adapter": "Wi-Fi"}, {"ip": "100.101.7.9", "adapter": "x"},
                                {"ip": "10.147.17.3", "adapter": "ZeroTier One"}, {"ip": "nope"}])
    assert found == [{"ip": "100.101.7.9", "kind": "Tailscale"}, {"ip": "10.147.17.3", "kind": "ZeroTier"}]


# ----------------------------------------------------------------------------- servidor
H = {"Content-Type": "application/json", "X-Requested-With": "AlertaSilente"}


@pytest.fixture
def host(tmp_path):
    sv = Services(db_path=tmp_path / "a.db", simulate=True, console=False, custom_path=tmp_path / "c.npz")
    sv.accounts.create("ana", "Hola_2026!")
    s = AlertaWebServer(sv, port=0, https=False, cert_dir=tmp_path / "cert", host_mode=True)
    s.start()
    yield s
    s.stop()
    sv.close()


def call(srv, path, method="GET", body=None, headers=None):
    if not getattr(srv, "_cookie", None):
        req = urllib.request.Request(srv.url + "api/login", method="POST", headers=H,
                                     data=json.dumps({"username": "ana", "password": "Hola_2026!"}).encode())
        with urllib.request.urlopen(req, timeout=5) as r:
            srv._cookie = r.headers.get("Set-Cookie").split(";")[0]
    req = urllib.request.Request(srv.url + path.lstrip("/"), method=method,
                                 headers={**H, "Cookie": srv._cookie, **(headers or {})},
                                 data=json.dumps(body).encode() if body is not None else None)
    try:
        with urllib.request.urlopen(req, timeout=5) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()


def test_host_endpoints_reject_proxied_requests(host):
    st, body = call(host, "/api/host/status")
    assert st == 200 and "remote" in json.loads(body)
    for hdr in ("Cf-Connecting-Ip", "X-Forwarded-For", "Forwarded", "Cf-Ray"):
        st, _ = call(host, "/api/host/status", headers={hdr: "203.0.113.9"})
        assert st == 403, hdr


def test_remote_qr_needs_active_link_and_public_url(host):
    class FakeLan:
        url, actual_port = "https://192.168.1.20:8443/", 8443
        def stop(self): pass
    host.lan_server = FakeLan()
    st, _ = call(host, "/api/host/qr?target=remote")
    assert st == 409
    assert host.remote_status()["state"] == "off"
    assert call(host, "/api/host/qr?target=ip:8.8.8.8")[0] == 400        # solo direcciones Tailscale/ZeroTier propias

    class FakeTunnel:
        state = "on"
        url = "https://demo-uni.trycloudflare.com"
        def status(self): return {"state": "on", "url": "https://demo-uni.trycloudflare.com", "error": ""}
        def stop(self): self.state = "off"
    host.tunnel = FakeTunnel()
    assert host.public_url() == "https://demo-uni.trycloudflare.com/"
    st, body = call(host, "/api/host/qr?target=remote")
    assert st == 200 and b"<svg" in body[:300]
    host.stop_remote()
    assert host.tunnel is None
    host.lan_server = None


def test_remote_toggle_starts_background_work(host, monkeypatch):
    started = []
    monkeypatch.setattr(AlertaWebServer, "start_remote", lambda self: started.append(True))
    monkeypatch.setattr(AlertaWebServer, "stop_remote", lambda self: started.append(False))
    assert call(host, "/api/host/remote", "POST", {"on": True})[0] == 200
    assert call(host, "/api/host/remote", "POST", {"on": False})[0] == 200
    assert started == [True, False]


# ----------------------------------------------------------------------------- APK
def _mini_apk(path: Path, manifest: bytes = b"\x03\x00\x08\x00" + b"\x00" * 8):
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("AndroidManifest.xml", manifest)
        z.writestr("classes.dex", b"dex\n035\x00" + b"\x00" * 5000)
        zi = zipfile.ZipInfo("lib/arm64-v8a/libdemo.so"); zi.compress_type = zipfile.ZIP_STORED
        z.writestr(zi, b"\x7fELF" + b"\x00" * 9000)
        z.writestr("assets/public/index.html", "<html>vieja</html>")
        z.writestr("assets/public/cordova.js", "// cordova")
        z.writestr("META-INF/CERT.RSA", b"old")
        z.writestr("META-INF/MANIFEST.MF", b"old")


def test_apk_rebuild_align_sign_and_verify(tmp_path):
    base, out = tmp_path / "base.apk", tmp_path / "nuevo.apk"
    _mini_apk(base)
    web = tmp_path / "web"; (web / "js").mkdir(parents=True)
    (web / "index.html").write_text('<head><link rel="manifest" href="manifest.webmanifest"></head>nueva')
    (web / "js" / "app.js").write_text("console.log(1)")
    (web / "sw.js").write_text("// fuera")
    (web / ".env.local").write_text("secreto")
    (web / "vercel.mjs").write_text("// solo Vercel")
    (web / "model.tflite").write_bytes(b"\x00" * 3000)
    r = rp.build(base, out, tmp_path / "firma", web_dir=web)
    assert r["archivos_web"] == 3
    with zipfile.ZipFile(out) as z:
        names = set(z.namelist())
        assert "assets/public/cordova.js" in names and "assets/public/sw.js" not in names
        assert "assets/public/.env.local" not in names and "assets/public/vercel.mjs" not in names
        assert "META-INF/CERT.RSA" not in names and "META-INF/MANIFEST.MF" not in names
        assert b"manifest" not in z.read("assets/public/index.html")
        assert z.getinfo("assets/public/model.tflite").compress_type == zipfile.ZIP_STORED
    assert rp.check_alignment(out) == []
    data = out.read_bytes()
    assert rp.verify_v2(data)["algoritmo"].startswith("RSA")
    # la misma clave se reutiliza: las versiones siguientes se instalan encima
    r2 = rp.build(base, tmp_path / "otra.apk", tmp_path / "firma", web_dir=web)
    assert r2["sha256_certificado"] == r["sha256_certificado"]
    # cualquier byte cambiado invalida la firma
    tampered = bytearray(data); tampered[100] ^= 1
    with pytest.raises(Exception):
        rp.verify_v2(bytes(tampered))


REAL = Path("/mnt/user-data/uploads/AlertaSilente-debug__1_.apk")


@pytest.mark.skipif(not REAL.exists(), reason="APK base de Gradle no disponible")
def test_real_apk_keeps_native_code_and_bumps_version(tmp_path):
    out = tmp_path / "AlertaSilente.apk"
    rp.build(REAL, out, tmp_path / "firma", version_code=7)
    from repro_apk import binres
    info = binres.get_manifest_info_apk(str(out))
    assert info.version_code == 7 and info.appid == "com.alertasilente.app" and info.min_sdk == 24
    with zipfile.ZipFile(out) as z, zipfile.ZipFile(REAL) as old:
        assert set(old.namelist()) - set(z.namelist()) == set()
        assert z.read("assets/public/js/facematch.js") == (ROOT / "frontend/web/js/facematch.js").read_bytes()
