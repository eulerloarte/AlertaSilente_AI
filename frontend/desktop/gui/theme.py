"""Tema visual: claro, oscuro y alto contraste. Mismos colores que la app web (web/css/app.css)."""
from __future__ import annotations

LIGHT = dict(bg="#F3F6F7", surface="#FFFFFF", surface2="#E9EFF1", ink="#11262D", ink2="#44585F", line="#D3DDE1",
             brand="#0B5563", brand_ink="#FFFFFF", brand_soft="#D9EBEF", danger="#B3261E", danger_soft="#FBE7E5",
             ok="#1B7F4B", ok_soft="#DDF1E6", accent="#F4B740", p1="#5B7B86", p2="#1F6FB2", p3="#C25E00", p4="#B3261E")
DARK = dict(bg="#0B181D", surface="#12262D", surface2="#1A323B", ink="#E7F0F2", ink2="#9FB5BC", line="#26414B",
            brand="#56BCCB", brand_ink="#062A31", brand_soft="#17414B", danger="#F2877F", danger_soft="#3A1B19",
            ok="#5CCB8E", ok_soft="#153A27", accent="#F4B740", p1="#86A3AE", p2="#66A9E0", p3="#F0A04B", p4="#F2877F")
HIGH = dict(bg="#000000", surface="#000000", surface2="#1A1A1A", ink="#FFFFFF", ink2="#F0F0F0", line="#FFFFFF",
            brand="#FFE600", brand_ink="#000000", brand_soft="#2A2600", danger="#FF8A80", danger_soft="#2A0000",
            ok="#7CFFB0", ok_soft="#002A12", accent="#FFE600", p1="#FFFFFF", p2="#7CC4FF", p3="#FFB74D", p4="#FF8A80")


def _check_icon(color: str) -> str:
    """Marca de verificación SVG para los casilleros (Qt solo acepta archivos en `image:url(...)`)."""
    import tempfile
    from pathlib import Path
    folder = Path(tempfile.gettempdir()) / "alertasilente_icons"
    folder.mkdir(exist_ok=True)
    path = folder / f"check_{color.lstrip('#')}.svg"
    if not path.exists():
        path.write_text('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24"><path d="M5 12.5l4.5 4.5L19 7.5" '
                        f'fill="none" stroke="{color}" stroke-width="3.2" stroke-linecap="round" '
                        'stroke-linejoin="round"/></svg>', encoding="utf-8")
    return path.as_posix()


def is_dark(theme: str, system_dark: bool = False) -> bool:
    return theme == "dark" or (theme == "auto" and system_dark)


def tokens(settings, system_dark: bool = False) -> dict:
    if settings.high_contrast:
        return HIGH
    return DARK if is_dark(settings.theme, system_dark) else LIGHT


def prio_color(t: dict, level: int) -> str:
    return t[f"p{max(1, min(4, int(level)))}"]


