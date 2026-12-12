"""Detailed original illustrations for sources, detectors and active devices.

All drawings are original work for this project (no third-party artwork).
Coordinates are item-local millimetres, beam along +x through y = 0, y down.
The drawings fill exactly the component's footprint (``item_rect``), so the
optical model and the picture always agree; nothing here affects physics.
"""
from __future__ import annotations

import math

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QBrush, QColor, QFont, QLinearGradient, QPainter, QPainterPath, QPen, QPolygonF, \
    QRadialGradient

ANODISED = QColor("#2b3138")
ALU = QColor("#b9c0c7")


def _pen(c, w=0.35):
    p = QPen(QColor(c), w)
    p.setJoinStyle(Qt.RoundJoin)
    p.setCapStyle(Qt.RoundCap)
    return p


def housing(qp: QPainter, r: QRectF, base: QColor, radius: float = 1.2, outline=None, vertical=True):
    """Anodised housing: soft top light, darker bottom, thin specular edge."""
    g = QLinearGradient(0, r.top(), 0, r.bottom()) if vertical else QLinearGradient(r.left(), 0, r.right(), 0)
    g.setColorAt(0.0, base.lighter(150))
    g.setColorAt(0.18, base.lighter(118))
    g.setColorAt(0.55, base)
    g.setColorAt(1.0, base.darker(135))
    qp.setPen(_pen(outline or base.darker(170), 0.3))
    qp.setBrush(QBrush(g))
    qp.drawRoundedRect(r, radius, radius)
    # specular highlight along the top edge
    hl = QColor(255, 255, 255, 70)
    qp.setPen(_pen(hl, 0.25))
    inset = min(radius, r.width() * 0.1)
    qp.drawLine(QPointF(r.left() + inset, r.top() + 0.35), QPointF(r.right() - inset, r.top() + 0.35))


def metal_band(qp: QPainter, r: QRectF, base: QColor = ALU, radius: float = 0.4):
    g = QLinearGradient(0, r.top(), 0, r.bottom())
    g.setColorAt(0.0, base.darker(115))
    g.setColorAt(0.3, base.lighter(130))
    g.setColorAt(0.5, base.lighter(112))
    g.setColorAt(1.0, base.darker(140))
    qp.setPen(_pen(base.darker(170), 0.25))
    qp.setBrush(QBrush(g))
    qp.drawRoundedRect(r, radius, radius)


def knurl(qp: QPainter, r: QRectF, step: float = 0.9, col=QColor(0, 0, 0, 70)):
    qp.setPen(_pen(col, 0.18))
    x = r.left() + step / 2
    while x < r.right():
        qp.drawLine(QPointF(x, r.top() + 0.2), QPointF(x, r.bottom() - 0.2))
        x += step


def glow(qp: QPainter, c: QPointF, rad: float, col: QColor):
    g = QRadialGradient(c, rad)
    core = QColor(col).lighter(160)
    core.setAlpha(255)
    g.setColorAt(0.0, QColor(255, 255, 255, 255))
    g.setColorAt(0.25, core)
    mid = QColor(col)
    mid.setAlpha(200)
    g.setColorAt(0.6, mid)
    edge = QColor(col)
    edge.setAlpha(0)
    g.setColorAt(1.0, edge)
    qp.setPen(Qt.NoPen)
    qp.setBrush(QBrush(g))
    qp.drawEllipse(c, rad, rad)


def hazard_triangle(qp: QPainter, c: QPointF, s: float):
    h = s * math.sqrt(3) / 2
    tri = QPolygonF([QPointF(c.x(), c.y() - 2 * h / 3), QPointF(c.x() + s / 2, c.y() + h / 3),
                     QPointF(c.x() - s / 2, c.y() + h / 3)])
    qp.setPen(_pen(QColor("#1b1b1b"), max(0.12, s * 0.07)))
    qp.setBrush(QColor("#f4c430"))
    qp.drawPolygon(tri)
    # starburst
    qp.setPen(_pen(QColor("#1b1b1b"), max(0.08, s * 0.05)))
    cc = QPointF(c.x(), c.y() + h * 0.05)
    for k in range(8):
        a = 2 * math.pi * k / 8
        qp.drawLine(cc + QPointF(math.cos(a), math.sin(a)) * s * 0.07, cc + QPointF(math.cos(a), math.sin(a)) * s * 0.17)
    qp.drawLine(cc, cc + QPointF(s * 0.3, 0))


