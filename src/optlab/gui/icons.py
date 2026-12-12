"""Original stroke icon set (24 × 24 grid, 1.6 px stroke, round caps).

Drawn for this project; no third-party icon font or artwork is embedded.
Icons are tinted with the theme's text / accent colours and rendered for the
screen's device-pixel ratio, so they stay sharp at 125–200 % scaling.
"""
from __future__ import annotations

from PySide6.QtCore import QByteArray, QRectF, QSize, Qt
from PySide6.QtGui import QGuiApplication, QIcon, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer

from . import theme

# path data only; wrapped in <svg> with the tint colour at render time
_P = {
    # files / edit
    "new": '<path d="M6 3h8l4 4v14H6z"/><path d="M14 3v4h4"/><path d="M12 11v6M9 14h6"/>',
    "open": '<path d="M3 7h6l2 2h10v10H3z"/><path d="M3 7V5h6"/>',
    "save": '<path d="M5 4h11l3 3v13H5z"/><path d="M8 4v5h7V4"/><rect x="8" y="13" width="8" height="5"/>',
    "undo": '<path d="M9 7L5 11l4 4"/><path d="M5 11h9a5 5 0 0 1 0 10h-3"/>',
    "redo": '<path d="M15 7l4 4-4 4"/><path d="M19 11h-9a5 5 0 0 0 0 10h3"/>',
    "export": '<rect x="3" y="5" width="13" height="14" rx="1"/><path d="M6 15l3-3 2 2 2-3 3 4"/>'
              '<path d="M14 3h7v7"/><path d="M21 3l-8 8"/>',
    "copy": '<rect x="8" y="8" width="12" height="12" rx="1.5"/><path d="M16 8V5a1 1 0 0 0-1-1H5a1 1 0 0 0-1 1v10a1 1 0 0 0 1 1h3"/>',
    "link": '<path d="M14 4h6v6"/><path d="M20 4l-9 9"/><path d="M18 14v5a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1V7a1 1 0 0 1 1-1h5"/>',
    # tools
    "select": '<path d="M5 3l13 8-6 1.5L9 19z"/><path d="M12.5 12.5L17 19"/>',
    "pan": '<path d="M12 3v18M3 12h18"/><path d="M9 6l3-3 3 3M9 18l3 3 3-3M6 9l-3 3 3 3M18 9l3 3-3 3"/>',
    "measure": '<rect x="2.5" y="8" width="19" height="8" rx="1" transform="rotate(-30 12 12)"/>'
               '<path d="M7.2 13.8l-1-1.7M10 12.2l-1.5-2.6M12.8 10.6l-1-1.7M15.6 9l-1.5-2.6"/>',
    "angle": '<path d="M4 20h16"/><path d="M4 20L15 5"/><path d="M11 20a7 7 0 0 0-2.4-5.3"/>',
    "constraint": '<path d="M9.5 14.5l5-5"/><path d="M11 6.5l1.5-1.5a3.5 3.5 0 0 1 5 5L16 11.5"/>'
                  '<path d="M13 17.5L11.5 19a3.5 3.5 0 0 1-5-5L8 12.5"/>',
    "text": '<path d="M5 6V4h14v2"/><path d="M12 4v16"/><path d="M9 20h6"/>',
    "region": '<path d="M4 8V4h4M16 4h4v4M20 16v4h-4M8 20H4v-4"/><circle cx="12" cy="12" r="3"/>',
    "refpoint": '<circle cx="12" cy="12" r="6"/><path d="M12 2v5M12 17v5M2 12h5M17 12h5"/>'
                '<circle cx="12" cy="12" r="1" fill="C"/>',
    # view
    "fit": '<path d="M4 9V4h5M15 4h5v5M20 15v5h-5M9 20H4v-5"/><rect x="8" y="9" width="8" height="6" rx="1"/>',
    "fit_table": '<rect x="3" y="5" width="18" height="14" rx="1"/><circle cx="7.5" cy="9" r=".8" fill="C"/>'
                 '<circle cx="12" cy="9" r=".8" fill="C"/><circle cx="16.5" cy="9" r=".8" fill="C"/>'
                 '<circle cx="7.5" cy="15" r=".8" fill="C"/><circle cx="12" cy="15" r=".8" fill="C"/>'
                 '<circle cx="16.5" cy="15" r=".8" fill="C"/>',
    "fit_sel": '<path d="M4 9V4h5M15 4h5v5M20 15v5h-5M9 20H4v-5"/><path d="M9 8l7 4-3 .8L11.5 16z"/>',
    "prev_view": '<path d="M4 12a8 8 0 1 0 2.4-5.7"/><path d="M4 4v5h5"/><path d="M12 8v4l3 2"/>',
    "zoom_in": '<circle cx="10.5" cy="10.5" r="6.5"/><path d="M15.5 15.5L21 21M10.5 7.5v6M7.5 10.5h6"/>',
    "zoom_out": '<circle cx="10.5" cy="10.5" r="6.5"/><path d="M15.5 15.5L21 21M7.5 10.5h6"/>',
    "table": '<rect x="3" y="4" width="18" height="16" rx="1.5"/><circle cx="8" cy="9" r="1" fill="C"/>'
             '<circle cx="16" cy="9" r="1" fill="C"/><circle cx="8" cy="15" r="1" fill="C"/>'
             '<circle cx="16" cy="15" r="1" fill="C"/><circle cx="12" cy="12" r="1" fill="C"/>',
    "magnet": '<path d="M6 4v8a6 6 0 0 0 12 0V4"/><path d="M6 4h4v8a2 2 0 0 0 4 0V4h4"/><path d="M6 8h4M14 8h4"/>',
    "minimap": '<rect x="3" y="4" width="18" height="16" rx="1.5"/><rect x="11" y="12" width="7" height="5"/>',
    "canvas_only": '<path d="M4 9V4h5M15 4h5v5M20 15v5h-5M9 20H4v-5"/>',
    "panel_left": '<rect x="3" y="4" width="18" height="16" rx="1.5"/><path d="M9 4v16"/>',
    "panel_right": '<rect x="3" y="4" width="18" height="16" rx="1.5"/><path d="M15 4v16"/>',
    "panel_bottom": '<rect x="3" y="4" width="18" height="16" rx="1.5"/><path d="M3 15h18"/>',
    "theme": '<circle cx="12" cy="12" r="8"/><path d="M12 4a8 8 0 0 1 0 16z" fill="C"/>',
    "layers": '<path d="M12 4l9 5-9 5-9-5z"/><path d="M3 14l9 5 9-5"/>',
    # simulation
    "simulate": '<path d="M20 12a8 8 0 1 1-2.3-5.7"/><path d="M20 4v5h-5"/>',
    "auto": '<path d="M13 3L5 14h6l-1 7 8-11h-6z"/>',
    "rays": '<path d="M3 12h16"/><path d="M15 8l4 4-4 4"/><circle cx="4" cy="12" r="1.2" fill="C"/>',
    "multiray": '<path d="M3 12l17-6M3 12h17M3 12l17 6"/><circle cx="3.5" cy="12" r="1.2" fill="C"/>',
    "gaussian": '<path d="M2 6c6 0 7 4 10 4s4-4 10-4"/><path d="M2 18c6 0 7-4 10-4s4 4 10 4"/><path d="M2 12h20" stroke-dasharray="2 2"/>',
    "analysis": '<path d="M4 4v16h16"/><path d="M7 15l4-5 3 3 5-7"/>',
    "chart": '<path d="M4 4v16h16"/><path d="M7 17c3-9 5-9 7-4s3 4 5-6"/>',
    "cavity": '<path d="M5 5c2 4 2 10 0 14"/><path d="M19 5c-2 4-2 10 0 14"/><path d="M7 12h10" stroke-dasharray="2 2"/>',
    "settings": '<path d="M4 7h10M18 7h2M4 17h4M12 17h8"/><circle cx="16" cy="7" r="2"/><circle cx="10" cy="17" r="2"/>',
    "warning": '<path d="M12 3l10 18H2z"/><path d="M12 10v5"/><circle cx="12" cy="18" r=".6" fill="C"/>',
    "check": '<path d="M4 12l5 5L20 6"/>',
    "info": '<circle cx="12" cy="12" r="9"/><path d="M12 11v6"/><circle cx="12" cy="7.5" r=".6" fill="C"/>',
    # library
    "search": '<circle cx="10.5" cy="10.5" r="6.5"/><path d="M15.5 15.5L21 21"/>',
    "grid": '<rect x="4" y="4" width="7" height="7" rx="1"/><rect x="13" y="4" width="7" height="7" rx="1"/>'
            '<rect x="4" y="13" width="7" height="7" rx="1"/><rect x="13" y="13" width="7" height="7" rx="1"/>',
    "list": '<path d="M9 6h11M9 12h11M9 18h11"/><circle cx="5" cy="6" r="1" fill="C"/><circle cx="5" cy="12" r="1" fill="C"/>'
            '<circle cx="5" cy="18" r="1" fill="C"/>',
    "star": '<path d="M12 3.5l2.6 5.3 5.9.9-4.3 4.1 1 5.8L12 16.9 6.8 19.6l1-5.8-4.3-4.1 5.9-.9z"/>',
    "star_on": '<path d="M12 3.5l2.6 5.3 5.9.9-4.3 4.1 1 5.8L12 16.9 6.8 19.6l1-5.8-4.3-4.1 5.9-.9z" fill="C"/>',
    "clock": '<circle cx="12" cy="12" r="8.5"/><path d="M12 7v5l3.5 2"/>',
    "components": '<path d="M12 3l8 4.5v9L12 21l-8-4.5v-9z"/><path d="M4 7.5l8 4.5 8-4.5M12 12v9"/>',
    "catalog": '<path d="M5 4h11a3 3 0 0 1 3 3v13H8a3 3 0 0 1-3-3z"/><path d="M5 17a3 3 0 0 1 3-3h11"/><path d="M9 8h6"/>',
    "folder_star": '<path d="M3 7h6l2 2h10v10H3z"/><path d="M12 11.5l1.2 2.4 2.6.4-1.9 1.8.5 2.6-2.4-1.3-2.4 1.3.5-2.6-1.9-1.8 2.6-.4z"/>',
    "plus": '<path d="M12 5v14M5 12h14"/>',
    "minus": '<path d="M5 12h14"/>',
    "close": '<path d="M6 6l12 12M18 6L6 18"/>',
    "chevron_down": '<path d="M6 9l6 6 6-6"/>',
    "chevron_right": '<path d="M9 6l6 6-6 6"/>',
    "chevron_up": '<path d="M6 15l6-6 6 6"/>',
    "expand": '<path d="M5 15l7-7 7 7"/><path d="M5 20h14"/>',
    "detach": '<rect x="3" y="8" width="13" height="12" rx="1"/><path d="M9 4h11v11"/>',
    "lock": '<rect x="5" y="11" width="14" height="9" rx="1.5"/><path d="M8 11V8a4 4 0 0 1 8 0v3"/>',
    "eye": '<path d="M2 12s4-7 10-7 10 7 10 7-4 7-10 7S2 12 2 12z"/><circle cx="12" cy="12" r="3"/>',
    "place": '<path d="M3 12h18"/><path d="M8 8v8M16 8v8"/><path d="M10 5h4"/><path d="M12 5v2"/>',
}

