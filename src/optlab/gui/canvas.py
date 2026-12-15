"""Infinite optical workspace: scene, items, view, minimap.

World coordinates (model): metres, y up.  Scene coordinates: millimetres,
y down (Qt).  Conversion only through ``to_scene`` / ``to_world``.

The table appearance (``CanvasLook``) depends only on ``Scene.table`` -
never on the application theme - and every drawing here is display only:
nothing in this module changes the model or the simulation.
"""
from __future__ import annotations

import math
import random
from dataclasses import dataclass
from typing import TYPE_CHECKING

from PySide6.QtCore import QElapsedTimer, QLineF, QPointF, QRect, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import (QBrush, QColor, QCursor, QFont, QFontMetricsF, QImage, QLinearGradient, QPainter,
                           QPainterPath, QPen, QPixmap, QPolygonF, QRadialGradient, QTransform)
from PySide6.QtWidgets import (QApplication, QGraphicsItem, QGraphicsScene, QGraphicsSimpleTextItem, QGraphicsView,
                               QRubberBand)

from ..model.component import Component
from .symbols import MM, Style, item_rect, paint_component

if TYPE_CHECKING:  # pragma: no cover
    from .main_window import MainWindow

MIME_COMPONENT = "application/x-optlab-component"
MIME_TEMPLATE = "application/x-optlab-template"
MIME_PART = "application/x-optlab-catalog-part"

Z_TABLE, Z_MECH, Z_OPT, Z_GAUSS, Z_RAYS, Z_MEASURE, Z_TEXT, Z_HANDLE = -100, 0, 100, 200, 300, 400, 500, 1000
LAYER_Z = {"mechanical": Z_MECH, "optical": Z_OPT, "custom": Z_OPT + 50, "rays": Z_RAYS, "gaussian": Z_GAUSS,
           "measure": Z_MEASURE, "text": Z_TEXT}
SELECT_COLOR = QColor("#2f86d6")
LEGACY_TABLE_COLOR = "#5b6066"     # dark default of projects saved before the redesign


def to_scene(x: float, y: float) -> QPointF:
    return QPointF(x * MM, -y * MM)


def to_world(p: QPointF) -> tuple[float, float]:
    return (p.x() / MM, -p.y() / MM)


def _px_per_unit(qp: QPainter) -> float:
    t = qp.worldTransform()
    return math.hypot(t.m11(), t.m12()) or 1.0


def _is_minimap(widget) -> bool:
    return widget is not None and bool(widget.property("minimap"))


# ---------------------------------------------------------------------------
# table appearance
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class CanvasLook:
    dark: bool                 # background is dark -> light labels / outlines
    surround: QColor           # area outside the table
    table: QColor              # table surface
    table_edge: QColor
    hole: QColor               # hole interior
    hole_rim: QColor           # lit lower rim
    grid_minor: QColor
    grid_major: QColor
    texture: bool              # brushed-metal texture
    label: QColor
    label_halo: QColor


def canvas_look(t, export: bool = False, layer_hidden: bool = False) -> CanvasLook:
    style = t.style
    table_on = t.enabled and not layer_hidden
    if style == "dark":
        return CanvasLook(True, QColor("#14171b"), QColor("#2c3238"), QColor("#0b0d10"), QColor("#0a0c0e"),
                          QColor(255, 255, 255, 46), QColor(255, 255, 255, 20), QColor(255, 255, 255, 42), True,
                          QColor("#e8edf2"), QColor(20, 23, 27, 190))
    if style == "breadboard":   # matte anodised aluminium breadboard (no brushing, crisp edge)
        return CanvasLook(False, QColor("#eef0f2"), QColor("#a9b0b8"), QColor("#6f7881"), QColor("#262b31"),
                          QColor(255, 255, 255, 120), QColor(40, 60, 90, 22), QColor(40, 60, 90, 45), False,
                          QColor("#1f2933"), QColor(255, 255, 255, 205))
    if style == "grid":
        return CanvasLook(False, QColor("#fbfcfd"), QColor("#fbfcfd"), QColor("#b9c3cd"), QColor("#9aa4ae"),
                          QColor(255, 255, 255, 0), QColor(40, 90, 150, 26), QColor(40, 90, 150, 60), False,
                          QColor("#1f2933"), QColor(255, 255, 255, 215))
    if style == "white":
        return CanvasLook(False, QColor("#ffffff"), QColor("#ffffff"), QColor("#d5dbe1"), QColor("#c3cad1"),
                          QColor(255, 255, 255, 0), QColor(40, 90, 150, 22), QColor(40, 90, 150, 50), False,
                          QColor("#1f2933"), QColor(255, 255, 255, 215))
    # realistic light stainless-steel optical table (default)
    col = QColor(t.table_color if t.table_color and t.table_color.lower() != LEGACY_TABLE_COLOR else "#c9ced3")
    dark = col.lightness() < 110
    if not table_on:
        return CanvasLook(False, QColor("#f6f7f8"), col, col.darker(130), QColor("#3a3f45"), QColor(255, 255, 255, 120),
                          QColor(40, 90, 150, 22), QColor(40, 90, 150, 50), False,
                          QColor("#1f2933"), QColor(255, 255, 255, 210))
    return CanvasLook(dark, QColor("#1b1f24") if dark else QColor("#e6e9ec"), col, col.darker(135),
                      QColor("#2f343a") if not dark else QColor("#0d0f12"),
                      QColor(255, 255, 255, 170 if not dark else 50),
                      QColor(30, 50, 80, 20), QColor(30, 50, 80, 42), True,
                      QColor("#e8edf2") if dark else QColor("#1b2430"),
                      QColor(20, 23, 27, 180) if dark else QColor(255, 255, 255, 200))


_SPRITES: dict[tuple, QPixmap] = {}
_TEXTURE: dict[bool, QPixmap] = {}


def _hole_sprite(r_px: float, look: CanvasLook, alpha: float, contrast: float) -> QPixmap:
    """Pre-rendered threaded hole (screen space) - drawn thousands of times per frame."""
    rq = max(0.6, round(r_px * 2) / 2)
    key = (rq, look.hole.rgba(), look.hole_rim.rgba(), look.table.rgba(), round(alpha, 2), round(contrast, 2))
    pm = _SPRITES.get(key)
    if pm is not None:
        return pm
    dpr = 2.0
    size = int(math.ceil(2 * rq + 4))
    pm = QPixmap(int(size * dpr), int(size * dpr))
    pm.setDevicePixelRatio(dpr)
    pm.fill(Qt.transparent)
    qp = QPainter(pm)
    qp.setRenderHint(QPainter.Antialiasing)
    c = QPointF(size / 2, size / 2)
    a = max(0.0, min(1.0, alpha))
    k = max(0.2, min(2.0, contrast))
    if rq >= 2.5:
        # lit rim (lower right), countersink shadow (upper left), dark bore
        rim = QColor(look.hole_rim)
        rim.setAlphaF(rim.alphaF() * a)
        qp.setPen(Qt.NoPen)
        qp.setBrush(rim)
        qp.drawEllipse(c + QPointF(0.35, 0.45), rq, rq)
        sh = QColor(0, 0, 0, int(min(255, 70 * k * a)))
        qp.setBrush(sh)
        qp.drawEllipse(c + QPointF(-0.25, -0.3), rq, rq)
        g = QRadialGradient(c + QPointF(-0.2 * rq, -0.25 * rq), rq)
        inner = QColor(look.hole)
        inner.setAlphaF(min(1.0, 0.92 * a * (0.6 + 0.4 * k)))
        mid = QColor(look.hole).lighter(135)
        mid.setAlphaF(min(1.0, 0.85 * a * (0.6 + 0.4 * k)))
        g.setColorAt(0.0, inner)
        g.setColorAt(0.7, inner)
        g.setColorAt(1.0, mid)
        qp.setBrush(QBrush(g))
        qp.drawEllipse(c, rq * 0.9, rq * 0.9)
    else:
        col = QColor(look.hole)
        col.setAlphaF(min(1.0, 0.55 * a * k))
        qp.setPen(Qt.NoPen)
        qp.setBrush(col)
        qp.drawEllipse(c, rq, rq)
    qp.end()
    if len(_SPRITES) > 200:
        _SPRITES.clear()
    _SPRITES[key] = pm
    return pm


