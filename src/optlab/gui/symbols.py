"""Original vector illustrations of optical components (QPainter).

Coordinates: item-local millimetres, x along the optical axis, **y down**
(Qt convention; component-local y is up, so ``Y(y) = -y``).  The drawings are
original work for this project (no third-party artwork is embedded).
"""
from __future__ import annotations

import math

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (QBrush, QColor, QLinearGradient, QPainter, QPainterPath, QPen, QPolygonF,
                           QRadialGradient)

from ..model.component import Component
from . import artwork as art

MM = 1000.0


class Style:
    def __init__(self, dark: bool = False):
        self.dark = dark
        self.outline = QColor("#d8dde3") if dark else QColor("#1d2329")
        self.glass_a = QColor(180, 220, 245, 210)
        self.glass_b = QColor(110, 170, 215, 230)
        self.metal_a = QColor("#f2f4f6")
        self.metal_b = QColor("#8d969e")
        self.body = QColor("#2f3940")
        self.body_light = QColor("#56636d")
        self.mech = QColor("#9aa3ab") if not dark else QColor("#6f7a84")
        self.mech_fill = QColor(190, 196, 202, 140) if not dark else QColor(90, 98, 108, 150)
        self.accent = QColor("#e8a33d")
        self.select = QColor("#2e86de")
        self.text = QColor("#e6e9ec") if dark else QColor("#1d2329")


def _pen(c, w=0.35):
    p = QPen(c, w)
    p.setCosmetic(False)
    p.setJoinStyle(Qt.RoundJoin)
    return p


def glass_brush(x0, x1, st: Style):
    g = QLinearGradient(x0, 0, x1, 0)
    g.setColorAt(0.0, st.glass_b)
    g.setColorAt(0.45, st.glass_a)
    g.setColorAt(1.0, st.glass_b)
    return QBrush(g)


def metal_brush(y0, y1, st: Style):
    g = QLinearGradient(0, y0, 0, y1)
    g.setColorAt(0.0, st.metal_b)
    g.setColorAt(0.5, st.metal_a)
    g.setColorAt(1.0, st.metal_b)
    return QBrush(g)


def visual_half_height(c: Component, schematic: bool) -> float:
    d = float(c.p("diameter", 0.0254) or 0.0254)
    if schematic:
        return 12.7
    return 0.5 * d * MM


# ---------------------------------------------------------------------------
# lens shapes
# ---------------------------------------------------------------------------

def lens_path(h: float, t: float, front: float, back: float) -> QPainterPath:
    """front/back: bulge in mm (+ convex outward, - concave), symmetric lens of half height h."""
    p = QPainterPath()
    xf, xb = -t / 2, t / 2
    p.moveTo(xf, -h)
    p.lineTo(xb, -h)
    p.quadTo(xb + 2 * back, 0, xb, h)
    p.lineTo(xf, h)
    p.quadTo(xf - 2 * front, 0, xf, -h)
    p.closeSubpath()
    return p


def paint_lens(qp: QPainter, c: Component, st: Style, schematic: bool, kind: str):
    h = visual_half_height(c, schematic)
    f = float(c.p("focal_length", 0.1) or 0.1)
    t = max(float(c.p("thickness", 0.004)) * MM, 1.6)
    bulge = min(0.3 * h, 0.12 * h * 100.0 / max(abs(f) * MM, 15.0) + 0.12 * h)
    if kind in ("lens_pos", "lens_achromat", "lens_asphere"):
        fr, bk = bulge, bulge
        if f < 0:
            fr, bk = -bulge, -bulge
    elif kind == "lens_neg":
        fr, bk = -bulge, -bulge
        t = max(t, 0.5 * bulge * 2 + 1.5)
    elif kind == "lens_pcx":
        front = c.p("orientation", "Curved side → -x (towards input)").startswith("Curved side → -x")
        fr, bk = (1.6 * bulge, 0.0) if front else (0.0, 1.6 * bulge)
    elif kind == "lens_pcv":
        front = c.p("orientation", "Curved side → -x (towards input)").startswith("Curved side → -x")
        fr, bk = (-1.4 * bulge, 0.0) if front else (0.0, -1.4 * bulge)
        t = max(t, 1.4 * bulge * 2 + 1.0)
    else:
        fr = bk = bulge
    path = lens_path(h, t, fr, bk)
    qp.setPen(_pen(st.outline, 0.35))
    qp.setBrush(glass_brush(-t / 2 - abs(fr), t / 2 + abs(bk), st))
    qp.drawPath(path)
    if kind == "lens_achromat":
        qp.setPen(_pen(st.outline, 0.25))
        qp.drawLine(QPointF(0.15 * t, -h), QPointF(0.15 * t, h))
    if kind == "lens_asphere":
        qp.setPen(_pen(st.accent, 0.3))
        qp.drawLine(QPointF(0, -0.5 * h), QPointF(0, 0.5 * h))
    # glint
    qp.setPen(_pen(QColor(255, 255, 255, 170), 0.5))
    qp.drawLine(QPointF(-0.2 * t, -0.65 * h), QPointF(-0.2 * t, -0.25 * h))


