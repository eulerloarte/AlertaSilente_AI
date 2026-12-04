"""Conexión desde OTRAS redes (edición 5): teléfonos que no están en el mismo Wi-Fi que la PC.

Dos caminos, los dos sin abrir puertos del router ni configurar nada técnico:

1. **Enlace por internet (Cloudflare Quick Tunnel, gratis y sin cuenta).** La PC lanza `cloudflared`, que abre una
   conexión SALIENTE hacia Cloudflare y recibe una dirección pública `https://<palabras>.trycloudflare.com`. El teléfono
   la abre desde cualquier red (datos móviles, otro Wi-Fi). El certificado es real (no aparece el aviso de seguridad), así
   que el micrófono y la cámara funcionan en el navegador. El enlace cambia cada vez que se activa y se apaga al cerrar.
   El túnel apunta al servidor de los teléfonos (HTTPS, sin «modo anfitrión»): desde internet NUNCA se llega a las
   funciones de la ventana de la PC. Cada persona entra con su cuenta (contraseña con PBKDF2 y bloqueo tras intentos).
2. **Red privada (Tailscale o ZeroTier).** Si la PC y los teléfonos tienen Tailscale con la misma cuenta, la PC tiene una
   IP 100.x.y.z alcanzable desde cualquier red, cifrada de punta a punta y sin enlace público. Aquí solo se detecta y se
   muestra en un QR.

`cloudflared` se descarga una vez desde GitHub (releases oficiales de Cloudflare) a data/bin/. Si la descarga no es
posible, se explica cómo instalarlo a mano.
"""
from __future__ import annotations

import ipaddress
import logging
import os
import platform
import re
import shutil
import stat
import subprocess
import threading
import urllib.request
from pathlib import Path
from typing import Callable, Optional

from .config import DATA_DIR

log = logging.getLogger(__name__)

URL_RE = re.compile(r"https://[a-z0-9-]+\.trycloudflare\.com")
RELEASES = "https://github.com/cloudflare/cloudflared/releases/latest/download/"
CGNAT = ipaddress.ip_network("100.64.0.0/10")      # rango que usa Tailscale


def asset_name(system: Optional[str] = None, machine: Optional[str] = None) -> Optional[str]:
    """Nombre del archivo oficial de cloudflared para este sistema (o None si no hay uno)."""
    system = (system or platform.system()).lower()
    machine = (machine or platform.machine()).lower()
    arch = "arm64" if machine in ("arm64", "aarch64") else "386" if machine in ("i386", "i686", "x86") else "amd64"
    if system == "windows":
        return f"cloudflared-windows-{arch}.exe"
    if system == "linux":
        return f"cloudflared-linux-{arch}"
    if system == "darwin":
        return f"cloudflared-darwin-{'arm64' if arch == 'arm64' else 'amd64'}.tgz"
    return None


def local_binary(bin_dir: Optional[Path] = None) -> Path:
    bin_dir = Path(bin_dir or DATA_DIR / "bin")
    return bin_dir / ("cloudflared.exe" if platform.system() == "Windows" else "cloudflared")


def find_cloudflared(bin_dir: Optional[Path] = None) -> Optional[str]:
    """cloudflared instalado en el sistema o descargado antes en data/bin/."""
    found = shutil.which("cloudflared")
    if found:
        return found
    local = local_binary(bin_dir)
    return str(local) if local.is_file() else None