def _brushed_texture(dark: bool) -> QPixmap:
    pm = _TEXTURE.get(dark)
    if pm is not None:
        return pm
    w, h = 512, 256
    img = QImage(w, h, QImage.Format_ARGB32_Premultiplied)
    img.fill(Qt.transparent)
    qp = QPainter(img)
    rnd = random.Random(7)
    for _ in range(900):
        y = rnd.uniform(0, h)
        x0 = rnd.uniform(-w, w)
        L = rnd.uniform(60, 420)
        v = rnd.random()
        col = QColor(255, 255, 255, int(10 + 16 * v)) if rnd.random() < 0.5 else QColor(0, 0, 0, int(6 + 12 * v))
        if dark:
            col.setAlpha(col.alpha() // 2)
        qp.setPen(QPen(col, rnd.uniform(0.4, 1.1)))
        for dx in (0, w, -w):
            qp.drawLine(QPointF(x0 + dx, y), QPointF(x0 + dx + L, y))
    qp.end()
    pm = QPixmap.fromImage(img)
    _TEXTURE[dark] = pm
    return pm


# ---------------------------------------------------------------------------
# scene with optical-table background
# ---------------------------------------------------------------------------

class LabScene(QGraphicsScene):
    def __init__(self, win: "MainWindow"):
        super().__init__()
        self.win = win
        self.export_mode = False
        self.export_background: QColor | None = None   # None = transparent
        self.export_table = True
        self.export_label_scale = 1.0
        self.navigation_preview = False
        self.setItemIndexMethod(QGraphicsScene.BspTreeIndex)
        self.setSceneRect(QRectF(-5e6, -5e6, 1e7, 1e7))  # effectively infinite (±5 km)

    def look(self) -> CanvasLook:
        return canvas_look(self.win.scene_model.table, self.export_mode, self.win.layer_hidden("table"))

    def drawBackground(self, qp: QPainter, rect: QRectF) -> None:
        sc = self.win.scene_model
        t = sc.table
        look = self.look()
        if self.export_mode:
            if self.export_background is not None:
                qp.fillRect(rect, self.export_background)
            if not self.export_table:
                return
        else:
            qp.fillRect(rect, look.surround)
        table_on = t.enabled and not self.win.layer_hidden("table")
        lod = _px_per_unit(qp)
        if table_on:
            tr = QRectF(t.origin_x * MM, -(t.origin_y + t.height) * MM, t.width * MM, t.height * MM)
            if self.navigation_preview and not self.export_mode and t.style in ("optical_table", "breadboard", "dark"):
                qp.fillRect(tr, look.table)
                if t.show_boundary:
                    pen = QPen(look.table_edge)
                    pen.setCosmetic(True)
                    qp.setPen(pen)
                    qp.setBrush(Qt.NoBrush)
                    qp.drawRect(tr)
            elif t.style in ("optical_table", "breadboard", "dark"):
                self._draw_surface(qp, rect, tr, t, look, lod)
                if t.show_holes:
                    self._draw_holes(qp, rect, tr, t, look, lod)
            elif t.show_boundary:
                pen = QPen(look.table_edge, 1.0)
                pen.setCosmetic(True)
                if t.style == "grid":
                    pen.setStyle(Qt.DashLine)
                qp.setPen(pen)
                qp.setBrush(Qt.NoBrush)
                qp.drawRect(tr)
        if t.show_grid or (t.style == "grid" and table_on):
            self._draw_grid(qp, rect, t, look, lod)
        self._draw_origin(qp, sc, look, lod)

    def _draw_surface(self, qp, rect, tr, t, look: CanvasLook, lod):
        # soft drop shadow and edge (display only)
        if t.show_boundary and not self.export_mode:
            s = 6.0 / lod
            qp.setPen(Qt.NoPen)
            for i, a in enumerate((18, 12, 6)):
                qp.setBrush(QColor(0, 0, 0, a))
                d = s * (i + 1) * 0.6
                qp.drawRect(tr.adjusted(-d * 0.3, -d * 0.1, d, d))
        g = QLinearGradient(tr.topLeft(), tr.bottomRight())
        g.setColorAt(0.0, look.table.lighter(106))
        g.setColorAt(0.55, look.table)
        g.setColorAt(1.0, look.table.darker(106))
        qp.setPen(Qt.NoPen)
        qp.setBrush(QBrush(g))
        qp.drawRect(tr)
        if look.texture and not self.export_mode and lod > 0.05:
            vis = rect.intersected(tr)
            if not vis.isEmpty():
                dev = qp.worldTransform().mapRect(vis)
                qp.save()
                qp.setWorldTransform(QTransform())
                qp.setOpacity(0.45 if look.dark else 0.8)
                qp.drawTiledPixmap(dev, _brushed_texture(look.dark), QPointF(0, 0))
                qp.restore()
        if t.show_boundary:
            pen = QPen(look.table_edge, 1.2)
            pen.setCosmetic(True)
            qp.setPen(pen)
            qp.setBrush(Qt.NoBrush)
            qp.drawRect(tr)

    def _draw_holes(self, qp, rect, tr, t, look: CanvasLook, lod):
        sp = t.hole_spacing * MM
        sp_px = sp * lod
        if sp_px < 5.0:
            return      # level of detail: plain surface when the pattern would only alias
        fade = min(1.0, (sp_px - 5.0) / 9.0)
        vis = rect.intersected(tr)
        if vis.isEmpty():
            return
        off = t.first_hole_offset * MM
        i0 = max(0, int(math.floor((vis.left() - tr.left() - off) / sp)))
        i1 = min(int(math.ceil((vis.right() - tr.left() - off) / sp)), int((tr.width() - off) / sp))
        j0 = max(0, int(math.floor((tr.bottom() - vis.bottom() - off) / sp)))
        j1 = min(int(math.ceil((tr.bottom() - vis.top() - off) / sp)), int((tr.height() - off) / sp))
        if i1 < i0 or j1 < j0 or (i1 - i0 + 1) * (j1 - j0 + 1) > 60000:
            return
        r_px = 0.5 * t.hole_diameter * MM * lod
        alpha = t.hole_opacity * fade
        pm = _hole_sprite(r_px, look, alpha, getattr(t, "hole_contrast", 1.0))
        half = pm.width() / pm.devicePixelRatio() / 2
        T = qp.worldTransform()
        qp.save()
        qp.setWorldTransform(QTransform())
        x_base = tr.left() + off
        y_base = tr.bottom() - off
        for i in range(i0, i1 + 1):
            x = x_base + i * sp
            for j in range(j0, j1 + 1):
                p = T.map(QPointF(x, y_base - j * sp))
                qp.drawPixmap(QPointF(p.x() - half, p.y() - half), pm)
        qp.restore()

    def _draw_grid(self, qp, rect, t, look: CanvasLook, lod):
        for spacing, col in ((t.minor_grid, look.grid_minor), (t.major_grid, look.grid_major)):
            sp = spacing * MM
            sp_px = sp * lod
            if sp_px < 7:
                continue
            c = QColor(col)
            c.setAlphaF(c.alphaF() * min(1.0, (sp_px - 7) / 10))
            pen = QPen(c, 1.0)
            pen.setCosmetic(True)
            qp.setPen(pen)
            lines = []
            x = math.floor(rect.left() / sp) * sp
            while x <= rect.right():
                lines.append(QLineF(x, rect.top(), x, rect.bottom()))
                x += sp
            y = math.floor(rect.top() / sp) * sp
            while y <= rect.bottom():
                lines.append(QLineF(rect.left(), y, rect.right(), y))
                y += sp
            qp.drawLines(lines)

    def _draw_origin(self, qp, sc, look, lod):
        t = sc.table
        if self.export_mode or not (t.show_axes or getattr(t, "show_origin", True)):
            return
        o = qp.worldTransform().map(QPointF(0, 0))
        qp.save()
        qp.setWorldTransform(QTransform())
        qp.setRenderHint(QPainter.Antialiasing)
        if t.show_axes:
            for d, col in ((QPointF(1, 0), QColor(214, 72, 60, 200)), (QPointF(0, -1), QColor(46, 160, 90, 200))):
                qp.setPen(QPen(col, 1.6))
                tip = o + d * 34
                qp.drawLine(o, tip)
                n = QPointF(-d.y(), d.x())
                qp.setBrush(col)
                qp.setPen(Qt.NoPen)
                qp.drawPolygon(QPolygonF([tip + d * 6, tip + n * 3, tip - n * 3]))
        if getattr(t, "show_origin", True):
            qp.setPen(QPen(look.label, 1.2))
            qp.setBrush(Qt.NoBrush)
            qp.drawEllipse(o, 3.5, 3.5)
        qp.restore()


# ---------------------------------------------------------------------------
# items
# ---------------------------------------------------------------------------

class ComponentItem(QGraphicsItem):
    def __init__(self, win: "MainWindow", comp: Component):
        super().__init__()
        self.win = win
        self.cid = comp.id
        self._last = comp
        self.setFlags(QGraphicsItem.ItemIsSelectable | QGraphicsItem.ItemIsMovable |
                      QGraphicsItem.ItemSendsGeometryChanges)
        self.setAcceptHoverEvents(True)
        self._syncing = False
        self._hover = False
        self._preview_setup = None
        self._preview_components = []
        self._preview_rays = []
        self._preview_bounds = QRectF()
        self.sync()

    @property
    def comp(self) -> Component:
        c = self.win.scene_model.components.get(self.cid)
        if c is None:  # being removed (model already changed): use the last known state
            return self._last
        self._last = c
        return c

    def sync(self):
        c = self.comp
        # The folded-cavity symbol already draws the live mirrors at their optical coordinates.
        if c.type_id != "folded_cavity" and c.internal_setup != self._preview_setup:
            self._sync_internal_preview(c.internal_setup)
        self._syncing = True
        self.prepareGeometryChange()
        self.setPos(to_scene(c.x, c.y))
        self.setRotation(-c.angle)
        layer = self.win.scene_model.layer(c.layer)
        self.setVisible(c.visible and (layer is None or layer.visible))
        locked = c.locked or (layer is not None and layer.locked)
        self.setFlag(QGraphicsItem.ItemIsMovable, not locked)
        self.setZValue(LAYER_Z.get(c.layer, Z_OPT) + min(c.z, 49) * 0.01)
        self.setOpacity(1.0 if c.simulate else 0.55)
        self._syncing = False
        self.update()

    def _sync_internal_preview(self, setup):
        from ..model.scene import Scene
        from ..model.simulation import simulate
        from .render_sim import beam_color

        self._preview_setup = setup
        self._preview_components = []
        self._preview_rays = []
        self._preview_bounds = QRectF()
        if setup is None:
            return
        try:
            scene = Scene.from_dict(setup)
        except (KeyError, TypeError, ValueError):
            return
        for component in sorted(scene.components.values(), key=lambda c: c.z):
            layer = scene.layer(component.layer)
            if not component.visible or (layer is not None and not layer.visible):
                continue
            transform = QTransform()
            transform.translate(component.x * MM, -component.y * MM)
            transform.rotate(-component.angle)
            self._preview_components.append((component, transform))
            self._preview_bounds = self._preview_bounds.united(transform.mapRect(item_rect(component)))
        if self._preview_bounds.isEmpty() or not scene.sim.rays:
            return
        try:
            result = simulate(scene, gaussian=False, aux=False)
        except (KeyError, TypeError, ValueError, ArithmeticError):
            return
        self._preview_rays = [(to_scene(*seg.p0), to_scene(*seg.p1), beam_color(seg.wavelength, scene.sim))
                              for seg in result.trace.chief_segments()]

    def _paint_internal_preview(self, qp: QPainter, style):
        bounds = self._preview_bounds
        outer = item_rect(self.comp)
        margin = 0.06 * min(outer.width(), outer.height())
        target = outer.adjusted(margin, margin, -margin, -margin)
        if bounds.isEmpty() or target.isEmpty():
            return
        bounds = bounds.adjusted(-2, -2, 2, 2)
        scale = min(target.width() / bounds.width(), target.height() / bounds.height())
        qp.save()
        qp.setClipRect(target)
        qp.translate(target.center())
        qp.scale(scale, scale)
        qp.translate(-bounds.center())
        for start, end, color in self._preview_rays:
            qp.setPen(QPen(color, 0.7 / scale))
            qp.drawLine(start, end)
        for component, transform in self._preview_components:
            qp.save()
            qp.setWorldTransform(transform, True)
            paint_component(qp, component, style, False)
            qp.restore()
        qp.restore()

    def _rep(self) -> str:
        return self.win.scene_model.view.representation

    def boundingRect(self) -> QRectF:
        c = self.comp
        r = item_rect(c)
        rep = self._rep()
        if rep == "schematic" and c.ctype.category in (
                "Lenses", "Mirrors", "Beam splitters & polarisation", "Beam manipulation & measurement"):
            r = r.united(QRectF(-8, -16, 16, 32))
        if rep == "laboratory":
            r = r.adjusted(-10, -10, 10, 10)
        if c.ctype.symbol in ("telescope", "expander", "fiber_coupler", "fiber_out"):
            r = r.adjusted(-2, -18, 25, 18)
        return r.adjusted(-4, -4, 4, 4)

    def shape(self) -> QPainterPath:
        p = QPainterPath()
        p.addRect(self.boundingRect().adjusted(3, 3, -3, -3))
        return p

    def paint(self, qp: QPainter, option, widget=None):
        c = self.comp
        scene = self.scene()
        export = scene is not None and scene.export_mode
        st = Style(self.win.canvas_dark())
        rep = self._rep()
        paint_component(qp, c, st, rep == "schematic", laboratory=(rep == "laboratory"))
        if not _is_minimap(widget):
            self._paint_internal_preview(qp, st)
        if export or _is_minimap(widget):
            return
        k = 1.0 / _px_per_unit(qp)          # scene units per screen pixel (handles stay screen-sized)
        if self.isSelected():
            pen = QPen(SELECT_COLOR, 1.3)
            pen.setCosmetic(True)
            qp.setPen(pen)
            qp.setBrush(Qt.NoBrush)
            r = self.boundingRect().adjusted(2, 2, -2, -2)
            qp.drawRoundedRect(r, 3 * k, 3 * k)
            # corner ticks
            qp.setBrush(QColor("white"))
            for p in (r.topLeft(), r.topRight(), r.bottomLeft(), r.bottomRight()):
                qp.drawRect(QRectF(p.x() - 2.5 * k, p.y() - 2.5 * k, 5 * k, 5 * k))
            # optical axis / orientation arrow
            pen = QPen(SELECT_COLOR, 1.3)
            pen.setCosmetic(True)
            qp.setPen(pen)
            L = max(r.right(), 4.0) + 10 * k
            qp.drawLine(QPointF(0, 0), QPointF(L, 0))
            qp.setBrush(SELECT_COLOR)
            qp.drawPolygon(QPolygonF([QPointF(L + 6 * k, 0), QPointF(L, -3 * k), QPointF(L, 3 * k)]))
            # optical reference point (ring) and mechanical mount point (cross)
            qp.setPen(QPen(QColor("#d64545"), 1.4 * k))
            qp.setBrush(QColor(255, 255, 255, 220))
            qp.drawEllipse(QPointF(0, 0), 3.2 * k, 3.2 * k)
            mx, my = c.effective_mount_offset()
            mp = QPointF(mx * MM, -my * MM)
            if (mp - QPointF(0, 0)).manhattanLength() > 0.5:
                qp.setPen(QPen(QColor("#2f86d6"), 1.4 * k))
                qp.drawLine(mp + QPointF(-4 * k, 0), mp + QPointF(4 * k, 0))
                qp.drawLine(mp + QPointF(0, -4 * k), mp + QPointF(0, 4 * k))
        elif self._hover:
            pen = QPen(QColor(47, 134, 214, 140), 1.0)
            pen.setCosmetic(True)
            qp.setPen(pen)
            qp.setBrush(Qt.NoBrush)
            qp.drawRoundedRect(self.boundingRect().adjusted(2, 2, -2, -2), 3 * k, 3 * k)
        if c.locked:
            r = self.boundingRect()
            p = r.topLeft() + QPointF(3 * k, 3 * k)
            qp.setPen(QPen(QColor("#7f8c8d"), 1.2 * k))
            qp.setBrush(QColor(255, 255, 255, 200))
            qp.drawRect(QRectF(p.x(), p.y() + 4 * k, 8 * k, 6 * k))
            qp.setBrush(Qt.NoBrush)
            qp.drawArc(QRectF(p.x() + 1.5 * k, p.y(), 5 * k, 8 * k), 0, 180 * 16)

    def hoverEnterEvent(self, ev):
        self._hover = True
        self.setToolTip(self.win.component_tooltip(self.comp))
        self.update()
        super().hoverEnterEvent(ev)

    def hoverLeaveEvent(self, ev):
        self._hover = False
        self.update()
        super().hoverLeaveEvent(ev)

    def itemChange(self, change, value):
        if change == QGraphicsItem.ItemPositionChange and not self._syncing:
            return self.win.snap_item_position(self, value)
        if change == QGraphicsItem.ItemPositionHasChanged and not self._syncing:
            self.win.on_item_dragged(self)
        if change == QGraphicsItem.ItemSelectedHasChanged:
            self.win.schedule_selection_changed()
        return super().itemChange(change, value)

    def mouseDoubleClickEvent(self, ev):
        if ev.button() == Qt.LeftButton and self.win.has_internal_setup(self.comp):
            ev.accept()
            self.win.edit_internal_setup(self.cid)
            return
        self.win.focus_properties()
        super().mouseDoubleClickEvent(ev)


class LabelItem(QGraphicsItem):
    """Component label drawn at a constant screen size (readable at every zoom).

    In exports the label keeps the size it had on screen relative to the
    setup (``LabScene.export_label_scale``)."""

    def __init__(self, text: str = "", *, cid: str | None = None):
        super().__init__()
        self.cid = cid
        self.lines: list[str] = []
        self.light = False
        self.wanted = True
        self.setFlag(QGraphicsItem.ItemIgnoresTransformations, True)
        self.setZValue(Z_TEXT)
        self.setAcceptedMouseButtons(Qt.NoButton)
        self._f1 = QFont("Segoe UI", 8)
        self._f1.setWeight(QFont.DemiBold)
        self._f2 = QFont("Segoe UI", 7)
        self._rect = QRectF()
        self.set_label(text, False)

    def set_label(self, text: str, light: bool):
        self.prepareGeometryChange()
        self.lines = [ln for ln in text.split("\n") if ln]
        self.light = light
        w = 0.0
        h = 0.0
        for i, ln in enumerate(self.lines):
            fm = QFontMetricsF(self._f1 if i == 0 else self._f2)
            w = max(w, fm.horizontalAdvance(ln))
            h += fm.height()
        self._rect = QRectF(-w / 2 - 4, 6, w + 8, h + 3)
        self.update()

    def text(self) -> str:
        return "\n".join(self.lines)

    def boundingRect(self):
        return self._rect.adjusted(-1, -1, 1, 1)

    def paint(self, qp, option, widget=None):
        if not self.lines or _is_minimap(widget):
            return
        sc = self.scene()
        if sc is not None and sc.export_mode:
            qp.scale(sc.export_label_scale, sc.export_label_scale)
        look = sc.look() if sc is not None else None
        txt = look.label if look is not None else QColor("#1b2430")
        halo = look.label_halo if look is not None else QColor(255, 255, 255, 200)
        qp.setRenderHint(QPainter.Antialiasing)
        qp.setPen(Qt.NoPen)
        qp.setBrush(halo)
        qp.drawRoundedRect(self._rect, 3, 3)
        y = self._rect.top() + 1.5
        for i, ln in enumerate(self.lines):
            f = self._f1 if i == 0 else self._f2
            fm = QFontMetricsF(f)
            qp.setFont(f)
            c = QColor(txt)
            if i:
                c.setAlphaF(0.78)
            qp.setPen(c)
            qp.drawText(QRectF(self._rect.left(), y, self._rect.width(), fm.height()), Qt.AlignHCenter, ln)
            y += fm.height()


class RotationHandle(QGraphicsItem):
    """Drag to rotate the single selected component about its optical reference point."""

    R = 3.0

    def __init__(self, win: "MainWindow"):
        super().__init__()
        self.win = win
        self.cid: str | None = None
        self.setZValue(Z_HANDLE)
        self.setFlag(QGraphicsItem.ItemIgnoresTransformations, True)
        self.setCursor(Qt.CrossCursor)
        self.setToolTip("Drag to rotate (Shift: snap to the angle step; R / Shift+R rotate by the step)")
        self.setAcceptHoverEvents(True)
        self._hover = False
        self.hide()
        self._start = None

    def boundingRect(self):
        return QRectF(-9, -9, 18, 18)

    def paint(self, qp, option, widget=None):
        if _is_minimap(widget):
            return
        qp.setRenderHint(QPainter.Antialiasing)
        qp.setPen(QPen(SELECT_COLOR, 1.5))
        qp.setBrush(SELECT_COLOR if self._hover else QColor(255, 255, 255, 240))
        qp.drawEllipse(QPointF(0, 0), 6, 6)
        qp.setPen(QPen(QColor("white") if self._hover else SELECT_COLOR, 1.3))
        qp.setBrush(Qt.NoBrush)
        qp.drawArc(QRectF(-3.2, -3.2, 6.4, 6.4), 40 * 16, 250 * 16)

    def hoverEnterEvent(self, ev):
        self._hover = True
        self.update()

    def hoverLeaveEvent(self, ev):
        self._hover = False
        self.update()

    def attach(self, item: ComponentItem | None):
        if item is None or item.comp.locked:
            self.cid = None
            self.hide()
            return
        self.cid = item.cid
        c = item.comp
        r = item.boundingRect()
        off = max(r.height(), r.width()) * 0.5 + 6
        ang = math.radians(c.angle + 90.0)
        p = to_scene(c.x + off / MM * math.cos(ang), c.y + off / MM * math.sin(ang))
        self.setPos(p)
        self.show()

    def mousePressEvent(self, ev):
        if self.cid:
            self._start = self.win.snapshot()
            ev.accept()

    def mouseMoveEvent(self, ev):
        if not self.cid:
            return
        c = self.win.scene_model.get(self.cid)
        if c is None:
            return
        wx, wy = to_world(ev.scenePos())
        ang = math.degrees(math.atan2(wy - c.y, wx - c.x)) - 90.0
        if ev.modifiers() & Qt.ShiftModifier:
            step = self.win.scene_model.snap.angle_step or 15.0
            ang = round(ang / step) * step
        c.angle = ((ang + 180.0) % 360.0) - 180.0
        self.win.message(f"Angle {c.angle:.2f}°", 1500)
        self.win.on_model_changed(ids=[c.id], light=True)

    def mouseReleaseEvent(self, ev):
        if self._start is not None:
            self.win.push_snapshot(self._start, "Rotate component")
            self._start = None


class RaysItem(QGraphicsItem):
    """All traced rays and Gaussian envelopes in cached batches (fast repaint)."""

    def __init__(self, kind: str):
        super().__init__()
        self.kind = kind
        self.batches: list[tuple[QPainterPath, QPen, QBrush | None]] = []
        self.gradients: list[tuple[QPolygonF, QBrush]] = []
        self._rect = QRectF()
        self.setZValue(Z_RAYS if kind == "rays" else Z_GAUSS)
        self.setAcceptedMouseButtons(Qt.NoButton)

    def set_batches(self, batches, gradients=None):
        self.prepareGeometryChange()
        self.batches = batches
        self.gradients = gradients or []
        r = QRectF()
        for p, _pen, _b in batches:
            r = r.united(p.boundingRect())
        for poly, _b in self.gradients:
            r = r.united(poly.boundingRect())
        self._rect = r.adjusted(-5, -5, 5, 5)
        self.update()

    def boundingRect(self):
        return self._rect

    def paint(self, qp, option, widget=None):
        scene = self.scene()
        if self.kind == "gaussian" and scene is not None and scene.navigation_preview and not scene.export_mode:
            return
        qp.setRenderHint(QPainter.Antialiasing, True)
        for poly, brush in self.gradients:
            qp.setPen(Qt.NoPen)
            qp.setBrush(brush)
            qp.drawPolygon(poly)
        for path, pen, brush in self.batches:
            qp.setPen(pen)
            qp.setBrush(brush if brush is not None else Qt.NoBrush)
            qp.drawPath(path)


DIM_STYLES = {
    # kind: (colour, dashed)
    "measure": (QColor("#c2571a"), False),
    "constraint": (QColor("#2f6fb0"), True),
    "locked": (QColor("#2f6fb0"), False),
    "violated": (QColor("#c2414b"), True),
    "opl": (QColor("#7d4bb3"), False),
    "beam": (QColor("#1f8a70"), False),
}


class DimensionItem(QGraphicsItem):
    """CAD-style dimension: extension lines, dimension line, arrowheads and a
    label drawn at constant screen size.  Geometry is supplied by the main window."""

    def __init__(self, did: str):
        super().__init__()
        self.did = did
        self.a = QPointF()
        self.b = QPointF()
        self.offset = 0.0
        self.text = ""
        self.color = QColor("#c2571a")
        self.dashed = False
        self.locked = False
        self.editable = False
        self._label_rect = QRectF()
        self.setZValue(Z_MEASURE)
        self.setFlag(QGraphicsItem.ItemIsSelectable, True)
        self.setAcceptHoverEvents(True)

    def set_geometry(self, a: QPointF, b: QPointF, offset: float, text: str, color: QColor, dashed=False,
                     locked=False, editable=False):
        self.prepareGeometryChange()
        self.a, self.b, self.offset, self.text, self.color, self.dashed = a, b, offset, text, color, dashed
        self.locked, self.editable = locked, editable
        self.setToolTip(("Double-click the value to edit the distance. " if editable else "") +
                        ("Locked constraint." if locked else ""))
        self.update()

    def _pts(self):
        d = self.b - self.a
        L = math.hypot(d.x(), d.y()) or 1.0
        n = QPointF(-d.y() / L, d.x() / L)
        o = n * self.offset
        return self.a + o, self.b + o, n

    def boundingRect(self):
        a2, b2, n = self._pts()
        r = QRectF(self.a, self.b).normalized().united(QRectF(a2, b2).normalized())
        return r.adjusted(-40, -40, 40, 40)

    def label_scene_rect(self) -> QRectF:
        return self._label_rect

    def paint(self, qp, option, widget=None):
        if _is_minimap(widget):
            return
        a2, b2, n = self._pts()
        k = 1.0 / _px_per_unit(qp)
        sc = self.scene()
        export = sc is not None and sc.export_mode
        if export:
            k *= sc.export_label_scale
        pen = QPen(self.color, 1.1 * k)
        if self.dashed:
            pen.setStyle(Qt.DashLine)
        qp.setRenderHint(QPainter.Antialiasing)
        qp.setPen(pen)
        ext = n * (4 * k if self.offset >= 0 else -4 * k)
        qp.drawLine(self.a, a2 + ext)
        qp.drawLine(self.b, b2 + ext)
        solid = QPen(self.color, 1.1 * k)
        qp.setPen(solid)
        qp.drawLine(a2, b2)
        d = b2 - a2
        L = math.hypot(d.x(), d.y()) or 1.0
        u = d / L
        qp.setBrush(self.color)
        qp.setPen(Qt.NoPen)
        for p, s in ((a2, 1), (b2, -1)):
            qp.drawPolygon(QPolygonF([p, p + u * 8 * k * s + n * 2.6 * k, p + u * 8 * k * s - n * 2.6 * k]))
        # label (screen-size font)
        mid = (a2 + b2) / 2
        ang = math.degrees(math.atan2(d.y(), d.x()))
        if ang > 90 or ang < -90:
            ang += 180
        f = QFont("Segoe UI", 8)
        f.setWeight(QFont.DemiBold)
        fm = QFontMetricsF(f)
        txt = self.text
        w = fm.horizontalAdvance(txt) + (14 if self.locked else 8)
        h = fm.height() + 2
        qp.save()
        qp.translate(mid)
        qp.rotate(ang)
        qp.scale(k, k)
        rect = QRectF(-w / 2, -h - 2, w, h)
        if not (export and sc.export_background is None):
            qp.setPen(QPen(self.color, 1.0) if self.editable and not export else Qt.NoPen)
            qp.setBrush(QColor(255, 255, 255, 225))
            qp.drawRoundedRect(rect, 3, 3)
        qp.setFont(f)
        qp.setPen(self.color)
        tr = rect.adjusted(10 if self.locked else 0, 0, 0, 0)
        qp.drawText(tr, Qt.AlignCenter, txt)
        if self.locked:   # small padlock glyph
            x0, y0 = rect.left() + 4, rect.center().y() - 3
            qp.setPen(QPen(self.color, 1.0))
            qp.setBrush(Qt.NoBrush)
            qp.drawRect(QRectF(x0, y0 + 2, 6, 4.5))
            qp.drawArc(QRectF(x0 + 1, y0 - 2, 4, 6), 0, 180 * 16)
        qp.restore()
        # label rectangle in item coordinates (for double-click editing)
        tf = QTransform().translate(mid.x(), mid.y()).rotate(ang).scale(k, k)
        self._label_rect = tf.mapRect(rect)
        if self.isSelected() and not export:
            pen = QPen(SELECT_COLOR, 1.0)
            pen.setCosmetic(True)
            qp.setPen(pen)
            qp.setBrush(Qt.NoBrush)
            qp.drawRect(QRectF(a2, b2).normalized().adjusted(-3 * k, -3 * k, 3 * k, 3 * k))

    def mouseDoubleClickEvent(self, ev):
        sc = self.scene()
        if sc is not None and self.editable:
            sc.win.edit_dimension(self.did, ev.screenPos())
            ev.accept()
            return
        super().mouseDoubleClickEvent(ev)


class TextItem(QGraphicsSimpleTextItem):
    def __init__(self, tid: str):
        super().__init__("")
        self.tid = tid
        self.setFlags(QGraphicsItem.ItemIsSelectable | QGraphicsItem.ItemIsMovable | QGraphicsItem.ItemSendsGeometryChanges)
        self.setZValue(Z_TEXT)


# ---------------------------------------------------------------------------
# view
# ---------------------------------------------------------------------------

# keyboard panning: direction in viewport pixels (+x right, +y down); W/up shows what lies above
PAN_KEYS = {Qt.Key_W: (0, -1), Qt.Key_A: (-1, 0), Qt.Key_S: (0, 1), Qt.Key_D: (1, 0)}
ARROW_PAN_KEYS = {Qt.Key_Up: (0, -1), Qt.Key_Left: (-1, 0), Qt.Key_Down: (0, 1), Qt.Key_Right: (1, 0)}
KEY_PAN_SPEED = 900.0      # screen px / s while a pan key is held (independent of the zoom)
KEY_PAN_FAST = 3.0         # factor with Shift
KEY_PAN_TAP = 40.0         # px moved immediately on a key press, so a short tap still moves


class LabView(QGraphicsView):
    cursorMoved = Signal(float, float)
    zoomChanged = Signal(float)

    def __init__(self, scene: LabScene, win: "MainWindow"):
        super().__init__(scene)
        self.win = win
        self.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform | QPainter.TextAntialiasing)
        self.setViewportUpdateMode(QGraphicsView.SmartViewportUpdate)
        self.setTransformationAnchor(QGraphicsView.AnchorUnderMouse)
        self.setResizeAnchor(QGraphicsView.AnchorViewCenter)
        self.setDragMode(QGraphicsView.RubberBandDrag)
        self.setRubberBandSelectionMode(Qt.IntersectsItemShape)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setFrameShape(QGraphicsView.NoFrame)
        self.setAcceptDrops(True)
        self.setMouseTracking(True)
        self.setCacheMode(QGraphicsView.CacheNone)
        self.setOptimizationFlags(QGraphicsView.DontSavePainterState)
        self.zoom_sensitivity = 1.0015
        self.tool = "select"
        self._panning = False
        self._pan_start = QPointF()
        self._space = False
        self._tool_points: list[QPointF] = []
        self._band: QRubberBand | None = None
        self._band_origin = None
        self.angle_points: list[tuple[float, float]] = []
        self.angle_value: float | None = None
        self._drag_preview = None       # (component, world point, how, segment)
        self._preview_cache: dict[tuple, Component] = {}
        self._pan_keys: list[int] = []          # pan keys currently held, in press order
        self._pan_fast = False
        self._pan_rest = QPointF()               # sub-pixel remainder of keyboard panning
        self._pan_clock = QElapsedTimer()
        self._pan_timer = QTimer(self)
        self._pan_timer.setInterval(15)
        self._pan_timer.timeout.connect(self._key_pan_step)
        self._rpan: dict | None = None           # right-button press: pans if dragged, else context menu
        self.setFocusPolicy(Qt.StrongFocus)

    # ----- zoom -----
    def scale_factor(self) -> float:
        return self.transform().m11()

    def zoom_by(self, f: float, anchor_view_pos=None):
        s = self.scale_factor()
        f = max(min(f, 2000.0 / s), 0.0005 / s)
        if anchor_view_pos is not None:
            old = self.mapToScene(anchor_view_pos)
            self.scale(f, f)
            new = self.mapToScene(anchor_view_pos)
            d = new - old
            self.translate(d.x(), d.y())
        else:
            self.scale(f, f)
        self.zoomChanged.emit(self.scale_factor())
        self.win.minimap_update()

    def set_scale(self, s: float):
        self.setTransform(QTransform.fromScale(s, s))
        self.zoomChanged.emit(s)

    def wheelEvent(self, ev):
        if ev.modifiers() & Qt.ShiftModifier:
            dx = ev.angleDelta().y() or ev.angleDelta().x()
            self.horizontalScrollBar().setValue(self.horizontalScrollBar().value() - dx)
            self.win.minimap_update()
            return
        pd = ev.pixelDelta()
        if not pd.isNull() and not (ev.modifiers() & Qt.ControlModifier) and ev.phase() != Qt.NoScrollPhase:
            # trackpad two-finger scroll -> pan
            self.horizontalScrollBar().setValue(self.horizontalScrollBar().value() - pd.x())
            self.verticalScrollBar().setValue(self.verticalScrollBar().value() - pd.y())
            self.win.minimap_update()
            return
        delta = ev.angleDelta().y()
        self.zoom_by(self.zoom_sensitivity ** delta, ev.position().toPoint())

    def event(self, ev):
        from PySide6.QtCore import QEvent
        if ev.type() == QEvent.NativeGesture:
            if ev.gestureType() == Qt.ZoomNativeGesture:
                self.zoom_by(1.0 + ev.value(), self.mapFromGlobal(QCursor.pos()))
                return True
        return super().event(ev)

    def resizeEvent(self, ev):
        super().resizeEvent(ev)
        self.win.place_overlays()

    def focusNextPrevChild(self, nxt):
        return False      # Tab toggles the canvas-only mode instead of moving the focus

    def scrollContentsBy(self, dx: int, dy: int):
        if dx or dy:
            self.win.begin_navigation()
        # By default Qt pans with viewport().scroll(), which shifts the drawn pixels
        # (the screen-space scale bar would leave copies behind) and also moves every
        # child widget of the viewport (mini-map, zoom bar, badges would drift away
        # from their corners).  In FullViewportUpdate mode Qt repaints instead of
        # scrolling, so the mode is switched for the duration of the scroll only.
        mode = self.viewportUpdateMode()
        self.setViewportUpdateMode(QGraphicsView.FullViewportUpdate)
        try:
            super().scrollContentsBy(dx, dy)
        finally:
            self.setViewportUpdateMode(mode)
        if dx or dy:
            self.viewport().update()

    # ----- pan / tools -----
    def pan_pixels(self, dx: float, dy: float):
        """Move the view by (dx, dy) viewport pixels: positive dx shows what lies to the right."""
        p = self._pan_rest + QPointF(dx, dy)
        ix, iy = int(round(p.x())), int(round(p.y()))
        self._pan_rest = QPointF(p.x() - ix, p.y() - iy)
        if ix:
            self.horizontalScrollBar().setValue(self.horizontalScrollBar().value() + ix)
        if iy:
            self.verticalScrollBar().setValue(self.verticalScrollBar().value() + iy)
        if ix or iy:
            self.win.minimap_update()

    def _pan_dir(self, key: int, mods) -> tuple[int, int] | None:
        if mods & (Qt.ControlModifier | Qt.AltModifier | Qt.MetaModifier):
            return None
        if key in PAN_KEYS:
            return PAN_KEYS[key]
        if key in ARROW_PAN_KEYS and not self.win.selected_ids():
            return ARROW_PAN_KEYS[key]      # with a selection the arrow keys nudge it instead
        return None

    def _key_pan_vector(self) -> tuple[float, float]:
        dx = dy = 0
        for k in self._pan_keys:
            d = PAN_KEYS.get(k) or ARROW_PAN_KEYS.get(k) or (0, 0)
            dx += d[0]
            dy += d[1]
        dx, dy = max(-1, min(1, dx)), max(-1, min(1, dy))
        n = math.hypot(dx, dy)
        return (dx / n, dy / n) if n else (0.0, 0.0)

    def _key_pan_step(self):
        if not self._pan_keys:
            self.stop_key_pan()
            return
        dt = min(self._pan_clock.restart() / 1000.0, 0.05)
        ux, uy = self._key_pan_vector()
        v = KEY_PAN_SPEED * (KEY_PAN_FAST if self._pan_fast else 1.0) * dt
        self.pan_pixels(ux * v, uy * v)

    def stop_key_pan(self):
        self._pan_keys.clear()
        self._pan_timer.stop()
        self._pan_rest = QPointF()

    def focusOutEvent(self, ev):
        self.stop_key_pan()           # a key released while another widget has the focus must not keep panning
        if self._space:
            self._space = False
            self.viewport().unsetCursor()
        super().focusOutEvent(ev)

    def keyPressEvent(self, ev):
        if ev.key() == Qt.Key_Shift:
            self._pan_fast = True
        d = self._pan_dir(ev.key(), ev.modifiers())
        if d is not None:
            if not ev.isAutoRepeat() and ev.key() not in self._pan_keys:
                self._pan_keys.append(ev.key())
                self._pan_fast = bool(ev.modifiers() & Qt.ShiftModifier)
                tap = KEY_PAN_TAP * (KEY_PAN_FAST if self._pan_fast else 1.0)
                self.pan_pixels(d[0] * tap, d[1] * tap)
                if not self._pan_timer.isActive():
                    self._pan_clock.start()
                    self._pan_timer.start()
            ev.accept()
            return
        if ev.key() == Qt.Key_Space and not ev.isAutoRepeat():
            self._space = True
            self.viewport().setCursor(Qt.OpenHandCursor)
            return
        if ev.key() == Qt.Key_Tab and not ev.modifiers():
            self.win.toggle_canvas_only()
            return
        if ev.key() == Qt.Key_Escape:
            self._tool_points.clear()
            self.angle_points.clear()
            self.angle_value = None
            if hasattr(self.win, "placement"):
                self.win.placement.hide()
            self.win.set_tool("select")
        if self.win.handle_key(ev):
            return
        super().keyPressEvent(ev)

    def keyReleaseEvent(self, ev):
        if ev.key() == Qt.Key_Shift:
            self._pan_fast = False
        if not ev.isAutoRepeat() and ev.key() in self._pan_keys:
            self._pan_keys.remove(ev.key())
            if not self._pan_keys:
                self.stop_key_pan()
            ev.accept()
            return
        if ev.key() == Qt.Key_Space and not ev.isAutoRepeat():
            self._space = False
            self.viewport().unsetCursor()
            return
        super().keyReleaseEvent(ev)

    def mousePressEvent(self, ev):
        if ev.button() == Qt.RightButton:
            # right button: drag to pan, click (no movement) for the context menu - see mouseReleaseEvent
            self._rpan = {"origin": ev.position(), "last": ev.position(), "moved": False}
            ev.accept()
            return
        if ev.button() == Qt.MiddleButton or (ev.button() == Qt.LeftButton and (self._space or self.tool == "pan")):
            self._panning = True
            self._pan_start = ev.position()
            self.viewport().setCursor(Qt.ClosedHandCursor)
            ev.accept()
            return
        if ev.button() == Qt.LeftButton and self.tool in ("measure", "constraint", "text", "refpoint", "angle"):
            sp = self.mapToScene(ev.position().toPoint())
            self.win.tool_click(self.tool, sp, self.itemAt(ev.position().toPoint()))
            ev.accept()
            return
        if ev.button() == Qt.LeftButton and self.tool == "export_region":
            self._band_origin = ev.position().toPoint()
            if self._band is None:
                self._band = QRubberBand(QRubberBand.Rectangle, self.viewport())
            self._band.setGeometry(self._band_origin.x(), self._band_origin.y(), 0, 0)
            self._band.show()
            ev.accept()
            return
        if ev.button() == Qt.LeftButton:
            self.win.begin_drag()
        super().mousePressEvent(ev)

    def mouseMoveEvent(self, ev):
        sp = self.mapToScene(ev.position().toPoint())
        wx, wy = to_world(sp)
        self.cursorMoved.emit(wx, wy)
        if self._rpan is not None and ev.buttons() & Qt.RightButton:
            pos = ev.position()
            if not self._rpan["moved"]:
                if (pos - self._rpan["origin"]).manhattanLength() < QApplication.startDragDistance():
                    ev.accept()
                    return
                self._rpan["moved"] = True
                self.viewport().setCursor(Qt.ClosedHandCursor)
            d = pos - self._rpan["last"]
            self._rpan["last"] = pos
            self.pan_pixels(-d.x(), -d.y())
            ev.accept()
            return
        if self._panning:
            d = ev.position() - self._pan_start
            self._pan_start = ev.position()
            self.horizontalScrollBar().setValue(int(self.horizontalScrollBar().value() - d.x()))
            self.verticalScrollBar().setValue(int(self.verticalScrollBar().value() - d.y()))
            self.win.minimap_update()
            ev.accept()
            return
        if self._band is not None and self._band.isVisible() and self._band_origin is not None:
            g = QRect(self._band_origin, ev.position().toPoint()).normalized()
            self._band.setGeometry(g)
            r = QRectF(self.mapToScene(g.topLeft()), self.mapToScene(g.bottomRight())).normalized()
            self.win.message(f"Export region {r.width():.1f} × {r.height():.1f} mm", 2000)
            return
        if self.tool == "angle" and self.angle_points and len(self.angle_points) < 3:
            self.viewport().update()
        super().mouseMoveEvent(ev)

    def mouseReleaseEvent(self, ev):
        if ev.button() == Qt.RightButton and self._rpan is not None:
            rp, self._rpan = self._rpan, None
            if rp["moved"]:
                self._pan_rest = QPointF()
                self.viewport().setCursor(Qt.OpenHandCursor if (self._space or self.tool == "pan") else Qt.ArrowCursor)
            else:
                p = rp["origin"].toPoint()
                self.win.show_context_menu(self.viewport().mapToGlobal(p), self._context_item_at(p), self.mapToScene(p))
            ev.accept()
            return
        if self._panning and ev.button() in (Qt.MiddleButton, Qt.LeftButton):
            self._panning = False
            self.viewport().setCursor(Qt.OpenHandCursor if (self._space or self.tool == "pan") else Qt.ArrowCursor)
            ev.accept()
            return
        if self._band is not None and self._band.isVisible():
            g = self._band.geometry()
            self._band.hide()
            r = QRectF(self.mapToScene(g.topLeft()), self.mapToScene(g.bottomRight())).normalized()
            if r.width() > 1e-3 and r.height() > 1e-3:
                self.win.export_region_selected(r)
            return
        super().mouseReleaseEvent(ev)
        if ev.button() == Qt.LeftButton:
            self.win.end_drag()

    def _context_item_at(self, pos):
        for item in self.items(pos):
            if isinstance(item, (LabelItem, RotationHandle)):
                component = self.win.items.get(item.cid)
                if component is not None:
                    return component
            elif isinstance(item, (ComponentItem, DimensionItem, TextItem)):
                return item
        return None

    def contextMenuEvent(self, ev):
        from PySide6.QtGui import QContextMenuEvent
        if ev.reason() == QContextMenuEvent.Mouse:
            ev.accept()          # the right-button release opens the menu, unless the button was dragged to pan
            return
        item = self._context_item_at(ev.pos())
        self.win.show_context_menu(ev.globalPos(), item, self.mapToScene(ev.pos()))

    # ----- drag & drop from library -----
    @staticmethod
    def _ours(md) -> bool:
        return md.hasFormat(MIME_COMPONENT) or md.hasFormat(MIME_TEMPLATE) or md.hasFormat(MIME_PART)

    def _preview_component(self, md) -> Component | None:
        from ..model.component import REGISTRY, make_component
        try:
            if md.hasFormat(MIME_PART):
                key = ("part", bytes(md.data(MIME_PART)).decode())
                if key not in self._preview_cache:
                    from ..catalog import find
                    p = find(key[1])
                    if p is None:
                        return None
                    tid, prm = p.component()
                    self._preview_cache[key] = make_component(tid, name=p.part_no, **prm)
                return self._preview_cache[key]
            if md.hasFormat(MIME_COMPONENT):
                tid = bytes(md.data(MIME_COMPONENT)).decode()
                if tid not in REGISTRY:
                    return None
                key = ("type", tid)
                if key not in self._preview_cache:
                    self._preview_cache[key] = make_component(tid)
                return self._preview_cache[key]
        except Exception:
            return None
        return None

    def dragEnterEvent(self, ev):
        if self._ours(ev.mimeData()):
            ev.acceptProposedAction()
            self.win.begin_insert_preview()
        else:
            super().dragEnterEvent(ev)

    def dragMoveEvent(self, ev):
        if self._ours(ev.mimeData()):
            ev.acceptProposedAction()
            c = self._preview_component(ev.mimeData())
            if c is not None:
                wpt = to_world(self.mapToScene(ev.position().toPoint()))
                self._drag_preview = self.win.insert_preview(c, wpt)
                self.cursorMoved.emit(*self._drag_preview[1])
                self.viewport().update()
        else:
            super().dragMoveEvent(ev)

    def dragLeaveEvent(self, ev):
        self._drag_preview = None
        self.viewport().update()
        super().dragLeaveEvent(ev)

    def dropEvent(self, ev):
        md = ev.mimeData()
        sp = self.mapToScene(ev.position().toPoint())
        self._drag_preview = None
        self.viewport().update()
        if self._ours(md):
            self.setFocus(Qt.MouseFocusReason)   # so W A S D pan right after a drop (the placement bar may take it)
        if md.hasFormat(MIME_PART):
            self.win.add_catalog_part(bytes(md.data(MIME_PART)).decode(), to_world(sp))
            ev.acceptProposedAction()
        elif md.hasFormat(MIME_COMPONENT):
            tid = bytes(md.data(MIME_COMPONENT)).decode()
            self.win.add_component_at(tid, to_world(sp))
            ev.acceptProposedAction()
        elif md.hasFormat(MIME_TEMPLATE):
            idx = int(bytes(md.data(MIME_TEMPLATE)).decode())
            self.win.insert_template(idx, to_world(sp))
            ev.acceptProposedAction()
        else:
            super().dropEvent(ev)

    # ----- overlays (screen space, never exported) -----
    def drawForeground(self, qp, rect):
        if self._drag_preview is not None:
            self._paint_drag_preview(qp)
        if self.tool == "angle" and self.angle_points:
            self._paint_angle(qp)
        if self.win.plot_marker is not None:
            self._paint_plot_marker(qp)
        qp.save()
        qp.resetTransform()
        qp.setRenderHint(QPainter.Antialiasing)
        if self.win.scene_model.table.show_ruler:
            self._paint_scale_bar(qp)
        qp.restore()

    def _paint_drag_preview(self, qp):
        c, wpt, how, seg, angle = self._drag_preview
        from .symbols import paint_component as _pc
        qp.save()
        if seg is not None:
            pen = QPen(QColor(47, 134, 214, 150), 6)
            pen.setCosmetic(True)
            pen.setCapStyle(Qt.RoundCap)
            qp.setPen(pen)
            qp.drawLine(to_scene(*seg.p0), to_scene(*seg.p1))
        p = to_scene(*wpt)
        qp.translate(p)
        qp.rotate(-angle)
        qp.setOpacity(0.6)
        rep = self.win.scene_model.view.representation
        _pc(qp, c, Style(self.win.canvas_dark()), rep == "schematic", laboratory=(rep == "laboratory"))
        qp.setOpacity(1.0)
        k = 1.0 / _px_per_unit(qp)
        pen = QPen(SELECT_COLOR, 1.2)
        pen.setCosmetic(True)
        qp.setPen(pen)
        qp.drawLine(QPointF(-14 * k, 0), QPointF(14 * k, 0))
        qp.drawLine(QPointF(0, -14 * k), QPointF(0, 14 * k))
        qp.setBrush(SELECT_COLOR)
        qp.drawPolygon(QPolygonF([QPointF(22 * k, 0), QPointF(16 * k, -3 * k), QPointF(16 * k, 3 * k)]))
        qp.restore()
        # coordinate read-out next to the cursor
        dev = self.mapFromScene(p)
        u = self.win.scene_model.view.units
        txt = f"x {self.win.fmt(wpt[0])}   y {self.win.fmt(wpt[1])}" + (f"   · {how}" if how else "")
        info = self.win.preview_info
        lines = [txt] + ([info] if info else [])
        qp.save()
        qp.resetTransform()
        f = QFont("Segoe UI", 8)
        qp.setFont(f)
        fm = QFontMetricsF(f)
        w = max(fm.horizontalAdvance(s) for s in lines) + 12
        h = fm.height() * len(lines) + 8
        r = QRectF(dev.x() + 18, dev.y() + 14, w, h)
        qp.setPen(Qt.NoPen)
        qp.setBrush(QColor(30, 36, 44, 220))
        qp.drawRoundedRect(r, 4, 4)
        qp.setPen(QColor("white"))
        for i, s in enumerate(lines):
            qp.drawText(QPointF(r.left() + 6, r.top() + 4 + fm.ascent() + i * fm.height()), s)
        qp.restore()

    def _paint_angle(self, qp):
        pts = [self.mapFromScene(to_scene(*p)) for p in self.angle_points]
        if len(pts) < 3:
            pts.append(self.mapFromGlobal(QCursor.pos()))
        qp.save()
        qp.resetTransform()
        qp.setRenderHint(QPainter.Antialiasing)
        pen = QPen(QColor("#c2571a"), 1.4)
        qp.setPen(pen)
        for p in pts:
            qp.drawEllipse(QPointF(p), 3, 3)
        if len(pts) >= 2:
            qp.drawLine(QPointF(pts[0]), QPointF(pts[1]))
        if len(pts) >= 3:
            qp.drawLine(QPointF(pts[1]), QPointF(pts[2]))
            v = QPointF(pts[1])
            a1 = math.degrees(math.atan2(-(pts[0].y() - v.y()), pts[0].x() - v.x()))
            a2 = math.degrees(math.atan2(-(pts[2].y() - v.y()), pts[2].x() - v.x()))
            span = (a2 - a1 + 540) % 360 - 180
            qp.drawArc(QRectF(v.x() - 26, v.y() - 26, 52, 52), int(a1 * 16), int(span * 16))
            if self.angle_value is not None and len(self.angle_points) == 3:
                txt = f"{self.angle_value:.2f}°"
                f = QFont("Segoe UI", 9)
                f.setWeight(QFont.DemiBold)
                qp.setFont(f)
                mid = math.radians(a1 + span / 2)
                tp = v + QPointF(40 * math.cos(mid), -40 * math.sin(mid))
                fm = QFontMetricsF(f)
                r = QRectF(tp.x() - fm.horizontalAdvance(txt) / 2 - 5, tp.y() - fm.height() / 2 - 2,
                           fm.horizontalAdvance(txt) + 10, fm.height() + 4)
                qp.setBrush(QColor(255, 255, 255, 230))
                qp.setPen(QPen(QColor("#c2571a"), 1))
                qp.drawRoundedRect(r, 3, 3)
                qp.setPen(QColor("#c2571a"))
                qp.drawText(r, Qt.AlignCenter, txt)
        qp.restore()

    def _paint_plot_marker(self, qp):
        (x, y), label = self.win.plot_marker
        p = self.mapFromScene(to_scene(x, y))
        qp.save()
        qp.resetTransform()
        qp.setRenderHint(QPainter.Antialiasing)
        qp.setPen(QPen(QColor("white"), 3))
        qp.drawEllipse(QPointF(p), 6, 6)
        qp.setPen(QPen(SELECT_COLOR, 2))
        qp.drawEllipse(QPointF(p), 6, 6)
        if label:
            f = QFont("Segoe UI", 8)
            qp.setFont(f)
            fm = QFontMetricsF(f)
            r = QRectF(p.x() + 10, p.y() - fm.height() - 10, fm.horizontalAdvance(label) + 10, fm.height() + 4)
            qp.setPen(Qt.NoPen)
            qp.setBrush(QColor(30, 36, 44, 220))
            qp.drawRoundedRect(r, 3, 3)
            qp.setPen(QColor("white"))
            qp.drawText(r, Qt.AlignCenter, label)
        qp.restore()

    def _paint_scale_bar(self, qp):
        s = self.scale_factor()  # px per mm
        mm = 120 / max(s, 1e-12)
        nice = 10 ** math.floor(math.log10(mm))
        for m in (1, 2, 5, 10):
            if nice * m * s >= 60:
                nice *= m
                break
        px = nice * s
        h = self.viewport().height()
        look = self.scene().look() if self.scene() is not None else None
        col = look.label if look is not None else QColor("#1d2329")
        halo = look.label_halo if look is not None else QColor(255, 255, 255, 200)
        label = f"{nice:g} mm" if nice < 1000 else f"{nice / 1000:g} m"
        if nice < 1:
            label = f"{nice * 1000:g} µm"
        f = QFont("Segoe UI", 8)
        qp.setFont(f)
        fm = QFontMetricsF(f)
        bg = QRectF(8, h - 30, px + fm.horizontalAdvance(label) + 22, 22)
        qp.setPen(Qt.NoPen)
        qp.setBrush(halo)
        qp.drawRoundedRect(bg, 4, 4)
        qp.setPen(QPen(col, 1.6))
        y = h - 19
        qp.drawLine(QPointF(14, y), QPointF(14 + px, y))
        qp.drawLine(QPointF(14, y - 4), QPointF(14, y + 4))
        qp.drawLine(QPointF(14 + px, y - 4), QPointF(14 + px, y + 4))
        qp.drawText(QPointF(20 + px, y + fm.ascent() / 2 - 1), label)