_cache: dict[tuple, QIcon] = {}


def clear_cache():
    _cache.clear()


def _svg(name: str, color: str) -> bytes:
    body = _P[name].replace('fill="C"', f'fill="{color}" stroke="none"')
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="{color}" '
            f'stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round">{body}</svg>').encode()


def pixmap(name: str, size: int = 20, color: str | None = None) -> QPixmap:
    t = theme.tokens()
    col = color or t.text
    screen = QGuiApplication.primaryScreen()
    dpr = screen.devicePixelRatio() if screen else 1.0
    dpr = max(dpr, 2.0)  # supersample: crisp at 100-200 % and when the window moves between screens
    pm = QPixmap(int(size * dpr), int(size * dpr))
    pm.setDevicePixelRatio(dpr)
    pm.fill(Qt.transparent)
    r = QSvgRenderer(QByteArray(_svg(name, col)))
    qp = QPainter(pm)
    qp.setRenderHint(QPainter.Antialiasing)
    r.render(qp, QRectF(0, 0, size, size))
    qp.end()
    return pm


def icon(name: str, size: int = 20) -> QIcon:
    """Themed icon: text colour normally, accent when checked, tertiary when disabled."""
    t = theme.tokens()
    key = (name, size, t.name)
    ic = _cache.get(key)
    if ic is None:
        ic = QIcon()
        for mode, state, col in ((QIcon.Normal, QIcon.Off, t.text), (QIcon.Active, QIcon.Off, t.text),
                                 (QIcon.Normal, QIcon.On, t.accent), (QIcon.Active, QIcon.On, t.accent),
                                 (QIcon.Disabled, QIcon.Off, t.text3), (QIcon.Disabled, QIcon.On, t.text3),
                                 (QIcon.Selected, QIcon.Off, t.text), (QIcon.Selected, QIcon.On, t.accent)):
            ic.addPixmap(pixmap(name, size, col), mode, state)
        _cache[key] = ic
    return ic


def names() -> list[str]:
    return list(_P)


def size(kind: str = "toolbar") -> QSize:
    s = theme.ICON.get(kind, 20)
    return QSize(s, s)
