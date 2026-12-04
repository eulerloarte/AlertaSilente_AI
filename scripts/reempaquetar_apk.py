"""Actualiza el APK de Android con la interfaz web nueva SIN Android Studio ni el SDK (edición 5).

La app Android es Capacitor: el código nativo (servicio de escucha en segundo plano, plugin MonitorAmbiental, permisos)
está compilado en el APK base y la interfaz completa vive en `assets/public/` (la misma carpeta web/ del proyecto).
Cuando solo cambia la interfaz o la lógica en JavaScript —como en las ediciones 3, 4 y 5— basta con:

  1. copiar web/ (sin service worker ni manifiesto, igual que movil/scripts/prepare-web.mjs) a assets/public/;
  2. alinear el ZIP (las bibliotecas .so a 4 KiB y lo demás sin comprimir a 4 bytes, como `zipalign -p 4`);
  3. firmarlo con el esquema de firma de APK v2 (el que exige Android 7+; este APK pide Android 7 como mínimo).

Uso:
    python scripts/reempaquetar_apk.py --base movil/AlertaSilente-base.apk --out movil/AlertaSilente.apk

La clave de firma de DEPURACIÓN se crea la primera vez en movil/firma/ (no es secreta: sirve para que las siguientes
versiones se instalen encima). Un APK firmado con otra clave no puede actualizar al anterior: Android pide desinstalar.

Si cambia el código nativo (Kotlin/Java) hay que compilar con Gradle: `movil/construir_apk.bat` o el flujo de GitHub.
"""
from __future__ import annotations

import argparse
import datetime
import hashlib
import struct
import sys
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / "frontend" / "web"
SKIP_WEB = {"sw.js", "manifest.webmanifest", "vercel.mjs"}
STORE_EXT = {".tflite", ".onnx", ".wasm", ".traineddata", ".png", ".jpg", ".jpeg", ".wav", ".mp3", ".ogg", ".webp"}
SIG_FILES = (".SF", ".RSA", ".DSA", ".EC")
FIXED_DATE = (2026, 12, 1, 0, 0, 0)          # fechas fijas: el mismo contenido da el mismo APK

APK_SIG_BLOCK_MAGIC = b"APK Sig Block 42"
V2_BLOCK_ID = 0x7109871A
RSA_PKCS1_SHA256 = 0x0103
CHUNK = 1 << 20


# ----------------------------------------------------------------------------- 1. contenido web
def web_files(web_dir: Path = WEB) -> dict:
    """Ruta dentro de assets/public -> bytes. Igual que prepare-web.mjs: sin sw.js ni manifiesto."""
    out = {}
    for p in sorted(web_dir.rglob("*")):
        if p.is_file() and p.name not in SKIP_WEB and not p.name.startswith(".env") and "__pycache__" not in p.parts:
            data = p.read_bytes()
            rel = p.relative_to(web_dir).as_posix()
            if rel == "index.html":
                import re
                data = re.sub(rb'\s*<link rel="manifest"[^>]*>', b"", data)
            out[rel] = data
    return out


def patch_version_code(axml: bytes, new_code: int) -> bytes:
    """Cambia android:versionCode en el AndroidManifest binario (valor entero de tamaño fijo, sin mover nada)."""
    # El atributo versionCode es un entero decimal (tipo 0x10). Se localiza por su nombre en la tabla de cadenas.
    pool_names = _string_pool(axml)
    try:
        idx = pool_names.index("versionCode")
    except ValueError:
        return axml
    pat = struct.pack("<IIIHBB", 0, idx, 0xFFFFFFFF, 8, 0, 0x10)[4:]           # nombre, sin valor crudo, tamaño, tipo
    pos = axml.find(pat)
    if pos < 4:
        return axml
    start = pos + len(pat)
    return axml[:start] + struct.pack("<I", new_code) + axml[start + 4:]