class Minimap(QGraphicsView):
    """Compact overview (bottom-right corner); hidden when the whole setup is in view."""

    def __init__(self, scene: LabScene, main: LabView, win: "MainWindow"):
        super().__init__()
        self._map_scene = QGraphicsScene(self)
        self.setScene(self._map_scene)
        self._source_scene = scene
        self.main = main
        self.win = win
        self.setInteractive(False)
        self.setRenderHints(QPainter.Antialiasing)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setFixedSize(176, 112)
        self.setViewportUpdateMode(QGraphicsView.MinimalViewportUpdate)
        self.setCacheMode(QGraphicsView.CacheBackground)
        self.viewport().setProperty("minimap", True)
        self.setCursor(Qt.PointingHandCursor)
        self.setToolTip("Mini-map: click or drag to move the view")
        self._bounds = QRectF(-100, -100, 1300, 1000)
        self._content = None
        self.restyle()

    def restyle(self):
        from . import theme
        t = theme.tokens()
        self.setStyleSheet(f"QGraphicsView {{ border: 1px solid {t.border_strong}; border-radius: 4px; "
                           f"background: {t.panel}; }}")
        self.invalidate_map()

    def invalidate_map(self):
        self._content = None
        self.resetCachedContent()

    def content_rect(self) -> QRectF:
        """What must be in view for the mini-map to be unnecessary: the setup (or the table if empty)."""
        if self._content is None:
            r = self.win.setup_rect()
            self._content = r if r is not None else (
                self.win.table_rect() if self.win.scene_model.table.enabled else self._bounds
            )
        return self._content

    def refit(self, bounds: QRectF):
        self._bounds = bounds.adjusted(-0.05 * bounds.width(), -0.05 * bounds.height(),
                                       0.05 * bounds.width(), 0.05 * bounds.height())
        self._map_scene.setSceneRect(self._bounds)
        self.fitInView(self._bounds, Qt.KeepAspectRatio)
        self.invalidate_map()
        self.viewport().update()

    def drawBackground(self, qp, rect):
        # simplified: surround + table outline (no holes / textures)
        look = self._source_scene.look()
        qp.fillRect(rect, look.surround)
        t = self.win.scene_model.table
        if t.enabled and not self.win.layer_hidden("table"):
            qp.setPen(Qt.NoPen)
            qp.setBrush(look.table)
            qp.drawRect(self.win.table_rect())
        result = self.win.result
        if result is not None and self.win.scene_model.sim.rays and not self.win.layer_hidden("rays"):
            path = QPainterPath()
            for segment in result.trace.chief_segments():
                if segment.end_event != "escape":
                    path.moveTo(to_scene(*segment.p0))
                    path.lineTo(to_scene(*segment.p1))
            pen = QPen(QColor("#c87936"), 1.0)
            pen.setCosmetic(True)
            qp.setPen(pen)
            qp.setBrush(Qt.NoBrush)
            qp.drawPath(path)
        pen = QPen(look.label, 3.0)
        pen.setCosmetic(True)
        pen.setCapStyle(Qt.RoundCap)
        qp.setPen(pen)
        for item in self.win.items.values():
            if item.isVisible():
                qp.drawPoint(item.scenePos())

    def drawForeground(self, qp, rect):
        vr = self.main.mapToScene(self.main.viewport().rect()).boundingRect()
        pen = QPen(SELECT_COLOR, 1.5)
        pen.setCosmetic(True)
        qp.setPen(pen)
        qp.setBrush(QColor(47, 134, 214, 36))
        qp.drawRect(vr)

    def mousePressEvent(self, ev):
        self.main.centerOn(self.mapToScene(ev.position().toPoint()))
        self.viewport().update()

    def mouseMoveEvent(self, ev):
        if ev.buttons() & Qt.LeftButton:
            self.main.centerOn(self.mapToScene(ev.position().toPoint()))
            self.viewport().update()

    def wheelEvent(self, ev):
        ev.ignore()
