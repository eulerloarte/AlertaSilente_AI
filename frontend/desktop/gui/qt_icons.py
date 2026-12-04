"""Iconos SVG para Qt: se dibujan con el color del tema (sin emojis ni imágenes externas)."""
from __future__ import annotations

from PySide6.QtCore import QByteArray, Qt
from PySide6.QtGui import QIcon, QImage, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer

from ..icons import priority_bars_svg, svg_markup

_cache: dict = {}


def clear_cache() -> None:
    """Libera los iconos guardados. Hay que llamarlo antes de que termine la aplicación de Qt: destruir
    QPixmap/QIcon después de cerrar QApplication puede terminar el programa con un error de memoria."""
    _cache.clear()


def _render(svg: str, size: int, ratio: float) -> QPixmap:
    renderer = QSvgRenderer(QByteArray(svg.encode("utf-8")))
    px = int(size * ratio)
    img = QImage(px, px, QImage.Format_ARGB32_Premultiplied)
    img.fill(Qt.transparent)
    painter = QPainter(img)
    renderer.render(painter)
    painter.end()
    pm = QPixmap.fromImage(img)
    pm.setDevicePixelRatio(ratio)
    return pm


def pixmap(name: str, color: str = "#1F2937", size: int = 24, ratio: float = 2.0, stroke: float = 1.8) -> QPixmap:
    key = ("p", name, color, size, ratio, stroke)
    if key not in _cache:
        _cache[key] = _render(svg_markup(name, color, 24, stroke), size, ratio)
    return _cache[key]


def qicon(name: str, color: str = "#1F2937", size: int = 24, active_color: str = None) -> QIcon:
    key = ("i", name, color, size, active_color)
    if key not in _cache:
        icon = QIcon()
        icon.addPixmap(pixmap(name, color, size), QIcon.Normal, QIcon.Off)
        icon.addPixmap(pixmap(name, active_color or color, size), QIcon.Normal, QIcon.On)
        icon.addPixmap(pixmap(name, color, size), QIcon.Disabled, QIcon.Off)
        _cache[key] = icon
    return _cache[key]


def priority_pixmap(level: int, color: str = "#1F2937", size: int = 22) -> QPixmap:
    key = ("b", level, color, size)
    if key not in _cache:
        _cache[key] = _render(priority_bars_svg(level, color, 24), size, 2.0)
    return _cache[key]
