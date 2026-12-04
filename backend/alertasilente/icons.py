"""Iconos vectoriales propios (SVG de línea, cuadrícula de 24x24).

Sustituyen a los emojis: se ven igual en todos los sistemas, escalan sin perder nitidez y
toman el color del tema. La misma tabla se usa en la interfaz de escritorio (Qt) y se
exporta a la app web/móvil con `scripts/build_web_assets.py` (una sola fuente de verdad).

Módulo del curso: diccionarios, cadenas, funciones puras, validación de entradas.
"""
from __future__ import annotations

# nombre -> marcado interior del <svg viewBox="0 0 24 24"> (sin color: se aplica al dibujar)
ICONS: dict = {
    # ---- sonidos y alertas ----
    "bell": '<path d="M6 17v-6a6 6 0 0 1 12 0v6l2 2H4z"/><path d="M10 21.5h4"/>',
    "door": '<rect x="6" y="3" width="12" height="18" rx="1.5"/><circle cx="15" cy="12" r="1"/><path d="M3 21h18"/>',
    "siren": '<path d="M5 20v-5a7 7 0 0 1 14 0v5z"/><path d="M12 3v2M4.5 6.5l1.4 1.4M19.5 6.5l-1.4 1.4M3 20h18"/>',
    "flame": '<path d="M12 3c1 4 5 5.5 5 10a5 5 0 0 1-10 0c0-2 1-3.2 2-4 .3 1.4 1 2 2 2.2C10.5 8.5 11 5.5 12 3z"/>',
    "alarm": '<circle cx="12" cy="13" r="7.5"/><path d="M12 9v4l2.5 2M4 5l3-2M20 5l-3-2"/>',
    "baby": '<circle cx="12" cy="12.5" r="8.5"/><circle cx="9" cy="11.5" r=".7"/><circle cx="15" cy="11.5" r=".7"/>'
            '<path d="M9.5 15.5c1.5 1.3 3.5 1.3 5 0M11 4c0-1.2 1.2-1.8 2.4-1.2"/>',
    "paw": '<circle cx="7" cy="10" r="1.8"/><circle cx="12" cy="7" r="1.8"/><circle cx="17" cy="10" r="1.8"/>'
           '<path d="M12 12.5c-3 0-5.5 3-5.5 5.2 0 1.6 1.4 2.3 3 2.3 1 0 1.6-.4 2.5-.4s1.5.4 2.5.4c1.6 0 3-.7 3-2.3 0-2.2-2.5-5.2-5.5-5.2z"/>',
    "phone": '<path d="M5 4h4l2 5-2.5 1.5a11 11 0 0 0 5 5L15 13l5 2v4a2 2 0 0 1-2 2A15 15 0 0 1 3 6a2 2 0 0 1 2-2z"/>',
    "burst": '<path d="M12 2l1.5 5L18 5l-2 5 5 2-5 2 2 5-4.5-2L12 22l-1.5-5L6 19l2-5-5-2 5-2-2-5 4.5 2z"/>',
    "car": '<path d="M4 16v-4l2-5h12l2 5v4M4 16h16M4 16v2.5h3V16M17 16v2.5h3V16"/><circle cx="8" cy="13" r=".8"/><circle cx="16" cy="13" r=".8"/>',
    "star": '<path d="M12 3l2.7 5.6 6.1.9-4.4 4.3 1 6.1L12 17l-5.4 2.9 1-6.1L3.2 9.5l6.1-.9z"/>',
    # ---- navegación y acciones ----
    "home": '<path d="M3 11l9-7 9 7M5 10v10h14V10"/>',
    "mic": '<rect x="9" y="3" width="6" height="12" rx="3"/><path d="M5 11a7 7 0 0 0 14 0M12 18v3M9 21h6"/>',
    "mic-off": '<rect x="9" y="3" width="6" height="12" rx="3"/><path d="M5 11a7 7 0 0 0 14 0M12 18v3M9 21h6M3.5 3.5l17 17"/>',
    "activity": '<path d="M3 12h4l3-8 4 16 3-8h4"/>',
    "captions": '<rect x="3" y="5" width="18" height="14" rx="2"/><path d="M7 10h4M13 10h4M7 14h2M11 14h6"/>',
    "history": '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>',
    "sliders": '<path d="M4 7h10M18 7h2M4 17h2M10 17h10"/><circle cx="16" cy="7" r="2"/><circle cx="8" cy="17" r="2"/>',
    "smartphone": '<rect x="7" y="2.5" width="10" height="19" rx="2"/><path d="M11 18.5h2"/>',
    "vibrate": '<rect x="8" y="4" width="8" height="16" rx="1.5"/><path d="M4 8v8M20 8v8M2 10.5v3M22 10.5v3"/>',
    "face": '<path d="M4 8V6a2 2 0 0 1 2-2h2M16 4h2a2 2 0 0 1 2 2v2M20 16v2a2 2 0 0 1-2 2h-2M8 20H6a2 2 0 0 1-2-2v-2"/>'
            '<circle cx="9.5" cy="10.5" r=".8"/><circle cx="14.5" cy="10.5" r=".8"/><path d="M12 10.5v3h-1M9.5 16c1.5 1.2 3.5 1.2 5 0"/>',
    "users": '<circle cx="9" cy="8" r="3.5"/><path d="M2.5 20c0-3.7 2.9-6 6.5-6s6.5 2.3 6.5 6M16 4.7a3.5 3.5 0 0 1 0 6.6M18 14.3c2.2.7 3.5 2.6 3.5 5.7"/>',
    "key": '<circle cx="8" cy="15" r="4"/><path d="M11 12l9-9M16 7l3 3M14 9l2 2"/>',
    "edit": '<path d="M4 20h4L19 9l-4-4L4 16z"/><path d="M13.5 6.5l4 4"/>',
    "refresh": '<path d="M20 11a8 8 0 0 0-14.5-3.5M4 4v4h4M4 13a8 8 0 0 0 14.5 3.5M20 20v-4h-4"/>',
    "user": '<circle cx="12" cy="8" r="4"/><path d="M4 21c0-4.4 3.6-7 8-7s8 2.6 8 7"/>',
    "lock": '<rect x="5" y="11" width="14" height="10" rx="2"/><path d="M8 11V8a4 4 0 0 1 8 0v3"/>',
    "logout": '<path d="M10 4H5v16h5M15 8l4 4-4 4M19 12H9"/>',
    "eye": '<path d="M2 12s3.6-7 10-7 10 7 10 7-3.6 7-10 7S2 12 2 12z"/><circle cx="12" cy="12" r="3"/>',
    "eye-off": '<path d="M2 12s3.6-7 10-7 10 7 10 7-3.6 7-10 7S2 12 2 12z"/><circle cx="12" cy="12" r="3"/><path d="M3.5 3.5l17 17"/>',
    "check": '<path d="M5 12.5l4.5 4.5L19 7.5"/>',
    "alert": '<path d="M12 3.5l9.5 16.5h-19z"/><path d="M12 10v4.5M12 17.4v.2"/>',
    "info": '<circle cx="12" cy="12" r="9"/><path d="M12 11v5M12 8v.2"/>',
    "volume": '<path d="M4 9.5v5h3.5L12 18.5v-13L7.5 9.5z"/><path d="M15.5 9a4 4 0 0 1 0 6M18 6.5a8 8 0 0 1 0 11"/>',
    "trash": '<path d="M4 7h16M10 11v6M14 11v6M6 7l1 13h10l1-13M9 7V4h6v3"/>',
    "download": '<path d="M12 4v11M7.5 11L12 15.5 16.5 11M5 20h14"/>',
    "upload": '<path d="M12 16V5M7.5 9.5L12 5l4.5 4.5M5 20h14"/>',
    "brain": '<path d="M9 4a3 3 0 00-3 3v.5A3 3 0 004 10.5 3 3 0 005 13a3 3 0 001 5 3 3 0 003 2V4zM15 4a3 3 0 013 3v.5a3 3 0 012 3 3 3 0 01-1 2.5 3 3 0 01-1 5 3 3 0 01-3 2V4z"/>',
    "wifi-off": '<path d="M3 3l18 18M8.5 16.5a5 5 0 017 0M5 12.5a10 10 0 015.5-2.8M19 12.5a10 10 0 00-3-2M2 8.8a15 15 0 014.5-2.6M22 8.8A15 15 0 0011 5.1M12 20h.01"/>',
    "play": '<path d="M8 5l11 7-11 7z"/>',
    "stop": '<rect x="6" y="6" width="12" height="12" rx="1.5"/>',
    "record": '<circle cx="12" cy="12" r="6"/>',
    "plus": '<path d="M12 5v14M5 12h14"/>',
    "x": '<path d="M6 6l12 12M18 6L6 18"/>',
    "send": '<path d="M21 3L10 14M21 3l-7 18-4-7-7-4z"/>',
    "qr": '<rect x="3.5" y="3.5" width="6" height="6" rx="1"/><rect x="14.5" y="3.5" width="6" height="6" rx="1"/>'
          '<rect x="3.5" y="14.5" width="6" height="6" rx="1"/><path d="M14.5 14.5h2v2h-2zM18.5 14.5h2M14.5 18.5h2M18.5 18.5h2v2"/>',
    "shield": '<path d="M12 3l8 3v6c0 5-3.5 8-8 9-4.5-1-8-4-8-9V6z"/><path d="M8.5 12l2.5 2.5 4.5-4.5"/>',
    "sun": '<circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M2 12h2M20 12h2M5 5l1.4 1.4M17.6 17.6L19 19M5 19l1.4-1.4M17.6 6.4L19 5"/>',
    "moon": '<path d="M20 14.5A8.5 8.5 0 0 1 9.5 4a8.5 8.5 0 1 0 10.5 10.5z"/>',
    "link": '<path d="M10 14a4 4 0 0 0 5.7 0l3-3a4 4 0 0 0-5.7-5.7l-1 1M14 10a4 4 0 0 0-5.7 0l-3 3a4 4 0 0 0 5.7 5.7l1-1"/>',
    "chevron-right": '<path d="M9 5l7 7-7 7"/>',
    "wave": '<path d="M3 12h2M7 8v8M11 5v14M15 9v6M19 11v2"/>',
    # ---- edición 3: sonidos nuevos ----
    "boom": '<path d="M12 3l1.8 4.2L18 5.5l-1.6 4.3L21 12l-4.6 1.6L18 18l-4.2-1.6L12 21l-1.8-4.6L6 18l1.6-4.4L3 12l4.6-2.2L6 5.5l4.2 1.7z"/><circle cx="12" cy="12" r="2.2"/>',
    "megaphone": '<path d="M3 10v4l3 .5V9.5zM6 9.5L18 5v14L6 14.5"/><path d="M8 15l1.5 5h2.5L10.8 15.4M21 10v4"/>',
    "drop": '<path d="M12 3c3.5 4.5 6 7.6 6 10.8A6 6 0 0 1 6 13.8C6 10.6 8.5 7.5 12 3z"/><path d="M9.5 14.5a2.5 2.5 0 0 0 2.5 2.3"/>',
    "pot": '<path d="M4 10h16v6a4 4 0 0 1-4 4H8a4 4 0 0 1-4-4zM2 10h20M9 7c0-1.5 1-1.5 1-3M13 7c0-1.5 1-1.5 1-3"/>',
    "microwave": '<rect x="2.5" y="5" width="19" height="14" rx="2"/><rect x="5" y="8" width="10" height="8" rx="1"/><path d="M18 9v.01M18 12v.01M18 15h0"/>',
    "truck": '<path d="M2 6h11v10H2zM13 9h4l3 3.5V16h-7"/><circle cx="6" cy="17.5" r="1.8"/><circle cx="16.5" cy="17.5" r="1.8"/>',
    "storm": '<path d="M7 16a4.5 4.5 0 1 1 .8-8.9A6 6 0 0 1 19 9a3.5 3.5 0 0 1-1 7"/><path d="M12.5 12l-2 4h3l-2 4"/>',
    "cat": '<path d="M5 20v-7l-1-8 4.5 3.5h7L20 5l-1 8v7z"/><circle cx="9.5" cy="13" r=".7"/><circle cx="14.5" cy="13" r=".7"/><path d="M11 16h2"/>',
    "speech": '<path d="M4 5h16v10H9l-5 4z"/><path d="M8 9h8M8 12h5"/>',
    # ---- edición 3: salas, turnos y logros ----
    "hand": '<path d="M8 13V5.5a1.5 1.5 0 0 1 3 0V11M11 10V4a1.5 1.5 0 0 1 3 0v7M14 10.5V5.5a1.5 1.5 0 0 1 3 0V14a7 7 0 0 1-7 7c-2.2 0-3.6-.8-5-2.6L3 15.5a1.6 1.6 0 0 1 2.5-2L8 16"/>',
    "ticket": '<path d="M3 7a2 2 0 0 0 2-2h14a2 2 0 0 0 2 2v3a2 2 0 0 0 0 4v3a2 2 0 0 0-2 2H5a2 2 0 0 0-2-2v-3a2 2 0 0 0 0-4z"/><path d="M9 5v14" stroke-dasharray="2 2"/>',
    "desktop": '<rect x="2.5" y="4" width="19" height="12" rx="1.5"/><path d="M8 20h8M12 16v4"/>',
    "camera": '<path d="M4 7h3l2-2.5h6L17 7h3a1 1 0 0 1 1 1v10a1 1 0 0 1-1 1H4a1 1 0 0 1-1-1V8a1 1 0 0 1 1-1z"/><circle cx="12" cy="13" r="3.5"/>',
    "trophy": '<path d="M8 4h8v5a4 4 0 0 1-8 0zM8 6H5a3 3 0 0 0 3 4M16 6h3a3 3 0 0 1-3 4M12 13v4M8.5 20h7M10 17h4"/>',
    "sparkle": '<path d="M12 3l1.9 5.6L19.5 10l-5.6 1.9L12 17.5l-1.9-5.6L4.5 10l5.6-1.4z"/><path d="M19 16l.7 2 2 .7-2 .7-.7 2-.7-2-2-.7 2-.7z"/>',
    "heart": '<path d="M12 20s-7.5-4.6-7.5-10A4.3 4.3 0 0 1 12 7.4 4.3 4.3 0 0 1 19.5 10c0 5.4-7.5 10-7.5 10z"/>',
    "leaf": '<path d="M5 19c0-9 6-14 15-14 0 9-5 15-14 15"/><path d="M5 19c3-4 6-6.5 10-8.5"/>',
    "music": '<path d="M9 18V6l10-2v12"/><circle cx="6.5" cy="18" r="2.5"/><circle cx="16.5" cy="16" r="2.5"/>',
    "smile": '<circle cx="12" cy="12" r="9"/><circle cx="9" cy="10" r=".7"/><circle cx="15" cy="10" r=".7"/><path d="M8.5 14.5c1.8 2 5.2 2 7 0"/>',
    "rocket": '<path d="M12 3c3 2 5 5.5 5 10l-2 3H9l-2-3c0-4.5 2-8 5-10z"/><circle cx="12" cy="10" r="1.8"/><path d="M9 16l-2.5 3.5M15 16l2.5 3.5M12 17v4"/>',
    "chevron-left": '<path d="M15 6l-6 6 6 6"/>',
    "copy": '<rect x="8" y="8" width="12" height="12" rx="2"/><path d="M16 8V5a1 1 0 0 0-1-1H5a1 1 0 0 0-1 1v10a1 1 0 0 0 1 1h3"/>',
    "door-open": '<path d="M4 21h16M6 21V4h8M14 4l5 2v15M11 12v.01"/>',
    "settings": '<circle cx="12" cy="12" r="3"/><path d="M12 2.5v3M12 18.5v3M2.5 12h3M18.5 12h3M5.3 5.3l2.1 2.1M16.6 16.6l2.1 2.1M5.3 18.7l2.1-2.1M16.6 7.4l2.1-2.1"/>',
    "wifi": '<path d="M2.5 9a14 14 0 0 1 19 0M5.5 12.5a9.5 9.5 0 0 1 13 0M8.5 16a5 5 0 0 1 7 0"/><circle cx="12" cy="19" r=".8"/>',
    "clock": '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3.5 2"/>',
    "grid": '<rect x="4" y="4" width="7" height="7" rx="1.5"/><rect x="13" y="4" width="7" height="7" rx="1.5"/><rect x="4" y="13" width="7" height="7" rx="1.5"/><rect x="13" y="13" width="7" height="7" rx="1.5"/>',
    "map-pin": '<path d="M12 21s-6.5-6-6.5-11a6.5 6.5 0 0 1 13 0c0 5-6.5 11-6.5 11z"/><circle cx="12" cy="10" r="2.3"/>',
    "hash": '<path d="M5 9h15M4 15h15M10 3L8 21M16 3l-2 18"/>',
}

