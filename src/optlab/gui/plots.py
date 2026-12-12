"""Scientific plots of the Gaussian beam along a selected beam path."""
from __future__ import annotations

import csv
import math
from typing import TYPE_CHECKING

import numpy as np
from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg, NavigationToolbar2QT
from matplotlib.figure import Figure
from PySide6.QtCore import QSize, Qt
from PySide6.QtWidgets import (QCheckBox, QComboBox, QFileDialog, QGridLayout, QHBoxLayout, QLabel, QMessageBox,
                               QPushButton, QSizePolicy, QStackedWidget, QToolButton, QVBoxLayout, QWidget)

from ..model.simulation import path_description, sample_path
from ..units import LENGTH_LABELS, LENGTH_UNITS

if TYPE_CHECKING:  # pragma: no cover
    from .main_window import MainWindow


class PlotPanel(QWidget):
    """Beam plots in the analysis drawer: a compact control column and a themed figure.

    Hovering the curve shows the value and marks the corresponding point of the
    beam path on the canvas (display only)."""

    def __init__(self, win: "MainWindow"):
        super().__init__()
        self.win = win
        self.paths: list = []
        self.pinned: list[dict] = []
        self.last: dict | None = None
        self._ps = None
        self._path = None
        outer = QHBoxLayout(self)
        outer.setContentsMargins(8, 6, 8, 6)
        outer.setSpacing(10)
        # ---- controls
        ctl = QWidget()
        ctl.setFixedWidth(236)
        cl = QVBoxLayout(ctl)
        cl.setContentsMargins(0, 0, 0, 0)
        cl.setSpacing(4)
        lab = QLabel("Beam path")
        lab.setProperty("role", "secondary")
        cl.addWidget(lab)
        self.path_combo = QComboBox()
        self.path_combo.setMinimumWidth(120)
        self.path_combo.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.path_combo.setMinimumContentsLength(14)
        self.path_combo.currentIndexChanged.connect(self.redraw)
        cl.addWidget(self.path_combo)
        lab = QLabel("Quantity")
        lab.setProperty("role", "secondary")
        cl.addWidget(lab)
        self.qty = QComboBox()
        for k, v in (("w", "Beam radius w (1/e²)"), ("d", "Beam diameter 2w"), ("R", "Wavefront radius R"),
                     ("opl", "Optical path length")):
            self.qty.addItem(v, k)
        self.qty.currentIndexChanged.connect(self.redraw)
        cl.addWidget(self.qty)
        grid = QGridLayout()
        grid.setContentsMargins(0, 4, 0, 0)
        grid.setHorizontalSpacing(8)
        grid.setVerticalSpacing(2)
        self.cb_t = QCheckBox("Tangential")
        self.cb_s = QCheckBox("Sagittal")
        self.cb_meas = QCheckBox("Measured")
        self.cb_marks = QCheckBox("Components")
        self.cb_t.setToolTip("Table plane (x-z)")
        self.cb_s.setToolTip("Vertical plane (y-z)")
        self.cb_meas.setToolTip("Knife-edge measurements and caustic fit, if loaded")
        for i, cb in enumerate((self.cb_t, self.cb_s, self.cb_meas, self.cb_marks)):
            cb.setChecked(True)
            cb.toggled.connect(self.redraw)
            grid.addWidget(cb, i // 2, i % 2)
        cl.addLayout(grid)
        row = QHBoxLayout()
        row.setSpacing(2)
        row.setContentsMargins(0, 4, 0, 0)
        self.tool_btns = {}
        for key, ic, tip, fn in (("pin", "plus", "Pin the current curve for comparison", self.pin),
                                 ("clear", "close", "Clear pinned curves", self.clear_pins),
                                 ("csv", "export", "Export the plotted data as CSV", self.export_csv),
                                 ("png", "save", "Save the figure as an image", self._save_figure),
                                 ("home", "fit", "Reset the plot axes", self._home),
                                 ("zoom", "zoom_in", "Zoom a rectangle of the plot", self._zoom_mode),
                                 ("pan", "pan", "Pan the plot", self._pan_mode)):
            b = QToolButton()
            b.setIconSize(QSize(16, 16))
            b.setToolTip(tip)
            b.setAutoRaise(True)
            b.setCheckable(key in ("zoom", "pan"))
            b.clicked.connect(fn)
            b.setProperty("icon_name", ic)
            row.addWidget(b)
            self.tool_btns[key] = b
        row.addStretch(1)
        cl.addLayout(row)
        self.info = QLabel("")
        self.info.setProperty("role", "secondary")
        self.info.setWordWrap(True)
        cl.addWidget(self.info)
        self.readout = QLabel("")
        self.readout.setProperty("role", "metric")
        self.readout.setWordWrap(True)
        cl.addWidget(self.readout)
        cl.addStretch(1)
        outer.addWidget(ctl)
        # ---- figure / empty state
        self.stack = QStackedWidget()
        self.fig = Figure(figsize=(6, 2.4), dpi=100, layout="constrained")
        self.canvas = FigureCanvasQTAgg(self.fig)
        self.canvas.setMinimumSize(120, 120)
        self.canvas.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.ax = self.fig.add_subplot(111)
        self.toolbar = NavigationToolbar2QT(self.canvas, self)   # used for its actions only
        self.toolbar.hide()
        self.stack.addWidget(self.canvas)
        empty = QWidget()
        el = QVBoxLayout(empty)
        el.addStretch(1)
        self.empty_title = QLabel("Gaussian propagation is off")
        self.empty_title.setProperty("role", "title")
        self.empty_title.setAlignment(Qt.AlignCenter)
        el.addWidget(self.empty_title)
        self.empty_text = QLabel("Enable it to plot the beam radius, wavefront curvature and optical path length "
                                 "along any beam path. Hover a curve to locate the point on the canvas.")
        self.empty_text.setProperty("role", "secondary")
        self.empty_text.setAlignment(Qt.AlignCenter)
        self.empty_text.setWordWrap(True)
        self.empty_text.setMinimumWidth(200)
        el.addWidget(self.empty_text)
        self.enable_btn = QPushButton("Enable Gaussian propagation")
        self.enable_btn.setProperty("role", "primary")
        self.enable_btn.clicked.connect(lambda: self.win.a_gauss.setChecked(True))
        h = QHBoxLayout()
        h.addStretch(1)
        h.addWidget(self.enable_btn)
        h.addStretch(1)
        el.addLayout(h)
        el.addStretch(1)
        self.stack.addWidget(empty)
        outer.addWidget(self.stack, 1)
        self._focus_comp: str | None = None
        self.canvas.mpl_connect("motion_notify_event", self._on_motion)
        self.canvas.mpl_connect("axes_leave_event", lambda ev: self._clear_marker())
        self.canvas.mpl_connect("figure_leave_event", lambda ev: self._clear_marker())
        self.restyle()

    # ------------------------------------------------------------------ appearance / tools
    def restyle(self):
        from . import icons
        for b in self.tool_btns.values():
            b.setIcon(icons.icon(b.property("icon_name"), 16))

    def _home(self):
        self.toolbar.home()

    def _zoom_mode(self):
        self.toolbar.zoom()
        self.tool_btns["pan"].setChecked(False)

    def _pan_mode(self):
        self.toolbar.pan()
        self.tool_btns["zoom"].setChecked(False)

    def _save_figure(self):
        path, _ = QFileDialog.getSaveFileName(self, "Save plot", "beam_plot.png", "PNG (*.png);;SVG (*.svg);;PDF (*.pdf)")
        if path:
            self.fig.savefig(path, dpi=200)
            self.win.message(f"Saved {path}")

    def _clear_marker(self):
        if self.win.plot_marker is not None:
            self.win.plot_marker = None
            self.win.view.viewport().update()
        self.readout.setText("")

    def _on_motion(self, ev):
        if ev.inaxes is not self.ax or ev.xdata is None or not self.last or self._path is None:
            self._clear_marker()
            return
        x = np.asarray(self.last["x"])
        if x.size == 0:
            return
        i = int(np.clip(np.searchsorted(x, ev.xdata), 0, x.size - 1))
        u, k, lab = self._unit()
        s = float(x[i]) * k
        parts = [f"s = {x[i]:.4g} {lab}"]
        if "wt" in self.last:
            yl = self.last["ylab"]
            parts.append(f"{'2w' if self.last['qty'] == 'd' else 'w'}ₜ = {self.last['wt'][i]:.4g} {yl}")
            parts.append(f"{'2w' if self.last['qty'] == 'd' else 'w'}ₛ = {self.last['ws'][i]:.4g} {yl}")
        elif "R" in self.last:
            r = self.last["R"][i]
            parts.append(f"R = {r:.4g} {lab}" if np.isfinite(r) else "R = ∞ (flat wavefront)")
        elif "opl" in self.last:
            parts.append(f"OPL = {self.last['opl'][i]:.6g} {lab}")
        self.readout.setText("\n".join(parts))
        pt = self._point_at(s)
        if pt is not None:
            self.win.plot_marker = (pt, parts[1] if len(parts) > 1 else parts[0])
            self.win.view.viewport().update()

    def _point_at(self, s: float):
        for seg in self._path or []:
            if seg.cum_geom - 1e-12 <= s <= seg.cum_geom + seg.length + 1e-12 or seg is self._path[-1]:
                t = min(max(s - seg.cum_geom, 0.0), seg.length)
                return (seg.p0[0] + seg.d[0] * t, seg.p0[1] + seg.d[1] * t)
        return None

    # ------------------------------------------------------------------
    def focus_component(self, cid: str):
        self._focus_comp = cid
        if self.win.result is not None and self.win.result.gaussian is None:
            self.win.a_gauss.setChecked(True)
        self.win.drawer.open("plots")
        self.refresh()

    _dirty = True

    def mark_dirty(self):
        """The simulation changed while the plots were hidden: refresh when they are shown."""
        self._dirty = True

    def refresh_if_dirty(self):
        if self._dirty:
            self.refresh()

    def refresh(self):
        self._dirty = False
        res = self.win.result
        self.enable_btn.setVisible(res is None or res.gaussian is None)
        prev = self.path_combo.currentText()
        self.path_combo.blockSignals(True)
        self.path_combo.clear()
        self.paths = []
        if res is not None and res.gaussian is not None:
            for sid in res.trace.roots:
                for p in res.trace.leaf_paths(sid):
                    p = [s for s in p if s.chief]
                    if p:
                        self.paths.append(p)
            self.paths.sort(key=lambda p: (-p[-1].power, -len(p)))
            for p in self.paths[:60]:
                self.path_combo.addItem(path_description(res, p))
                self.path_combo.setItemData(self.path_combo.count() - 1, path_description(res, p), Qt.ToolTipRole)
        idx = 0
        if self._focus_comp:
            for i, p in enumerate(self.paths[:60]):
                if any(s.end_comp == self._focus_comp for s in p):
                    idx = i
                    break
            self._focus_comp = None
        elif prev:
            j = self.path_combo.findText(prev)
            idx = j if j >= 0 else 0
        self.path_combo.setCurrentIndex(idx)
        self.path_combo.blockSignals(False)
        self.redraw()

    def _unit(self):
        u = self.win.scene_model.view.units
        return u, LENGTH_UNITS[u], LENGTH_LABELS[u]

    def redraw(self):
        from . import theme
        ax = self.ax
        ax.clear()
        res = self.win.result
        t = theme.tokens()
        dark = t.dark
        fg, fg2, grid = t.text, t.text2, t.border
        self.fig.set_facecolor(t.panel)
        ax.set_facecolor(t.surface)
        for name, sp in ax.spines.items():
            sp.set_color(t.border_strong)
            sp.set_visible(name in ("left", "bottom"))
        ax.tick_params(colors=fg2, labelsize=8, length=3)
        ax.xaxis.label.set_color(fg2)
        ax.yaxis.label.set_color(fg2)
        ax.xaxis.label.set_size(8.5)
        ax.yaxis.label.set_size(8.5)
        self.last = None
        self._path = None
        self._clear_marker()
        i = self.path_combo.currentIndex()
        if res is None or res.gaussian is None or not (0 <= i < len(self.paths)):
            if res is None or res.gaussian is None:
                self.empty_title.setText("Gaussian propagation is off")
                self.enable_btn.show()
            else:
                self.empty_title.setText("No beam path to plot")
                self.enable_btn.hide()
            self.stack.setCurrentIndex(1)
            self.info.setText("")
            return
        self.stack.setCurrentIndex(0)
        path = self.paths[i]
        ps = sample_path(res, path, 160)
        if ps is None:
            self.canvas.draw_idle()
            return
        self._path = path
        u, k, lab = self._unit()
        qty = self.qty.currentData()
        x = ps.s / k
        wl = path[0].wavelength
        if qty in ("w", "d"):
            f = 2.0 if qty == "d" else 1.0
            yk, ylab = 1e-6, "µm"
            if np.nanmax(ps.wt) > 2e-3:
                yk, ylab = 1e-3, "mm"
            if self.cb_t.isChecked():
                ax.plot(x, f * ps.wt / yk, color="#d1453b", lw=1.7, label="tangential (table plane)")
            if self.cb_s.isChecked():
                ax.plot(x, f * ps.ws / yk, color="#2879bd", lw=1.4, ls=(0, (5, 3)), label="sagittal (vertical)")
            ax.set_ylabel(f"{'2w' if qty == 'd' else 'w'} [{ylab}]")
            for pin in self.pinned:
                if pin["qty"] == qty:
                    ax.plot(pin["x"], pin["y"], color=fg2, lw=1.0, ls=":", label=pin["label"])
            if self.cb_meas.isChecked():
                self._plot_measured(ax, path, f, yk, k)
            self.last = {"x": x, "wt": f * ps.wt / yk, "ws": f * ps.ws / yk, "ylab": ylab, "qty": qty}
        elif qty == "R":
            R = ps.Rt / k
            R = np.where(np.abs(R) > 1e6, np.nan, R)
            ax.plot(x, R, color="#7d4bb3", lw=1.6, label="R (tangential)")
            ax.axhline(0, color=fg2, lw=0.6)
            ax.set_ylabel(f"R [{lab}]")
            lim = np.nanpercentile(np.abs(R), 90) if np.isfinite(R).any() else 1
            ax.set_ylim(-3 * lim, 3 * lim)
            self.last = {"x": x, "R": R, "qty": qty}
        else:
            ax.plot(x, ps.opl / k, color="#1f8a70", lw=1.6, label="optical path length")
            ax.set_ylabel(f"OPL [{lab}]")
            self.last = {"x": x, "opl": ps.opl / k, "qty": qty}
        if self.cb_marks.isChecked():
            for s0, name, cid in ps.marks:
                ax.axvline(s0 / k, color=fg2, lw=0.6, alpha=0.45, ls=(0, (2, 2)))
                ax.text(s0 / k, 0.98, " " + name, rotation=90, va="top", ha="left", fontsize=7, color=fg2,
                        transform=ax.get_xaxis_transform())
        if path[-1].end_comp is None and len(path) > 1:
            # the last segment escapes to "infinity": show only a sensible part of it
            s_last = path[-1].cum_geom
            ax.set_xlim(0, (s_last + max(0.15, 0.3 * s_last)) / k)
            if qty in ("w", "d"):
                vis = ps.s <= s_last + max(0.15, 0.3 * s_last)
                top = np.nanmax(np.concatenate([ps.wt[vis], ps.ws[vis]])) * (2.0 if qty == "d" else 1.0) / yk
                ax.set_ylim(0, 1.1 * top)
        ax.set_xlabel(f"geometric path from source [{lab}]")
        ax.grid(True, color=grid, lw=0.6, alpha=0.8)
        ax.set_axisbelow(True)
        leg = ax.legend(loc="best", fontsize=8, frameon=True, framealpha=0.85)
        leg.get_frame().set_facecolor(t.surface)
        leg.get_frame().set_edgecolor(t.border)
        for txt in leg.get_texts():
            txt.set_color(fg)
        self.info.setText(f"λ = {wl * 1e9:.1f} nm · end power {path[-1].power:.3g}")
        self.canvas.draw_idle()

    def _plot_measured(self, ax, path, f, yk, k):
        meas = self.win.scene_model.measurements.get("knife_edge")
        if not meas:
            return
        if meas.get("source") != path[0].source_id:
            return
        z = np.array(meas["s"]) / k
        w = np.array(meas["w"]) * f / yk
        e = np.array(meas["w_err"]) * f / yk
        ax.errorbar(z, w, yerr=e, fmt="o", ms=4, color="#24303c" if not self.win.dark else "#e6edf3",
                    label=f"knife-edge data ({meas.get('plane', 'both')})", capsize=2)
        fit = meas.get("fit")
        if fit:
            from ..physics.beamfit import caustic
            zz = np.linspace(min(meas["s"]), max(meas["s"]), 200)
            ax.plot(zz / k, caustic(zz, fit["w0"], fit["z0_s"], fit["M2"], fit["wavelength"]) * f / yk,
                    color="#27ae60", lw=1.0, label="caustic fit")

    def pin(self):
        if not self.last or "wt" not in self.last:
            return
        n = len(self.pinned) + 1
        self.pinned.append({"x": self.last["x"], "y": self.last["wt"], "qty": self.last["qty"], "label": f"pinned #{n} (t)"})
        self.redraw()

    def clear_pins(self):
        self.pinned = []
        self.redraw()

    def export_csv(self):
        if not self.last:
            QMessageBox.information(self, "Export", "Nothing to export.")
            return
        path, _ = QFileDialog.getSaveFileName(self, "Export plot data", "beam_profile.csv", "CSV (*.csv)")
        if not path:
            return
        u, k, lab = self._unit()
        with open(path, "w", newline="", encoding="utf-8") as fh:
            wr = csv.writer(fh)
            wr.writerow([f"# path: {self.path_combo.currentText()}"])
            keys = [kk for kk in ("wt", "ws", "R", "opl") if kk in self.last]
            unit_y = self.last.get("ylab", lab)
            wr.writerow([f"s_{lab}"] + [f"{kk}_{unit_y if kk in ('wt', 'ws') else lab}" for kk in keys])
            for row in zip(self.last["x"], *[self.last[kk] for kk in keys]):
                wr.writerow([f"{v:.9g}" for v in row])
        self.win.message(f"Exported {path}")
