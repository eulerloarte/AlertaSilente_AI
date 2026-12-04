"""Servidor local para usar AlertaSilente en el celular (y en cualquier navegador de la red).

Qué hace:
* sirve la app web/móvil (`web/`), que analiza el sonido EN el celular (el audio no sale de él);
* inicio de sesión con usuario y contraseña, o con el rostro (el celular calcula el vector; la foto no viaja);
* registro de cuentas nuevas (si el administrador lo permite) y panel de administración para los administradores;
* sincroniza ajustes, guarda en el historial de la PC las alertas del celular y envía al celular las alertas que
  detecta la PC (vibración) mediante eventos SSE;
* HTTPS con un certificado propio: los navegadores móviles solo dejan usar el micrófono en conexiones seguras;
* salas en vivo (edición 3): un canal SSE por sala (`/api/room-stream`) con mensajes, presencia, manos
  levantadas, «pedir la palabra» y «decir en voz alta»; códigos de 4 dígitos en lugar de direcciones;
* modo anfitrión (edición 3): la ventana de escritorio abre la MISMA interfaz web desde este equipo
  (127.0.0.1) y, solo para peticiones locales, expone las funciones de la PC: monitoreo con su micrófono,
  subtítulos con Whisper, voz sintética, sonidos propios y el acceso de los teléfonos por la red (QR).

Seguridad (se prueba en tests/test_webserver.py):
* por defecto escucha SOLO en este equipo (127.0.0.1); para el celular hay que activar `lan=True` a propósito;
* la API exige sesión (cookie HttpOnly + SameSite=Strict) y la cabecera `X-Requested-With` (anti-CSRF);
* la PRIMERA cuenta (la del administrador) solo se crea desde la PC (petición local en modo anfitrión), nunca desde la red;
* las funciones `/api/host/*` solo responden a peticiones locales del modo anfitrión;
* las acciones de administración exigen rol de administrador y volver a escribir la contraseña;
* tamaño máximo de petición de 256 KB, rutas de archivos sin salir de `web/`, cabeceras de seguridad.

Módulos del curso: redes y HTTP, hilos, sockets, JSON, patrón Observer, validación de entradas, criptografía (TLS).
"""
from __future__ import annotations

import datetime
import ipaddress
import json
import logging
import mimetypes
import queue
import socket
import ssl
import threading
import time
from http import cookies
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Optional
from urllib.parse import parse_qs, unquote, urlparse

from .accounts import (POLICY_DEFAULTS, ROLES, Account, AccountError, AccountLocked, AuthError, PermissionDenied,
                       SessionManager)
from .dictation import DictationUnavailable
from .face import (MAX_CLIENT_ENROLL, FaceError, enrollment_from_observations, login_from_observations,
                   observations_from_client)
from .config import WEB_DIR, DATA_DIR, Priority, Settings
from .models import Alert

log = logging.getLogger("alertasilente.web")
MAX_BODY = 256 * 1024
FACE_ENROLL_BODY = 768 * 1024
IMPORT_BODY = 8 * 1024 * 1024       # respaldo del historial (solo texto)
COOKIE = "as_session"
CSRF_HEADER = "X-Requested-With"
mimetypes.add_type("application/wasm", ".wasm")
mimetypes.add_type("application/manifest+json", ".webmanifest")
mimetypes.add_type("text/javascript", ".js")


# ----------------------------------------------------------------------------- red y certificado
VIRTUAL_HINTS = ("vethernet", "wsl", "hyper-v", "virtualbox", "vmware", "vbox", "docker", "br-", "veth", "virbr",
                 "tailscale", "zerotier", "hamachi", "loopback", "bluetooth", "npcap", "utun", "tun", "tap")


def _routed_ip(target: str) -> Optional[str]:
    """IP local que el sistema usaría para llegar a `target` (UDP sin enviar nada)."""
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect((target, 1))
        return s.getsockname()[0]
    except OSError:
        return None
    finally:
        s.close()


def candidate_ips() -> list:
    """Direcciones IPv4 de este equipo, de la más probable a la menos probable para que un TELÉFONO llegue a ella.

    Edición 4: antes se usaba solo la ruta hacia 10.255.255.255 y en Windows a veces salía la IP de un adaptador
    virtual (WSL, Hyper-V, VirtualBox, VPN), inalcanzable desde el teléfono. Ahora se puntúa cada dirección:
    +3 si es la de la ruta por defecto, +1 si es privada (192.168/10/172.16-31), -5 si el adaptador es virtual."""
    default = _routed_ip("8.8.8.8") or _routed_ip("10.255.255.255")
    found = {}                                   # ip -> nombre del adaptador ("" si no se sabe)
    try:
        import psutil
        for name, addrs in psutil.net_if_addrs().items():
            for a in addrs:
                if a.family == socket.AF_INET:
                    found[a.address] = name
    except Exception:                            # psutil es opcional
        pass
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            found.setdefault(info[4][0], "")
    except OSError:
        pass
    if default:
        found.setdefault(default, "")
    ranked = []
    for ip, name in found.items():
        try:
            addr = ipaddress.ip_address(ip)
        except ValueError:
            continue
        if addr.is_loopback or addr.is_link_local or addr.is_multicast or addr.is_unspecified:
            continue
        score = (3 if ip == default else 0) + (1 if addr.is_private else 0)
        if any(h in name.lower() for h in VIRTUAL_HINTS):
            score -= 5
        ranked.append((score, ip, name))
    ranked.sort(key=lambda t: (-t[0], t[1]))
    return [{"ip": ip, "adapter": name, "score": score} for score, ip, name in ranked]


def lan_ip() -> str:
    """La mejor dirección de este equipo en la red local. '127.0.0.1' si no hay red."""
    c = candidate_ips()
    return c[0]["ip"] if c else "127.0.0.1"


def mdns_name() -> str:
    """Nombre .local estable (no cambia aunque cambie la IP): alertasilente-<equipo>.local"""
    host = "".join(ch for ch in socket.gethostname().split(".")[0].lower() if ch.isalnum() or ch == "-")[:40] or "pc"
    return f"alertasilente-{host}.local"


def ensure_certificate(directory: Path, ip, extra_names=()) -> tuple:
    """Crea (o reutiliza) un certificado autofirmado válido para localhost, las IP de la red y los nombres del equipo.

    `ip` puede ser una IP o una lista. Se REGENERA solo si la IP principal ya no está en el certificado (cambio de red,
    carpeta data/ copiada de otra PC) o si vence en menos de 14 días."""
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.x509.oid import NameOID

    ips = [ip] if isinstance(ip, str) else list(dict.fromkeys(ip))
    main_ip = ips[0]
    directory.mkdir(parents=True, exist_ok=True)
    cert_path, key_path, ip_path = directory / "cert.pem", directory / "key.pem", directory / "cert.ip"
    if cert_path.exists() and key_path.exists() and ip_path.exists() and main_ip in ip_path.read_text().split(","):
        try:
            cert = x509.load_pem_x509_certificate(cert_path.read_bytes())
            if cert.not_valid_after_utc > datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(days=14):
                return cert_path, key_path
        except ValueError:
            pass
    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "AlertaSilente local")])
    sans = [x509.DNSName("localhost"), x509.IPAddress(ipaddress.ip_address("127.0.0.1"))]
    for one in ips[:8]:
        try:
            sans.append(x509.IPAddress(ipaddress.ip_address(one)))
        except ValueError:
            continue
    for dns in [socket.gethostname(), *extra_names]:
        if dns and all(ch.isalnum() or ch in "-." for ch in dns):
            sans.append(x509.DNSName(dns))
    now = datetime.datetime.now(datetime.timezone.utc)
    cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key())
            .serial_number(x509.random_serial_number()).not_valid_before(now - datetime.timedelta(days=1))
            .not_valid_after(now + datetime.timedelta(days=365))
            .add_extension(x509.SubjectAlternativeName(list(dict.fromkeys(sans))), critical=False)
            .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
            .sign(key, hashes.SHA256()))
    key_path.write_bytes(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                           serialization.NoEncryption()))
    try:
        key_path.chmod(0o600)
    except OSError:
        pass
    cert_path.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    ip_path.write_text(",".join(ips[:8]))
    log.info("Certificado HTTPS nuevo para %s", ", ".join(ips[:8]))
    return cert_path, key_path


