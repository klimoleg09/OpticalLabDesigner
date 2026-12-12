"""Infinite optical workspace: scene, items, view, minimap.

World coordinates (model): metres, y up.  Scene coordinates: millimetres,
y down (Qt).  Conversion only through ``to_scene`` / ``to_world``.
"""
from __future__ import annotations

import math
from typing import TYPE_CHECKING

from PySide6.QtCore import QLineF, QPointF, QRectF, Qt, Signal
from PySide6.QtGui import (QBrush, QColor, QCursor, QFont, QLinearGradient, QPainter, QPainterPath, QPen,
                           QPolygonF, QRadialGradient, QTransform)
from PySide6.QtWidgets import (QGraphicsItem, QGraphicsScene, QGraphicsSimpleTextItem, QGraphicsView,
                               QRubberBand, QStyleOptionGraphicsItem)

from ..model.component import Component
from ..units import LENGTH_LABELS, from_si
from .symbols import MM, Style, item_rect, paint_component

if TYPE_CHECKING:  # pragma: no cover
    from .main_window import MainWindow

MIME_COMPONENT = "application/x-optlab-component"
MIME_TEMPLATE = "application/x-optlab-template"
MIME_PART = "application/x-optlab-catalog-part"

Z_TABLE, Z_MECH, Z_OPT, Z_GAUSS, Z_RAYS, Z_MEASURE, Z_TEXT, Z_HANDLE = -100, 0, 100, 200, 300, 400, 500, 1000
LAYER_Z = {"mechanical": Z_MECH, "optical": Z_OPT, "custom": Z_OPT + 50, "rays": Z_RAYS, "gaussian": Z_GAUSS,
           "measure": Z_MEASURE, "text": Z_TEXT}


def to_scene(x: float, y: float) -> QPointF:
    return QPointF(x * MM, -y * MM)