def paint_real_lens(qp: QPainter, c: Component, st: Style, schematic: bool):
    """Datasheet lens drawn from its real surfaces (uniformly scaled in schematic mode)."""
    from ..model.components import lens_sag, lens_surfaces
    radii, thick, _mats = lens_surfaces(c)
    d = float(c.p("diameter", 0.0254) or 0.0254)
    half = 0.5 * d
    for R in radii:
        if not math.isinf(R) and abs(R) < half:
            half = 0.98 * abs(R)
    T = sum(thick)
    s = 1.0
    if schematic:  # uniform scale to the schematic size, kept inside the item's schematic box
        ext = 0.5 * T + max((abs(lens_sag(R, half)) for R in radii), default=0.0)
        s = min(12.7 / (half * MM), 7.0 / max(ext * MM, 1e-6))
    xv = [-0.5 * T]
    for t in thick:
        xv.append(xv[-1] + t)
    n = 16
    ys = [half * (2.0 * k / n - 1.0) for k in range(n + 1)]
    tints = [None, QColor(150, 175, 205, 120), QColor(120, 150, 190, 120)]
    for i in range(len(thick)):
        path = QPainterPath()
        pts = [QPointF((xv[i] + lens_sag(radii[i], y)) * MM * s, -y * MM * s) for y in ys]
        pts += [QPointF((xv[i + 1] + lens_sag(radii[i + 1], y)) * MM * s, -y * MM * s) for y in reversed(ys)]
        path.moveTo(pts[0])
        for p in pts[1:]:
            path.lineTo(p)
        path.closeSubpath()
        qp.setPen(_pen(st.outline, 0.3))
        br = path.boundingRect()
        qp.setBrush(glass_brush(br.left(), br.right(), st) if i == 0 else tints[min(i, 2)])
        qp.drawPath(path)
    h = half * MM * s
    qp.setPen(_pen(QColor(255, 255, 255, 170), 0.5))
    qp.drawLine(QPointF(xv[0] * MM * s + 0.3, -0.65 * h), QPointF(xv[0] * MM * s + 0.3, -0.25 * h))


def paint_cyl(qp, c, st, schematic):
    h = visual_half_height(c, schematic)
    t = max(float(c.p("thickness", 0.004)) * MM, 2.0)
    in_plane = str(c.p("power_axis", "In")).startswith("In")
    if in_plane:
        paint_lens(qp, c, st, schematic, "lens_pos")
    else:
        qp.setPen(_pen(st.outline))
        qp.setBrush(glass_brush(-t, t, st))
        qp.drawRect(QRectF(-t, -h, 2 * t, 2 * h))
    qp.setPen(_pen(st.outline, 0.25))
    for k in range(-3, 4):
        y = k * h / 4
        qp.drawLine(QPointF(-0.4 * t, y), QPointF(0.4 * t, y))


# ---------------------------------------------------------------------------
# mirrors
# ---------------------------------------------------------------------------