def _text(qp: QPainter, rect: QRectF, text: str, size: float, col: QColor, bold=False, align=Qt.AlignCenter):
    if size < 0.6:
        return
    f = QFont("Segoe UI")
    f.setPointSizeF(size)
    f.setWeight(QFont.DemiBold if bold else QFont.Normal)
    qp.setFont(f)
    qp.setPen(QPen(col))
    qp.drawText(rect, align, text)


# ---------------------------------------------------------------------------
# sources
# ---------------------------------------------------------------------------

def paint_laser(qp: QPainter, r: QRectF, beam: QColor, wavelength_nm: float):
    """Laser head: anodised body, finned back, label plate, front bezel and output aperture."""
    L, H = r.width(), r.height()
    rad = min(2.5, H * 0.1)
    housing(qp, r, ANODISED, rad)
    # cooling fins at the back
    fin = QRectF(r.left() + rad, r.top() + H * 0.12, min(L * 0.14, 40.0), H * 0.76)
    qp.setPen(_pen(QColor(255, 255, 255, 38), max(0.25, H * 0.012)))
    n = max(4, int(fin.width() / max(H * 0.06, 1.2)))
    for k in range(n):
        x = fin.left() + (k + 0.5) * fin.width() / n
        qp.drawLine(QPointF(x, fin.top()), QPointF(x, fin.bottom()))
    # wavelength-coloured accent line
    acc = QColor(beam)
    acc.setAlpha(220)
    qp.setPen(_pen(acc, max(0.3, H * 0.025)))
    qp.drawLine(QPointF(fin.right() + H * 0.12, r.top() + H * 0.16), QPointF(r.right() - H * 0.3, r.top() + H * 0.16))
    # label plate
    plate = QRectF(fin.right() + H * 0.18, r.top() + H * 0.3, min(L * 0.42, H * 2.6), H * 0.4)
    qp.setPen(_pen(QColor(255, 255, 255, 40), 0.2))
    qp.setBrush(QColor(255, 255, 255, 18))
    qp.drawRoundedRect(plate, H * 0.04, H * 0.04)
    hazard_triangle(qp, QPointF(plate.left() + plate.height() * 0.55, plate.center().y() + plate.height() * 0.04),
                    plate.height() * 0.7)
    tr = plate.adjusted(plate.height() * 1.05, 0, 0, 0)
    _text(qp, QRectF(tr.left(), tr.top(), tr.width(), tr.height() * 0.55), "LASER", tr.height() * 0.34,
          QColor(236, 240, 244, 230), True, Qt.AlignLeft | Qt.AlignBottom)
    _text(qp, QRectF(tr.left(), tr.top() + tr.height() * 0.52, tr.width(), tr.height() * 0.45),
          f"{wavelength_nm:.0f} nm", tr.height() * 0.26, QColor(236, 240, 244, 170), False, Qt.AlignLeft | Qt.AlignTop)
    # emission LED
    glow(qp, QPointF(r.right() - H * 0.55, r.top() + H * 0.82), H * 0.07, beam)
    # front bezel and aperture
    bz = QRectF(r.right() - max(1.2, H * 0.12), r.top() + H * 0.14, max(1.2, H * 0.12), H * 0.72)
    metal_band(qp, bz, QColor("#8d969f"), 0.3)
    qp.setPen(_pen(QColor("#0d0f11"), 0.2))
    qp.setBrush(QColor("#0d0f11"))
    ar = H * 0.1
    qp.drawEllipse(QPointF(r.right() - bz.width() * 0.5, 0), ar, ar)
    glow(qp, QPointF(r.right() - bz.width() * 0.5, 0), ar * 0.9, beam)