def to_world(p: QPointF) -> tuple[float, float]:
    return (p.x() / MM, -p.y() / MM)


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
        self.setItemIndexMethod(QGraphicsScene.BspTreeIndex)
        self.setSceneRect(QRectF(-5e6, -5e6, 1e7, 1e7))  # effectively infinite (±5 km)

    def drawBackground(self, qp: QPainter, rect: QRectF) -> None:
        sc = self.win.scene_model
        t = sc.table
        dark = self.win.dark
        if self.export_mode:
            if self.export_background is not None:
                qp.fillRect(rect, self.export_background)
            if not self.export_table:
                return
        else:
            base = {"white": QColor("#ffffff"), "dark": QColor("#1e2328")}.get(t.style)
            if base is None:
                base = QColor("#2a2f35") if dark else QColor(t.background)
            qp.fillRect(rect, base)
        if not t.enabled or (self.win.layer_hidden("table")):
            self._draw_axes(qp, rect, sc, dark)
            return
        x0, y0 = t.origin_x * MM, -(t.origin_y + t.height) * MM
        tr = QRectF(x0, y0, t.width * MM, t.height * MM)
        lod = QStyleOptionGraphicsItem.levelOfDetailFromTransform(qp.worldTransform())
        if t.style in ("optical_table", "breadboard"):
            if t.style == "optical_table":
                g = QLinearGradient(tr.topLeft(), tr.bottomRight())
                c0 = QColor(t.table_color)
                g.setColorAt(0, c0.lighter(118))
                g.setColorAt(0.5, c0)
                g.setColorAt(1, c0.darker(112))
                qp.setPen(QPen(QColor("#2b2f33"), 3.0))
                qp.setBrush(QBrush(g))
                qp.drawRect(tr.adjusted(-12, -12, 12, 12))
                qp.setPen(QPen(QColor(255, 255, 255, 40), 1.0))
                qp.drawRect(tr)
            else:
                qp.setPen(QPen(QColor("#7b8288"), 1.0))
                qp.setBrush(QColor("#aab1b7"))
                qp.drawRect(tr)
            if t.show_holes:
                self._draw_holes(qp, rect, tr, t, lod)
        elif t.style in ("grid", "white", "dark"):
            pass
        if t.show_grid or t.style == "grid":
            self._draw_grid(qp, rect, t, dark, lod)
        self._draw_axes(qp, rect, sc, dark)

    def _draw_holes(self, qp, rect, tr, t, lod):
        sp = t.hole_spacing * MM
        if sp * lod < 3.0:
            return  # too dense to be useful at this zoom: plain surface
        vis = rect.intersected(tr)
        if vis.isEmpty():
            return
        off = t.first_hole_offset * MM
        i0 = max(0, int(math.floor((vis.left() - tr.left() - off) / sp)))
        i1 = int(math.ceil((vis.right() - tr.left() - off) / sp))
        j0 = max(0, int(math.floor((tr.bottom() - vis.bottom() - off) / sp)))
        j1 = int(math.ceil((tr.bottom() - vis.top() - off) / sp))
        nmax_x = int((tr.width() - off) / sp)
        nmax_y = int((tr.height() - off) / sp)
        i1 = min(i1, nmax_x)
        j1 = min(j1, nmax_y)
        if (i1 - i0 + 1) * (j1 - j0 + 1) > 60000:
            return
        r = 0.5 * t.hole_diameter * MM
        alpha = int(255 * t.hole_opacity)
        detailed = r * lod > 3.0
        if detailed:
            rg = QRadialGradient(QPointF(0, 0), r)
            rg.setColorAt(0.0, QColor(10, 10, 12, alpha))
            rg.setColorAt(0.75, QColor(25, 27, 30, alpha))
            rg.setColorAt(1.0, QColor(120, 125, 130, alpha))
            brush = QBrush(rg)
        else:
            brush = QBrush(QColor(20, 22, 25, alpha))
        qp.setPen(Qt.NoPen)
        for i in range(i0, i1 + 1):
            x = tr.left() + off + i * sp
            for j in range(j0, j1 + 1):
                y = tr.bottom() - off - j * sp
                if detailed:
                    qp.save()
                    qp.translate(x, y)
                    qp.setBrush(brush)
                    qp.drawEllipse(QPointF(0, 0), r, r)
                    qp.restore()
                else:
                    qp.setBrush(brush)
                    qp.drawEllipse(QPointF(x, y), r, r)

    def _draw_grid(self, qp, rect, t, dark, lod):
        for spacing, alpha, w in ((t.minor_grid, 45, 0.0), (t.major_grid, 90, 0.0)):
            sp = spacing * MM
            if sp * lod < 6:
                continue
            col = QColor(200, 210, 220, alpha) if dark else QColor(60, 80, 110, alpha)
            pen = QPen(col, w)
            pen.setCosmetic(True)
            qp.setPen(pen)
            x = math.floor(rect.left() / sp) * sp
            lines = []
            while x <= rect.right():
                lines.append(QLineF(x, rect.top(), x, rect.bottom()))
                x += sp
            y = math.floor(rect.top() / sp) * sp
            while y <= rect.bottom():
                lines.append(QLineF(rect.left(), y, rect.right(), y))
                y += sp
            qp.drawLines(lines)

    def _draw_axes(self, qp, rect, sc, dark):
        if not sc.table.show_axes or self.export_mode:
            return
        pen = QPen(QColor(220, 80, 60, 160), 1.2)
        pen.setCosmetic(True)
        qp.setPen(pen)
        qp.drawLine(QPointF(0, 0), QPointF(60, 0))
        pen.setColor(QColor(60, 170, 80, 160))
        qp.setPen(pen)
        qp.drawLine(QPointF(0, 0), QPointF(0, -60))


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

    def boundingRect(self) -> QRectF:
        c = self.comp
        r = item_rect(c)
        if self.win.scene_model.view.representation == "schematic" and c.ctype.category in (
                "Lenses", "Mirrors", "Beam splitters & polarisation", "Beam manipulation & measurement"):
            r = r.united(QRectF(-8, -16, 16, 32))
        if c.ctype.symbol in ("telescope", "expander", "fiber_coupler", "fiber_out"):
            r = r.adjusted(-2, -18, 25, 18)
        return r.adjusted(-4, -4, 4, 4)

    def shape(self) -> QPainterPath:
        p = QPainterPath()
        p.addRect(self.boundingRect().adjusted(3, 3, -3, -3))
        return p

    def paint(self, qp: QPainter, option, widget=None):
        c = self.comp
        st = Style(self.win.dark and not self.scene().export_mode)
        paint_component(qp, c, st, self.win.scene_model.view.representation == "schematic")
        if self.scene().export_mode:
            return
        if self.isSelected():
            pen = QPen(st.select, 0)
            pen.setStyle(Qt.DashLine)
            pen.setCosmetic(True)
            qp.setPen(pen)
            qp.setBrush(Qt.NoBrush)
            qp.drawRect(self.boundingRect().adjusted(2, 2, -2, -2))
            # optical reference point (circle) and mechanical mount point (cross)
            pen = QPen(QColor("#e74c3c"), 0)
            pen.setCosmetic(True)
            qp.setPen(pen)
            qp.drawEllipse(QPointF(0, 0), 1.2, 1.2)
            mx, my = c.effective_mount_offset()
            mp = QPointF(mx * MM, -my * MM)
            pen.setColor(QColor("#2e86de"))
            qp.setPen(pen)
            qp.drawLine(mp + QPointF(-2, 0), mp + QPointF(2, 0))
            qp.drawLine(mp + QPointF(0, -2), mp + QPointF(0, 2))
        if c.locked:
            qp.setPen(QPen(QColor("#7f8c8d"), 0))
            f = QFont()
            f.setPointSizeF(3)
            qp.setFont(f)
            qp.drawText(self.boundingRect().topLeft() + QPointF(1, 4), "🔒")

    def itemChange(self, change, value):
        if change == QGraphicsItem.ItemPositionChange and not self._syncing:
            return self.win.snap_item_position(self, value)
        if change == QGraphicsItem.ItemPositionHasChanged and not self._syncing:
            self.win.on_item_dragged(self)
        if change == QGraphicsItem.ItemSelectedHasChanged:
            self.win.schedule_selection_changed()
        return super().itemChange(change, value)

    def mouseDoubleClickEvent(self, ev):
        self.win.focus_properties()
        super().mouseDoubleClickEvent(ev)