def paint_mirror(qp: QPainter, c: Component, st: Style, schematic: bool, kind: str):
    h = visual_half_height(c, schematic)
    t = max(float(c.p("thickness", 0.006)) * MM, 2.5)
    roc = c.p("roc", math.inf)
    try:
        roc = float(roc)
    except (TypeError, ValueError):
        roc = math.inf
    if kind == "mirror_convex":
        roc = -abs(roc)
    curved = not math.isinf(roc) and abs(roc) * MM > h
    # substrate
    body = QPainterPath()
    if curved:
        sag = abs(roc * MM) - math.sqrt(max((roc * MM) ** 2 - h * h, 0.0))
        sag = max(min(sag, 0.8 * t), 0.6)
        e = sag if roc > 0 else -sag   # edge position of the reflecting surface (vertex at x = 0)
        body.moveTo(-t, -h)
        body.lineTo(e, -h)
        body.quadTo(-e, 0, e, h)
        body.lineTo(-t, h)
        body.closeSubpath()
        front = QPainterPath()
        front.moveTo(e, -h)
        front.quadTo(-e, 0, e, h)
    else:
        body.addRect(QRectF(-t, -h, t, 2 * h))
        front = QPainterPath()
        front.moveTo(0, -h)
        front.lineTo(0, h)
    if kind in ("mirror_partial", "plate_bs", "mirror_dichroic"):
        qp.setBrush(glass_brush(-t, 0, st))
    else:
        qp.setBrush(metal_brush(-h, h, st))
    qp.setPen(_pen(st.outline, 0.35))
    qp.drawPath(body)
    # coating line
    coat = {"mirror_dielectric": QColor("#c0392b"), "mirror_metal": QColor("#b7950b"),
            "mirror_dichroic": QColor("#8e44ad"), "mirror_partial": QColor("#16a085"),
            "plate_bs": QColor("#16a085")}.get(kind, QColor("#5d6d7e"))
    qp.setPen(_pen(coat, 0.9))
    qp.setBrush(Qt.NoBrush)
    qp.drawPath(front)
    # hatch on back (mirror convention)
    if kind not in ("plate_bs", "mirror_partial", "mirror_dichroic"):
        qp.setPen(_pen(st.outline, 0.22))
        n = int(2 * h / 2.2)
        for k in range(n + 1):
            y = -h + k * 2 * h / max(n, 1)
            qp.drawLine(QPointF(-t, y), QPointF(-t - 2.0, y + 2.0))


def paint_grating(qp, c, st, schematic):
    h = visual_half_height(c, schematic)
    t = max(float(c.p("thickness", 0.006)) * MM, 3.0)
    qp.setPen(_pen(st.outline))
    if c.p("mode") == "Transmissive":
        qp.setBrush(glass_brush(-t, 0, st))
        qp.drawRect(QRectF(-t, -h, t, 2 * h))
        qp.setPen(_pen(st.accent, 0.45))
        for i in range(1, 8):
            y = -h + i * h / 4
            qp.drawLine(QPointF(-0.3 * t, y), QPointF(0, y))
        return
    qp.setBrush(QBrush(QColor("#c9b27c")))
    qp.drawRect(QRectF(-t, -h, t, 2 * h))
    p = QPainterPath()
    n = max(6, int(h / 1.2))
    p.moveTo(0, -h)
    for k in range(n):
        y0 = -h + 2 * h * k / n
        p.lineTo(0.9, y0 + h / n)
        p.lineTo(0, y0 + 2 * h / n)
    qp.setPen(_pen(QColor("#5e4b1c"), 0.25))
    qp.setBrush(Qt.NoBrush)
    qp.drawPath(p)


# ---------------------------------------------------------------------------
# splitters / polarisation
# ---------------------------------------------------------------------------

def paint_cube(qp, c, st, schematic, pol: bool):
    s = float(c.p("size", 0.0127)) * MM
    if schematic:
        s = max(s, 12.7)
    r = QRectF(-s / 2, -s / 2, s, s)
    qp.setPen(_pen(st.outline))
    qp.setBrush(glass_brush(-s / 2, s / 2, st))
    qp.drawRect(r)
    qp.setPen(_pen(QColor("#16a085") if not pol else QColor("#8e44ad"), 0.8))
    qp.drawLine(QPointF(-s / 2, s / 2), QPointF(s / 2, -s / 2))
    if pol:   # polarising coating: tick marks along the hypotenuse
        qp.setPen(_pen(QColor("#8e44ad"), 0.35))
        for k in (-0.3, -0.1, 0.1, 0.3):
            p = QPointF(k * s, -k * s)
            qp.drawLine(p + QPointF(-0.06 * s, -0.06 * s), p + QPointF(0.06 * s, 0.06 * s))