def paint_beam_source(qp: QPainter, r: QRectF, beam: QColor, kind: str):
    """Compact source module; the emblem shows the kind of beam it emits."""
    H = r.height()
    housing(qp, r, QColor("#34404c"), min(2.0, H * 0.1))
    bz = QRectF(r.right() - H * 0.12, r.top() + H * 0.18, H * 0.12, H * 0.64)
    metal_band(qp, bz, QColor("#8d969f"), 0.3)
    glow(qp, QPointF(r.right() - bz.width() * 0.5, 0), H * 0.11, beam)
    # emblem panel
    e = QRectF(r.left() + H * 0.22, r.top() + H * 0.22, r.width() - H * 0.62, H * 0.56)
    qp.setPen(_pen(QColor(255, 255, 255, 35), 0.2))
    qp.setBrush(QColor(0, 0, 0, 40))
    qp.drawRoundedRect(e, H * 0.05, H * 0.05)
    col = QColor(beam).lighter(130)
    w = max(0.25, H * 0.035)
    qp.setPen(_pen(col, w))
    qp.setBrush(Qt.NoBrush)
    cx, cy, hw, hh = e.center().x(), e.center().y(), e.width() * 0.36, e.height() * 0.32
    if kind == "gaussian_source":            # waist: two hyperbolae
        for s in (-1, 1):
            p = QPainterPath(QPointF(cx - hw, cy + s * hh))
            p.quadTo(QPointF(cx, cy + s * hh * 0.05), QPointF(cx + hw, cy + s * hh))
            qp.drawPath(p)
        qp.setPen(_pen(col, w * 0.6))
        qp.drawLine(QPointF(cx, cy - hh * 0.35), QPointF(cx, cy + hh * 0.35))
    elif kind == "collimated_source":        # parallel rays
        for s in (-0.7, 0.0, 0.7):
            y = cy + s * hh
            qp.drawLine(QPointF(cx - hw, y), QPointF(cx + hw, y))
            qp.drawLine(QPointF(cx + hw, y), QPointF(cx + hw - hh * 0.3, y - hh * 0.22))
            qp.drawLine(QPointF(cx + hw, y), QPointF(cx + hw - hh * 0.3, y + hh * 0.22))
    elif kind == "diverging_source":         # cone from a point
        p0 = QPointF(cx - hw, cy)
        for s in (-1, 0, 1):
            qp.drawLine(p0, QPointF(cx + hw, cy + s * hh))
        qp.setBrush(col)
        qp.drawEllipse(p0, w * 1.2, w * 1.2)
    else:                                    # custom: sliders
        for k, t in enumerate((0.3, 0.7, 0.45)):
            y = cy + (k - 1) * hh * 0.8
            qp.setPen(_pen(col, w * 0.7))
            qp.drawLine(QPointF(cx - hw, y), QPointF(cx + hw, y))
            qp.setBrush(col)
            qp.drawEllipse(QPointF(cx - hw + 2 * hw * t, y), w * 1.4, w * 1.4)


def paint_fiber_output(qp: QPainter, r: QRectF):
    """Fibre collimator: FC connector, knurled barrel and output lens at the front (+x)."""
    H = r.height()
    con = QRectF(r.left(), r.top() + H * 0.22, r.width() * 0.22, H * 0.56)
    metal_band(qp, con, QColor("#c9a227"), 0.4)               # brass FC connector
    knurl(qp, con.adjusted(con.width() * 0.2, 0, -con.width() * 0.2, 0), max(0.5, H * 0.08))
    barrel = QRectF(con.right(), r.top(), r.width() - con.width(), H)
    metal_band(qp, barrel, ALU, H * 0.12)
    knurl(qp, QRectF(barrel.left() + barrel.width() * 0.12, barrel.top(), barrel.width() * 0.25, H),
          max(0.5, H * 0.08))
    lens = QRectF(r.right() - H * 0.18, -H * 0.36, H * 0.18, H * 0.72)
    g = QLinearGradient(lens.left(), 0, lens.right(), 0)
    g.setColorAt(0, QColor(150, 205, 240, 230))
    g.setColorAt(1, QColor(210, 238, 252, 240))
    qp.setPen(_pen(QColor("#2b5f86"), 0.2))
    qp.setBrush(QBrush(g))
    qp.drawRoundedRect(lens, H * 0.08, H * 0.08)
    # fibre jacket leaving the connector
    qp.setPen(_pen(QColor("#f08a24"), max(0.5, H * 0.12)))
    qp.setBrush(Qt.NoBrush)
    p = QPainterPath(QPointF(r.left(), 0))
    p.cubicTo(QPointF(r.left() - H * 0.8, 0), QPointF(r.left() - H * 0.9, H * 0.6), QPointF(r.left() - H * 1.6, H * 0.8))
    qp.drawPath(p)


def paint_point_source(qp: QPainter, r: QRectF, beam: QColor):
    housing(qp, r, QColor("#34404c"), r.height() * 0.2)
    glow(qp, r.center(), r.width() * 0.36, beam)


# ---------------------------------------------------------------------------
# active devices
# ---------------------------------------------------------------------------

def _windows(qp: QPainter, r: QRectF, ap: float):
    """Clear apertures on both end faces of a housing."""
    for x in (r.left(), r.right()):
        qp.setPen(_pen(QColor("#2b5f86"), 0.2))
        qp.setBrush(QColor(170, 215, 240, 210))
        qp.drawRoundedRect(QRectF(x - 0.5, -ap, 1.0, 2 * ap), 0.3, 0.3)


