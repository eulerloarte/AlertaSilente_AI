"""Código QR para conectar el celular (se dibuja con Qt a partir de la matriz de `segno`)."""
from __future__ import annotations

from typing import Optional

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QImage, QPainter, QPixmap


def qr_matrix(text: str) -> list:
    """Matriz de módulos (1 = oscuro) con una zona de silencio de 4 módulos. Lanza ImportError sin `segno`."""
    import segno
    code = segno.make(text, error="m", micro=False)
    return [list(row) for row in code.matrix_iter(scale=1, border=4)]


def qr_pixmap(text: str, size: int = 220) -> Optional[QPixmap]:
    """Devuelve el QR como imagen cuadrada de `size` px, o None si falta `segno`.

    Siempre negro sobre blanco: los lectores de QR necesitan ese contraste, también en el tema oscuro."""
    try:
        matrix = qr_matrix(text)
    except ImportError:
        return None
    n = len(matrix)
    cell = max(1, size // n)
    img = QImage(n * cell, n * cell, QImage.Format_RGB32)
    img.fill(QColor("#FFFFFF"))
    p = QPainter(img)
    p.setPen(Qt.NoPen)
    p.setBrush(QColor("#000000"))
    for y, row in enumerate(matrix):
        for x, v in enumerate(row):
            if v:
                p.drawRect(x * cell, y * cell, cell, cell)
    p.end()
    return QPixmap.fromImage(img)