def download_cloudflared(bin_dir: Optional[Path] = None, opener: Callable = urllib.request.urlopen,
                         progress: Callable = lambda done, total: None) -> str:
    """Descarga cloudflared desde los releases oficiales de GitHub. Devuelve la ruta del ejecutable."""
    name = asset_name()
    if not name:
        raise RuntimeError("Este sistema no tiene una versión de cloudflared. Instálalo a mano: "
                           "https://developers.cloudflare.com/cloudflare-one/connections/connect-networks/downloads/")
    target = local_binary(bin_dir)
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_suffix(".descarga")
    try:
        with opener(RELEASES + name, timeout=60) as r, open(tmp, "wb") as f:
            total = int(r.headers.get("Content-Length") or 0)
            done = 0
            while True:
                chunk = r.read(1 << 16)
                if not chunk:
                    break
                f.write(chunk)
                done += len(chunk)
                progress(done, total)
        if done < 1_000_000:                     # el binario real pesa decenas de MB
            raise RuntimeError("La descarga de cloudflared llegó incompleta.")
        if name.endswith(".tgz"):
            import tarfile
            with tarfile.open(tmp) as tar:
                member = next(m for m in tar.getmembers() if m.name.endswith("cloudflared") and m.isfile())
                with tar.extractfile(member) as src, open(target, "wb") as dst:
                    shutil.copyfileobj(src, dst)
            tmp.unlink()
        else:
            os.replace(tmp, target)
        target.chmod(target.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
        return str(target)
    except Exception as exc:
        tmp.unlink(missing_ok=True)
        if isinstance(exc, RuntimeError):
            raise
        raise RuntimeError("No se pudo descargar cloudflared (¿hay internet?). Instálalo a mano desde "
                           "https://github.com/cloudflare/cloudflared/releases y vuelve a intentarlo.") from exc


class QuickTunnel:
    """Túnel temporal de Cloudflare hacia el servidor de los teléfonos. Estados: off, starting, on, error."""

    def __init__(self, binary: str, target: str, on_change: Callable[[dict], None] = lambda s: None,
                 popen: Callable = subprocess.Popen):
        self.binary, self.target, self.on_change, self._popen = binary, target, on_change, popen
        self.proc = None
        self.url: Optional[str] = None
        self.state, self.error = "off", ""
        self._lock = threading.Lock()

    def status(self) -> dict:
        return {"state": self.state, "url": self.url, "error": self.error}

    def _set(self, state: str, url: Optional[str] = None, error: str = "") -> None:
        self.state, self.error = state, error
        if url is not None or state in ("off", "error"):
            self.url = url
        try:
            self.on_change(self.status())
        except Exception:                                    # la interfaz nunca debe tumbar el túnel
            log.debug("aviso de túnel falló", exc_info=True)

    def start(self, wait_s: float = 45.0) -> dict:
        """Lanza cloudflared y espera la dirección pública (o un error claro)."""
        with self._lock:
            if self.proc is not None and self.proc.poll() is None:
                return self.status()
            args = [self.binary, "tunnel", "--no-autoupdate", "--url", self.target]
            if self.target.startswith("https://"):
                args.append("--no-tls-verify")              # el servidor local usa certificado propio
            flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
            self._set("starting")
            try:
                self.proc = self._popen(args, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                                        bufsize=1, creationflags=flags)
            except OSError as exc:
                self._set("error", error=f"No se pudo iniciar cloudflared: {exc}")
                return self.status()
            found = threading.Event()
            threading.Thread(target=self._read, args=(self.proc, found), daemon=True, name="cloudflared").start()
        if not found.wait(wait_s) and self.state == "starting":
            self.stop()
            self._set("error", error="Cloudflare no respondió. Revisa la conexión a internet de la PC e inténtalo otra vez.")
        return self.status()

    def _read(self, proc, found: threading.Event) -> None:
        for line in iter(proc.stdout.readline, ""):
            m = URL_RE.search(line)
            if m and self.state == "starting":
                self._set("on", url=m.group(0))
                found.set()
            elif "failed to" in line.lower() and self.state == "starting" and "retry" not in line.lower():
                log.info("cloudflared: %s", line.strip())
        code = proc.wait()
        if self.proc is proc and self.state != "off":       # se cerró solo (sin internet, PC dormida…)
            self._set("error", error=f"El enlace por internet se cerró (código {code}). Vuelve a activarlo.")
        found.set()

    def stop(self) -> None:
        with self._lock:
            proc, self.proc = self.proc, None
        if proc is not None and proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()
        if self.state != "off":
            self._set("off")


def overlay_ips(candidates: list) -> list:
    """Direcciones de redes privadas virtuales que funcionan desde CUALQUIER red (Tailscale 100.x, ZeroTier)."""
    out = []
    for c in candidates:
        try:
            ip = ipaddress.ip_address(c["ip"])
        except ValueError:
            continue
        name = (c.get("adapter") or "").lower()
        if ip in CGNAT or "tailscale" in name:
            out.append({"ip": c["ip"], "kind": "Tailscale"})
        elif "zerotier" in name or name.startswith("zt"):
            out.append({"ip": c["ip"], "kind": "ZeroTier"})
    return out