def paint_faraday(qp: QPainter, r: QRectF):
    H = r.height()
    housing(qp, r, QColor("#30363e"), H * 0.12)
    # magnet ring
    band = QRectF(r.left() + r.width() * 0.25, r.top() + 0.5, r.width() * 0.5, H - 1.0)
    g = QLinearGradient(0, band.top(), 0, band.bottom())
    g.setColorAt(0, QColor("#a78bc4"))
    g.setColorAt(0.4, QColor("#6f4f96"))
    g.setColorAt(1, QColor("#3e2a5c"))
    qp.setPen(_pen(QColor("#2a1d40"), 0.25))
    qp.setBrush(QBrush(g))
    qp.drawRoundedRect(band, 0.6, 0.6)
    # rotation glyph
    c = band.center()
    rad = min(band.width(), band.height()) * 0.28
    qp.setPen(_pen(QColor(255, 255, 255, 220), max(0.3, H * 0.04)))
    qp.setBrush(Qt.NoBrush)
    qp.drawArc(QRectF(c.x() - rad, c.y() - rad, 2 * rad, 2 * rad), 40 * 16, 280 * 16)
    a = math.radians(40)
    tip = QPointF(c.x() + rad * math.cos(a), c.y() - rad * math.sin(a))
    qp.setBrush(QColor(255, 255, 255, 220))
    qp.setPen(Qt.NoPen)
    qp.drawPolygon(QPolygonF([tip + QPointF(rad * 0.35, -rad * 0.05), tip + QPointF(-rad * 0.25, -rad * 0.3),
                              tip + QPointF(-rad * 0.05, rad * 0.32)]))
    _windows(qp, r, H * 0.16)


def paint_isolator(qp: QPainter, r: QRectF):
    H = r.height()
    housing(qp, r, QColor("#2c3a48"), H * 0.12)
    band = QRectF(r.left() + r.width() * 0.3, r.top() + 0.5, r.width() * 0.4, H - 1.0)
    g = QLinearGradient(0, band.top(), 0, band.bottom())
    g.setColorAt(0, QColor("#7fb3d9"))
    g.setColorAt(0.4, QColor("#2f6fa3"))
    g.setColorAt(1, QColor("#1b4366"))
    qp.setPen(_pen(QColor("#0f2a40"), 0.25))
    qp.setBrush(QBrush(g))
    qp.drawRoundedRect(band, 0.6, 0.6)
    # input / output polariser cells
    for x0 in (r.left() + r.width() * 0.08, r.right() - r.width() * 0.08 - r.width() * 0.12):
        cell = QRectF(x0, r.top() + H * 0.2, r.width() * 0.12, H * 0.6)
        metal_band(qp, cell, QColor("#8d969f"), 0.4)
        qp.setPen(_pen(QColor(0, 0, 0, 90), 0.15))
        for k in range(4):
            y = cell.top() + (k + 0.5) * cell.height() / 4
            qp.drawLine(QPointF(cell.left() + 0.3, y), QPointF(cell.right() - 0.3, y))
    # forward arrow (transmitted direction)
    c = band.center()
    w = band.width() * 0.36
    qp.setPen(_pen(QColor(255, 255, 255, 230), max(0.3, H * 0.05)))
    qp.drawLine(QPointF(c.x() - w, c.y()), QPointF(c.x() + w, c.y()))
    qp.setPen(Qt.NoPen)
    qp.setBrush(QColor(255, 255, 255, 230))
    qp.drawPolygon(QPolygonF([QPointF(c.x() + w * 1.25, c.y()), QPointF(c.x() + w * 0.55, c.y() - H * 0.12),
                              QPointF(c.x() + w * 0.55, c.y() + H * 0.12)]))
    _windows(qp, r, H * 0.14)


def _sma(qp: QPainter, x: float, top: float, s: float):
    """SMA RF connector standing on the top face."""
    metal_band(qp, QRectF(x - s * 0.5, top - s * 0.9, s, s * 0.9), QColor("#d4af37"), 0.2)
    metal_band(qp, QRectF(x - s * 0.32, top - s * 1.5, s * 0.64, s * 0.6), QColor("#d4af37"), 0.15)


