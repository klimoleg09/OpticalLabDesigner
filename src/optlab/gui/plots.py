"""Scientific plots of the Gaussian beam along a selected beam path."""
from __future__ import annotations

import csv
import math
from typing import TYPE_CHECKING

import numpy as np
from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg, NavigationToolbar2QT
from matplotlib.figure import Figure
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QCheckBox, QComboBox, QFileDialog, QHBoxLayout, QLabel, QMessageBox, QPushButton,
                               QVBoxLayout, QWidget)

from ..model.simulation import path_description, sample_path
from ..units import LENGTH_LABELS, LENGTH_UNITS

if TYPE_CHECKING:  # pragma: no cover
    from .main_window import MainWindow


class PlotPanel(QWidget):
    def __init__(self, win: "MainWindow"):
        super().__init__()
        self.win = win
        self.paths: list = []
        self.pinned: list[dict] = []
        self.last: dict | None = None
        lay = QVBoxLayout(self)
        lay.setContentsMargins(4, 4, 4, 4)
        row = QHBoxLayout()
        row.addWidget(QLabel("Beam path"))
        self.path_combo = QComboBox()
        self.path_combo.setMinimumWidth(380)
        self.path_combo.currentIndexChanged.connect(self.redraw)
        row.addWidget(self.path_combo, 1)
        row.addWidget(QLabel("Quantity"))
        self.qty = QComboBox()
        for k, v in (("w", "Beam radius w (1/e²)"), ("d", "Beam diameter 2w"), ("R", "Wavefront radius R"),
                     ("opl", "Optical path length")):
            self.qty.addItem(v, k)
        self.qty.currentIndexChanged.connect(self.redraw)
        row.addWidget(self.qty)
        self.cb_t = QCheckBox("tangential")
        self.cb_t.setChecked(True)
        self.cb_s = QCheckBox("sagittal")
        self.cb_s.setChecked(True)
        self.cb_meas = QCheckBox("measured data")
        self.cb_meas.setChecked(True)
        self.cb_marks = QCheckBox("components")
        self.cb_marks.setChecked(True)
        for cb in (self.cb_t, self.cb_s, self.cb_meas, self.cb_marks):
            cb.toggled.connect(self.redraw)
            row.addWidget(cb)
        lay.addLayout(row)
        row2 = QHBoxLayout()
        b = QPushButton("Pin curve")
        b.setToolTip("Keep the current curve for comparison with later configurations")
        b.clicked.connect(self.pin)
        row2.addWidget(b)
        b = QPushButton("Clear pinned")
        b.clicked.connect(self.clear_pins)
        row2.addWidget(b)
        b = QPushButton("Export CSV…")
        b.clicked.connect(self.export_csv)
        row2.addWidget(b)
        self.info = QLabel("")
        self.info.setStyleSheet("color: gray;")
        row2.addWidget(self.info, 1)
        self.enable_btn = QPushButton("Enable Gaussian propagation")
        self.enable_btn.clicked.connect(lambda: self.win.a_gauss.setChecked(True))
        row2.addWidget(self.enable_btn)
        lay.addLayout(row2)
        self.fig = Figure(figsize=(6, 2.6), dpi=100, layout="constrained")
        self.canvas = FigureCanvasQTAgg(self.fig)
        self.canvas.setMinimumHeight(220)
        self.ax = self.fig.add_subplot(111)
        self.toolbar = NavigationToolbar2QT(self.canvas, self)
        lay.addWidget(self.toolbar)
        lay.addWidget(self.canvas, 1)
        self._focus_comp: str | None = None

    # ------------------------------------------------------------------
    def focus_component(self, cid: str):
        self._focus_comp = cid
        self.win.dock_plots.show()
        self.win.dock_plots.raise_()
        if self.win.result is not None and self.win.result.gaussian is None:
            self.win.a_gauss.setChecked(True)
        self.refresh()

    def refresh(self):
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
        ax = self.ax
        ax.clear()
        res = self.win.result
        dark = self.win.dark
        fg = "#e6e9ec" if dark else "#1d2329"
        self.fig.set_facecolor("#2b2f34" if dark else "white")
        ax.set_facecolor("#22262a" if dark else "white")
        for sp in ax.spines.values():
            sp.set_color(fg)
        ax.tick_params(colors=fg)
        ax.xaxis.label.set_color(fg)
        ax.yaxis.label.set_color(fg)
        self.last = None
        i = self.path_combo.currentIndex()
        if res is None or res.gaussian is None or not (0 <= i < len(self.paths)):
            ax.text(0.5, 0.5, "Enable Gaussian propagation to plot beam radius, wavefront curvature and OPL "
                    "along a beam path." if (res is None or res.gaussian is None) else "No beam path.",
                    ha="center", va="center", transform=ax.transAxes, color=fg, wrap=True)
            self.canvas.draw_idle()
            return
        path = self.paths[i]
        ps = sample_path(res, path, 160)
        if ps is None:
            self.canvas.draw_idle()
            return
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
                ax.plot(x, f * ps.wt / yk, color="#c0392b", lw=1.6, label="tangential (table plane)")
            if self.cb_s.isChecked():
                ax.plot(x, f * ps.ws / yk, color="#2471a3", lw=1.4, ls="--", label="sagittal (vertical)")
            ax.set_ylabel(f"{'2w' if qty == 'd' else 'w'} [{ylab}]")
            for pin in self.pinned:
                if pin["qty"] == qty:
                    ax.plot(pin["x"], pin["y"], color="gray", lw=1.0, ls=":", label=pin["label"])
            if self.cb_meas.isChecked():
                self._plot_measured(ax, path, f, yk, k)
            self.last = {"x": x, "wt": f * ps.wt / yk, "ws": f * ps.ws / yk, "ylab": ylab, "qty": qty}
        elif qty == "R":
            R = ps.Rt / k
            R = np.where(np.abs(R) > 1e6, np.nan, R)
            ax.plot(x, R, color="#8e44ad", lw=1.5, label="R (tangential)")
            ax.axhline(0, color=fg, lw=0.5)
            ax.set_ylabel(f"R [{lab}]")
            lim = np.nanpercentile(np.abs(R), 90) if np.isfinite(R).any() else 1
            ax.set_ylim(-3 * lim, 3 * lim)
            self.last = {"x": x, "R": R, "qty": qty}
        else:
            ax.plot(x, ps.opl / k, color="#16a085", lw=1.5, label="optical path length")
            ax.set_ylabel(f"OPL [{lab}]")
            self.last = {"x": x, "opl": ps.opl / k, "qty": qty}
        if self.cb_marks.isChecked():
            for s0, name, cid in ps.marks:
                ax.axvline(s0 / k, color="gray", lw=0.6, alpha=0.6)
                ax.text(s0 / k, 1.0, " " + name, rotation=90, va="top", ha="left", fontsize=7, color=fg,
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
        ax.grid(True, alpha=0.25)
        ax.legend(loc="best", fontsize=8)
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
        ax.errorbar(z, w, yerr=e, fmt="o", ms=4, color="black" if not self.win.dark else "white",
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