def build_stylesheet(settings, system_dark: bool = False) -> str:
    t = tokens(settings, system_dark)
    base = int(13 * settings.font_scale)
    css = (f"* {{ font-size:{base}px; }} QPushButton {{ min-height:{int(28 * settings.font_scale)}px; padding:4px 10px; }}")
    hc = settings.high_contrast
    border = "2px" if hc else "1px"
    css += (
        f"QWidget{{background:{t['bg']};color:{t['ink']};}}" if not hc else "QWidget{background:#000;color:#FFF;}")
    css += f"""
QLabel {{ background: transparent; }}
QWidget[plain="true"] {{ background: transparent; }}
QFrame#rail {{ background:{t['surface']}; border-right:{border} solid {t['line']}; }}
QFrame#topbar {{ background:transparent; }}
QFrame[card="true"] {{ background:{t['surface']}; border:{border} solid {t['line']}; border-radius:14px; }}
QFrame[card="true"] QLabel, QFrame[card="true"] QCheckBox, QFrame[card="true"] QRadioButton {{ background:transparent; }}
QLabel[role="title"] {{ font-size:{int(base * 1.5)}px; font-weight:700; }}
QLabel[role="h2"] {{ font-size:{int(base * 1.15)}px; font-weight:700; }}
QLabel[role="muted"] {{ color:{t['ink2']}; }}
QLabel[role="error"] {{ color:{t['danger']}; font-weight:600; }}
QLabel[role="ok"] {{ color:{t['ok']}; font-weight:600; }}
QPushButton {{ background:{t['brand']}; color:{t['brand_ink']}; border:1px solid transparent; border-radius:10px; font-weight:600; }}
QPushButton:hover {{ background:{t['brand']}; border:{border} solid {t['ink2']}; }}
QPushButton:disabled {{ background:{t['surface2']}; color:{t['ink2']}; }}
QPushButton[variant="secondary"] {{ background:{t['brand_soft']}; color:{t['ink']}; }}
QPushButton[variant="ghost"] {{ background:transparent; color:{t['ink']}; border:{border} solid {t['line']}; }}
QPushButton[variant="danger"] {{ background:{t['danger']}; color:{'#2A0B09' if t is DARK else '#FFFFFF'}; }}
QPushButton[nav="true"] {{ background:transparent; color:{t['ink2']}; text-align:left; padding:8px 12px; min-height:{int(34 * settings.font_scale)}px; border-radius:10px; }}
QPushButton[nav="true"]:hover {{ background:{t['surface2']}; }}
QPushButton[nav="true"]:checked {{ background:{t['brand_soft']}; color:{t['ink']}; }}
QPushButton[listen="true"] {{ border-radius:60px; font-size:{int(base * 1.1)}px; padding:8px; }}
QPushButton[listen="true"]:disabled {{ border-radius:60px; }}
QPushButton[listen="true"]:checked {{ background:{t['danger']}; color:{'#2A0B09' if t is DARK else '#FFFFFF'}; }}
QToolButton {{ background:transparent; border:none; border-radius:8px; padding:6px; }}
QToolButton:hover {{ background:{t['surface2']}; }}
QToolButton:checked {{ background:{t['danger_soft']}; }}
QLineEdit, QSpinBox, QComboBox, QTextEdit, QListWidget, QTableWidget {{ background:{t['surface']}; color:{t['ink']};
  border:{border} solid {t['line']}; border-radius:10px; padding:6px 8px; selection-background-color:{t['brand']}; selection-color:{t['brand_ink']}; }}
QLineEdit:focus, QSpinBox:focus, QComboBox:focus, QTextEdit:focus {{ border:2px solid {t['brand']}; }}
QComboBox QAbstractItemView {{ background:{t['surface']}; color:{t['ink']}; selection-background-color:{t['brand']}; selection-color:{t['brand_ink']}; }}
QHeaderView::section {{ background:{t['surface2']}; color:{t['ink']}; border:none; padding:6px 8px; font-weight:600; }}
QTableWidget {{ gridline-color:{t['line']}; alternate-background-color:{t['surface2']}; }}
QCheckBox {{ spacing:10px; }}
QCheckBox::indicator {{ width:20px; height:20px; border-radius:6px; border:2px solid {t['ink2']}; background:{t['surface']}; }}
QCheckBox::indicator:checked {{ background:{t['brand']}; border-color:{t['brand']}; image:url({_check_icon(t['brand_ink'])}); }}
QSlider::groove:horizontal {{ height:6px; background:{t['surface2']}; border-radius:3px; }}
QSlider::sub-page:horizontal {{ background:{t['brand']}; border-radius:3px; }}
QSlider::handle:horizontal {{ width:20px; height:20px; margin:-8px 0; border-radius:10px; background:{t['brand']}; border:2px solid {t['surface']}; }}
QProgressBar {{ background:{t['surface2']}; border:none; border-radius:5px; min-height:10px; max-height:10px; }}
QProgressBar::chunk {{ background:{t['brand']}; border-radius:5px; }}
QScrollArea {{ border:none; background:transparent; }}
QScrollBar:vertical {{ background:transparent; width:12px; }} QScrollBar::handle:vertical {{ background:{t['line']}; border-radius:6px; min-height:30px; }}
QScrollBar::add-line, QScrollBar::sub-line {{ height:0; width:0; }}
QToolTip {{ background:{t['ink']}; color:{t['bg']}; border:none; padding:6px; }}
QDialog {{ background:{t['bg']}; }}
"""
    if hc:
        css += ("QPushButton{background:#222;border:2px solid #FFF;color:#FFF;}"
                "QPushButton:focus,QLineEdit:focus{border:3px solid #FFFF00;}")
    else:
        css += f"QPushButton:focus,QLineEdit:focus,QComboBox:focus,QToolButton:focus{{border:2px solid {t['brand']};}}"
    return css