def paint_aom(qp: QPainter, r: QRectF):
    H = r.height()
    housing(qp, r, QColor("#4a4f57"), H * 0.1)
    win = QRectF(r.left() + r.width() * 0.18, -H * 0.22, r.width() * 0.64, H * 0.44)
    g = QLinearGradient(win.left(), 0, win.right(), 0)
    g.setColorAt(0, QColor(196, 226, 244, 235))
    g.setColorAt(0.5, QColor(225, 242, 252, 245))
    g.setColorAt(1, QColor(196, 226, 244, 235))
    qp.setPen(_pen(QColor("#2b5f86"), 0.2))
    qp.setBrush(QBrush(g))
    qp.drawRect(win)
    # transducer and acoustic wavefronts
    td = QRectF(win.left(), win.bottom(), win.width(), H * 0.1)
    qp.setBrush(QColor("#c9a227"))
    qp.setPen(_pen(QColor("#7a6114"), 0.2))
    qp.drawRect(td)
    qp.setPen(_pen(QColor(43, 95, 134, 150), max(0.15, H * 0.02)))
    n = 6
    for k in range(n):
        y = win.bottom() - (k + 0.6) * win.height() / (n + 0.4)
        qp.drawLine(QPointF(win.left() + 0.3, y), QPointF(win.right() - 0.3, y))
    _sma(qp, r.center().x(), r.top(), H * 0.22)


def paint_eom(qp: QPainter, r: QRectF):
    H = r.height()
    housing(qp, r, QColor("#2e4a47"), H * 0.45)
    win = QRectF(r.left() + r.width() * 0.12, -H * 0.24, r.width() * 0.76, H * 0.48)
    qp.setPen(_pen(QColor(0, 0, 0, 120), 0.2))
    qp.setBrush(QColor(0, 0, 0, 70))
    qp.drawRoundedRect(win, 0.6, 0.6)
    crystal = QRectF(win.left() + win.width() * 0.08, -H * 0.1, win.width() * 0.84, H * 0.2)
    qp.setPen(_pen(QColor("#2b5f86"), 0.2))
    qp.setBrush(QColor(206, 232, 248, 235))
    qp.drawRect(crystal)
    for y in (crystal.top() - H * 0.07, crystal.bottom()):
        metal_band(qp, QRectF(crystal.left(), y, crystal.width(), H * 0.07), QColor("#d4af37"), 0.1)
    _sma(qp, r.center().x(), r.top() + H * 0.04, H * 0.22)


def paint_objective(qp: QPainter, r: QRectF, magnification: float):
    """Microscope objective: threaded back (-x), tapered nose towards the focus (+x)."""
    H = r.height()
    L = r.width()
    thread = QRectF(r.left(), -H * 0.38, L * 0.1, H * 0.76)
    metal_band(qp, thread, QColor("#9aa2aa"), 0.2)
    knurl(qp, thread, max(0.4, H * 0.05))
    body = QRectF(thread.right(), r.top(), L * 0.5, H)
    metal_band(qp, body, QColor("#c7cdd3"), H * 0.06)
    # magnification colour band (standard colour code)
    code = [(1.0, "#202020"), (2.5, "#8b4513"), (4.0, "#d62d20"), (10.0, "#f4c430"), (20.0, "#2e9e4f"),
            (40.0, "#5aa7e0"), (60.0, "#1f4fa8"), (1e9, "#f0f0f0")]
    col = next(c for m, c in code if magnification <= m)
    qp.setPen(Qt.NoPen)
    qp.setBrush(QColor(col))
    qp.drawRect(QRectF(body.left() + body.width() * 0.62, body.top() + 0.3, body.width() * 0.12, body.height() - 0.6))
    _text(qp, QRectF(body.left(), body.top(), body.width() * 0.6, body.height()), f"{magnification:g}×",
          H * 0.22, QColor("#2a3138"), True)
    nose = QPolygonF([QPointF(body.right(), r.top() + H * 0.06), QPointF(r.right(), -H * 0.22),
                      QPointF(r.right(), H * 0.22), QPointF(body.right(), r.bottom() - H * 0.06)])
    g = QLinearGradient(0, r.top(), 0, r.bottom())
    g.setColorAt(0, QColor("#9ca5ad"))
    g.setColorAt(0.3, QColor("#e6eaee"))
    g.setColorAt(1, QColor("#6d757d"))
    qp.setPen(_pen(QColor("#4c545c"), 0.25))
    qp.setBrush(QBrush(g))
    qp.drawPolygon(nose)
    qp.setBrush(QColor(180, 220, 245, 230))
    qp.drawRoundedRect(QRectF(r.right() - 0.8, -H * 0.12, 0.8, H * 0.24), 0.2, 0.2)