class LabelItem(QGraphicsSimpleTextItem):
    def __init__(self, text: str):
        super().__init__(text)
        f = QFont("Segoe UI")
        f.setPointSizeF(4.2)
        self.setFont(f)
        self.setZValue(Z_TEXT)
        self.setAcceptedMouseButtons(Qt.NoButton)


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
        self.setToolTip("Drag to rotate (Shift: snap to the angle step)")
        self.hide()
        self._start = None

    def boundingRect(self):
        return QRectF(-7, -7, 14, 14)

    def paint(self, qp, option, widget=None):
        qp.setRenderHint(QPainter.Antialiasing)
        qp.setPen(QPen(QColor("#2e86de"), 1.5))
        qp.setBrush(QColor(255, 255, 255, 230))
        qp.drawEllipse(QPointF(0, 0), 5, 5)
        qp.drawArc(QRectF(-3, -3, 6, 6), 30 * 16, 240 * 16)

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
        self.win.on_model_changed(ids=[c.id], light=True)

    def mouseReleaseEvent(self, ev):
        if self._start is not None:
            self.win.push_snapshot(self._start, "Rotate component")
            self._start = None


class RaysItem(QGraphicsItem):
    """All traced rays and Gaussian envelopes in two cached batches (fast repaint)."""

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
        qp.setRenderHint(QPainter.Antialiasing, True)
        for poly, brush in self.gradients:
            qp.setPen(Qt.NoPen)
            qp.setBrush(brush)
            qp.drawPolygon(poly)
        for path, pen, brush in self.batches:
            qp.setPen(pen)
            qp.setBrush(brush if brush is not None else Qt.NoBrush)
            qp.drawPath(path)


