"""Dialogs: export, placement, constraints, settings, optimisation, tolerance
analysis and knife-edge measurement import."""
from __future__ import annotations

import csv
import json
import math
import os
from contextlib import contextmanager
from pathlib import Path
from typing import TYPE_CHECKING

import numpy as np
from PySide6.QtCore import QMarginsF, QPointF, QRectF, QSize, QSizeF, Qt, QThread, Signal
from PySide6.QtGui import QColor, QImage, QPageLayout, QPageSize, QPainter, QPdfWriter
from PySide6.QtWidgets import (QAbstractItemView, QCheckBox, QColorDialog, QComboBox, QDialog, QDialogButtonBox,
                               QDoubleSpinBox, QFileDialog, QFormLayout, QGroupBox, QHBoxLayout, QHeaderView, QLabel,
                               QLineEdit, QMessageBox, QProgressBar, QPushButton, QRadioButton, QSpinBox, QSplitter,
                               QTableWidget, QTableWidgetItem, QTabWidget, QTextBrowser, QVBoxLayout, QWidget)

from ..model import constraints as K
from ..model import optimize as O
from ..model.component import new_id
from ..model.scene import DistanceConstraint
from ..units import LENGTH_LABELS, LENGTH_UNITS, auto_length
from .canvas import ComponentItem, DimensionItem, LabelItem, TextItem, to_scene
from .symbols import MM
from .widgets import ValueEdit

if TYPE_CHECKING:  # pragma: no cover
    from .main_window import MainWindow


def _form_buttons(dlg: QDialog, ok_text="OK"):
    bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
    bb.button(QDialogButtonBox.Ok).setText(ok_text)
    bb.accepted.connect(dlg.accept)
    bb.rejected.connect(dlg.reject)
    return bb


# ---------------------------------------------------------------------------
# export
# ---------------------------------------------------------------------------

def setup_bounds(win: "MainWindow") -> QRectF:
    """Bounding rectangle (scene units) of components, annotations and nearby beams."""
    r = QRectF()
    for it in list(win.items.values()) + list(win.dim_items.values()) + list(win.text_items.values()):
        if it.isVisible():
            r = r.united(it.sceneBoundingRect())
    for lab in win.labels.values():
        if lab.isVisible():
            r = r.united(lab.sceneBoundingRect())
    if r.isNull():
        t = win.scene_model.table
        return QRectF(t.origin_x * MM, -(t.origin_y + t.height) * MM, t.width * MM, t.height * MM)
    lim = r.adjusted(-0.25 * r.width() - 50, -0.25 * r.height() - 50, 0.25 * r.width() + 50, 0.25 * r.height() + 50)
    if win.result is not None:
        for s in win.result.trace.segments:
            if not s.chief:
                continue
            sr = QRectF(to_scene(*s.p0), to_scene(*s.p1)).normalized()
            r = r.united(sr.intersected(lim) if not sr.intersected(lim).isNull() else QRectF())
    m = 0.04 * max(r.width(), r.height()) + 5
    return r.adjusted(-m, -m, m, m)


def table_rect(win: "MainWindow") -> QRectF:
    t = win.scene_model.table
    return QRectF(t.origin_x * MM, -(t.origin_y + t.height) * MM, t.width * MM, t.height * MM).adjusted(-15, -15, 15, 15)


@contextmanager
def export_scene(win: "MainWindow", transparent: bool = False, background: str = "#ffffff", table: bool = True,
                 rays: bool = True, gaussian: bool = True, labels: bool = True, annotations: bool = True):
    """Prepare the canvas scene for an export render (content toggles, no selection, export look).

    Used by :func:`export_image` and by the export preview, so the preview shows exactly what is written."""
    lab = win.lab
    sel = [it for it in lab.selectedItems()]
    guard = win._selection_guard
    win._selection_guard = True
    for it in sel:
        it.setSelected(False)
    hidden = []

    def hide(it):
        if it.isVisible():
            it.hide()
            hidden.append(it)
    if not rays:
        hide(win.rays_item)
    if not gaussian:
        hide(win.gauss_item)
    hide(win.handle)
    for lid, items in (("text", list(win.labels.values()) + list(win.text_items.values())),
                       ("measure", list(win.dim_items.values()))):
        layer = win.scene_model.layer(lid)
        if (lid == "text" and not labels) or (lid == "measure" and not annotations) or (layer and not layer.export):
            for it in items:
                hide(it)
    for cid, it in win.items.items():
        layer = win.scene_model.layer(win.scene_model.components[cid].layer)
        if layer is not None and not layer.export:
            hide(it)
    for kind, it in (("rays", win.rays_item), ("gaussian", win.gauss_item)):
        layer = win.scene_model.layer(kind)
        if layer is not None and not layer.export:
            hide(it)
    tlayer = win.scene_model.layer("table")
    lab.export_mode = True
    lab.export_background = None if transparent else QColor(background)
    lab.export_table = table and (tlayer is None or tlayer.export)
    try:
        yield lab
    finally:
        lab.export_mode = False
        lab.export_background = None
        lab.export_table = True
        for it in hidden:
            it.show()
        for it in sel:
            it.setSelected(True)
        win._selection_guard = guard
        win.update_handle()


def export_image(win: "MainWindow", path: str, rect: QRectF, width_px: int | None = None, dpi: float = 300.0,
                 transparent: bool = False, background: str = "#ffffff", table: bool = True, rays: bool = True,
                 gaussian: bool = True, labels: bool = True, annotations: bool = True) -> str:
    """Render ``rect`` (scene units = mm) to PNG / SVG / PDF.

    PNG: ``width_px`` pixels wide (default: 1:1 scale at ``dpi``).
    SVG / PDF: true scale (1 mm on the table = 1 mm on the page).
    """
    fmt = os.path.splitext(path)[1].lower().lstrip(".")
    with export_scene(win, transparent, background, table, rays, gaussian, labels, annotations) as lab:
        w_mm, h_mm = rect.width(), rect.height()
        if fmt == "png":
            if width_px is None:
                width_px = max(1, int(round(w_mm / 25.4 * dpi)))
            height_px = max(1, int(round(width_px * h_mm / w_mm)))
            if width_px * height_px > 400e6:
                raise ValueError("image too large (> 400 megapixels) - reduce the DPI or the region")
            img = QImage(width_px, height_px, QImage.Format_ARGB32_Premultiplied)
            img.fill(Qt.transparent if transparent else QColor(background))
            ppm = width_px / (w_mm / 1000.0)
            img.setDotsPerMeterX(int(ppm if width_px is None else dpi / 0.0254))
            img.setDotsPerMeterY(int(dpi / 0.0254))
            qp = QPainter(img)
            qp.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform | QPainter.TextAntialiasing)
            lab.render(qp, QRectF(0, 0, width_px, height_px), rect, Qt.KeepAspectRatio)
            qp.end()
            if not img.save(path):
                raise OSError(f"cannot write {path}")
        elif fmt == "svg":
            from PySide6.QtSvg import QSvgGenerator
            gen = QSvgGenerator()
            gen.setFileName(path)
            res = 96.0
            wpx, hpx = w_mm / 25.4 * res, h_mm / 25.4 * res
            gen.setSize(QSize(int(math.ceil(wpx)), int(math.ceil(hpx))))
            gen.setViewBox(QRectF(0, 0, wpx, hpx))
            gen.setResolution(int(res))
            gen.setTitle(win.scene_model.metadata.get("title", "Optical setup"))
            gen.setDescription("Exported by Optical Laboratory Designer (true scale)")
            qp = QPainter(gen)
            qp.setRenderHints(QPainter.Antialiasing | QPainter.TextAntialiasing)
            lab.render(qp, QRectF(0, 0, wpx, hpx), rect, Qt.KeepAspectRatio)
            qp.end()
        elif fmt == "pdf":
            pdf = QPdfWriter(path)
            pdf.setResolution(int(dpi))
            pdf.setPageLayout(QPageLayout(QPageSize(QSizeF(w_mm, h_mm), QPageSize.Millimeter), QPageLayout.Portrait,
                                          QMarginsF(0, 0, 0, 0)))
            pdf.setTitle(win.scene_model.metadata.get("title", "Optical setup"))
            pdf.setCreator("Optical Laboratory Designer")
            qp = QPainter(pdf)
            qp.setRenderHints(QPainter.Antialiasing | QPainter.TextAntialiasing)
            vp = qp.viewport()
            lab.render(qp, QRectF(vp), rect, Qt.KeepAspectRatio)
            qp.end()
        else:
            raise ValueError(f"unsupported export format {fmt!r}")
    return path