def _string_pool(axml: bytes) -> list:
    """Cadenas del primer bloque StringPool de un XML binario de Android (UTF-16 o UTF-8)."""
    off = 8                                                     # cabecera del documento
    typ, hsize, size = struct.unpack_from("<HHI", axml, off)
    if typ != 0x0001:
        return []
    count, _styles, flags, strings_start, _ = struct.unpack_from("<IIIII", axml, off + 8)
    offsets = struct.unpack_from(f"<{count}I", axml, off + hsize)
    base, utf8, out = off + strings_start, bool(flags & 0x100), []
    for o in offsets:
        p = base + o
        if utf8:
            n = axml[p]; p += 2 if n & 0x80 else 1
            m = axml[p]
            if m & 0x80:
                m = ((m & 0x7F) << 8) | axml[p + 1]; p += 2
            else:
                p += 1
            out.append(axml[p:p + m].decode("utf-8", "replace"))
        else:
            n = struct.unpack_from("<H", axml, p)[0]; p += 2
            if n & 0x8000:
                n = ((n & 0x7FFF) << 16) | struct.unpack_from("<H", axml, p)[0]; p += 2
            out.append(axml[p:p + n * 2].decode("utf-16-le", "replace"))
    return out


def rebuild(base_apk: Path, out_zip: Path, files: dict, version_code: int | None = None) -> dict:
    """Copia el APK base cambiando assets/public/ por `files`. Devuelve un resumen."""
    kept = replaced = 0
    with zipfile.ZipFile(base_apk) as src, zipfile.ZipFile(out_zip, "w") as dst:
        old_public = {i.filename: i for i in src.infolist() if i.filename.startswith("assets/public/")}
        for info in src.infolist():
            name = info.filename
            if name.startswith("assets/public/") and not name.startswith("assets/public/cordova"):
                continue                                            # se reemplaza con la web nueva
            if name.startswith("META-INF/") and (name.endswith(SIG_FILES) or name == "META-INF/MANIFEST.MF"):
                continue                                            # firmas antiguas (v1)
            data = src.read(name)
            if name == "AndroidManifest.xml" and version_code:
                data = patch_version_code(data, version_code)
            zi = zipfile.ZipInfo(name, date_time=FIXED_DATE)
            zi.compress_type, zi.external_attr = info.compress_type, info.external_attr
            dst.writestr(zi, data)
            kept += 1
        for rel, data in sorted(files.items()):
            name = "assets/public/" + rel
            zi = zipfile.ZipInfo(name, date_time=FIXED_DATE)
            prev = old_public.get(name)
            stored = (prev.compress_type == zipfile.ZIP_STORED) if prev else Path(rel).suffix.lower() in STORE_EXT
            zi.compress_type = zipfile.ZIP_STORED if stored else zipfile.ZIP_DEFLATED
            zi.external_attr = 0o644 << 16
            dst.writestr(zi, data, compresslevel=9 if not stored else None)
            replaced += 1
    return {"nativos_y_recursos": kept, "archivos_web": replaced}


# ----------------------------------------------------------------------------- 2. alineación
def align(src: Path, dst: Path) -> None:
    from repro_apk.zipalign import zipalign
    zipalign(str(src), str(dst), page_align=True)


# ----------------------------------------------------------------------------- 3. firma v2
def _lp(b: bytes) -> bytes:
    return struct.pack("<I", len(b)) + b


def _zip_sections(apk: bytes) -> tuple:
    eocd = apk.rfind(b"PK\x05\x06", max(0, len(apk) - 65557))
    if eocd < 0:
        raise ValueError("No es un ZIP válido (sin EOCD).")
    cd_size, cd_off = struct.unpack_from("<II", apk, eocd + 12)
    return cd_off, cd_size, eocd


def _chunked_digest(parts: list) -> bytes:
    """Resumen del esquema v2: SHA-256 por trozos de 1 MiB y luego SHA-256 de todos los resúmenes."""
    digests = []
    for part in parts:
        for i in range(0, len(part), CHUNK):
            c = part[i:i + CHUNK]
            digests.append(hashlib.sha256(b"\xa5" + struct.pack("<I", len(c)) + c).digest())
    return hashlib.sha256(b"\x5a" + struct.pack("<I", len(digests)) + b"".join(digests)).digest()