def certificate_mismatch(directory: Path) -> Optional[str]:
    """Si el certificado guardado es de OTRA red o de otra PC (carpeta data/ copiada), devuelve la IP que tenía."""
    ip_path = Path(directory) / "cert.ip"
    if not ip_path.exists():
        return None
    saved = [x for x in ip_path.read_text().strip().split(",") if x]
    mine = {c["ip"] for c in candidate_ips()} | {"127.0.0.1"}
    return None if any(x in mine for x in saved) else ",".join(saved)


class MdnsAnnouncer:
    """Anuncia la app en la red local (mDNS/Zeroconf, opcional): «alertasilente-<equipo>.local» apunta a esta PC
    aunque cambie la IP. Si la biblioteca `zeroconf` no está instalada, no hace nada."""

    def __init__(self):
        self._zc = self._info = None

    def start(self, ip: str, port: int) -> bool:
        try:
            from zeroconf import ServiceInfo, Zeroconf
        except ImportError:
            return False
        try:
            self.stop()
            name = mdns_name()
            self._info = ServiceInfo("_https._tcp.local.", f"AlertaSilente {name.split('.')[0]}._https._tcp.local.",
                                     addresses=[socket.inet_aton(ip)], port=port, server=name + ".",
                                     properties={"app": "alertasilente", "path": "/"})
            self._zc = Zeroconf()
            self._zc.register_service(self._info)
            return True
        except Exception:
            log.warning("No se pudo anunciar por mDNS", exc_info=True)
            self.stop()
            return False

    def stop(self) -> None:
        try:
            if self._zc is not None:
                if self._info is not None:
                    self._zc.unregister_service(self._info)
                self._zc.close()
        except Exception:
            pass
        self._zc = self._info = None


# ----------------------------------------------------------------------------- ajustes web <-> Python
def settings_to_web(s: Settings) -> dict:
    return {"sensitivity": s.sensitivity, "confirmK": s.confirm_k, "confirmN": s.confirm_n, "disabled": list(s.disabled),
            "priorityOverrides": dict(s.priority_overrides), "flash": s.flash_enabled, "vibration": s.vibration_enabled,
            "highContrast": s.high_contrast, "fontScale": s.font_scale, "retentionDays": s.retention_days,
            "thresholdOffsets": dict(s.threshold_offsets), "adaptive": s.adaptive,
            "ambientFilter": s.ambient_filter, "place": s.place}


def settings_from_web(current: Settings, data: dict) -> Settings:
    new = Settings.from_json(current.to_json())
    mapping = {"sensitivity": "sensitivity", "confirmK": "confirm_k", "confirmN": "confirm_n", "disabled": "disabled",
               "priorityOverrides": "priority_overrides", "flash": "flash_enabled", "vibration": "vibration_enabled",
               "highContrast": "high_contrast", "fontScale": "font_scale", "retentionDays": "retention_days",
               "adaptive": "adaptive", "ambientFilter": "ambient_filter", "place": "place"}
    # los ajustes aprendidos (A14) no se escriben desde fuera: los calcula la PC con las correcciones
    for web_key, py_key in mapping.items():
        if web_key in data:
            setattr(new, py_key, data[web_key])
    return new


class Broadcaster:
    """Reparte las alertas de la PC a los celulares conectados (un `queue.Queue` por cliente SSE).
    Una carga con la clave `_event` se envía con ese nombre de evento (por defecto `alert`)."""

    def __init__(self):
        self._clients: list = []
        self._lock = threading.Lock()

    def subscribe(self) -> queue.Queue:
        q: queue.Queue = queue.Queue(maxsize=50)
        with self._lock:
            self._clients.append(q)
        return q

    def unsubscribe(self, q) -> None:
        with self._lock:
            if q in self._clients:
                self._clients.remove(q)

    @property
    def count(self) -> int:
        return len(self._clients)

    def publish(self, payload: dict) -> None:
        with self._lock:
            clients = list(self._clients)
        for q in clients:
            try:
                q.put_nowait(payload)
            except queue.Full:
                pass


# ----------------------------------------------------------------------------- servidor
class _QuietServer(ThreadingHTTPServer):
    request_queue_size = 64
    # En Windows SO_REUSEADDR deja que dos servidores abran el mismo puerto: allí se desactiva.
    allow_reuse_address = os.name != "nt"
    """El navegador cierra conexiones a mitad de respuesta con frecuencia: no es un error del servidor."""

    def handle_error(self, request, client_address):
        import sys
        exc = sys.exc_info()[1]
        if isinstance(exc, (BrokenPipeError, ConnectionResetError, ssl.SSLError, TimeoutError)):
            log.debug("Conexión cerrada por el cliente %s: %s", client_address, exc)
        else:
            log.exception("Error atendiendo a %s", client_address)