# ---------------------------------------------------------------------------
# detectors
# ---------------------------------------------------------------------------

def paint_detector(qp: QPainter, r: QRectF, kind: str):
    """Photodiode, camera and beam profiler: sensitive face at x = 0 (beam arrives from -x)."""
    H = r.height()
    base = {"photodiode": QColor("#262c33"), "camera": QColor("#1f2a36"), "profiler": QColor("#2a3540")}[kind]
    body = QRectF(r.left() + (H * 0.16 if kind != "photodiode" else 0), r.top(), r.width() - (H * 0.16 if kind != "photodiode" else 0) - H * 0.2, H)
    housing(qp, body, base, H * 0.1)
    # rear connector (BNC / USB)
    metal_band(qp, QRectF(body.right(), -H * 0.18, H * 0.2, H * 0.36), QColor("#9aa2aa"), 0.15)
    if kind == "photodiode":
        face = QRectF(r.left(), -H * 0.34, H * 0.14, H * 0.68)
        metal_band(qp, face, QColor("#8d969f"), 0.2)
        g = QLinearGradient(0, -H * 0.2, 0, H * 0.2)
        g.setColorAt(0, QColor("#f7dc6f"))
        g.setColorAt(0.5, QColor("#b8860b"))
        g.setColorAt(1, QColor("#f7dc6f"))
        qp.setPen(_pen(QColor("#6b4f00"), 0.15))
        qp.setBrush(QBrush(g))
        qp.drawRect(QRectF(r.left() - 0.05, -H * 0.2, H * 0.1, H * 0.4))
    else:
        mount = QRectF(r.left(), -H * 0.36, H * 0.16, H * 0.72)
        metal_band(qp, mount, QColor("#7d868f"), 0.2)
        knurl(qp, mount, max(0.25, H * 0.04))
        sensor = QRectF(body.left() + 0.15, -H * 0.26, H * 0.08, H * 0.52)
        qp.setPen(_pen(QColor("#0b2238"), 0.12))
        qp.setBrush(QColor("#3b6ea5") if kind == "camera" else QColor("#4f9a8a"))
        qp.drawRect(sensor)
        # status LED and fins
        glow(qp, QPointF(body.right() - H * 0.18, body.top() + H * 0.2), H * 0.05,
             QColor("#3ddc84") if kind == "camera" else QColor("#4fc3f7"))
        qp.setPen(_pen(QColor(255, 255, 255, 30), max(0.15, H * 0.02)))
        for k in range(4):
            x = body.left() + body.width() * (0.45 + 0.1 * k)
            qp.drawLine(QPointF(x, body.top() + H * 0.3), QPointF(x, body.bottom() - H * 0.15))
        if kind == "profiler":
            qp.setPen(_pen(QColor(255, 255, 255, 120), max(0.12, H * 0.015)))
            cx = body.left() + body.width() * 0.25
            qp.drawEllipse(QPointF(cx, 0), H * 0.12, H * 0.12)
            qp.drawLine(QPointF(cx - H * 0.18, 0), QPointF(cx + H * 0.18, 0))
            qp.drawLine(QPointF(cx, -H * 0.18), QPointF(cx, H * 0.18))


def paint_dump(qp: QPainter, r: QRectF):
    """Beam dump: finned housing with a dark conical cavity opening towards -x."""
    W, H = r.width(), r.height()
    housing(qp, r, QColor("#23282e"), min(W, H) * 0.08)
    qp.setPen(_pen(QColor(255, 255, 255, 35), max(0.2, H * 0.01)))
    for k in range(6):
        x = r.left() + W * (0.45 + 0.09 * k)
        qp.drawLine(QPointF(x, r.top() + H * 0.08), QPointF(x, r.bottom() - H * 0.08))
    cone = QPolygonF([QPointF(r.left(), -H * 0.3), QPointF(r.left() + W * 0.42, 0), QPointF(r.left(), H * 0.3)])
    g = QLinearGradient(r.left(), 0, r.left() + W * 0.42, 0)
    g.setColorAt(0, QColor("#3a2a2a"))
    g.setColorAt(1, QColor("#050505"))
    qp.setPen(_pen(QColor("#0a0a0a"), 0.25))
    qp.setBrush(QBrush(g))
    qp.drawPolygon(cone)
    qp.setPen(_pen(QColor(255, 255, 255, 60), 0.2))
    qp.drawLine(QPointF(r.left(), -H * 0.3), QPointF(r.left(), H * 0.3))