def apk_content_digest(section1: bytes, central_dir: bytes, eocd: bytes, cd_offset_value: int) -> bytes:
    """Resumen de las secciones 1 (entradas), 3 (directorio central) y 4 (EOCD). En el EOCD el offset del directorio
    central se reemplaza por el inicio del bloque de firma, tal como lo exige el esquema v2."""
    tail = bytearray(eocd)
    struct.pack_into("<I", tail, 16, cd_offset_value)
    return _chunked_digest([section1, central_dir, bytes(tail)])


def load_or_create_key(key_dir: Path):
    """Clave RSA 2048 + certificado autofirmado de DEPURACIÓN (30 años). Se reutiliza para que las versiones se actualicen."""
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import rsa
    from cryptography.x509.oid import NameOID
    key_dir.mkdir(parents=True, exist_ok=True)
    kp, cp = key_dir / "alertasilente-debug.key.pem", key_dir / "alertasilente-debug.cert.pem"
    if kp.exists() and cp.exists():
        key = serialization.load_pem_private_key(kp.read_bytes(), None)
        cert = x509.load_pem_x509_certificate(cp.read_bytes())
        return key, cert
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "AlertaSilente AI (depuración)"),
                      x509.NameAttribute(NameOID.ORGANIZATION_NAME, "Proyecto académico FIIS UNI")])
    now = datetime.datetime.now(datetime.timezone.utc)
    cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key())
            .serial_number(x509.random_serial_number()).not_valid_before(now - datetime.timedelta(days=1))
            .not_valid_after(now + datetime.timedelta(days=365 * 30)).sign(key, hashes.SHA256()))
    kp.write_bytes(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                     serialization.NoEncryption()))
    cp.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    return key, cert


def sign_v2(apk: bytes, key, cert) -> bytes:
    """Inserta el bloque de firma APK v2 (RSASSA-PKCS1-v1_5 con SHA-256) antes del directorio central."""
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import padding
    cd_off, cd_size, eocd = _zip_sections(apk)
    if apk[cd_off - 16:cd_off] == APK_SIG_BLOCK_MAGIC:
        raise ValueError("El APK ya está firmado: vuelve a generarlo antes de firmar.")
    digest = apk_content_digest(apk[:cd_off], apk[cd_off:cd_off + cd_size], apk[eocd:], cd_off)
    cert_der = cert.public_bytes(serialization.Encoding.DER)
    pub_der = cert.public_key().public_bytes(serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)
    signed_data = (_lp(_lp(struct.pack("<I", RSA_PKCS1_SHA256) + _lp(digest)))
                   + _lp(_lp(cert_der)) + _lp(b""))
    signature = key.sign(signed_data, padding.PKCS1v15(), hashes.SHA256())
    signer = _lp(signed_data) + _lp(_lp(struct.pack("<I", RSA_PKCS1_SHA256) + _lp(signature))) + _lp(pub_der)
    value = _lp(_lp(signer))
    pair = struct.pack("<Q", 4 + len(value)) + struct.pack("<I", V2_BLOCK_ID) + value
    size = len(pair) + 8 + 16
    block = struct.pack("<Q", size) + pair + struct.pack("<Q", size) + APK_SIG_BLOCK_MAGIC
    tail = bytearray(apk[eocd:])
    struct.pack_into("<I", tail, 16, cd_off + len(block))
    return apk[:cd_off] + block + apk[cd_off:cd_off + cd_size] + bytes(tail)