class DimensionItem(QGraphicsItem):
    """CAD-style dimension annotation; geometry supplied by the main window."""

    def __init__(self, did: str):
        super().__init__()
        self.did = did
        self.a = QPointF()
        self.b = QPointF()
        self.offset = 0.0
        self.text = ""
        self.color = QColor("#d35400")
        self.dashed = False
        self.setZValue(Z_MEASURE)
        self.setFlag(QGraphicsItem.ItemIsSelectable, True)

    def set_geometry(self, a: QPointF, b: QPointF, offset: float, text: str, color: QColor, dashed=False):
        self.prepareGeometryChange()
        self.a, self.b, self.offset, self.text, self.color, self.dashed = a, b, offset, text, color, dashed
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
        return r.adjusted(-25, -25, 25, 25)

    def paint(self, qp, option, widget=None):
        a2, b2, n = self._pts()
        pen = QPen(self.color, 0.35)
        if self.dashed:
            pen.setStyle(Qt.DashLine)
        qp.setRenderHint(QPainter.Antialiasing)
        qp.setPen(pen)
        qp.drawLine(self.a, a2 + n * (1.5 if self.offset >= 0 else -1.5))
        qp.drawLine(self.b, b2 + n * (1.5 if self.offset >= 0 else -1.5))
        qp.drawLine(a2, b2)
        d = b2 - a2
        L = math.hypot(d.x(), d.y()) or 1.0
        u = d / L
        for p, s in ((a2, 1), (b2, -1)):
            tip = QPolygonF([p, p + u * 2.2 * s + n * 0.8, p + u * 2.2 * s - n * 0.8])
            qp.setBrush(self.color)
            qp.drawPolygon(tip)
        mid = (a2 + b2) / 2
        ang = math.degrees(math.atan2(d.y(), d.x()))
        if ang > 90 or ang < -90:
            ang += 180
        qp.save()
        qp.translate(mid)
        qp.rotate(ang)
        f = QFont("Segoe UI")
        f.setPointSizeF(3.4)
        qp.setFont(f)
        fm_w = 3.4 * 0.55 * len(self.text) + 2
        rect = QRectF(-fm_w / 2, -5.2, fm_w, 4.6)
        if not (self.scene() and self.scene().export_mode and self.scene().export_background is None):
            qp.setPen(Qt.NoPen)
            qp.setBrush(QColor(255, 255, 255, 200))
            qp.drawRoundedRect(rect, 0.8, 0.8)
        qp.setPen(self.color)
        qp.drawText(rect, Qt.AlignCenter, self.text)
        qp.restore()
        if self.isSelected() and not (self.scene() and self.scene().export_mode):
            qp.setPen(QPen(QColor("#2e86de"), 0))
            qp.setBrush(Qt.NoBrush)
            qp.drawRect(QRectF(a2, b2).normalized().adjusted(-1, -1, 1, 1))


class TextItem(QGraphicsSimpleTextItem):
    def __init__(self, tid: str):
        super().__init__("")
        self.tid = tid
        self.setFlags(QGraphicsItem.ItemIsSelectable | QGraphicsItem.ItemIsMovable | QGraphicsItem.ItemSendsGeometryChanges)
        self.setZValue(Z_TEXT)


