"""Utilidades para seleccionar el endpoint directo sin modificar credenciales."""
from urllib.parse import urlsplit, urlunsplit


def direct_url(url: str) -> str:
    parts = urlsplit(url)
    credentials, separator, hostport = parts.netloc.rpartition("@")
    hostport = hostport.replace("-pooler.", ".", 1)
    netloc = credentials + separator + hostport if separator else hostport
    return urlunsplit((parts.scheme, netloc, parts.path, parts.query, parts.fragment))