def verify_v2(apk: bytes) -> dict:
    """Comprobación independiente: vuelve a calcular el resumen y verifica la firma con la clave pública del bloque."""
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import padding
    cd_off, cd_size, eocd = _zip_sections(apk)
    if apk[cd_off - 16:cd_off] != APK_SIG_BLOCK_MAGIC:
        raise ValueError("Sin bloque de firma APK.")
    size = struct.unpack_from("<Q", apk, cd_off - 24)[0]
    start = cd_off - size - 8
    pos, end, v2 = start + 8, cd_off - 24, None
    while pos < end:
        ln, bid = struct.unpack_from("<QI", apk, pos)
        if bid == V2_BLOCK_ID:
            v2 = apk[pos + 12:pos + 8 + ln]
        pos += 8 + ln
    if v2 is None:
        raise ValueError("Sin firma v2.")

    def rd(buf, p):
        n = struct.unpack_from("<I", buf, p)[0]
        return buf[p + 4:p + 4 + n], p + 4 + n
    signers, _ = rd(v2, 0)
    signer, _ = rd(signers, 0)
    signed_data, p = rd(signer, 0)
    sigs, p = rd(signer, p)
    pub, _ = rd(signer, p)
    digests, q = rd(signed_data, 0)
    certs, _ = rd(signed_data, q)
    d0, _ = rd(digests, 0)
    alg = struct.unpack_from("<I", d0, 0)[0]
    digest, _ = rd(d0, 4)
    s0, _ = rd(sigs, 0)
    signature, _ = rd(s0, 4)
    cert_der, _ = rd(certs, 0)
    cert = x509.load_der_x509_certificate(cert_der)
    key = serialization.load_der_public_key(pub)
    key.verify(signature, signed_data, padding.PKCS1v15(), hashes.SHA256())        # lanza si no coincide
    if cert.public_key().public_bytes(serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo) != pub:
        raise ValueError("El certificado no corresponde a la clave pública.")
    expected = apk_content_digest(apk[:start], apk[cd_off:cd_off + cd_size], apk[eocd:], start)
    if alg != RSA_PKCS1_SHA256 or digest != expected:
        raise ValueError("El contenido del APK no coincide con la firma.")
    return {"algoritmo": "RSA-PKCS1v1.5-SHA256", "sha256_certificado": hashlib.sha256(cert_der).hexdigest()}


def check_alignment(apk_path: Path) -> list:
    """Entradas sin comprimir mal alineadas (.so a 4096, el resto a 4). Lista vacía = correcto."""
    bad = []
    with open(apk_path, "rb") as fh, zipfile.ZipFile(apk_path) as z:
        for info in z.infolist():
            if info.compress_type != zipfile.ZIP_STORED:
                continue
            fh.seek(info.header_offset + 26)
            n, m = struct.unpack("<HH", fh.read(4))
            data_off = info.header_offset + 30 + n + m
            need = 4096 if info.filename.endswith(".so") else 4
            if data_off % need:
                bad.append(info.filename)
    return bad


def build(base: Path, out: Path, key_dir: Path, version_code: int | None = None, web_dir: Path = WEB) -> dict:
    files = web_files(web_dir)
    with tempfile.TemporaryDirectory() as tmp:
        raw, aligned = Path(tmp) / "sin_alinear.apk", Path(tmp) / "alineado.apk"
        summary = rebuild(base, raw, files, version_code)
        align(raw, aligned)
        bad = check_alignment(aligned)
        if bad:
            raise RuntimeError(f"Entradas mal alineadas: {bad[:5]}")
        key, cert = load_or_create_key(key_dir)
        signed = sign_v2(aligned.read_bytes(), key, cert)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(signed)
    info = verify_v2(signed)
    with zipfile.ZipFile(out) as z:
        bad_crc = z.testzip()
    if bad_crc:
        raise RuntimeError(f"Entrada dañada en el APK: {bad_crc}")
    return {**summary, **info, "bytes": len(signed)}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--base", type=Path, default=ROOT / "frontend" / "movil" / "AlertaSilente-base.apk",
                    help="APK compilado con Gradle (aporta el código nativo)")
    ap.add_argument("--out", type=Path, default=ROOT / "frontend" / "movil" / "AlertaSilente.apk")
    ap.add_argument("--firma", type=Path, default=ROOT / "frontend" / "movil" / "firma", help="carpeta de la clave de depuración")
    ap.add_argument("--version-code", type=int, default=None, help="número de versión interno (sube en cada entrega)")
    a = ap.parse_args(argv)
    if not a.base.exists():
        print(f"No existe el APK base: {a.base}", file=sys.stderr)
        return 1
    r = build(a.base, a.out, a.firma, a.version_code)
    print(f"APK listo: {a.out} ({r['bytes'] / 1e6:.1f} MB) · {r['archivos_web']} archivos web · firma v2 verificada "
          f"(certificado {r['sha256_certificado'][:16]}…)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