PRIORITY_NAMES = {1: "Baja", 2: "Normal", 3: "Alta", 4: "Crítica"}


def has_icon(name: str) -> bool:
    return name in ICONS


def svg_markup(name: str, color: str = "#1F2937", size: int = 24, stroke: float = 1.8) -> str:
    """Devuelve el SVG completo de un icono con el color y el tamaño pedidos.

    Si el nombre no existe usa la campana (nunca falla: una interfaz sin icono sigue siendo usable)."""
    inner = ICONS.get(name, ICONS["bell"])
    fill_icons = {"play", "record"}
    fill = color if name in fill_icons else "none"
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{size}" height="{size}" viewBox="0 0 24 24" '
            f'fill="{fill}" stroke="{color}" stroke-width="{stroke}" stroke-linecap="round" '
            f'stroke-linejoin="round">{inner}</svg>')


def priority_bars_svg(level: int, color: str = "#1F2937", size: int = 20) -> str:
    """Indicador de prioridad con 4 barras (1 a 4 rellenas): la prioridad se entiende sin depender del color."""
    level = max(1, min(4, int(level)))
    bars = []
    for i in range(4):
        h = 5 + i * 4
        opacity = "1" if i < level else "0.22"
        bars.append(f'<rect x="{2 + i * 5.5}" y="{20 - h}" width="3.4" height="{h}" rx="1" '
                    f'fill="{color}" fill-opacity="{opacity}"/>')
    return f'<svg xmlns="http://www.w3.org/2000/svg" width="{size}" height="{size}" viewBox="0 0 24 24">{"".join(bars)}</svg>'