class AlertaWebServer:
    def __init__(self, services, host: Optional[str] = None, port: int = 8443, lan: bool = False,
                 https: bool = True, web_dir: Path = WEB_DIR, cert_dir: Optional[Path] = None,
                 host_mode: bool = False, shared: "Optional[AlertaWebServer]" = None):
        from .rooms import RoomHub, Rooms
        if shared is not None:                  # segundo servidor (red local) que comparte salas, sesiones y eventos
            self.sync, self.rooms, self.voice, self.hub = shared.sync, shared.rooms, shared.voice, shared.hub
            self.sessions, self._registrations = shared.sessions, shared._registrations
            self.broadcaster, self.host_events = shared.broadcaster, shared.host_events
        else:
            from .device_sync import DeviceSync
            from .social_voice import SocialVoice
            self.sync = DeviceSync(services.db)
            self.rooms = Rooms(services.db)
            self.voice = SocialVoice(services)
            self.hub = RoomHub()
            self.sessions = SessionManager()
            self._registrations: list = []              # instantes de los registros recientes (límite por hora)
            self.broadcaster = Broadcaster()
            self.host_events = Broadcaster()            # estado, subtítulos y avisos solo para la ventana de la PC
        self.shared = shared
        self.host_mode = host_mode
        self.lan_server: "Optional[AlertaWebServer]" = None
        self._dictation_lock = threading.Lock()
        self._last_status = 0.0
        self.sv = services
        self.lan = lan
        self.host = host or ("0.0.0.0" if lan else "127.0.0.1")
        self.port = port
        self.https = https
        self.web_dir = Path(web_dir)
        self.cert_dir = Path(cert_dir) if cert_dir else DATA_DIR / "cert"
        self._httpd: Optional[ThreadingHTTPServer] = None
        self._thread: Optional[threading.Thread] = None
        self._notifier_added = False
        self._candidates = candidate_ips() if lan else []
        self.ip = self._candidates[0]["ip"] if self._candidates else "127.0.0.1"
        self._ssl_ctx: Optional[ssl.SSLContext] = None
        self._mdns = MdnsAnnouncer()
        self.mdns_ok = False
        self._watch_stop = threading.Event()
        self.tunnel = None                       # enlace por internet (remote.QuickTunnel)
        self._remote_note = None                 # (estado, mensaje) mientras se descarga o si falló

    @property
    def url(self) -> str:
        host = self.ip if self.lan else "localhost"
        return f"{'https' if self.https else 'http'}://{host}:{self.actual_port}/"

    @property
    def actual_port(self) -> int:
        return self._httpd.server_address[1] if self._httpd else self.port

    @property
    def running(self) -> bool:
        return self._httpd is not None

    def start(self) -> str:
        if self._httpd:
            return self.url
        handler = _make_handler(self)
        self._httpd = _QuietServer((self.host, self.port), handler)
        self._httpd.daemon_threads = True
        if self.https:
            cert, key = ensure_certificate(self.cert_dir, self._cert_ips(), [mdns_name()] if self.lan else [])
            ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            ctx.minimum_version = ssl.TLSVersion.TLSv1_2
            ctx.load_cert_chain(str(cert), str(key))
            self._ssl_ctx = ctx
            self._httpd.socket = ctx.wrap_socket(self._httpd.socket, server_side=True)
        if not self._notifier_added and self.shared is None:
            self.sv.add_alert_listener(self._on_alert)
            self._notifier_added = True
        self._thread = threading.Thread(target=self._httpd.serve_forever, daemon=True, name="alertasilente-web")
        self._thread.start()
        if self.lan:
            self.mdns_ok = self._mdns.start(self.ip, self.actual_port)
            self._watch_stop.clear()
            threading.Thread(target=self._watch_ip, daemon=True, name="alertasilente-ip").start()
        log.info("Servidor web en %s (lan=%s)", self.url, self.lan)
        return self.url

    # ------------------------------------------------------------------ red local (edición 4)
    def _cert_ips(self) -> list:
        ips = [c["ip"] for c in self._candidates] or [self.ip]
        return [self.ip] + [x for x in ips if x != self.ip]

    def lan_alternatives(self) -> list:
        """Otras direcciones por si el teléfono no abre la principal (p. ej. hay varios adaptadores)."""
        srv = self.lan_server or (self if self.lan else None)
        if srv is None:
            return []
        port = srv.actual_port
        out = [f"https://{c['ip']}:{port}/" for c in srv._candidates[1:4] if c["score"] > 0]
        if srv.mdns_ok:
            out.insert(0, f"https://{mdns_name()}:{port}/")
        return out

    def refresh_network(self) -> bool:
        """Si cambió la IP (otra red Wi-Fi, otro router), rehace el certificado y avisa a la ventana para renovar el QR.
        Las conexiones nuevas usan el certificado nuevo sin reiniciar el servidor. Devuelve True si hubo cambio."""
        cands = candidate_ips()
        best = cands[0]["ip"] if cands else "127.0.0.1"
        if best == self.ip and {c["ip"] for c in cands} == {c["ip"] for c in self._candidates}:
            return False
        old, self._candidates, self.ip = self.ip, cands, best
        if self.https and self._ssl_ctx is not None:
            cert, key = ensure_certificate(self.cert_dir, self._cert_ips(), [mdns_name()])
            self._ssl_ctx.load_cert_chain(str(cert), str(key))
        if self.lan:
            self.mdns_ok = self._mdns.start(self.ip, self.actual_port)
        owner = self.shared or self
        owner.publish_host("lan", {"url": self.url, "old": old, "alternatives": owner.lan_alternatives()})
        log.info("La IP cambió de %s a %s: certificado y QR renovados", old, best)
        return True

    def _watch_ip(self, every_s: float = 20.0) -> None:
        while not self._watch_stop.wait(every_s):
            if self._httpd is None:
                return
            try:
                self.refresh_network()
            except Exception:
                log.warning("No se pudo revisar la red", exc_info=True)

    def stop(self) -> None:
        self.stop_remote()
        self._watch_stop.set()
        self._mdns.stop()
        self.stop_lan()
        if self.host_mode and getattr(self.sv, "captions_active", False):
            self.sv.stop_captions()
        if self._httpd:
            self._httpd.shutdown()
            self._httpd.server_close()
            self._httpd = None
        if self.shared is None:
            self.sessions.close_all()

    # ------------------------------------------------------------------ modo anfitrión
    def start_lan(self, port: int = 8443) -> str:
        """Abre el acceso de los teléfonos por la red local (HTTPS), compartiendo salas y sesiones."""
        if self.lan_server is None:
            srv = AlertaWebServer(self.sv, port=port, lan=True, https=True, web_dir=self.web_dir,
                                  cert_dir=self.cert_dir, shared=self)
            try:
                srv.start()
            except OSError:
                srv = AlertaWebServer(self.sv, port=0, lan=True, https=True, web_dir=self.web_dir,
                                      cert_dir=self.cert_dir, shared=self)
                srv.start()
            self.lan_server = srv
        return self.lan_server.url

    def stop_lan(self) -> None:
        self.stop_remote()                                 # sin servidor de teléfonos no hay túnel
        if self.lan_server is not None:
            self.lan_server.stop()
            self.lan_server = None

    # ------------------------------------------------------------------ otras redes (edición 5, ver remote.py)
    def remote_status(self) -> dict:
        from .remote import find_cloudflared, overlay_ips
        st = self.tunnel.status() if self.tunnel else {"state": "off", "url": None, "error": ""}
        if self._remote_note and st["state"] in ("off", "error"):
            st = {**st, "state": self._remote_note[0], "error": self._remote_note[1]}
        port = self.lan_server.actual_port if self.lan_server else 8443
        overlay = [{**o, "url": f"https://{o['ip']}:{port}/"} for o in overlay_ips(candidate_ips())]
        return {**st, "cloudflared": bool(find_cloudflared()), "overlay": overlay if self.lan_server else
                [{**o, "url": None} for o in overlay]}

    def public_url(self) -> Optional[str]:
        """La dirección que sirve desde cualquier red: el enlace por internet si está activo; si no, la de la red local."""
        if self.tunnel and self.tunnel.state == "on" and self.tunnel.url:
            return self.tunnel.url + "/"
        return self.lan_server.url if self.lan_server else None

    def start_remote(self) -> None:
        """Activa el enlace por internet en segundo plano: abre el servidor de teléfonos si hace falta, descarga
        cloudflared la primera vez y lanza el túnel. El progreso llega a la ventana por el evento «remote»."""
        from .remote import QuickTunnel, download_cloudflared, find_cloudflared
        if self.tunnel and self.tunnel.state in ("starting", "on"):
            return
        self.start_lan()
        target = f"https://127.0.0.1:{self.lan_server.actual_port}"

        def work():
            try:
                binary = find_cloudflared()
                if not binary:
                    self._remote_note = ("downloading", "")
                    self.publish_host("remote", self.remote_status())
                    last = [0.0]

                    def progress(done, total):
                        if time.time() - last[0] > 0.7:
                            last[0] = time.time()
                            self.publish_host("remote", {**self.remote_status(), "progress": round(done / total, 2) if total else None})
                    binary = download_cloudflared(progress=progress)
                self._remote_note = None
                self.tunnel = QuickTunnel(binary, target, on_change=lambda st: self.publish_host("remote", self.remote_status()))
                self.tunnel.start()
            except Exception as exc:
                log.warning("No se pudo activar el enlace por internet: %s", exc)
                self._remote_note = ("error", str(exc))
                self.publish_host("remote", self.remote_status())
        self._remote_note = ("starting", "")
        threading.Thread(target=work, daemon=True, name="alertasilente-remote").start()

    def stop_remote(self) -> None:
        self._remote_note = None
        if self.tunnel is not None:
            self.tunnel.stop()
            self.tunnel = None
            self.publish_host("remote", self.remote_status())

    def host_status(self) -> dict:
        sv = self.sv
        return {"monitoring": bool(getattr(sv, "_mon_queue", None)) or bool(getattr(sv, "monitoring", False)),
                "mic": bool(sv.mic_active), "simulate": bool(sv.simulate), "captions": self.host_mode and getattr(sv, "captions_active", False),
                "lan": self.lan_server.url if self.lan_server else None,
                "lanAlternatives": self.lan_alternatives(),
                "remote": self.remote_status(),
                "ambient": {"on": sv.settings.ambient_filter, "place": sv.settings.place,
                            "ready": bool(getattr(sv, "ambient", None) and sv.ambient.ready),
                            "top": getattr(sv, "ambient", None).top_floors(3) if getattr(sv, "ambient", None) else []},
                "backlog": {"dropped": getattr(sv.backlog, "dropped_blocks", 0), "catchups": getattr(sv.backlog, "catchups", 0)},
                "custom": {"names": list(sv.recognizer.names), "consent": sv.settings.consent_custom_recording,
                           "counts": {n: sv.recognizer.example_count(n) for n in [*sv.recognizer.names, "__fondo__"]}}}

    def publish_host(self, event: str, payload: dict) -> None:
        self.host_events.publish({**payload, "_event": event})

    def _on_alert(self, alert: Alert) -> None:
        if alert.source == "mobile":
            return
        self.publish_host("pcalert", {"key": alert.key, "title": alert.title, "message": alert.message,
                                      "priority": int(alert.priority), "confidence": alert.confidence,
                                      "icon": alert.icon, "color": alert.color, "repeats": alert.repeats,
                                      "timestamp": round(alert.timestamp * 1000), "source": alert.source})
        payload = {"key": alert.key, "title": alert.title, "message": alert.message,
                                  "priority": int(alert.priority), "confidence": alert.confidence,
                                  "icon": alert.icon, "color": alert.color, "repeats": alert.repeats, "timestamp":round(alert.timestamp*1000), "simulated":alert.source=="simulated"}
        payload["eventId"], _ = self.sync.store(payload)
        self.broadcaster.publish(payload)
        self.sync.push(payload)