def render_preview(win: "MainWindow", rect: QRectF, box: QSize, dpr: float = 1.0, **opts) -> QImage:
    """Small image of exactly what :func:`export_image` would write for ``rect`` (aspect ratio kept).

    A transparent background is shown on a checkerboard."""
    w_mm, h_mm = max(rect.width(), 1e-6), max(rect.height(), 1e-6)
    k = min(box.width() / w_mm, box.height() / h_mm)
    w, h = max(1, int(w_mm * k * dpr)), max(1, int(h_mm * k * dpr))
    img = QImage(w, h, QImage.Format_ARGB32_Premultiplied)
    img.setDevicePixelRatio(dpr)
    transparent = opts.get("transparent", False)
    qp = QPainter(img)
    if transparent:
        cell = 8
        for yy in range(0, h, cell):
            for xx in range(0, w, cell):
                qp.fillRect(xx, yy, cell, cell, QColor("#ffffff" if (xx // cell + yy // cell) % 2 else "#d9dde2"))
    else:
        img.fill(QColor(opts.get("background", "#ffffff")))
    qp.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform | QPainter.TextAntialiasing)
    with export_scene(win, **opts) as lab:
        lab.render(qp, QRectF(0, 0, w / dpr, h / dpr), rect, Qt.KeepAspectRatio)
    qp.end()
    return img


class ExportDialog(QDialog):
    PRESETS = [("Full HD (1920 px wide)", 1920, None), ("4K (3840 px wide)", 3840, None),
               ("8K (7680 px wide)", 7680, None), ("1:1 at 150 dpi", None, 150), ("1:1 at 300 dpi", None, 300),
               ("1:1 at 600 dpi", None, 600), ("Custom width", -1, None)]
    PREVIEW = QSize(460, 320)

    def __init__(self, win: "MainWindow", region: QRectF | None = None):
        super().__init__(win)
        self.win = win
        self.region = region
        self.setWindowTitle("Export image")
        outer = QHBoxLayout(self)
        outer.setSpacing(14)
        left = QVBoxLayout()
        self.preview = QLabel()
        self.preview.setObjectName("exportPreview")
        self.preview.setAlignment(Qt.AlignCenter)
        self.preview.setFixedSize(self.PREVIEW.width() + 20, self.PREVIEW.height() + 20)
        self.preview.setProperty("role", "card")
        self.preview.setToolTip("Preview of the exported image (same renderer as the export)")
        left.addWidget(self.preview)
        self.size_label = QLabel()
        self.size_label.setProperty("role", "secondary")
        self.size_label.setWordWrap(True)
        left.addWidget(self.size_label)
        left.addStretch(1)
        outer.addLayout(left)
        lay = QVBoxLayout()
        f = QFormLayout()
        self.fmt = QComboBox()
        for k, v in (("png", "PNG (raster)"), ("svg", "SVG (vector, true scale)"), ("pdf", "PDF (vector, true scale)")):
            self.fmt.addItem(v, k)
        f.addRow("Format", self.fmt)
        self.area = QComboBox()
        if region is not None:
            self.area.addItem("Selected region (rectangle)", "region")
        self.area.addItem("Whole setup (components, beams, annotations)", "setup")
        self.area.addItem("Optical table", "table")
        self.area.addItem("Current view", "view")
        if win.selected_ids():
            self.area.addItem("Selected components", "selection")
        f.addRow("Area", self.area)
        self.preset = QComboBox()
        for name, w, d in self.PRESETS:
            self.preset.addItem(name, (w, d))
        self.preset.setCurrentIndex(4)
        f.addRow("Resolution (PNG)", self.preset)
        self.custom_w = QSpinBox()
        self.custom_w.setRange(64, 30000)
        self.custom_w.setValue(2400)
        f.addRow("Custom width [px]", self.custom_w)
        self.dpi = QSpinBox()
        self.dpi.setRange(72, 2400)
        self.dpi.setValue(300)
        f.addRow("PDF resolution [dpi]", self.dpi)
        lay.addLayout(f)
        gb = QGroupBox("Content")
        g = QVBoxLayout(gb)
        self.cb = {}
        for key, label, val in (("transparent", "Transparent background", False), ("table", "Optical table / holes", True),
                                ("rays", "Rays", True), ("gaussian", "Gaussian envelopes", True),
                                ("labels", "Labels and text", True), ("annotations", "Dimensions and constraints", True)):
            c = QCheckBox(label)
            c.setChecked(val)
            c.toggled.connect(self._schedule_preview)
            self.cb[key] = c
            g.addWidget(c)
        lay.addWidget(gb)
        note = QLabel("The exported image uses the light, print-friendly table look regardless of the app theme. "
                      "Exporting never changes the simulation.")
        note.setProperty("role", "tertiary")
        note.setWordWrap(True)
        lay.addWidget(note)
        lay.addStretch(1)
        for w in (self.fmt, self.area, self.preset):
            w.currentIndexChanged.connect(self._update)
        self.area.currentIndexChanged.connect(self._schedule_preview)
        self.custom_w.valueChanged.connect(self._update)
        lay.addWidget(_form_buttons(self, "Export…"))
        outer.addLayout(lay, 1)
        from PySide6.QtCore import QTimer
        self._preview_timer = QTimer(self)
        self._preview_timer.setSingleShot(True)
        self._preview_timer.setInterval(80)
        self._preview_timer.timeout.connect(self.update_preview)
        self._update()
        self.update_preview()

    def rect(self) -> QRectF:
        a = self.area.currentData()
        if a == "region":
            return self.region
        if a == "table":
            return table_rect(self.win)
        if a == "view":
            v = self.win.view
            return v.mapToScene(v.viewport().rect()).boundingRect()
        if a == "selection":
            r = QRectF()
            for cid in self.win.selected_ids():
                r = r.united(self.win.items[cid].sceneBoundingRect())
            return r.adjusted(-10, -10, 10, 10)
        return setup_bounds(self.win)

    def _width(self, r):
        w, d = self.preset.currentData()
        if w == -1:
            return self.custom_w.value(), None
        if w is not None:
            return w, None
        return int(round(r.width() / 25.4 * d)), d

    def _update(self):
        r = self.rect()
        fmt = self.fmt.currentData()
        self.custom_w.setEnabled(fmt == "png" and self.preset.currentData()[0] == -1)
        self.preset.setEnabled(fmt == "png")
        self.dpi.setEnabled(fmt == "pdf")
        if fmt == "png":
            w, _ = self._width(r)
            h = int(round(w * r.height() / max(r.width(), 1e-9)))
            mp = w * h / 1e6
            self.size_label.setText(f"Region {r.width():.1f} × {r.height():.1f} mm → {w} × {h} px ({mp:.1f} MP)")
        else:
            self.size_label.setText(f"Region {r.width():.1f} × {r.height():.1f} mm, exported at true scale "
                                    "(1 mm on the table = 1 mm on the page)")

    def _schedule_preview(self, *_):
        self._preview_timer.start()

    def options(self) -> dict:
        return {k: c.isChecked() for k, c in self.cb.items()}

    def update_preview(self):
        from PySide6.QtGui import QPixmap
        dpr = self.devicePixelRatioF() if hasattr(self, "devicePixelRatioF") else 1.0
        img = render_preview(self.win, self.rect(), self.PREVIEW, dpr, **self.options())
        self.preview.setPixmap(QPixmap.fromImage(img))

    def accept(self):
        fmt = self.fmt.currentData()
        path, _ = QFileDialog.getSaveFileName(self, "Export", f"optical_setup.{fmt}", f"{fmt.upper()} (*.{fmt})")
        if not path:
            return
        if not path.lower().endswith("." + fmt):
            path += "." + fmt
        r = self.rect()
        w, d = self._width(r)
        try:
            export_image(self.win, path, r, width_px=w if fmt == "png" else None,
                         dpi=d or (self.dpi.value() if fmt == "pdf" else 300), **self.options())
        except Exception as exc:
            QMessageBox.critical(self, "Export failed", str(exc))
            return
        self.win.message(f"Exported {path}")
        super().accept()


def export_simulation_data(win: "MainWindow", path: str | None = None) -> str | None:
    res = win.result
    if res is None:
        return None
    if path is None:
        path, _ = QFileDialog.getSaveFileName(win, "Export simulation data", "simulation.csv",
                                              "Ray segments CSV (*.csv);;Analysis summary JSON (*.json)")
        if not path:
            return None
    if path.lower().endswith(".json"):
        from ..model.scene import _json_safe
        out = {"warnings": res.warnings, "cavities": {}, "mode_matching": {}, "detectors": res.detectors,
               "fiber_coupling": res.fiber_coupling}
        for cid, cav in res.cavities.items():
            out["cavities"][cid] = {k: v for k, v in cav.items() if k != "resonator"}
        for cid, mm in res.mode_matching.items():
            out["mode_matching"][cid] = mm

        def conv(o):
            if isinstance(o, complex):
                return {"re": o.real, "im": o.imag}
            if isinstance(o, dict):
                return {k: conv(v) for k, v in o.items()}
            if isinstance(o, (list, tuple)):
                return [conv(v) for v in o]
            return o
        Path(path).write_text(json.dumps(_json_safe(conv(out)), indent=2), encoding="utf-8")
    else:
        with open(path, "w", newline="", encoding="utf-8") as fh:
            wr = csv.writer(fh)
            wr.writerow(["segment", "source", "chief", "x0_m", "y0_m", "x1_m", "y1_m", "length_m", "n", "wavelength_m",
                         "power", "cum_geometric_m", "cum_optical_m", "end_event", "end_component", "w_t_start_m",
                         "w_s_start_m", "gaussian_power"])
            for s in res.trace.segments:
                wt = ws = gaussian_power = ""
                if res.gaussian is not None and s.id in res.gaussian.start:
                    st = res.gaussian.start[s.id]
                    wt, ws = f"{st.wt:.9g}", f"{st.ws:.9g}"
                    gaussian_power = f"{res.gaussian.power_at(s):.9g}"
                wr.writerow([s.id, s.source_id, int(s.chief), f"{s.p0[0]:.9g}", f"{s.p0[1]:.9g}", f"{s.p1[0]:.9g}",
                             f"{s.p1[1]:.9g}", f"{s.length:.9g}", f"{s.n:.6f}", f"{s.wavelength:.6e}", f"{s.power:.6g}",
                             f"{s.cum_geom:.9g}", f"{s.cum_opt:.9g}", s.end_event, s.end_comp or "", wt, ws,
                             gaussian_power])
    win.message(f"Exported {path}")
    return path


# ---------------------------------------------------------------------------
# placement & constraints
# ---------------------------------------------------------------------------

class PlaceRelativeDialog(QDialog):
    def __init__(self, win: "MainWindow", comps):
        super().__init__(win)
        self.win = win
        self.comps = comps
        self.setWindowTitle("Place relative to another component")
        lay = QVBoxLayout(self)
        f = QFormLayout()
        self.ref = QComboBox()
        ids = {c.id for c in comps}
        for c in sorted(win.scene_model.components.values(), key=lambda c: c.name):
            if c.id not in ids:
                self.ref.addItem(c.name, c.id)
        f.addRow("Reference component", self.ref)
        u = win.scene_model.view.units
        self.dist = ValueEdit("length", 0.1, u, 3)
        f.addRow("Distance", self.dist)
        self.along = QRadioButton("Along the outgoing beam of the reference (after its interaction)")
        self.absdir = QRadioButton("In a fixed direction")
        self.along.setChecked(True)
        f.addRow(self.along)
        f.addRow(self.absdir)
        self.angle = ValueEdit("angle", 0.0, decimals=2)
        f.addRow("Direction (fixed) [°]", self.angle)
        self.lateral = ValueEdit("length", 0.0, u, 3, tooltip="Offset perpendicular to the direction (positive = left)")
        f.addRow("Lateral offset", self.lateral)
        self.orient = QCheckBox("Orient transmissive components along the beam")
        self.orient.setChecked(True)
        f.addRow(self.orient)
        self.make_con = QCheckBox("Keep this distance as a locked constraint")
        f.addRow(self.make_con)
        lay.addLayout(f)
        self.note = QLabel("The optical reference point of the (first) selected component is placed; a multi-selection "
                           "moves rigidly.")
        self.note.setWordWrap(True)
        self.note.setStyleSheet("color: gray;")
        lay.addWidget(self.note)
        lay.addWidget(_form_buttons(self, "Place"))

    def accept(self):
        ref_id = self.ref.currentData()
        if not ref_id:
            return
        sc = self.win.scene_model
        p = K.place_relative(sc, ref_id, self.dist._value, self.angle._value if self.absdir.isChecked() else None,
                             along_beam=self.along.isChecked(), lateral=self.lateral._value)
        if p is None:
            QMessageBox.warning(self, "Place", "Reference not found.")
            return
        x, y, ang = p
        first = self.comps[0]
        dx, dy = x - first.x, y - first.y
        mode = "beam" if self.along.isChecked() else "ref"
        dist = self.dist._value

        def fn():
            for c in self.comps:
                c.x += dx
                c.y += dy
                if self.orient.isChecked() and c.ctype.category in ("Lenses", "Beam manipulation & measurement") or \
                        (self.orient.isChecked() and c.type_id in ("hwp", "qwp", "polarizer", "faraday", "isolator")):
                    c.angle = ang
            if self.make_con.isChecked():
                sc.constraints.append(DistanceConstraint(new_id("k"), ref_id, first.id, dist, mode, True))
        self.win.mutate("Place relative", fn)
        super().accept()


class ConstraintDialog(QDialog):
    def __init__(self, win: "MainWindow", a: str, b: str):
        super().__init__(win)
        self.win = win
        self.a, self.b = a, b
        sc = win.scene_model
        ca, cb = sc.get(a), sc.get(b)
        self.setWindowTitle("Distance constraint")
        lay = QVBoxLayout(self)
        lay.addWidget(QLabel(f"<b>{ca.name}</b> → <b>{cb.name}</b> (the second component follows)"))
        f = QFormLayout()
        self.mode = QComboBox()
        self.current = {}
        for k, v in K.MODE_LABELS.items():
            try:
                val = K.measure(sc, a, b, k, win.result)
            except Exception:
                val = None
            self.current[k] = val
            self.mode.addItem(f"{v} — now {win.fmt(val) if val is not None else 'n/a'}", k)
        f.addRow("Distance definition", self.mode)
        self.target = ValueEdit("length", self.current.get("ref") or 0.0, sc.view.units, 4)
        f.addRow("Target distance", self.target)
        self.locked = QCheckBox("Locked (maintained automatically)")
        self.locked.setChecked(True)
        f.addRow(self.locked)
        self.show_dim = QCheckBox("Show as dimension")
        self.show_dim.setChecked(True)
        f.addRow(self.show_dim)
        lay.addLayout(f)
        self.mode.currentIndexChanged.connect(self._mode_changed)
        info = QLabel("Beam/OPL constraints are directional: the second component is moved along the beam arriving at it. "
                      "Conflicting constraints are reported, never silently ignored.")
        info.setWordWrap(True)
        info.setStyleSheet("color: gray;")
        lay.addWidget(info)
        lay.addWidget(_form_buttons(self, "Add constraint"))

    def _mode_changed(self, _i):
        v = self.current.get(self.mode.currentData())
        if v is not None:
            self.target.set_value(v)

    def accept(self):
        mode = self.mode.currentData()
        if mode in ("center", "surface", "opl") and self.locked.isChecked():
            if mode != "opl":
                pass
        k = DistanceConstraint(new_id("k"), self.a, self.b, float(self.target._value), mode, self.locked.isChecked(),
                               self.show_dim.isChecked())
        rep_holder = {}

        def fn():
            self.win.scene_model.constraints.append(k)
            if k.locked:
                rep_holder["rep"] = K.solve(self.win.scene_model, {self.a})
        self.win.mutate("Add constraint", fn)
        rep = rep_holder.get("rep")
        if rep is not None and (rep.conflicts or rep.violations):
            QMessageBox.warning(self, "Constraint conflict",
                                "\n".join(rep.conflicts) or "The constraint could not be satisfied exactly "
                                "(the beam may not reach the second component).")
        super().accept()


# ---------------------------------------------------------------------------
# settings
# ---------------------------------------------------------------------------

class TableDialog(QDialog):
    def __init__(self, win: "MainWindow"):
        super().__init__(win)
        self.win = win
        self.setWindowTitle("Table & workspace settings")
        t = win.scene_model.table
        sn = win.scene_model.snap
        u = win.scene_model.view.units
        lay = QVBoxLayout(self)
        f = QFormLayout()
        self.enabled = QCheckBox("Show optical table")
        self.enabled.setChecked(t.enabled)
        f.addRow(self.enabled)
        self.style = QComboBox()
        for k, v in (("optical_table", "Realistic optical table"), ("breadboard", "Breadboard"), ("grid", "Grid"),
                     ("white", "White background"), ("dark", "Dark background")):
            self.style.addItem(v, k)
        self.style.setCurrentIndex(max(0, self.style.findData(t.style)))
        f.addRow("Style", self.style)
        self.preset = QComboBox()
        self.preset.addItem("Metric: 25 mm, M6", (0.025, 0.006, 0.0125))
        self.preset.addItem("Imperial: 1 inch, 1/4-20", (0.0254, 0.00635, 0.0127))
        self.preset.addItem("Custom", None)
        self.preset.setCurrentIndex(0 if abs(t.hole_spacing - 0.025) < 1e-9 else (1 if abs(t.hole_spacing - 0.0254) < 1e-9 else 2))
        f.addRow("Hole pattern", self.preset)
        self.e = {}
        for key, label in (("hole_spacing", "Hole spacing"), ("hole_diameter", "Hole diameter"),
                           ("first_hole_offset", "First hole offset from edge"), ("width", "Table width"),
                           ("height", "Table depth"), ("origin_x", "Table corner x"), ("origin_y", "Table corner y"),
                           ("major_grid", "Major grid"), ("minor_grid", "Minor grid")):
            self.e[key] = ValueEdit("length", getattr(t, key), u, 3)
            f.addRow(label, self.e[key])
        self.preset.currentIndexChanged.connect(self._preset)
        self.holes = QCheckBox("Show holes")
        self.holes.setChecked(t.show_holes)
        f.addRow(self.holes)
        self.grid = QCheckBox("Show grid")
        self.grid.setChecked(t.show_grid)
        f.addRow(self.grid)
        self.axes = QCheckBox("Show origin axes")
        self.axes.setChecked(t.show_axes)
        f.addRow(self.axes)
        self.opacity = QDoubleSpinBox()
        self.opacity.setRange(0.05, 1.0)
        self.opacity.setSingleStep(0.05)
        self.opacity.setValue(t.hole_opacity)
        f.addRow("Hole opacity", self.opacity)
        self.colors = {"table_color": t.table_color, "background": t.background}
        for key, label in (("table_color", "Table colour"), ("background", "Background colour")):
            b = QPushButton(self.colors[key])
            b.clicked.connect(lambda _=False, k=key, btn=b: self._pick(k, btn))
            f.addRow(label, b)
        self.tol = QDoubleSpinBox()
        self.tol.setRange(2, 60)
        self.tol.setValue(sn.tolerance_px)
        f.addRow("Snap tolerance [px]", self.tol)
        self.angle_step = QDoubleSpinBox()
        self.angle_step.setRange(0.1, 90)
        self.angle_step.setValue(sn.angle_step)
        f.addRow("Rotation step [°]", self.angle_step)
        self.nudge = ValueEdit("length", win.nudge_step, u, 4)
        f.addRow("Arrow-key step", self.nudge)
        self.zoom_sens = QDoubleSpinBox()
        self.zoom_sens.setRange(0.2, 5.0)
        self.zoom_sens.setSingleStep(0.1)
        self.zoom_sens.setValue(math.log(win.view.zoom_sensitivity) / math.log(1.0015))
        f.addRow("Zoom sensitivity", self.zoom_sens)
        lay.addLayout(f)
        lay.addWidget(_form_buttons(self, "Apply"))

    def _preset(self, i):
        d = self.preset.itemData(i)
        if d:
            for key, v in zip(("hole_spacing", "hole_diameter", "first_hole_offset"), d):
                self.e[key].set_value(v)
                self.e[key].setText(f"{v / LENGTH_UNITS[self.e[key].unit]:.3f} {LENGTH_LABELS[self.e[key].unit]}")

    def _pick(self, key, btn):
        c = QColorDialog.getColor(QColor(self.colors[key]), self)
        if c.isValid():
            self.colors[key] = c.name()
            btn.setText(c.name())

    def accept(self):
        sc = self.win.scene_model

        def fn():
            t = sc.table
            t.enabled = self.enabled.isChecked()
            t.style = self.style.currentData()
            for key, e in self.e.items():
                e._commit()
                setattr(t, key, float(e._value))
            t.show_holes = self.holes.isChecked()
            t.show_grid = self.grid.isChecked()
            t.show_axes = self.axes.isChecked()
            t.hole_opacity = self.opacity.value()
            t.table_color = self.colors["table_color"]
            t.background = self.colors["background"]
            sc.snap.tolerance_px = self.tol.value()
            sc.snap.angle_step = self.angle_step.value()
        self.win.mutate("Table settings", fn)
        self.nudge._commit()
        self.win.nudge_step = float(self.nudge._value)
        self.win.view.zoom_sensitivity = 1.0015 ** self.zoom_sens.value()
        self.win.lab.update()
        super().accept()


class SimSettingsDialog(QDialog):
    def __init__(self, win: "MainWindow"):
        super().__init__(win)
        self.win = win
        self.setWindowTitle("Simulation settings")
        s = win.scene_model.sim
        lay = QVBoxLayout(self)
        f = QFormLayout()
        self.maxint = QSpinBox()
        self.maxint.setRange(1, 100000)
        self.maxint.setValue(s.max_interactions)
        f.addRow("Max. interactions per ray", self.maxint)
        self.maxseg = QSpinBox()
        self.maxseg.setRange(10, 1_000_000)
        self.maxseg.setValue(s.max_segments)
        f.addRow("Max. segments in total", self.maxseg)
        self.minp = QDoubleSpinBox()
        self.minp.setDecimals(12)
        self.minp.setRange(0, 0.5)
        self.minp.setValue(s.min_relative_power)
        f.addRow("Stop rays below relative power", self.minp)
        self.width = QDoubleSpinBox()
        self.width.setRange(0.3, 10)
        self.width.setValue(s.beam_width_px)
        f.addRow("Ray line width [px]", self.width)
        self.opacity = QDoubleSpinBox()
        self.opacity.setRange(0.05, 1)
        self.opacity.setSingleStep(0.05)
        self.opacity.setValue(s.beam_opacity)
        f.addRow("Ray opacity", self.opacity)
        self.colors = {"ir_color": s.ir_color, "uv_color": s.uv_color}
        for key, label in (("ir_color", "Infrared false colour (> 750 nm)"), ("uv_color", "Ultraviolet false colour (< 380 nm)")):
            b = QPushButton(self.colors[key])
            b.clicked.connect(lambda _=False, k=key, btn=b: self._pick(k, btn))
            f.addRow(label, b)
        self.rlabels = QCheckBox("Show curvature radii in labels")
        self.rlabels.setChecked(s.show_radius_labels)
        f.addRow(self.rlabels)
        self.physics_options = {}
        for key, label in (
            ("aperture_power_loss", "Apply Gaussian aperture loss to power"),
            ("fiber_angle_loss", "Include in-plane angular mismatch at fibres"),
            ("useful_beams_only", "Idealise trace: remove unused back-reflections from calculations"),
        ):
            option = QCheckBox(label)
            option.setChecked(getattr(s, key))
            self.physics_options[key] = option
            f.addRow(option)
        lay.addLayout(f)
        lay.addWidget(_form_buttons(self, "Apply"))

    def _pick(self, key, btn):
        c = QColorDialog.getColor(QColor(self.colors[key]), self)
        if c.isValid():
            self.colors[key] = c.name()
            btn.setText(c.name())

    def accept(self):
        s = self.win.scene_model.sim
        s.max_interactions = self.maxint.value()
        s.max_segments = self.maxseg.value()
        s.min_relative_power = self.minp.value()
        s.beam_width_px = self.width.value()
        s.beam_opacity = self.opacity.value()
        s.ir_color = self.colors["ir_color"]
        s.uv_color = self.colors["uv_color"]
        s.show_radius_labels = self.rlabels.isChecked()
        for key, option in self.physics_options.items():
            setattr(s, key, option.isChecked())
        self.win.refresh_labels()
        self.win.run_simulation()
        super().accept()


# ---------------------------------------------------------------------------
# background worker
# ---------------------------------------------------------------------------

class Worker(QThread):
    progress = Signal(float, float)
    done = Signal(object)
    failed = Signal(str)

    def __init__(self, fn):
        super().__init__()
        self.fn = fn
        self.cancelled = False

    def run(self):
        try:
            out = self.fn(lambda a, b: self.progress.emit(float(a), float(b)), lambda: self.cancelled)
            self.done.emit(out)
        except O.Cancelled:
            self.failed.emit("cancelled")
        except Exception as exc:  # pragma: no cover - shown to the user
            import traceback
            traceback.print_exc()
            self.failed.emit(str(exc))


def _cavity_combo(win, preset=None) -> QComboBox:
    cb = QComboBox()
    for c in win.scene_model.components.values():
        if c.ctype.is_cavity:
            cb.addItem(c.name, c.id)
    if preset:
        i = cb.findData(preset)
        if i >= 0:
            cb.setCurrentIndex(i)
    return cb


# ---------------------------------------------------------------------------
# optimiser
# ---------------------------------------------------------------------------

KIND_LABELS = {"axial": "move along beam", "x": "move in x", "y": "move in y", "angle": "rotate",
               "param": "focal length"}


class OptimizerDialog(QDialog):
    def __init__(self, win: "MainWindow", cavity_id: str | None = None):
        super().__init__(win)
        self.win = win
        self.setWindowTitle("Optimise mode matching")
        self.resize(900, 640)
        self.result: O.OptResult | None = None
        self.previewing = False
        self.backup = None
        self.worker: Worker | None = None
        lay = QVBoxLayout(self)
        top = QFormLayout()
        self.cav = _cavity_combo(win, cavity_id)
        top.addRow("Target cavity", self.cav)
        lay.addLayout(top)
        if self.cav.count() == 0:
            lay.addWidget(QLabel("The setup contains no cavity. Add a linear / Fabry–Pérot, ring or bow-tie cavity first."))
            bb = QDialogButtonBox(QDialogButtonBox.Close)
            bb.rejected.connect(self.reject)
            lay.addWidget(bb)
            return
        self.table = QTableWidget(0, 6)
        self.table.setHorizontalHeaderLabels(["Component", "Variable", "Lower", "Upper", "Use inventory", "Locked"])
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        lay.addWidget(QLabel("Variables (limits are relative to the current value; lengths in "
                             f"{LENGTH_LABELS[win.scene_model.view.units]}, angles in °, focal lengths absolute):"))
        lay.addWidget(self.table, 1)
        row = QHBoxLayout()
        b = QPushButton("Add selected components")
        b.clicked.connect(self.add_selected)
        row.addWidget(b)
        b = QPushButton("Remove row")
        b.clicked.connect(lambda: self.table.removeRow(self.table.currentRow()))
        row.addWidget(b)
        row.addStretch(1)
        row.addWidget(QLabel("Min. clearance"))
        self.clear = ValueEdit("length", 0.02, win.scene_model.view.units, 3)
        row.addWidget(self.clear)
        self.robust = QCheckBox("Robust (maximise mean η under ±0.5 mm jitter)")
        row.addWidget(self.robust)
        self.iters = QSpinBox()
        self.iters.setRange(5, 1000)
        self.iters.setValue(60)
        row.addWidget(QLabel("iterations"))
        row.addWidget(self.iters)
        lay.addLayout(row)
        inv = ", ".join(f"{f * 1e3:g}" for f in win.scene_model.inventory)
        self.inv = QLineEdit(inv)
        self.inv.setToolTip("Available focal lengths in mm (used for rows with 'Use inventory')")
        r2 = QHBoxLayout()
        r2.addWidget(QLabel("Lens inventory f [mm]:"))
        r2.addWidget(self.inv, 1)
        lay.addLayout(r2)
        r3 = QHBoxLayout()
        self.run_btn = QPushButton("Run optimisation")
        self.run_btn.clicked.connect(self.run)
        self.cancel_btn = QPushButton("Cancel")
        self.cancel_btn.setEnabled(False)
        self.cancel_btn.clicked.connect(self.cancel)
        self.prog = QLabel("")
        r3.addWidget(self.run_btn)
        r3.addWidget(self.cancel_btn)
        r3.addWidget(self.prog, 1)
        lay.addLayout(r3)
        self.out = QTextBrowser()
        lay.addWidget(self.out, 1)
        r4 = QHBoxLayout()
        self.preview_btn = QPushButton("Preview on canvas")
        self.preview_btn.setCheckable(True)
        self.preview_btn.toggled.connect(self.preview)
        self.accept_btn = QPushButton("Accept proposal")
        self.accept_btn.clicked.connect(self.accept_proposal)
        self.reject_btn = QPushButton("Reject / close")
        self.reject_btn.clicked.connect(self.reject)
        for b in (self.preview_btn, self.accept_btn):
            b.setEnabled(False)
        r4.addWidget(self.preview_btn)
        r4.addStretch(1)
        r4.addWidget(self.accept_btn)
        r4.addWidget(self.reject_btn)
        lay.addLayout(r4)
        self.add_selected()

    def add_selected(self):
        for c in self.win.selected_components():
            if c.ctype.is_cavity:
                continue
            self._add_row(c, "axial", -0.05, 0.05)

    def _add_row(self, c, kind, lo, hi):
        r = self.table.rowCount()
        self.table.insertRow(r)
        it = QTableWidgetItem(c.name)
        it.setData(Qt.UserRole, c.id)
        it.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable)
        self.table.setItem(r, 0, it)
        kc = QComboBox()
        for k, v in KIND_LABELS.items():
            if k == "param" and "focal_length" not in c.params:
                continue
            kc.addItem(v, k)
        kc.setCurrentIndex(max(0, kc.findData(kind)))
        self.table.setCellWidget(r, 1, kc)
        u = self.win.scene_model.view.units
        lo_e = ValueEdit("float", lo / LENGTH_UNITS[u])
        hi_e = ValueEdit("float", hi / LENGTH_UNITS[u])
        self.table.setCellWidget(r, 2, lo_e)
        self.table.setCellWidget(r, 3, hi_e)
        inv = QCheckBox()
        self.table.setCellWidget(r, 4, inv)
        lk = QCheckBox()
        lk.setChecked(c.locked)
        self.table.setCellWidget(r, 5, lk)

    def variables(self) -> list[O.OptVariable]:
        u = LENGTH_UNITS[self.win.scene_model.view.units]
        inv = []
        for p in self.inv.text().replace(";", ",").split(","):
            try:
                inv.append(float(p) * 1e-3)
            except ValueError:
                pass
        out = []
        for r in range(self.table.rowCount()):
            cid = self.table.item(r, 0).data(Qt.UserRole)
            kind = self.table.cellWidget(r, 1).currentData()
            lo = float(self.table.cellWidget(r, 2)._value)
            hi = float(self.table.cellWidget(r, 3)._value)
            c = self.win.scene_model.get(cid)
            if kind in ("axial", "x", "y"):
                lo, hi = lo * u, hi * u
                if kind in ("x", "y"):
                    base = c.x if kind == "x" else c.y
                    lo, hi = base + lo, base + hi
            elif kind == "angle":
                lo, hi = c.angle + lo, c.angle + hi
            elif kind == "param":
                f = float(c.p("focal_length"))
                lo, hi = f + lo * u, f + hi * u
            disc = inv if (kind == "param" and self.table.cellWidget(r, 4).isChecked()) else None
            out.append(O.OptVariable(cid, kind, "focal_length" if kind == "param" else None, lo, hi, disc,
                                     self.table.cellWidget(r, 5).isChecked()))
        return out

    def run(self):
        vs = [v for v in self.variables() if not v.locked]
        if not vs:
            QMessageBox.information(self, "Optimise", "Add at least one unlocked variable (select components and "
                                                      "press 'Add selected components').")
            return
        self.clear._commit()
        st = O.OptSettings(self.cav.currentData(), min_clearance=float(self.clear._value), robust=self.robust.isChecked(),
                           maxiter=self.iters.value())
        base = self.backup.clone() if self.previewing and self.backup else self.win.scene_model.clone()
        base.sim.gaussian = True
        self.run_btn.setEnabled(False)
        self.cancel_btn.setEnabled(True)
        self.prog.setText("running…")
        self.worker = Worker(lambda prog, cancel: O.optimise(base, vs, st, prog, cancel))
        self.worker.progress.connect(lambda n, best: self.prog.setText(f"{int(n)} steps, best objective {best:.5f}"))
        self.worker.done.connect(self._done)
        self.worker.failed.connect(self._failed)
        self.worker.start()

    def cancel(self):
        if self.worker:
            self.worker.cancelled = True

    def _failed(self, msg):
        self.run_btn.setEnabled(True)
        self.cancel_btn.setEnabled(False)
        self.prog.setText(f"stopped: {msg}")

    def _done(self, res: O.OptResult):
        self.result = res
        self.run_btn.setEnabled(True)
        self.cancel_btn.setEnabled(False)
        self.prog.setText(f"{res.n_eval} evaluations in {res.elapsed:.1f} s")
        sc = self.win.scene_model
        h = (f"<h3>η: {res.eta0 * 100:.3f} % → <b>{res.eta_best * 100:.3f} %</b></h3>"
             f"<p>{res.message}</p>")
        if res.eta_robust is not None:
            h += f"<p>Mean η under the robustness jitter: {res.eta_robust * 100:.3f} %</p>"
        h += "<table cellspacing=4><tr><th>variable</th><th>current</th><th>proposed</th><th>change</th></tr>"
        for ch in res.changes:
            if ch["kind"] in ("axial",):
                fmt = lambda v: self.win.fmt(v)
            elif ch["kind"] in ("x", "y"):
                fmt = lambda v: self.win.fmt(v)
            elif ch["kind"] == "angle":
                fmt = lambda v: f"{v:.3f}°"
            else:
                fmt = lambda v: self.win.fmt(v)
            h += f"<tr><td>{ch['variable']}</td><td>{fmt(ch['from'])}</td><td>{fmt(ch['to'])}</td><td>{fmt(ch['delta'])}</td></tr>"
        h += "</table>"
        if res.sensitivity:
            h += "<h4>Sensitivity at the optimum</h4><table cellspacing=4><tr><th>variable</th><th>tolerance for −1 %-point η</th></tr>"
            for s in res.sensitivity:
                tol = s["tol_1pct"]
                t = "—" if not math.isfinite(tol) else (f"{tol:.3f}°" if s["kind"] == "angle" else self.win.fmt(tol))
                h += f"<tr><td>{s['variable']}</td><td>{t}</td></tr>"
            h += "</table>"
        if res.ranking:
            h += "<h4>Ranking of inventory combinations</h4><ol>"
            for r in res.ranking[:10]:
                h += f"<li>f = {', '.join(f'{f * 1e3:g} mm' for f in r['combo'])}: η = {r['eta'] * 100:.3f} %</li>"
            h += "</ol>"
        h += ("<p style='color:gray'>The proposal is not applied until you press <b>Accept</b>. "
              "Constraints/clearances are penalties; check the preview for collisions with parts that were not modelled.</p>")
        self.out.setHtml(h)
        self.preview_btn.setEnabled(True)
        self.accept_btn.setEnabled(True)

    def _apply_proposal(self, scene):
        for cid, vals in self.result.proposal.items():
            c = scene.get(cid)
            if c is None:
                continue
            c.x, c.y, c.angle = vals["x"], vals["y"], vals["angle"]
            c.params.update(vals["params"])

    def preview(self, on: bool):
        if self.result is None:
            return
        if on and not self.previewing:
            self.backup = self.win.snapshot()
            self._apply_proposal(self.win.scene_model)
            self.previewing = True
            self.win.full_sync()
            self.win.run_simulation()
            self.win.message("Previewing the optimisation proposal (not applied)", 0)
        elif not on and self.previewing:
            self._restore()

    def _restore(self):
        if self.previewing and self.backup is not None:
            sim, view = self.win.scene_model.sim, self.win.scene_model.view
            self.win.scene_model = self.backup
            self.win.scene_model.sim, self.win.scene_model.view = sim, view
            self.win.full_sync()
            self.win.run_simulation()
            self.win.statusBar().clearMessage()
        self.previewing = False
        self.backup = None

    def accept_proposal(self):
        if self.result is None:
            return
        self._restore()
        self.win.mutate("Accept optimisation proposal", lambda: self._apply_proposal(self.win.scene_model))
        self.win.message(f"Optimisation accepted: η = {self.result.eta_best * 100:.3f} %")
        super().accept()

    def reject(self):
        if self.worker and self.worker.isRunning():
            self.worker.cancelled = True
            self.worker.wait(5000)
        self._restore()
        super().reject()


# ---------------------------------------------------------------------------
# tolerance analysis
# ---------------------------------------------------------------------------

class ToleranceDialog(QDialog):
    def __init__(self, win: "MainWindow"):
        super().__init__(win)
        from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg
        from matplotlib.figure import Figure
        self.win = win
        self.setWindowTitle("Tolerance analysis (mode matching)")
        self.resize(980, 700)
        self.worker = None
        lay = QVBoxLayout(self)
        f = QFormLayout()
        self.cav = _cavity_combo(win)
        f.addRow("Target cavity", self.cav)
        lay.addLayout(f)
        if self.cav.count() == 0:
            lay.addWidget(QLabel("The setup contains no cavity."))
            bb = QDialogButtonBox(QDialogButtonBox.Close)
            bb.rejected.connect(self.reject)
            lay.addWidget(bb)
            return
        u = LENGTH_LABELS[win.scene_model.view.units]
        lay.addWidget(QLabel(f"Tolerances (σ for normal, half width for uniform; lengths in {u}, angles in °, "
                             "focal-length tolerance relative in %):"))
        self.table = QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels(["Component", "Kind", "σ / half width", "Distribution"])
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        lay.addWidget(self.table, 1)
        row = QHBoxLayout()
        b = QPushButton("Add selected components")
        b.clicked.connect(self.add_selected)
        row.addWidget(b)
        b = QPushButton("Remove row")
        b.clicked.connect(lambda: self.table.removeRow(self.table.currentRow()))
        row.addWidget(b)
        row.addStretch(1)
        row.addWidget(QLabel("Samples"))
        self.n = QSpinBox()
        self.n.setRange(10, 100000)
        self.n.setValue(300)
        row.addWidget(self.n)
        row.addWidget(QLabel("Seed"))
        self.seed = QSpinBox()
        self.seed.setRange(0, 10**9)
        self.seed.setValue(3)
        row.addWidget(self.seed)
        lay.addLayout(row)
        self.use_fit = QCheckBox("Include the knife-edge fit uncertainty of the source (correlated w₀ / waist position)")
        meas = win.scene_model.measurements.get("knife_edge") or {}
        self.use_fit.setEnabled(bool(meas.get("source_fit")))
        lay.addWidget(self.use_fit)
        r2 = QHBoxLayout()
        self.run_btn = QPushButton("Run Monte Carlo")
        self.run_btn.clicked.connect(self.run_mc)
        self.sens_btn = QPushButton("Sensitivity table")
        self.sens_btn.clicked.connect(self.run_sens)
        self.sweep_btn = QPushButton("1-D sweep of selected row (±5σ)")
        self.sweep_btn.clicked.connect(self.run_sweep)
        self.cancel_btn = QPushButton("Cancel")
        self.cancel_btn.clicked.connect(lambda: self.worker and setattr(self.worker, "cancelled", True))
        self.prog = QLabel("")
        for w in (self.run_btn, self.sens_btn, self.sweep_btn, self.cancel_btn):
            r2.addWidget(w)
        r2.addWidget(self.prog, 1)
        lay.addLayout(r2)
        sp = QSplitter()
        self.fig = Figure(figsize=(5, 3), layout="constrained")
        self.canvas = FigureCanvasQTAgg(self.fig)
        sp.addWidget(self.canvas)
        self.out = QTextBrowser()
        sp.addWidget(self.out)
        lay.addWidget(sp, 2)
        self.add_selected()

    def add_selected(self):
        for c in self.win.selected_components():
            if c.ctype.is_cavity:
                continue
            for kind, sig in (("axial", 0.5e-3), ("lateral", 0.1e-3), ("angle", 0.05)):
                self._add_row(c, kind, sig)

    def _add_row(self, c, kind, sig):
        r = self.table.rowCount()
        self.table.insertRow(r)
        it = QTableWidgetItem(c.name)
        it.setData(Qt.UserRole, c.id)
        it.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable)
        self.table.setItem(r, 0, it)
        kc = QComboBox()
        for k, v in (("axial", "axial position"), ("lateral", "lateral position"), ("angle", "angle"),
                     ("param", "focal length (relative)")):
            if k == "param" and "focal_length" not in c.params:
                continue
            kc.addItem(v, k)
        kc.setCurrentIndex(max(0, kc.findData(kind)))
        self.table.setCellWidget(r, 1, kc)
        u = LENGTH_UNITS[self.win.scene_model.view.units]
        self.table.setCellWidget(r, 2, ValueEdit("float", sig / u if kind in ("axial", "lateral") else sig))
        dc = QComboBox()
        dc.addItem("normal", "normal")
        dc.addItem("uniform", "uniform")
        self.table.setCellWidget(r, 3, dc)

    def specs(self) -> list[O.ToleranceSpec]:
        u = LENGTH_UNITS[self.win.scene_model.view.units]
        out = []
        for r in range(self.table.rowCount()):
            cid = self.table.item(r, 0).data(Qt.UserRole)
            kind = self.table.cellWidget(r, 1).currentData()
            v = float(self.table.cellWidget(r, 2)._value)
            if kind in ("axial", "lateral"):
                v *= u
            elif kind == "param":
                v *= 0.01
            out.append(O.ToleranceSpec(cid, kind, "focal_length" if kind == "param" else None, v,
                                       self.table.cellWidget(r, 3).currentData(), relative=(kind == "param")))
        return out

    def _start(self, fn, done):
        self.run_btn.setEnabled(False)
        self.prog.setText("running…")
        self.worker = Worker(fn)
        self.worker.progress.connect(lambda a, b: self.prog.setText(f"{int(a)} / {int(b)}"))
        self.worker.done.connect(lambda r: (self.run_btn.setEnabled(True), self.prog.setText("done"), done(r)))
        self.worker.failed.connect(lambda m: (self.run_btn.setEnabled(True), self.prog.setText(f"stopped: {m}")))
        self.worker.start()

    def _base(self):
        b = self.win.scene_model.clone()
        b.sim.gaussian = True
        return b

    def run_mc(self):
        specs = self.specs()
        cav = self.cav.currentData()
        base = self._base()
        sf = None
        if self.use_fit.isChecked():
            sf = self.win.scene_model.measurements.get("knife_edge", {}).get("source_fit")
            if sf:
                sf = {"comp_id": sf["comp_id"], "mean": list(sf["mean"]), "cov": np.array(sf["cov"])}
        n, seed = self.n.value(), self.seed.value()
        self._start(lambda prog, cancel: O.monte_carlo(base, specs, cav, n, seed, cancel, prog, sf), self._mc_done)

    def _mc_done(self, r):
        self.fig.clear()
        ax = self.fig.add_subplot(111)
        ax.hist(r["eta"] * 100, bins=min(60, max(10, r["n"] // 10)), color="#2471a3", alpha=0.85)
        ax.axvline(r["nominal"] * 100, color="#c0392b", label="nominal")
        ax.axvline(r["mean"] * 100, color="#27ae60", ls="--", label="mean")
        ax.set_xlabel("mode-matching efficiency η [%]")
        ax.set_ylabel("count")
        ax.legend(fontsize=8)
        self.canvas.draw_idle()
        self.out.setHtml(f"<h4>Monte Carlo (N = {r['n']}, seed {r['seed']})</h4>"
                         f"<p>nominal η = {r['nominal'] * 100:.3f} %<br>mean = {r['mean'] * 100:.3f} %, "
                         f"std = {r['std'] * 100:.3f} %<br>5 % / 50 % / 95 % percentiles: {r['p05'] * 100:.2f} / "
                         f"{r['p50'] * 100:.2f} / {r['p95'] * 100:.2f} %</p>"
                         "<p style='color:gray'>Perturbations are independent between rows; lateral = perpendicular "
                         "to the beam in the table plane. Only the spatial mode overlap is evaluated.</p>")

    def _vars_for_sens(self):
        vs = []
        for sp in self.specs():
            if sp.kind == "axial":
                vs.append(O.OptVariable(sp.comp_id, "axial", lower=-sp.sigma, upper=sp.sigma))
            elif sp.kind == "angle":
                vs.append(O.OptVariable(sp.comp_id, "angle"))
            elif sp.kind == "param":
                vs.append(O.OptVariable(sp.comp_id, "param", "focal_length", lower=-1, upper=1))
        return vs

    def run_sens(self):
        cav = self.cav.currentData()
        base = self._base()
        vs = self._vars_for_sens()
        if not vs:
            return

        def fn(prog, cancel):
            O.fill_directions(base, vs)
            x = [O.initial_value(base, v) for v in vs]
            return O.sensitivity(base, vs, x, cav)

        def done(rows):
            h = "<h4>Local sensitivity</h4><table cellspacing=4><tr><th>variable</th><th>dη/dx</th><th>tolerance for −1 %-point</th></tr>"
            for s in rows:
                unit = "per °" if s["kind"] == "angle" else "per mm"
                k = 1.0 if s["kind"] == "angle" else 1e-3
                tol = s["tol_1pct"]
                t = "—" if not math.isfinite(tol) else (f"{tol:.4f}°" if s["kind"] == "angle" else self.win.fmt(tol))
                h += f"<tr><td>{s['variable']}</td><td>{s['deta_dx'] * k * 100:.4f} % {unit}</td><td>{t}</td></tr>"
            self.out.setHtml(h + "</table><p style='color:gray'>Lateral tolerances are covered by the Monte Carlo run.</p>")
        self._start(fn, done)

    def run_sweep(self):
        r = self.table.currentRow()
        specs = self.specs()
        if not (0 <= r < len(specs)):
            QMessageBox.information(self, "Sweep", "Select a row first.")
            return
        sp = specs[r]
        cav = self.cav.currentData()
        base = self._base()
        c = base.get(sp.comp_id)
        if sp.kind == "axial":
            v = O.OptVariable(sp.comp_id, "axial")
            vals = np.linspace(-5 * sp.sigma, 5 * sp.sigma, 41)
        elif sp.kind == "lateral":
            # lateral = perpendicular to the component axis
            v = O.OptVariable(sp.comp_id, "x" if abs(c.axis[1]) > abs(c.axis[0]) else "y")
            base0 = c.x if v.kind == "x" else c.y
            vals = base0 + np.linspace(-5 * sp.sigma, 5 * sp.sigma, 41)
        elif sp.kind == "angle":
            v = O.OptVariable(sp.comp_id, "angle")
            vals = c.angle + np.linspace(-5 * sp.sigma, 5 * sp.sigma, 41)
        else:
            v = O.OptVariable(sp.comp_id, "param", "focal_length")
            f0 = float(c.p("focal_length"))
            vals = f0 * (1 + np.linspace(-5 * sp.sigma, 5 * sp.sigma, 41))

        def done(eta):
            self.fig.clear()
            ax = self.fig.add_subplot(111)
            x = vals if sp.kind != "axial" else vals
            ax.plot(x * (1e3 if sp.kind in ("axial", "lateral", "param") else 1), eta * 100, "o-", ms=3)
            ax.set_xlabel({"axial": "axial shift [mm]", "lateral": "position [mm]", "angle": "angle [°]",
                           "param": "focal length [mm]"}[sp.kind])
            ax.set_ylabel("η [%]")
            ax.grid(alpha=0.3)
            self.canvas.draw_idle()
        self._start(lambda prog, cancel: O.sweep_1d(base, v, vals, cav, cancel), done)

    def reject(self):
        if self.worker and self.worker.isRunning():
            self.worker.cancelled = True
            self.worker.wait(5000)
        super().reject()


# ---------------------------------------------------------------------------
# knife-edge measurement import
# ---------------------------------------------------------------------------

class KnifeEdgeDialog(QDialog):
    def __init__(self, win: "MainWindow"):
        super().__init__(win)
        from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg
        from matplotlib.figure import Figure
        from ..integration import knife_edge_adapter as KA
        self.KA = KA
        self.win = win
        self.setWindowTitle("Import knife-edge measurement")
        self.resize(1000, 720)
        self.data = None   # dict z [m], w [m], err [m]
        self.fit = None
        self.worker = None
        lay = QVBoxLayout(self)
        tabs = QTabWidget()
        # --- source of data
        pk = QWidget()
        pl = QFormLayout(pk)
        self.pkg = QLineEdit()
        try:
            self.pkg.setText(str(KA.locate_package()))
            status = "found"
        except Exception as exc:
            status = f"not found ({exc})"
        self.pkg_status = QLabel(f"Reference package: {status}")
        self.pkg_status.setWordWrap(True)
        pl.addRow(self.pkg_status)
        row = QHBoxLayout()
        row.addWidget(self.pkg, 1)
        b = QPushButton("Browse…")
        b.clicked.connect(self._browse)
        row.addWidget(b)
        pl.addRow("Package folder", row)
        b = QPushButton("Run the package's knife-edge fit (its own configuration and data)")
        b.clicked.connect(self.run_package)
        pl.addRow(b)
        note = QLabel("The package is executed read-only through an adapter: its files are never modified. "
                      "Its per-file erf fits and z-combination are used unchanged.")
        note.setWordWrap(True)
        note.setStyleSheet("color: gray;")
        pl.addRow(note)
        tabs.addTab(pk, "Reference package")
        cs = QWidget()
        cl = QVBoxLayout(cs)
        cl.addWidget(QLabel("CSV with columns z, w, w_err (header row optional). Units:"))
        row = QHBoxLayout()
        self.csv_zu = QComboBox()
        self.csv_wu = QComboBox()
        for cb, default in ((self.csv_zu, "mm"), (self.csv_wu, "um")):
            for u in LENGTH_UNITS:
                cb.addItem(LENGTH_LABELS[u], u)
            cb.setCurrentIndex(list(LENGTH_UNITS).index(default))
        row.addWidget(QLabel("z in"))
        row.addWidget(self.csv_zu)
        row.addWidget(QLabel("w and error in"))
        row.addWidget(self.csv_wu)
        b = QPushButton("Load CSV…")
        b.clicked.connect(self.load_csv)
        row.addWidget(b)
        row.addStretch(1)
        cl.addLayout(row)
        cl.addStretch(1)
        tabs.addTab(cs, "CSV file")
        lay.addWidget(tabs)
        # --- fit
        fg = QGroupBox("Caustic fit  w(z) = w₀ √(1 + ((z − z₀)/z_R)²),  z_R = π w₀² / (M² λ)")
        ff = QFormLayout(fg)
        src_wl = 1064e-9
        srcs = [c for c in win.scene_model.components.values() if c.ctype.category == "Light sources"]
        if srcs:
            src_wl = float(srcs[0].p("wavelength", 1064e-9))
        self.wl = ValueEdit("wavelength", src_wl)
        ff.addRow("Wavelength", self.wl)
        self.fit_m2 = QCheckBox("Fit M² (needs data on both sides of the waist / well beyond z_R)")
        ff.addRow(self.fit_m2)
        b = QPushButton("Fit caustic")
        b.clicked.connect(self.do_fit)
        ff.addRow(b)
        lay.addWidget(fg)
        sp = QSplitter()
        self.figure = Figure(figsize=(5, 3), layout="constrained")
        self.canvas = FigureCanvasQTAgg(self.figure)
        sp.addWidget(self.canvas)
        self.out = QTextBrowser()
        sp.addWidget(self.out)
        lay.addWidget(sp, 1)
        self.prog = QLabel("")
        lay.addWidget(self.prog)
        # --- apply
        ag = QGroupBox("Use in the setup")
        af = QFormLayout(ag)
        self.src = QComboBox()
        for c in srcs:
            self.src.addItem(c.name, c.id)
        af.addRow("Source", self.src)
        self.offset = ValueEdit("length", 0.0, win.scene_model.view.units, 3,
                                tooltip="Beam path length from the source output plane to measurement z = 0")
        af.addRow("Path length source → z = 0", self.offset)
        self.sign = QComboBox()
        self.sign.addItem("z increases along the beam", 1.0)
        self.sign.addItem("z decreases along the beam", -1.0)
        af.addRow("Direction", self.sign)
        self.plane = QComboBox()
        for k, v in (("both", "both planes (round beam)"), ("t", "tangential (table plane) only"),
                     ("s", "sagittal (vertical) only")):
            self.plane.addItem(v, k)
        af.addRow("Measured plane", self.plane)
        row = QHBoxLayout()
        b1 = QPushButton("Overlay data in beam plots")
        b1.clicked.connect(lambda: self.apply(False))
        b2 = QPushButton("Set source waist from fit + overlay")
        b2.setToolTip("Valid only if no focusing element lies between the source and the measurement plane")
        b2.clicked.connect(lambda: self.apply(True))
        row.addWidget(b1)
        row.addWidget(b2)
        af.addRow(row)
        lay.addWidget(ag)
        bb = QDialogButtonBox(QDialogButtonBox.Close)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)

    def _browse(self):
        d = QFileDialog.getExistingDirectory(self, "knife_edge_multi_radius_F5_package folder", self.pkg.text())
        if d:
            self.pkg.setText(d)

    def run_package(self):
        KA = self.KA
        try:
            d = KA.locate_package(self.pkg.text() or None)
            cfg = KA.default_config(d)
        except Exception as exc:
            QMessageBox.warning(self, "Package", f"Cannot use the package: {exc}")
            return
        self.prog.setText("running the package fit…")

        def fn(prog, cancel):
            return KA.run_knife_edge(cfg, d, progress=lambda i, n, name: prog(i, n), cancel=cancel)
        self.worker = Worker(fn)
        self.worker.progress.connect(lambda a, b: self.prog.setText(f"file {int(a) + 1} / {int(b)}"))
        self.worker.done.connect(self._pkg_done)
        self.worker.failed.connect(lambda m: self.prog.setText(f"failed: {m}"))
        self.worker.start()

    def _pkg_done(self, res):
        if not res.combined:
            self.prog.setText("no successful fits")
            return
        rows = sorted(res.combined, key=lambda r: r["z_mm"])
        self.data = {"z": np.array([r["z_mm"] for r in rows]) * 1e-3,
                     "w": np.array([r["w_mean_um"] for r in rows]) * 1e-6,
                     "err": np.array([r["w_mean_err_um"] for r in rows]) * 1e-6,
                     "origin": "knife_edge_multi_radius_F5_package (adapter)"}
        txt = f"{len(res.per_file)} files fitted, {len(res.failed)} failed."
        if res.failed:
            txt += " Failed: " + "; ".join(f"{f['file']}: {f['reason']}" for f in res.failed[:5])
        self.prog.setText(txt)
        self._show()

    def load_csv(self):
        path, _ = QFileDialog.getOpenFileName(self, "Measurement CSV", "", "CSV (*.csv *.txt);;All files (*)")
        if not path:
            return
        try:
            zs, ws, es = [], [], []
            with open(path, newline="", encoding="utf-8-sig") as fh:
                for row in csv.reader(fh):
                    if not row or row[0].strip().startswith("#"):
                        continue
                    try:
                        vals = [float(x) for x in row[:3]]
                    except ValueError:
                        continue  # header
                    zs.append(vals[0])
                    ws.append(vals[1])
                    es.append(vals[2] if len(vals) > 2 else math.nan)
            zu = LENGTH_UNITS[self.csv_zu.currentData()]
            wu = LENGTH_UNITS[self.csv_wu.currentData()]
            err = np.array(es) * wu
            if np.isnan(err).any():
                err = None
            self.data = {"z": np.array(zs) * zu, "w": np.array(ws) * wu, "err": err, "origin": os.path.basename(path)}
        except Exception as exc:
            QMessageBox.warning(self, "CSV", str(exc))
            return
        self._show()

    def do_fit(self):
        if self.data is None:
            QMessageBox.information(self, "Fit", "Load data first.")
            return
        from ..physics.beamfit import fit_caustic
        self.wl._commit()
        try:
            self.fit = fit_caustic(self.data["z"], self.data["w"], self.data["err"], float(self.wl._value),
                                   fit_M2=self.fit_m2.isChecked())
        except Exception as exc:
            QMessageBox.warning(self, "Fit", str(exc))
            return
        self._show()

    def _show(self):
        self.figure.clear()
        ax = self.figure.add_subplot(111)
        d = self.data
        if d is None:
            return
        ax.errorbar(d["z"] * 1e3, d["w"] * 1e6, yerr=None if d["err"] is None else d["err"] * 1e6, fmt="o", capsize=3,
                    label="measured")
        h = f"<p>Data: {len(d['z'])} points from {d['origin']}</p>"
        if self.fit is not None:
            F = self.fit
            zz = np.linspace(min(d["z"].min(), F.z0 - 1.5 * F.zR), max(d["z"].max(), F.z0 + 1.5 * F.zR), 300)
            ax.plot(zz * 1e3, F.w(zz) * 1e6, label="fit")
            e = F.errors
            h += (f"<h4>Caustic fit</h4><p>w₀ = {F.w0 * 1e6:.2f} ± {e.get('w0', math.nan) * 1e6:.2f} µm<br>"
                  f"z₀ = {F.z0 * 1e3:.2f} ± {e.get('z0', math.nan) * 1e3:.2f} mm<br>"
                  f"M² = {F.M2:.3f}" + (f" ± {e.get('M2', math.nan):.3f}" if not F.fixed_M2 else " (fixed)") +
                  f"<br>z_R = {F.zR * 1e3:.2f} mm<br>χ²_red = {F.chi2_red:.2f} (ndof {F.ndof})</p>")
            if F.warnings:
                h += "<p style='color:#d35400'>" + "<br>".join(F.warnings) + "</p>"
            h += ("<p style='color:gray'>Uncertainties from the covariance matrix (scaled by √χ²_red if > 1). "
                  "The fit is new functionality of this application; the reference package does not fit a caustic.</p>")
        ax.set_xlabel("z [mm]")
        ax.set_ylabel("w [µm]")
        ax.grid(alpha=0.3)
        ax.legend(fontsize=8)
        self.canvas.draw_idle()
        self.out.setHtml(h)

    def apply(self, set_source: bool):
        if self.data is None or self.src.count() == 0:
            QMessageBox.information(self, "Apply", "Load data and add a Gaussian source first.")
            return
        self.offset._commit()
        cid = self.src.currentData()
        off = float(self.offset._value)
        sgn = float(self.sign.currentData())
        d = self.data
        s = off + sgn * d["z"]
        meas = {"source": cid, "s": s.tolist(), "w": d["w"].tolist(),
                "w_err": (d["err"] if d["err"] is not None else np.zeros_like(d["w"])).tolist(),
                "plane": self.plane.currentData(), "origin": d["origin"]}
        F = self.fit
        if F is not None:
            meas["fit"] = {"w0": F.w0, "z0_s": off + sgn * F.z0, "M2": F.M2, "wavelength": F.wavelength,
                           "errors": dict(F.errors), "chi2_red": F.chi2_red}
            names = list(F.names)
            if "w0" in names and "z0" in names:
                i, j = names.index("w0"), names.index("z0")
                cov = np.array(F.cov)
                sub = [[cov[i, i], sgn * cov[i, j]], [sgn * cov[j, i], cov[j, j]]]
                meas["source_fit"] = {"comp_id": cid, "mean": [F.w0, off + sgn * F.z0], "cov": sub}
        c = self.win.scene_model.get(cid)
        if set_source and F is None:
            QMessageBox.information(self, "Apply", "Fit the caustic first.")
            return
        if set_source and c is not None and "w0" not in c.params:
            QMessageBox.information(self, "Apply", "The selected source has no waist parameters "
                                                   "(use a Gaussian beam source or a laser).")
            return

        def fn():
            self.win.scene_model.measurements["knife_edge"] = meas
            if set_source and c is not None:
                plane = self.plane.currentData()
                wp = off + sgn * F.z0
                if plane in ("both", "t"):
                    c.params["w0"] = F.w0
                    c.params["waist_pos"] = wp
                    c.params["M2"] = F.M2
                if plane in ("both", "s"):
                    if plane == "s":
                        c.params["astigmatic"] = True
                    c.params["w0_s"] = F.w0
                    c.params["waist_pos_s"] = wp
                    c.params["M2_s"] = F.M2
        self.win.mutate("Import knife-edge measurement", fn)
        if not self.win.scene_model.sim.gaussian:
            self.win.a_gauss.setChecked(True)
        self.win.plots.focus_component(cid)
        self.win.message("Measurement attached to the setup")