# ---------------------------------------------------------------------------
# view
# ---------------------------------------------------------------------------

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
            from PySide6.QtCore import Qt as _Qt
            if ev.gestureType() == _Qt.ZoomNativeGesture:
                self.zoom_by(1.0 + ev.value(), self.mapFromGlobal(QCursor.pos()))
                return True
        return super().event(ev)

    # ----- pan / tools -----
    def keyPressEvent(self, ev):
        if ev.key() == Qt.Key_Space and not ev.isAutoRepeat():
            self._space = True
            self.viewport().setCursor(Qt.OpenHandCursor)
            return
        if ev.key() == Qt.Key_Escape:
            self._tool_points.clear()
            self.win.set_tool("select")
        if self.win.handle_key(ev):
            return
        super().keyPressEvent(ev)

    def keyReleaseEvent(self, ev):
        if ev.key() == Qt.Key_Space and not ev.isAutoRepeat():
            self._space = False
            self.viewport().unsetCursor()
            return
        super().keyReleaseEvent(ev)

    def mousePressEvent(self, ev):
        if ev.button() == Qt.MiddleButton or (ev.button() == Qt.LeftButton and (self._space or self.tool == "pan")):
            self._panning = True
            self._pan_start = ev.position()
            self.viewport().setCursor(Qt.ClosedHandCursor)
            ev.accept()
            return
        if ev.button() == Qt.LeftButton and self.tool in ("measure", "constraint", "text", "refpoint"):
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
        if self._panning:
            d = ev.position() - self._pan_start
            self._pan_start = ev.position()
            self.horizontalScrollBar().setValue(int(self.horizontalScrollBar().value() - d.x()))
            self.verticalScrollBar().setValue(int(self.verticalScrollBar().value() - d.y()))
            self.win.minimap_update()
            ev.accept()
            return
        if self._band is not None and self._band.isVisible() and self._band_origin is not None:
            from PySide6.QtCore import QRect
            self._band.setGeometry(QRect(self._band_origin, ev.position().toPoint()).normalized())
            return
        super().mouseMoveEvent(ev)

    def mouseReleaseEvent(self, ev):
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

    def contextMenuEvent(self, ev):
        item = self.itemAt(ev.pos())
        self.win.show_context_menu(ev.globalPos(), item, self.mapToScene(ev.pos()))

    # ----- drag & drop from library -----
    @staticmethod
    def _ours(md) -> bool:
        return md.hasFormat(MIME_COMPONENT) or md.hasFormat(MIME_TEMPLATE) or md.hasFormat(MIME_PART)

    def dragEnterEvent(self, ev):
        if self._ours(ev.mimeData()):
            ev.acceptProposedAction()
        else:
            super().dragEnterEvent(ev)

    def dragMoveEvent(self, ev):
        if self._ours(ev.mimeData()):
            ev.acceptProposedAction()
        else:
            super().dragMoveEvent(ev)

    def dropEvent(self, ev):
        md = ev.mimeData()
        sp = self.mapToScene(ev.position().toPoint())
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

    def drawForeground(self, qp, rect):
        """Fixed-position overlay: visualisation scale warning and scale bar."""
        sim = self.win.scene_model.sim
        qp.save()
        qp.resetTransform()
        qp.setRenderHint(QPainter.Antialiasing)
        y = 10
        if sim.gaussian and abs(sim.gaussian_scale - 1.0) > 1e-9:
            txt = f"Gaussian envelope drawn ×{sim.gaussian_scale:g} wider than physical (display only)"
            f = QFont("Segoe UI", 9)
            f.setBold(True)
            qp.setFont(f)
            w = qp.fontMetrics().horizontalAdvance(txt) + 16
            qp.setPen(Qt.NoPen)
            qp.setBrush(QColor(211, 84, 0, 220))
            qp.drawRoundedRect(QRectF(10, y, w, 22), 4, 4)
            qp.setPen(QColor("white"))
            qp.drawText(QRectF(10, y, w, 22), Qt.AlignCenter, txt)
            y += 28
        if self.win.sim_outdated:
            f = QFont("Segoe UI", 9)
            qp.setFont(f)
            txt = "Simulation results outdated - press F5 to recalculate"
            w = qp.fontMetrics().horizontalAdvance(txt) + 16
            qp.setPen(Qt.NoPen)
            qp.setBrush(QColor(120, 120, 120, 220))
            qp.drawRoundedRect(QRectF(10, y, w, 22), 4, 4)
            qp.setPen(QColor("white"))
            qp.drawText(QRectF(10, y, w, 22), Qt.AlignCenter, txt)
        # scale bar (bottom left)
        s = self.scale_factor()  # px per mm
        target_px = 120
        mm = target_px / max(s, 1e-12)
        nice = 10 ** math.floor(math.log10(mm))
        for m in (1, 2, 5, 10):
            if nice * m * s >= 60:
                nice *= m
                break
        px = nice * s
        h = self.viewport().height()
        col = QColor("#e6e9ec") if self.win.dark else QColor("#1d2329")
        qp.setPen(QPen(col, 2))
        qp.drawLine(QPointF(14, h - 18), QPointF(14 + px, h - 18))
        qp.drawLine(QPointF(14, h - 23), QPointF(14, h - 13))
        qp.drawLine(QPointF(14 + px, h - 23), QPointF(14 + px, h - 13))
        qp.setFont(QFont("Segoe UI", 8))
        label = f"{nice:g} mm" if nice < 1000 else f"{nice / 1000:g} m"
        if nice < 1:
            label = f"{nice * 1000:g} µm"
        qp.drawText(QPointF(18 + px, h - 14), label)
        qp.restore()


class Minimap(QGraphicsView):
    def __init__(self, scene: LabScene, main: LabView):
        super().__init__(scene)
        self.main = main
        self.setInteractive(False)
        self.setRenderHints(QPainter.Antialiasing)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setFixedSize(220, 150)
        self.setViewportUpdateMode(QGraphicsView.MinimalViewportUpdate)
        self._bounds = QRectF(-100, -100, 1300, 1000)

    def refit(self, bounds: QRectF):
        self._bounds = bounds.adjusted(-0.05 * bounds.width(), -0.05 * bounds.height(),
                                       0.05 * bounds.width(), 0.05 * bounds.height())
        self.fitInView(self._bounds, Qt.KeepAspectRatio)
        self.viewport().update()

    def drawForeground(self, qp, rect):
        vr = self.main.mapToScene(self.main.viewport().rect()).boundingRect()
        pen = QPen(QColor("#e67e22"), 0)
        pen.setCosmetic(True)
        pen.setWidth(2)
        qp.setPen(pen)
        qp.setBrush(QColor(230, 126, 34, 40))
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