def _make_handler(server: AlertaWebServer):
    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"
        server_version = "AlertaSilente"

        def log_message(self, fmt, *args):            # los registros no incluyen cuerpos ni cookies
            log.debug("%s %s", self.address_string(), fmt % args)

        # ---------- utilidades ----------
        def _security_headers(self):
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("X-Frame-Options", "DENY")
            self.send_header("Permissions-Policy", "microphone=(self), camera=(self)")
            self.send_header("Content-Security-Policy",
                             "default-src 'self'; script-src 'self' 'wasm-unsafe-eval' blob:; style-src 'self' 'unsafe-inline'; "
                             "img-src 'self' data: blob:; connect-src 'self' blob:; worker-src 'self' blob:; "
                             "media-src 'self' blob:; frame-ancestors 'none'")
            if server.https:
                self.send_header("Strict-Transport-Security", "max-age=31536000")

        def _json(self, status: int, payload, extra_headers=()):
            body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            for k, v in extra_headers:
                self.send_header(k, v)
            self._security_headers()
            self.end_headers()
            self.wfile.write(body)

        def _is_host(self) -> bool:
            """Petición hecha desde este mismo equipo a la ventana de escritorio (modo anfitrión)."""
            ip = (self.client_address or ("",))[0]
            # Lo que llega por un túnel o proxy también viene de 127.0.0.1: si trae cabeceras de reenvío, NO es la PC.
            proxied = any(self.headers.get(h) for h in ("Cf-Connecting-Ip", "X-Forwarded-For", "Forwarded", "Cf-Ray"))
            return server.host_mode and not proxied and ip in ("127.0.0.1", "::1", "::ffff:127.0.0.1")

        def _session_user(self) -> Optional[str]:
            acc = self._session_account()
            return acc.username if acc else None

        def _session_account(self) -> Optional[Account]:
            """La cuenta de la sesión, leída de nuevo cada vez: si la desactivaron o la borraron, la sesión deja de valer."""
            name = self._session_token_user()
            if name is None:
                return None
            acc = server.sv.accounts.get(name)
            if acc is None or not acc.active:
                return None
            return acc

        def _session_token_user(self) -> Optional[str]:
            raw = self.headers.get("Cookie")
            if not raw:
                return None
            jar = cookies.SimpleCookie()
            try:
                jar.load(raw)
            except cookies.CookieError:
                return None
            morsel = jar.get(COOKIE)
            return server.sessions.user_for(morsel.value if morsel else None)

        def _read_json(self, limit: int = MAX_BODY) -> Optional[dict]:
            try:
                length = int(self.headers.get("Content-Length", "0"))
            except ValueError:
                length = -1
            if length < 0 or length > limit:
                self._json(413, {"error": "Petición demasiado grande."})
                return None
            try:
                data = json.loads(self.rfile.read(length).decode("utf-8") or "{}")
            except (ValueError, UnicodeDecodeError):
                self._json(400, {"error": "JSON inválido."})
                return None
            if not isinstance(data, dict):
                self._json(400, {"error": "Se esperaba un objeto JSON."})
                return None
            return data

        def _require_csrf(self) -> bool:
            if self.headers.get(CSRF_HEADER) != "AlertaSilente":
                self._json(403, {"error": "Petición no permitida."})
                return False
            return True

        def _require_user(self, allow_must_change: bool = False) -> Optional[Account]:
            acc = self._session_account()
            if acc is None:
                self._json(401, {"error": "Inicia sesión."})
                return None
            if acc.must_change and not allow_must_change:
                self._json(403, {"error": "Debes elegir una contraseña nueva antes de continuar.", "mustChange": True})
                return None
            return acc

        def _require_admin(self) -> Optional[Account]:
            acc = self._require_user()
            if acc is None:
                return None
            if not acc.is_admin:
                self._json(403, {"error": "Solo un administrador puede hacer esto."})
                return None
            return acc

        def _reauth(self, acc: Account, data: dict) -> bool:
            """Acciones delicadas: se vuelve a pedir la contraseña de quien tiene la sesión."""
            pw = data.get("password", "")
            if not isinstance(pw, str) or not pw or len(pw) > 1024:
                self._json(401, {"error": "Escribe tu contraseña para confirmar."})
                return False
            try:
                server.sv.accounts.reauthenticate(acc, pw)
            except AccountLocked as exc:
                self._json(423, {"error": str(exc)})
                return False
            except AuthError:
                self._json(401, {"error": "La contraseña no es correcta."})
                return False
            return True

        @staticmethod
        def _account_json(a: Account) -> dict:
            return {"username": a.username, "role": a.role, "active": a.active, "hasFace": a.has_face,
                    "mustChange": a.must_change, "lastLogin": a.last_login, "created": a.created}

        # ---------- GET ----------
        def do_GET(self):
            path = urlparse(self.path).path
            if path.startswith("/api/"):
                return self._api_get(path)
            self._static(path)

        def _static(self, path: str):
            rel = unquote(path).lstrip("/") or "index.html"
            target = (server.web_dir / rel).resolve()
            root = server.web_dir.resolve()
            if root not in target.parents and target != root:
                return self._json(404, {"error": "No encontrado."})
            if target.is_dir():
                target = target / "index.html"
            if not target.is_file():
                return self._json(404, {"error": "No encontrado."})
            ctype = mimetypes.guess_type(str(target))[0] or "application/octet-stream"
            if ctype.startswith("text/") or ctype in ("application/json", "application/manifest+json"):
                ctype += "; charset=utf-8"
            size = target.stat().st_size
            self.send_response(200)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(size))
            cache = "no-cache" if target.name in ("index.html", "sw.js") else "public, max-age=3600"
            self.send_header("Cache-Control", cache)
            self._security_headers()
            self.end_headers()
            with open(target, "rb") as f:
                while chunk := f.read(65536):
                    self.wfile.write(chunk)

        def _api_get(self, path: str):
            if path == "/api/hello":
                acc, st = self._session_account(), server.sv.accounts
                return self._json(200, {"app": "AlertaSilente", "server": True, "accounts": st.has_accounts(),
                                        "setup": st.needs_setup(), "user": acc.username if acc else None,
                                        "role": acc.role if acc else None, "mustChange": bool(acc and acc.must_change),
                                        "registration": st.policy_bool("allow_registration") and not st.needs_setup(),
                                        "faceLogin": st.policy_bool("face_login"),
                                        "anyFace": st.face_login_available(),
                                        "host": self._is_host(),
                                        "lan": bool(server.lan_server or server.lan)})
            if path == "/api/me":
                acc = self._require_user(allow_must_change=True)
                return self._json(200, self._account_json(acc)) if acc else None
            if path.startswith("/api/admin/"):
                return self._admin_get(path)
            user = self._require_user()
            if user is None:
                return
            if path == "/api/room-stream":
                return self._room_stream(user.username)
            if path.startswith("/api/host/"):
                return self._host_get(path, user)
            if path == "/api/room-qr":
                from .room_qr import room_qr_svg

                room = parse_qs(urlparse(self.path).query).get("room", [""])[0]
                if not room or len(room) > 64:
                    return self._json(400, {"error": "Sala inválida."})
                try:
                    code = server.rooms.invitation_code(room, user.username)
                    owner = server.shared or server
                    data = room_qr_svg(owner.public_url() or server.url, code)
                except PermissionError as exc:
                    return self._json(403, {"error": str(exc)})
                except ValueError as exc:
                    return self._json(409, {"error": str(exc)})
                except ImportError:
                    return self._json(503, {"error": "Usa el código de invitación."})
                self.send_response(200);self.send_header("Content-Type","image/svg+xml");self.send_header("Content-Length",str(len(data)))
                self.send_header("Cache-Control","no-store");self._security_headers();self.end_headers();self.wfile.write(data)
                return
            if path == "/api/profile-settings":
                try:profile=json.loads(server.sv.db.get_pref("ui:"+user.username) or "{}")
                except ValueError:profile={}
                return self._json(200,profile)
            if path == "/api/settings":
                return self._json(200, settings_to_web(server.sv.settings))
            if path == "/api/events/export":
                return self._export_events()
            if path == "/api/adaptation":
                from .adaptation import explain
                sv = server.sv
                return self._json(200, {"adaptive": sv.settings.adaptive, "offsets": explain(sv.settings.threshold_offsets),
                                        "feedback": len(sv.db.feedback_list(limit=10_000))})
            if path == "/api/events":
                q = parse_qs(urlparse(self.path).query)
                try:
                    limit = max(1, min(500, int(q.get("limit", ["100"])[0])))
                except ValueError:
                    limit = 100
                return self._json(200, server.sv.db.search_events(limit=limit))
            if path == "/api/stream":
                return self._stream()
            self._json(404, {"error": "No encontrado."})

        def _export_events(self):
            """Descarga del historial de la PC: CSV (hoja de cálculo) o JSON (respaldo con correcciones). Nunca audio."""
            fmt = parse_qs(urlparse(self.path).query).get("format", ["csv"])[0]
            stamp = time.strftime("%Y%m%d-%H%M")
            if fmt == "json":
                body = json.dumps(server.sv.db.export_bundle(), ensure_ascii=False, indent=1).encode("utf-8")
                ctype, name = "application/json; charset=utf-8", f"alertasilente-respaldo-{stamp}.json"
            elif fmt == "csv":
                body = ("\ufeff" + server.sv.db.export("csv")).encode("utf-8")       # BOM: Excel abre bien las tildes
                ctype, name = "text/csv; charset=utf-8", f"alertasilente-historial-{stamp}.csv"
            else:
                return self._json(400, {"error": "Formato no soportado: usa csv o json."})
            self.send_response(200)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Content-Disposition", f'attachment; filename="{name}"')
            self.send_header("Cache-Control", "no-store")
            self._security_headers()
            self.end_headers()
            self.wfile.write(body)

        def _stream(self, source=None):
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Connection", "keep-alive")
            self._security_headers()
            self.end_headers()
            source = source or server.broadcaster
            q = source.subscribe()
            try:
                self.wfile.write(b"retry: 3000\nevent: ping\ndata: {}\n\n")
                self.wfile.flush()
                while server.running:
                    try:
                        payload = dict(q.get(timeout=15))
                        name = payload.pop("_event", "alert")
                        msg = f"event: {name}\ndata: {json.dumps(payload, ensure_ascii=False)}\n\n".encode("utf-8")
                    except queue.Empty:
                        msg = b"event: ping\ndata: {}\n\n"          # latido visible: el cliente detecta cortes y reconecta
                    self.wfile.write(msg)
                    self.wfile.flush()
            except (BrokenPipeError, ConnectionResetError, ssl.SSLError, OSError):
                pass
            finally:
                source.unsubscribe(q)
                self.close_connection = True

        def _room_stream(self, username: str):
            room = parse_qs(urlparse(self.path).query).get("room", [""])[0]
            try:
                server.rooms.handle(username, {"op": "read", "room": room, "after": 2 ** 62})   # comprueba que es miembro
            except ValueError as exc:
                return self._json(403, {"error": str(exc)})
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Connection", "keep-alive")
            self._security_headers()
            self.end_headers()
            q = server.hub.subscribe(room, username)
            try:
                self.wfile.write(b"retry: 3000\nevent: ping\ndata: {}\n\n")
                self.wfile.flush()
                while server.running:
                    try:
                        ev = q.get(timeout=15)
                        if ev.get("type") == "kicked" and ev.get("user") == username:
                            self.wfile.write(b"event: room\ndata: {\"type\": \"kicked\"}\n\n")
                            break
                        msg = f"event: room\ndata: {json.dumps(ev, ensure_ascii=False)}\n\n".encode("utf-8")
                    except queue.Empty:
                        msg = b"event: ping\ndata: {}\n\n"          # latido visible: el cliente detecta cortes y reconecta
                    self.wfile.write(msg)
                    self.wfile.flush()
            except (BrokenPipeError, ConnectionResetError, ssl.SSLError, OSError):
                pass
            finally:
                server.hub.unsubscribe(room, q)
                self.close_connection = True

        def _publish_room_events(self, username, result):
            for room, ev in result.pop("_events", []) or []:
                if ev.get("type") == "state":
                    try:
                        info = server.rooms.handle(username, {"op": "read", "room": room, "after": 2 ** 62})
                        ev = {"type": "state", "speaker": info["speaker"], "until": info["until"], "hands": info["hands"],
                              "mode": info["mode"], "locked": info["locked"], "members": info["members"],
                              "name": info["name"], "code": info["code"], "online": server.hub.online(room)}
                    except ValueError:
                        continue
                if ev.get("type") == "say" and ev.get("speaker") in ("host", "all") and server.host_mode:
                    try:
                        server.sv.speak(ev["text"])         # altavoz de la mesa: la PC lo dice en voz alta
                    except Exception:
                        log.warning("No se pudo usar la voz sintética de la PC", exc_info=True)
                server.hub.publish(room, ev)

        def _room_live(self, username, data):
            """Texto parcial mientras alguien habla («Lucía está hablando…»). No se guarda: solo se reparte."""
            room = data.get("room")
            text = data.get("text", "")
            if not isinstance(room, str) or not isinstance(text, str) or len(text) > 400:
                return self._json(422, {"error": "Datos inválidos."})
            try:
                info = server.rooms.handle(username, {"op": "read", "room": room, "after": 2 ** 62})
            except ValueError as exc:
                return self._json(403, {"error": str(exc)})
            from .rooms import color_for
            prof = next((m for m in info["members"] if m["user"] == username), {"avatar": "user", "color": color_for(username)})
            server.hub.publish(room, {"type": "partial", "user": username, "text": text.strip(), "color": prof["color"],
                                      "avatar": prof["avatar"]}, exclude_user=username)
            return self._json(200, {"ok": True})

        # ---------- modo anfitrión (solo peticiones locales) ----------
        def _host_get(self, path, acc):
            if not self._is_host():
                return self._json(403, {"error": "Solo disponible en la ventana de la computadora."})
            if path == "/api/host/status":
                return self._json(200, server.host_status())
            if path == "/api/host/stream":
                return self._stream(server.host_events)
            if path == "/api/host/qr":
                q = parse_qs(urlparse(self.path).query)
                if not server.lan_server:
                    return self._json(409, {"error": "Activa primero el acceso de los teléfonos."})
                which = q.get("target", ["lan"])[0]
                target = server.lan_server.url
                if which == "remote":
                    if not (server.tunnel and server.tunnel.url):
                        return self._json(409, {"error": "El enlace por internet no está activo."})
                    target = server.tunnel.url + "/"
                elif which.startswith("ip:"):            # dirección de Tailscale / ZeroTier
                    ok = {o["ip"] for o in server.remote_status()["overlay"]}
                    if which[3:] not in ok:
                        return self._json(400, {"error": "Dirección desconocida."})
                    target = f"https://{which[3:]}:{server.lan_server.actual_port}/"
                code = q.get("code", [""])[0]
                if code.isdigit() and len(code) == 4:
                    target = target.rstrip("/") + "/#/rooms?code=" + code
                try:
                    import io
                    import segno
                except ImportError:
                    return self._json(503, {"error": "Instala «segno» para ver el código QR.", "url": target})
                out = io.BytesIO()
                segno.make(target, micro=False).save(out, kind="svg", scale=6, border=2, dark="#0B2F36")
                data = out.getvalue()
                self.send_response(200)
                self.send_header("Content-Type", "image/svg+xml")
                self.send_header("Content-Length", str(len(data)))
                self.send_header("Cache-Control", "no-store")
                self._security_headers()
                self.end_headers()
                self.wfile.write(data)
                return
            self._json(404, {"error": "No encontrado."})

        def _host_post(self, path, acc, data):
            if not self._is_host():
                return self._json(403, {"error": "Solo disponible en la ventana de la computadora."})
            sv = server.sv
            try:
                if path == "/api/host/monitor":
                    if data.get("on"):
                        def status(result, latency_ms, alerts, window=None):
                            now = time.time()
                            if now - server._last_status < 0.9:
                                return
                            server._last_status = now
                            top = result.top(3) if result is not None else []
                            server.publish_host("status", {"top": [[n, round(float(v), 3)] for n, v in top],
                                                           "latencyMs": round(latency_ms, 1)})
                        sv.start_monitoring(on_status=status, on_error=lambda e: server.publish_host(
                            "error", {"message": f"Monitoreo detenido: {e}"}))
                    else:
                        sv.stop_monitoring()
                elif path == "/api/host/ambient":
                    if data.get("op") != "forget":
                        return self._json(400, {"error": "Operación desconocida."})
                    sv.forget_ambient()
                    if sv._mon_queue is not None and sv.settings.ambient_filter:
                        sv.ambient = sv._load_ambient()
                elif path == "/api/host/lan":
                    if data.get("on"):
                        server.start_lan()
                    else:
                        server.stop_lan()
                elif path == "/api/host/remote":
                    if data.get("on") is True:
                        server.start_remote()
                    elif data.get("on") is False:
                        server.stop_remote()
                    else:
                        return self._json(400, {"error": "Indica on: true o false."})
                elif path == "/api/host/speak":
                    text = data.get("text")
                    if not isinstance(text, str) or not text.strip() or len(text) > 600:
                        return self._json(422, {"error": "Escribe un texto corto."})
                    sv.speak(text.strip())
                elif path == "/api/host/captions":
                    if data.get("on") is True:
                        started = sv.start_captions(lambda t: server.publish_host("caption", {"text": t, "ts": time.time()}),
                                                    lambda e: server.publish_host("captionError", {"message": str(e)}))
                        if not started:
                            return self._json(503, {"error": "No se pudo abrir el micrófono de la PC."})
                    elif data.get("on") is False:
                        sv.stop_captions()
                    else:
                        return self._json(400, {"error": "Indica on: true o false."})
                elif path == "/api/host/simulate":
                    key = data.get("key")
                    from .config import DEFAULT_RULES
                    if key not in DEFAULT_RULES:
                        return self._json(422, {"error": "Sonido desconocido."})
                    sv.simulate_event(key)
                elif path == "/api/host/custom":
                    return self._host_custom(data)
                else:
                    return self._json(404, {"error": "No encontrado."})
            except Exception as exc:                      # micrófono ausente, modelo sin instalar, etc.
                log.warning("Acción de anfitrión fallida: %s", exc)
                return self._json(503, {"error": str(exc) or type(exc).__name__})
            return self._json(200, server.host_status())

        def _host_custom(self, data):
            sv = server.sv
            op = data.get("op")
            if op == "consent":
                new = Settings.from_json(sv.settings.to_json())
                new.consent_custom_recording = bool(data.get("value"))
                sv.update_settings(new)
            elif op == "record":
                name = data.get("name") if not data.get("background") else "__fondo__"
                from .custom_sounds import BACKGROUND
                name = BACKGROUND if data.get("background") else name
                if not isinstance(name, str) or not name.strip() or len(name) > 40:
                    return self._json(422, {"error": "Escribe un nombre para tu sonido."})
                if not data.get("background") and not sv.settings.consent_custom_recording:
                    return self._json(422, {"error": "Primero autoriza guardar las características de tus sonidos."})
                count = sv.record_custom_example(name.strip(), 3.0)
                return self._json(200, {**server.host_status(), "count": count})
            elif op == "train":
                stats = sv.train_custom(int(data.get("priority", 2)) if str(data.get("priority", 2)).isdigit() else 2)
                return self._json(200, {**server.host_status(), "accuracy": stats.get("cv_accuracy")})
            elif op == "remove":
                name = data.get("name")
                if not isinstance(name, str):
                    return self._json(422, {"error": "Falta el nombre."})
                sv.remove_custom(name)
            else:
                return self._json(404, {"error": "Operación desconocida."})
            return self._json(200, server.host_status())

        # ---------- POST / PUT ----------
        def do_POST(self):
            self._write_method(urlparse(self.path).path)

        def do_PUT(self):
            self._write_method(urlparse(self.path).path)

        def _write_method(self, path: str):
            if not path.startswith("/api/"):
                return self._json(404, {"error": "No encontrado."})
            if not self._require_csrf():
                return
            if path == "/api/login":
                return self._login()
            if path == "/api/register":
                return self._register()
            if path == "/api/face/login":
                return self._face_login()
            if path == "/api/logout":
                jar = cookies.SimpleCookie(self.headers.get("Cookie") or "")
                server.sessions.close(jar[COOKIE].value if COOKIE in jar else None)
                return self._json(200, {"ok": True}, [("Set-Cookie", self._cookie("", 0))])
            if path == "/api/change-password":
                return self._change_password()
            if path == "/api/host/dictate":           # antes de iniciar sesión: solo desde la ventana de la propia PC
                return self._host_dictate()
            if path.startswith("/api/admin/"):
                return self._admin_post(path)
            user = self._require_user()
            if user is None:
                return
            if path.startswith("/api/face/") or path == "/api/delete-account":
                return self._self_service(path, user)
            if path == "/api/events/import":
                return self._import_events(user)
            data = self._read_json()
            if data is None:
                return
            if path.startswith("/api/host/"):
                return self._host_post(path, user, data)
            if path == "/api/room-live" and self.command == "POST":
                return self._room_live(user.username, data)
            if path == "/api/profile-settings" and self.command=="PUT":
                prefs={k:data[k] for k in ("theme","captionLang","fontScale","highContrast") if k in data}
                server.sv.db.set_pref("ui:"+user.username,json.dumps(prefs))
                return self._json(200,{"ok":True})
            if path == "/api/devices" and self.command == "POST":
                try:
                    if data.get("op") == "pushKey":
                        import pywebpush
                        return self._json(200, {"key":server.sync.push_key()[0]})
                    return self._json(200,server.sync.poll(user.username,data))
                except ImportError:
                    return self._json(503,{"error":"Instala el grupo celular con pywebpush en la PC."})
                except (ValueError,TypeError):
                    return self._json(422,{"error":"Datos del dispositivo inválidos."})
            if path == "/api/voice" and self.command == "POST":
                try:return self._json(200, server.voice.process(user.username,data))
                except (ValueError,TypeError):return self._json(422,{"error":"No se pudo usar esa muestra en esta sala."})
                except ImportError:return self._json(503,{"error":"Instala las dependencias de voz en la PC y prepara Whisper."})
                except Exception:return self._json(503,{"error":"Modelo de voz no disponible. Comprueba CAM++ y Whisper en la PC."})
            if path == "/api/rooms" and self.command == "POST":
                try:
                    result=server.rooms.handle(user.username,data)
                    self._publish_room_events(user.username,result)
                    if data.get("op")=="list":
                        for r in result.get("rooms",[]):
                            r["online"]=sorted(server.hub.online(r["id"]))
                    ticket_notice=result.pop("notice",None)
                    if ticket_notice:
                        target,payload=ticket_notice
                        payload["eventId"],_=server.sync.store(payload,target)
                        server.sync.push(payload,target)
                        server.broadcaster.publish({**payload,"_event":"ticket","user":target})
                    return self._json(200, result)
                except ValueError as exc:
                    return self._json(422, {"error": str(exc)})
            if path == "/api/settings" and self.command == "PUT":
                if not (user.is_admin or self._is_host()):
                    return self._json(403, {"error": "Solo un administrador cambia la detección de la PC."})
                problems = server.sv.update_settings(settings_from_web(server.sv.settings, data))
                if problems:
                    return self._json(422, {"error": " ".join(problems)})
                return self._json(200, settings_to_web(server.sv.settings))
            if path == "/api/feedback" and self.command == "POST":
                key, verdict = data.get("key"), data.get("verdict")
                ev = data.get("eventTs")
                if (not isinstance(key, str) or not 0 < len(key) <= 80 or verdict not in ("falsa", "ok")
                        or (ev is not None and (isinstance(ev, bool) or not isinstance(ev, (int, float))))):
                    return self._json(422, {"error": "Corrección inválida."})
                from .adaptation import explain
                offsets = server.sv.record_feedback(key, verdict, user.username, ev)
                return self._json(200, {"ok": True, "offsets": explain(offsets)})
            if path == "/api/adaptation" and self.command == "POST":
                if not (user.is_admin or self._is_host()):
                    return self._json(403, {"error": "Solo un administrador cambia la detección de la PC."})
                sv = server.sv
                if data.get("op") == "reset":
                    sv.db.clear_feedback()
                elif data.get("op") == "toggle" and isinstance(data.get("on"), bool):
                    sv.engine.mutate(lambda: setattr(sv.settings, "adaptive", data["on"]))
                    sv.save_settings()
                else:
                    return self._json(400, {"error": "Operación desconocida."})
                from .adaptation import explain
                return self._json(200, {"adaptive": sv.settings.adaptive, "offsets": explain(sv.relearn())})
            if path == "/api/events" and self.command == "POST":
                try:
                    alert = Alert(key=str(data["key"])[:40], title=str(data["title"])[:80], message="",
                                  priority=Priority(int(data["priority"])), confidence=min(1.0, max(0.0, float(data["confidence"]))),
                                  source="mobile", repeats=max(1, min(999, int(data.get("repeats", 1)))))
                except (KeyError, ValueError, TypeError):
                    return self._json(422, {"error": "Evento inválido."})
                if data.get("eventId"):
                    eid=user.username+":"+str(data["eventId"])[:100]
                    payload={"key":alert.key,"title":alert.title,"message":str(data.get("message",""))[:180],"priority":int(alert.priority),"confidence":alert.confidence,
                             "source":"mobile","timestamp":data.get("timestamp"),"repeats":alert.repeats}
                    latency=data.get("latencyMs")
                    server.sync.store(payload,user.username,eid,(alert,latency if isinstance(latency,(int,float)) else None))
                    return self._json(200,{"ok":True})
                server.sv.db.add_event(alert, data.get("latencyMs") if isinstance(data.get("latencyMs"), (int, float)) else None)
                return self._json(200, {"ok": True})
            self._json(404, {"error": "No encontrado."})

        def _cookie(self, token: str, max_age: int) -> str:
            attrs = [f"{COOKIE}={token}", "Path=/", "HttpOnly", "SameSite=Strict", f"Max-Age={max_age}"]
            if server.https or os.environ.get("ALERTASILENTE_SECURE_COOKIES") == "1":
                attrs.append("Secure")
            return "; ".join(attrs)

        def _login(self):
            data = self._read_json()
            if data is None:
                return
            username, password = data.get("username", ""), data.get("password", "")
            if not isinstance(username, str) or not isinstance(password, str) or len(password) > 1024:
                return self._json(400, {"error": "Datos inválidos."})
            try:
                account = server.sv.accounts.verify(username, password)
            except AccountLocked as exc:
                return self._json(423, {"error": str(exc)})
            except AuthError as exc:
                return self._json(401, {"error": str(exc)})
            self._open_session(account)

        def _open_session(self, account: Account):
            token = server.sessions.open(account.username)
            self._json(200, {"ok": True, "user": account.username, "role": account.role,
                             "mustChange": account.must_change}, [("Set-Cookie", self._cookie(token, 12 * 3600))])

        def _register(self):
            data = self._read_json()
            if data is None:
                return
            st = server.sv.accounts
            setup_here = st.needs_setup() and self._is_host()
            if st.needs_setup() and not setup_here:
                return self._json(403, {"error": "Todavía no hay cuentas. La primera, la del administrador, se crea en la "
                                                 "aplicación de la computadora."})
            if not setup_here and not st.policy_bool("allow_registration"):
                return self._json(403, {"error": "El administrador desactivó el registro de cuentas nuevas."})
            now = time.time()
            server._registrations[:] = [t for t in server._registrations if now - t < 3600]
            if len(server._registrations) >= 10:
                return self._json(429, {"error": "Demasiados registros seguidos. Prueba más tarde."})
            username, password = data.get("username", ""), data.get("password", "")
            if not isinstance(username, str) or not isinstance(password, str) or len(password) > 1024:
                return self._json(400, {"error": "Datos inválidos."})
            try:
                account = st.register(username, password)
            except AccountError as exc:
                return self._json(422, {"error": str(exc)})
            server._registrations.append(now)
            self._open_session(account)

        def _change_password(self):
            acc = self._require_user(allow_must_change=True)
            if acc is None:
                return
            data = self._read_json()
            if data is None:
                return
            old, new = data.get("old", ""), data.get("new", "")
            if not isinstance(old, str) or not isinstance(new, str) or len(old) > 1024 or len(new) > 1024:
                return self._json(400, {"error": "Datos inválidos."})
            try:
                server.sv.accounts.change_password(acc.username, old, new)
            except AccountLocked as exc:
                return self._json(423, {"error": str(exc)})
            except AuthError as exc:
                return self._json(401, {"error": str(exc)})
            except AccountError as exc:
                return self._json(422, {"error": str(exc)})
            self._json(200, {"ok": True})

        def _import_events(self, user: Account):
            if not (user.is_admin or self._is_host()):
                return self._json(403, {"error": "Solo un administrador importa historial en la PC."})
            data = self._read_json(IMPORT_BODY)
            if data is None:
                return
            try:
                added = server.sv.db.import_bundle(data)
            except ValueError as exc:
                return self._json(422, {"error": str(exc)})
            from .adaptation import explain
            return self._json(200, {**added, "offsets": explain(server.sv.relearn())})

        # ---------- dictado de credenciales en la PC (Whisper) ----------
        def _host_dictate(self):
            """Dicta usuario o contraseña con el micrófono de la PC. Solo responde a 127.0.0.1 en modo anfitrión.

            Un dictado a la vez (409 si ya hay otro). El texto reconocido no se registra en los logs."""
            if not self._is_host():
                return self._json(403, {"error": "Solo disponible en la ventana de la computadora."})
            data = self._read_json()
            if data is None:
                return
            kind = data.get("kind")
            if kind not in ("username", "password"):
                return self._json(400, {"error": "Tipo de dictado inválido."})
            if not server._dictation_lock.acquire(blocking=False):
                return self._json(409, {"error": "Ya hay un dictado en curso."})
            try:
                res = server.sv.dictate(kind)
            except DictationUnavailable as exc:
                return self._json(503, {"error": str(exc)})
            except Exception:
                log.warning("Fallo del dictado en la PC", exc_info=False)
                return self._json(503, {"error": "No se pudo usar el micrófono de la PC. Revisa «python backend/main.py doctor»."})
            finally:
                server._dictation_lock.release()
            if not res.value:
                return self._json(422, {"error": "No se escuchó nada. Inténtalo otra vez."})
            return self._json(200, {"value": res.value, "notes": list(res.notes)})

        # ---------- rostro y datos propios ----------
        def _face_login(self):
            data = self._read_json()
            if data is None:
                return
            username = data.get("username")
            if username is not None and (not isinstance(username, str) or len(username) > 64):
                return self._json(400, {"error": "Datos inválidos."})
            try:
                vector = login_from_observations(observations_from_client(data.get("observations")))
                account = server.sv.accounts.verify_face(vector, username or None)
            except AccountLocked as exc:
                return self._json(423, {"error": str(exc)})
            except (FaceError, AuthError) as exc:
                return self._json(401, {"error": str(exc)})
            self._open_session(account)

        def _self_service(self, path: str, acc: Account):
            data = self._read_json(FACE_ENROLL_BODY if path == "/api/face/enroll" else MAX_BODY)
            if data is None:
                return
            st = server.sv.accounts
            if path == "/api/face/enroll":
                if not self._reauth(acc, data):
                    return
                try:
                    vectors = enrollment_from_observations(observations_from_client(data.get("observations"), MAX_CLIENT_ENROLL))
                    st.enroll_face(acc.username, vectors)
                    if acc.is_admin and data.get("allowAdminFace") is True:
                        st.set_policy(acc, "face_admin", True)      # ya confirmó con su contraseña
                except (FaceError, AccountError) as exc:
                    return self._json(422, {"error": str(exc)})
                note = ""
                if acc.is_admin and not st.policy_bool("face_admin"):
                    note = ("Por seguridad, las cuentas de administrador entran con contraseña. Puedes permitir el rostro "
                            "para administradores en Administración → Reglas.")
                return self._json(200, {"ok": True, "hasFace": True, "templates": len(vectors), "note": note})
            if path == "/api/face/remove":
                st.remove_face(acc.username)
                return self._json(200, {"ok": True, "hasFace": False})
            if path == "/api/delete-account":
                if not self._reauth(acc, data):
                    return
                try:
                    st.delete(acc.username, actor=acc.username)
                except AccountError as exc:
                    return self._json(422, {"error": str(exc)})
                return self._json(200, {"ok": True}, [("Set-Cookie", self._cookie("", 0))])
            self._json(404, {"error": "No encontrado."})

        # ---------- administración ----------
        def _admin_get(self, path: str):
            acc = self._require_admin()
            if acc is None:
                return
            st = server.sv.accounts
            if path == "/api/admin/users":
                return self._json(200, {"users": [self._account_json(a) for a in st.list_users()]})
            if path == "/api/admin/policy":
                return self._json(200, {k: st.policy_bool(k) for k in POLICY_DEFAULTS})
            if path == "/api/admin/audit":
                return self._json(200, {"entries": st.audit_log(acc, 200)})
            self._json(404, {"error": "No encontrado."})

        def _admin_post(self, path: str):
            acc = self._require_admin()
            if acc is None:
                return
            data = self._read_json()
            if data is None:
                return
            st = server.sv.accounts
            target = data.get("username", "")
            if path != "/api/admin/policy" and (not isinstance(target, str) or not target or len(target) > 64):
                return self._json(400, {"error": "Falta el usuario."})
            if not self._reauth(acc, data):
                return
            try:
                if path == "/api/admin/users":
                    role = data.get("role", "user")
                    pw = data.get("newPassword", "")
                    if not isinstance(role, str) or not isinstance(pw, str):
                        return self._json(400, {"error": "Datos inválidos."})
                    st.admin_create(acc, target, pw, role)
                elif path == "/api/admin/role":
                    role = data.get("role")
                    if role not in ROLES:
                        return self._json(422, {"error": "Rol desconocido."})
                    st.admin_set_role(acc, target, role)
                    server.sessions.close_user(target)
                elif path == "/api/admin/active":
                    st.admin_set_active(acc, target, bool(data.get("active")))
                    if not data.get("active"):
                        server.sessions.close_user(target)
                elif path == "/api/admin/reset":
                    pw = data.get("newPassword", "")
                    if not isinstance(pw, str):
                        return self._json(400, {"error": "Datos inválidos."})
                    st.admin_reset_password(acc, target, pw)
                    server.sessions.close_user(target)
                elif path == "/api/admin/unlock":
                    st.admin_unlock(acc, target)
                elif path == "/api/admin/remove-face":
                    st.admin_remove_face(acc, target)
                elif path == "/api/admin/delete":
                    st.admin_delete(acc, target)
                    server.sessions.close_user(target)
                elif path == "/api/admin/policy":
                    key = data.get("key")
                    if key not in POLICY_DEFAULTS or not isinstance(data.get("value"), bool):
                        return self._json(422, {"error": "Ajuste desconocido."})
                    st.set_policy(acc, key, data["value"])
                else:
                    return self._json(404, {"error": "No encontrado."})
            except PermissionDenied as exc:
                return self._json(403, {"error": str(exc)})
            except AccountError as exc:
                return self._json(422, {"error": str(exc)})
            self._json(200, {"ok": True})

    return Handler