def paint_plate(qp, c, st, schematic, color: QColor, stripes: bool = False, label: str = ""):
    h = visual_half_height(c, schematic)
    t = 1.6
    g = QLinearGradient(-t, 0, t, 0)
    g.setColorAt(0, color.darker(130))
    g.setColorAt(0.5, color.lighter(120))
    g.setColorAt(1, color.darker(130))
    qp.setPen(_pen(st.outline))
    qp.setBrush(QBrush(g))
    qp.drawRoundedRect(QRectF(-t, -h, 2 * t, 2 * h), 0.6, 0.6)
    if stripes:
        qp.setPen(_pen(st.outline, 0.2))
        for k in range(-int(h // 2), int(h // 2) + 1):
            qp.drawLine(QPointF(-t, 2 * k), QPointF(t, 2 * k + 1.2))
    # mount ring
    qp.setPen(_pen(st.outline, 0.3))
    qp.setBrush(QBrush(st.body_light))
    qp.drawRect(QRectF(-2.4, -h - 2.4, 4.8, 2.4))
    qp.drawRect(QRectF(-2.4, h, 4.8, 2.4))
    if label:
        f = qp.font()
        f.setPointSizeF(2.4)
        qp.setFont(f)
        qp.setPen(_pen(st.text, 0.2))
        qp.drawText(QRectF(-6, h + 2.6, 12, 4), Qt.AlignCenter, label)


def paint_box(qp, rect: QRectF, st: Style, fill: QColor, label: str = "", radius: float = 1.0, text_color=None):
    g = QLinearGradient(0, rect.top(), 0, rect.bottom())
    g.setColorAt(0, fill.lighter(125))
    g.setColorAt(1, fill.darker(115))
    qp.setPen(_pen(st.outline, 0.35))
    qp.setBrush(QBrush(g))
    qp.drawRoundedRect(rect, radius, radius)
    if label:
        f = qp.font()
        f.setPointSizeF(max(1.5, min(rect.height() * 0.32, 6.0)))
        qp.setFont(f)
        qp.setPen(QPen(text_color or QColor("#f0f0f0")))
        qp.drawText(rect, Qt.AlignCenter, label)


# ---------------------------------------------------------------------------
# main dispatcher
# ---------------------------------------------------------------------------

def item_rect(c: Component) -> QRectF:
    x0, y0, x1, y1 = c.footprint()
    return QRectF(x0 * MM, -y1 * MM, (x1 - x0) * MM, (y1 - y0) * MM)


MOUNTED_CATEGORIES = ("Lenses", "Mirrors", "Beam splitters & polarisation")


def paint_mount_underlay(qp: QPainter, c: Component, st: Style) -> None:
    """Laboratory representation: a simple kinematic-mount / post footprint under the optic.

    Purely visual - drawn around the component's mechanical mount point; it has
    no influence on the optical model."""
    if c.ctype.category not in MOUNTED_CATEGORIES:
        return
    sym = c.ctype.symbol
    r = item_rect(c)
    h = max(r.height() / 2, 6.35)
    mx, my = c.effective_mount_offset()
    mp = QPointF(mx * MM, -my * MM)
    body_col = QColor("#30363d") if not st.dark else QColor("#4a525b")
    qp.save()
    # post-holder foot (Ø 25 mm) under the mount point
    g = QRadialGradient(mp + QPointF(-3, -3), 14)
    g.setColorAt(0, QColor(214, 219, 224, 230))
    g.setColorAt(1, QColor(150, 157, 164, 230))
    qp.setPen(QPen(QColor("#6b737b"), 0.3))
    qp.setBrush(QBrush(g))
    qp.drawEllipse(mp, 12.5, 12.5)
    qp.setBrush(QColor(120, 127, 134, 230))
    qp.drawEllipse(mp, 6.35, 6.35)

    def plate(rect: QRectF):
        gg = QLinearGradient(rect.left(), 0, rect.right(), 0)
        gg.setColorAt(0.0, body_col.lighter(135))
        gg.setColorAt(0.45, body_col)
        gg.setColorAt(1.0, body_col.darker(125))
        qp.setPen(QPen(body_col.darker(160), 0.3))
        qp.setBrush(QBrush(gg))
        qp.drawRoundedRect(rect, 1.0, 1.0)

    if sym.startswith("mirror") or sym == "plate_bs":
        # kinematic mount: front plate around the optic, back plate with two adjusters
        front = QRectF(r.left() - 1.0, -h - 3.5, r.width() + 2.0, 2 * h + 7.0)
        back = QRectF(front.left() - 6.0, front.top(), 5.0, front.height())
        plate(back)
        plate(front)
        qp.setPen(QPen(QColor("#5b636b"), 0.3))
        qp.setBrush(QColor("#a7afb7"))
        for y in (front.top() + 3.0, front.bottom() - 3.0):
            qp.drawRoundedRect(QRectF(back.left() - 7.0, y - 1.6, 7.0, 3.2), 0.8, 0.8)
    elif sym in ("cube_bs", "pbs"):
        plate(r.adjusted(-3.0, -3.0, 3.0, 3.0))
    else:
        # lens / wave-plate holder: a plate framing the optic, which shows through its aperture
        t = max(6.0, min(12.0, r.width() + 4.0))
        plate(QRectF(r.center().x() - t / 2, -h - 4.0, t, 2 * h + 8.0))
        qp.setPen(QPen(QColor(0, 0, 0, 90), 0.25))
        qp.setBrush(QColor(20, 24, 28, 140))
        qp.drawRect(QRectF(r.center().x() - t / 2 + 0.8, -h - 0.4, t - 1.6, 2 * h + 0.8))
    qp.restore()


def paint_component(qp: QPainter, c: Component, st: Style, schematic: bool = True, laboratory: bool = False) -> None:
    sym = c.ctype.symbol
    r = item_rect(c)
    qp.setRenderHint(QPainter.Antialiasing, True)
    if laboratory:
        schematic = False
        paint_mount_underlay(qp, c, st)
    if sym == "lens_real":
        paint_real_lens(qp, c, st, schematic)
    elif sym.startswith("lens_") and sym != "lens_cyl":
        paint_lens(qp, c, st, schematic, sym)
    elif sym == "lens_cyl":
        paint_cyl(qp, c, st, schematic)
    elif sym.startswith("mirror") or sym == "plate_bs":
        paint_mirror(qp, c, st, schematic, sym)
    elif sym == "grating":
        paint_grating(qp, c, st, schematic)
    elif sym == "laser":
        from ..units import wavelength_to_rgb
        wl = float(c.p("wavelength", 1064e-9))
        art.paint_laser(qp, r, QColor(*wavelength_to_rgb(wl)), wl * 1e9)
    elif sym == "beam_source":
        from ..units import wavelength_to_rgb
        art.paint_beam_source(qp, r, QColor(*wavelength_to_rgb(float(c.p("wavelength", 1064e-9)))), c.type_id)
    elif sym == "point_source":
        from ..units import wavelength_to_rgb
        art.paint_point_source(qp, r, QColor(*wavelength_to_rgb(float(c.p("wavelength", 633e-9)))))
    elif sym == "fiber_out":
        art.paint_fiber_output(qp, r)
    elif sym == "fiber":
        qp.setPen(_pen(QColor("#f08a24"), 1.2))
        qp.setBrush(Qt.NoBrush)
        p = QPainterPath(QPointF(r.left(), 0))
        p.cubicTo(r.left() + r.width() / 3, -r.height() / 2, r.left() + 2 * r.width() / 3, r.height() / 2, r.right(), 0)
        qp.drawPath(p)
    elif sym in ("cube_bs", "pbs"):
        paint_cube(qp, c, st, schematic, sym == "pbs")
    elif sym == "waveplate":
        paint_plate(qp, c, st, schematic, QColor("#9b59b6"), label="λ/2")
    elif sym == "waveplate_q":
        paint_plate(qp, c, st, schematic, QColor("#27ae60"), label="λ/4")
    elif sym == "polarizer":
        paint_plate(qp, c, st, schematic, QColor("#7f8c8d"), stripes=True)
    elif sym == "faraday":
        art.paint_faraday(qp, r)
    elif sym == "isolator":
        art.paint_isolator(qp, r)
    elif sym == "aom":
        art.paint_aom(qp, r)
    elif sym == "eom":
        art.paint_eom(qp, r)
    elif sym == "objective":
        art.paint_objective(qp, r, float(c.p("magnification", 20.0)))
    elif sym in ("iris", "aperture", "pinhole", "knife"):
        o = r.height() / 2
        clear = min(o, float(c.p("clear", 0.0)) * MM / 2)
        qp.setPen(_pen(st.outline, 0.35))
        qp.setBrush(QBrush(QColor("#2c3e50")))
        if sym == "knife":
            e = float(c.p("edge", 0.0)) * MM
            qp.drawRect(QRectF(-1.0, -o, 2.0, o - e))
            qp.setBrush(QBrush(QColor("#bdc3c7")))
            poly = QPolygonF([QPointF(-1.0, -e), QPointF(1.0, -e), QPointF(0, -e + 2.0)])
            qp.drawPolygon(poly)
        else:
            qp.drawRect(QRectF(-1.0, -o, 2.0, o - clear))
            qp.drawRect(QRectF(-1.0, clear, 2.0, o - clear))
            if sym == "iris":
                qp.setPen(_pen(st.accent, 0.4))
                qp.drawLine(QPointF(-1.5, -clear), QPointF(1.5, -clear))
                qp.drawLine(QPointF(-1.5, clear), QPointF(1.5, clear))
    elif sym in ("photodiode", "camera", "profiler"):
        art.paint_detector(qp, r, sym)
    elif sym == "screen":
        qp.setPen(_pen(st.outline, 0.35))
        qp.setBrush(QBrush(QColor("#fdfefe")))
        qp.drawRect(r)
    elif sym == "dump":
        art.paint_dump(qp, r)
    elif sym in ("filter", "filter_nd"):
        paint_plate(qp, c, st, schematic, QColor("#d35400") if sym == "filter" else QColor("#4d5656"),
                    label="ND" if sym == "filter_nd" else "BP")
    elif sym == "fiber_coupler":
        f = float(c.p("focal_length", 0.011)) * MM
        # mirror image of the fibre collimator: lens facing the beam (-x), connector and fibre at +x
        qp.save()
        qp.translate(f + 3, 0)
        qp.scale(-1, 1)
        art.paint_fiber_output(qp, QRectF(0, -6, f + 6, 12))
        qp.restore()
    elif sym in ("telescope", "expander"):
        f1 = float(c.p("f1", 0.05))
        f2 = float(c.p("f2", 0.1))
        d = float(c.p("separation", 0.0)) or (f1 + f2)
        h = visual_half_height(c, schematic)
        qp.setPen(_pen(st.outline, 0.2))
        qp.setBrush(QColor(120, 130, 140, 60))
        qp.drawRect(QRectF(-2, -h - 1.5, d * MM + 4, 2 * h + 3))
        for x, f in ((0.0, f1), (d * MM, f2)):
            qp.save()
            qp.translate(x, 0)
            paint_lens(qp, _FakeLens(c, f), st, schematic, "lens_pos" if f > 0 else "lens_neg")
            qp.restore()
    elif sym == "prism":
        a = math.radians(float(c.p("apex", 60.0)))
        s = float(c.p("side", 0.025)) * MM
        hx, hy = s * math.sin(a / 2), s * math.cos(a / 2)
        cy = hy / 3
        poly = QPolygonF([QPointF(-hx, cy), QPointF(hx, cy), QPointF(0, -(hy - cy))])
        qp.setPen(_pen(st.outline))
        qp.setBrush(glass_brush(-hx, hx, st))
        qp.drawPolygon(poly)
    elif sym in ("window", "crystal"):
        fill = QColor(200, 230, 245, 170) if sym == "window" else QColor(235, 160, 190, 200)
        qp.setPen(_pen(st.outline))
        g = QLinearGradient(r.left(), 0, r.right(), 0)
        g.setColorAt(0, fill.darker(115))
        g.setColorAt(0.5, fill)
        g.setColorAt(1, fill.darker(115))
        qp.setBrush(QBrush(g))
        qp.drawRect(r)
    elif sym.startswith("cavity"):
        paint_cavity(qp, c, st, schematic, sym)
    elif sym == "custom":
        paint_plate(qp, c, st, schematic, QColor("#a04000"), label="ABCD")
    elif sym == "chamber":
        qp.setPen(_pen(st.mech, 1.2))
        qp.setBrush(QBrush(st.mech_fill))
        qp.drawRoundedRect(r, 6, 6)
        qp.setPen(_pen(st.mech, 0.5))
        qp.drawRoundedRect(r.adjusted(4, 4, -4, -4), 4, 4)
    else:
        paint_mechanical(qp, c, st, sym, r)


class _FakeLens:
    """Adapter so telescope sub-lenses can reuse paint_lens."""

    def __init__(self, c, f):
        self._c = c
        self._f = f

    def p(self, key, default=None):
        if key == "focal_length":
            return self._f
        return self._c.p(key, default)


def paint_cavity(qp, c, st, schematic, sym):
    if sym in ("cavity_fp", "cavity_lin"):
        L = float(c.p("length", 0.05)) * MM
        h = visual_half_height(c, schematic) * (0.8 if schematic else 1.0)
        qp.setPen(_pen(st.mech, 0.3))
        qp.setBrush(QColor(150, 160, 170, 40))
        qp.drawRoundedRect(QRectF(-6, -h - 4, L + 12, 2 * h + 8), 2, 2)
        for x, R, sgn in ((0.0, float(c.p("R1")), 1), (L, float(c.p("R2")), -1)):
            qp.save()
            qp.translate(x, 0)
            if sgn < 0:
                qp.scale(-1, 1)
            # mirror whose reflecting face looks towards +x (towards the other mirror)
            body = QPainterPath()
            t = 3.0
            sag = 0.0 if math.isinf(R) else min(0.25 * h, (h * h) / (2 * abs(R) * MM)) * (1 if R > 0 else -1)
            body.moveTo(-t, -h)
            body.lineTo(0, -h)
            body.quadTo(-2 * sag, 0, 0, h)
            body.lineTo(-t, h)
            body.closeSubpath()
            qp.setPen(_pen(st.outline, 0.35))
            qp.setBrush(glass_brush(-t, 0, st))
            qp.drawPath(body)
            qp.setPen(_pen(QColor("#c0392b"), 0.8))
            fr = QPainterPath()
            fr.moveTo(0, -h)
            fr.quadTo(-2 * sag, 0, 0, h)
            qp.setBrush(Qt.NoBrush)
            qp.drawPath(fr)
            qp.restore()
        pen = _pen(st.mech, 0.25)
        pen.setStyle(Qt.DashLine)
        qp.setPen(pen)
        qp.drawLine(QPointF(0, 0), QPointF(L, 0))
    elif sym == "cavity_folded":
        paint_folded_cavity(qp, c, st)
    else:
        from ..model.components import ring_geometry
        pts = [QPointF(x * MM, -y * MM) for x, y in ring_geometry(c)]
        pen = _pen(st.mech, 0.3)
        pen.setStyle(Qt.DashLine)
        qp.setPen(pen)
        qp.setBrush(QColor(150, 160, 170, 30))
        qp.drawPolygon(QPolygonF(pts))
        n = len(pts)
        for i, p in enumerate(pts):
            prev, nxt = pts[i - 1], pts[(i + 1) % n]
            din = QPointF(p.x() - prev.x(), p.y() - prev.y())
            dout = QPointF(nxt.x() - p.x(), nxt.y() - p.y())
            ln = math.hypot(din.x(), din.y()) or 1
            lo = math.hypot(dout.x(), dout.y()) or 1
            nx, ny = dout.x() / lo - din.x() / ln, dout.y() / lo - din.y() / ln
            ang = math.degrees(math.atan2(ny, nx))
            qp.save()
            qp.translate(p)
            qp.rotate(ang)
            qp.setPen(_pen(st.outline, 0.35))
            qp.setBrush(metal_brush(-5, 5, st) if i else glass_brush(-2, 0, st))
            qp.drawRect(QRectF(-2.5, -5, 2.5, 10))
            qp.setPen(_pen(QColor("#c0392b"), 0.7))
            qp.drawLine(QPointF(0, -5), QPointF(0, 5))
            qp.restore()


def paint_folded_cavity(qp, c, st):
    """Folded standing-wave cavity: dashed axis, IC / fold / end mirrors and the crystal (local mm, y down)."""
    from ..model.components import folded_geometry
    g = folded_geometry(c.params)

    def P(v):
        return QPointF(v[0] * MM, -v[1] * MM)

    x0, y0, x1, y1 = c.ctype.footprint(c.params)
    qp.setPen(_pen(st.mech, 0.3))
    qp.setBrush(QColor(120, 170, 230, 45))
    qp.drawRoundedRect(QRectF(QPointF(x0 * MM, -y1 * MM), QPointF(x1 * MM, -y0 * MM)), 5, 5)
    pen = _pen(st.mech, 0.25)
    pen.setStyle(Qt.DashLine)
    qp.setPen(pen)
    path = [g["IC"], g["M1"], g["M2"], g["E"]]
    for a, b in zip(path, path[1:]):
        qp.drawLine(P(a), P(b))
    Lc = float(c.p("crystal_length", 0.0))
    if Lc > 0:
        u = g["u1"]
        h = max(0.5 * float(c.p("crystal_aperture", 2e-3)) * MM, 1.5)
        qp.save()
        qp.translate(P(g["crystal"]))
        qp.rotate(math.degrees(math.atan2(-u[1], u[0])))
        qp.setPen(_pen(st.outline, 0.3))
        qp.setBrush(QColor(150, 170, 190, 200))
        qp.drawRect(QRectF(-0.5 * Lc * MM, -h, Lc * MM, 2 * h))
        qp.restore()
    hd = 0.5 * float(c.p("diameter", 12.7e-3)) * MM
    mirrors = [("IC", (1.0, 0.0), False), ("M1", (g["u1"][0] - 1.0, g["u1"][1]), True),
               ("M2", (g["u2"][0] - g["u1"][0], g["u2"][1] - g["u1"][1]), True),
               ("E", (-g["u2"][0], -g["u2"][1]), False)]
    if "E_short" in g:
        mirrors.append(("E_short", (-g["u2"][0], -g["u2"][1]), False))
    for key, n, curved in mirrors:
        qp.save()
        qp.translate(P(g[key]))
        qp.rotate(math.degrees(math.atan2(-n[1], n[0])))   # local +x = reflecting side
        qp.setPen(_pen(st.outline, 0.35))
        qp.setBrush(metal_brush(-hd, hd, st) if curved else glass_brush(-2, 0, st))
        qp.drawRect(QRectF(-2.5, -hd, 2.5, 2 * hd))
        qp.setPen(_pen(QColor("#2e86c1") if key == "E_short" else QColor("#c0392b"), 0.7))
        if curved:
            fr = QPainterPath()
            fr.moveTo(0, -hd)
            fr.quadTo(-0.6 * hd, 0, 0, hd)
            qp.drawPath(fr)
        else:
            qp.drawLine(QPointF(0, -hd), QPointF(0, hd))
        qp.restore()


def paint_mechanical(qp, c, st, sym, r: QRectF):
    qp.setPen(_pen(st.mech, 0.5))
    qp.setBrush(QBrush(st.mech_fill))
    if sym == "post":
        g = QRadialGradient(r.center(), r.width() / 2)
        g.setColorAt(0, QColor("#f2f3f4"))
        g.setColorAt(1, QColor("#909497"))
        qp.setBrush(g)
        qp.drawEllipse(r)
    elif sym in ("post_holder", "rot_stage"):
        qp.drawEllipse(r)
        qp.drawEllipse(r.adjusted(r.width() * 0.3, r.height() * 0.3, -r.width() * 0.3, -r.height() * 0.3))
        if sym == "rot_stage":
            for k in range(12):
                a = 2 * math.pi * k / 12
                c0 = r.center()
                qp.drawLine(QPointF(c0.x() + 0.42 * r.width() * math.cos(a), c0.y() + 0.42 * r.height() * math.sin(a)),
                            QPointF(c0.x() + 0.5 * r.width() * math.cos(a), c0.y() + 0.5 * r.height() * math.sin(a)))
    elif sym == "rail":
        qp.drawRect(r)
        qp.setPen(_pen(st.mech, 0.25))
        qp.drawLine(QPointF(r.left(), r.center().y()), QPointF(r.right(), r.center().y()))
        x = r.left()
        while x < r.right():
            qp.drawLine(QPointF(x, r.top()), QPointF(x, r.top() + 2))
            x += 10
    elif sym == "breadboard":
        qp.drawRect(r)
        qp.setBrush(QColor(60, 60, 60, 120))
        qp.setPen(Qt.NoPen)
        x = r.left() + 12.5
        while x < r.right():
            y = r.top() + 12.5
            while y < r.bottom():
                qp.drawEllipse(QPointF(x, y), 1.5, 1.5)
                y += 25
            x += 25
    elif sym in ("boundary", "enclosure"):
        pen = _pen(st.mech, 1.5 if sym == "boundary" else 0.8)
        if sym == "enclosure":
            pen.setStyle(Qt.DashDotLine)
        qp.setPen(pen)
        qp.setBrush(Qt.NoBrush)
        qp.drawRect(r)
    elif sym == "stage":
        qp.drawRoundedRect(r, 2, 2)
        qp.drawRect(r.adjusted(r.width() * 0.15, r.height() * 0.15, -r.width() * 0.15, -r.height() * 0.15))
        qp.drawEllipse(QPointF(r.right() + 4, r.center().y()), 3, 3)
    else:
        qp.drawRoundedRect(r, 1.5, 1.5)


def paint_icon(qp: QPainter, c: Component, size: int, dark: bool = False) -> None:
    """Paint a component centred into a square icon of ``size`` px."""
    st = Style(dark)
    r = item_rect(c)
    if c.ctype.symbol.startswith("lens") or c.ctype.symbol.startswith("mirror") or c.ctype.symbol in (
            "waveplate", "waveplate_q", "polarizer", "filter", "filter_nd", "custom", "grating", "plate_bs"):
        r = QRectF(-8, -16, 16, 32)
    span = max(r.width(), r.height(), 1e-6) * 1.15
    qp.save()
    qp.translate(size / 2, size / 2)
    qp.scale(size / span, size / span)
    qp.translate(-r.center().x(), -r.center().y())
    paint_component(qp, c, st, True)
    qp.restore()
