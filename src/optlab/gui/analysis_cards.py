"""Analysis drawer pages with summary cards: resonators and mode matching.

Every number shown here comes from :class:`optlab.model.simulation.SimResult`
(``res.cavities`` / ``res.mode_matching``).  The envelope plot only re-evaluates
the Gaussian beam radius ``w(z)`` of the two complex beam parameters that the
simulation stored at the input-mirror HR plane; it does not compute anything new.
"""
from __future__ import annotations

import html
import math
from typing import TYPE_CHECKING

import numpy as np
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (QFrame, QHBoxLayout, QLabel, QPushButton, QScrollArea, QSizePolicy, QSplitter,
                               QTextBrowser, QVBoxLayout, QWidget)

from ..physics.gaussian import w_of
from ..units import auto_length
from . import theme

if TYPE_CHECKING:  # pragma: no cover
    from .main_window import MainWindow

INCOMING = "#d1453b"      # same as the tangential curve in the beam plots
CAVITY = "#1f9d55"        # same as the cavity eigenmode on the canvas


def envelope_data(mm: dict, npts: int = 241) -> dict | None:
    """Beam radii of the incoming beam and the cavity eigenmode around the input mirror.

    Returns ``z`` (geometric distance from the HR plane, positive into the cavity)
    and ``w_in_t``, ``w_cav_t``, ``w_in_s``, ``w_cav_s`` arrays, or ``None`` if the
    report lacks the stored q parameters."""
    try:
        q_in = {"t": complex(mm["q_in_t"]), "s": complex(mm["q_in_s"])}
        q_cav = {"t": complex(mm["q_cav_t"]), "s": complex(mm["q_cav_s"])}
    except (KeyError, TypeError, ValueError):
        return None
    n = float(mm.get("n", 1.0))
    w0c = mm["t"]["w0_cav"]
    if not (q_cav["t"].imag > 0 and w0c > 0):
        return None
    wl = math.pi * w0c ** 2 / q_cav["t"].imag          # vacuum wavelength, from w0^2 = lambda Im(q^)/pi
    zr = [n * q.imag for q in (*q_in.values(), *q_cav.values()) if q.imag > 0]
    zw = [abs(n * q.real) for q in (*q_in.values(), *q_cav.values())]
    span = max(1.6 * max(zr, default=1e-3), 1.25 * max(zw, default=0.0), 1e-4)
    z = np.linspace(-span, span, npts)
    out = {"z": z, "wavelength": wl, "n": n}
    for p in ("t", "s"):
        w_in_here = mm[p]["w_in"]
        w_in_tem = float(w_of(q_in[p], wl))
        M2 = (w_in_here / w_in_tem) ** 2 if w_in_tem > 0 else 1.0
        out[f"w_in_{p}"] = w_of(q_in[p] + z / n, wl, M2)
        out[f"w_cav_{p}"] = w_of(q_cav[p] + z / n, wl)
        out[f"waist_in_{p}"] = n * -q_in[p].real
        out[f"waist_cav_{p}"] = n * -q_cav[p].real
    return out


def eta_color(eta: float) -> str:
    t = theme.tokens()
    return t.success if eta >= 0.95 else (t.warning if eta >= 0.8 else t.error)


class ModeEnvelope(QWidget):
    """±w(z) of the incoming beam (solid) and the cavity eigenmode (dashed)."""

    def __init__(self):
        super().__init__()
        self.data: dict | None = None
        self.setMinimumSize(260, 140)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)

    def set_report(self, mm: dict | None):
        self.data = envelope_data(mm) if mm else None
        self.update()

    def paintEvent(self, ev):
        t = theme.tokens()
        qp = QPainter(self)
        qp.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        qp.setPen(QPen(QColor(t.border), 1))
        qp.setBrush(QColor(t.panel))
        qp.drawRoundedRect(r, 6, 6)
        d = self.data
        f = QFont(self.font())
        f.setPointSizeF(max(7.0, f.pointSizeF() - 1))
        qp.setFont(f)
        if d is None:
            qp.setPen(QColor(t.text3))
            qp.drawText(r, Qt.AlignCenter, "No mode-matching result")
            return
        plot = r.adjusted(54, 26, -14, -26)
        z = d["z"]
        wmax = max(float(np.max(d[k])) for k in ("w_in_t", "w_cav_t", "w_in_s", "w_cav_s")) * 1.08
        zmin, zmax = float(z[0]), float(z[-1])

        def X(zz):
            return plot.left() + (zz - zmin) / (zmax - zmin) * plot.width()

        def Y(w):
            return plot.center().y() - w / wmax * plot.height() / 2

        # axes
        qp.setPen(QPen(QColor(t.border), 1))
        qp.drawLine(QPointF(plot.left(), plot.center().y()), QPointF(plot.right(), plot.center().y()))
        qp.setPen(QPen(QColor(t.text3), 1, Qt.DashLine))
        qp.drawLine(QPointF(X(0), plot.top() - 4), QPointF(X(0), plot.bottom() + 4))
        qp.setPen(QColor(t.text2))
        qp.drawText(QRectF(X(0) - 164, plot.top() - 4, 160, 14), Qt.AlignRight | Qt.AlignVCenter,
                    "input mirror (HR)")
        for w in (wmax / 1.08, -wmax / 1.08):
            y = Y(w)
            qp.setPen(QPen(QColor(t.border), 1, Qt.DotLine))
            qp.drawLine(QPointF(plot.left(), y), QPointF(plot.right(), y))
            qp.setPen(QColor(t.text2))
            qp.drawText(QRectF(r.left() + 2, y - 8, 48, 16), Qt.AlignRight | Qt.AlignVCenter,
                        ("±" if w > 0 else "") + auto_length(abs(w)) if w > 0 else "")
        fm = qp.fontMetrics()
        ends = []
        for zz, al in ((zmin, Qt.AlignLeft), (zmax, Qt.AlignRight)):
            txt = ("−" if zz < 0 else "+") + auto_length(abs(zz))
            ends.append(fm.horizontalAdvance(txt))
            qp.drawText(QRectF(X(zz) - (0 if al == Qt.AlignLeft else 120), plot.bottom() + 6, 120, 14),
                        al | Qt.AlignVCenter, txt)
        room = plot.width() - 2 * max(ends) - 16
        for caption in ("z from the HR plane (into the cavity →)", "z (into the cavity →)", "z →"):
            if fm.horizontalAdvance(caption) <= room:
                qp.drawText(QRectF(plot.left(), plot.bottom() + 6, plot.width(), 14),
                            Qt.AlignHCenter | Qt.AlignVCenter, caption)
                break

        def curve(w, color, dashed, alpha, width):
            col = QColor(color)
            col.setAlphaF(alpha)
            pen = QPen(col, width)
            pen.setCapStyle(Qt.FlatCap)
            if dashed:
                pen.setDashPattern([5, 3])
            qp.setPen(pen)
            for sgn in (1, -1):
                path = QPainterPath(QPointF(X(z[0]), Y(sgn * w[0])))
                for zz, ww in zip(z[1:], w[1:]):
                    path.lineTo(X(zz), Y(sgn * ww))
                qp.drawPath(path)

        qp.setBrush(Qt.NoBrush)
        curve(d["w_cav_s"], CAVITY, True, 0.4, 1.2)
        curve(d["w_in_s"], INCOMING, False, 0.4, 1.2)
        curve(d["w_cav_t"], CAVITY, True, 1.0, 1.8)
        curve(d["w_in_t"], INCOMING, False, 1.0, 1.8)
        # waists
        for key, color in (("waist_in_t", INCOMING), ("waist_cav_t", CAVITY)):
            zw = d[key]
            if zmin <= zw <= zmax:
                qp.setPen(QPen(QColor(color), 1))
                qp.drawLine(QPointF(X(zw), plot.center().y() - 4), QPointF(X(zw), plot.center().y() + 4))
        # legend
        lx, ly = r.left() + 10, r.top() + 13
        for label, color, dashed in (("incoming beam", INCOMING, False), ("cavity eigenmode", CAVITY, True)):
            pen = QPen(QColor(color), 1.8)
            if dashed:
                pen.setDashPattern([5, 3])
            qp.setPen(pen)
            qp.drawLine(QPointF(lx, ly), QPointF(lx + 22, ly))
            qp.setPen(QColor(t.text))
            qp.drawText(QPointF(lx + 27, ly + 4), label)
            lx += 34 + qp.fontMetrics().horizontalAdvance(label)
        qp.setPen(QColor(t.text3))
        qp.drawText(QPointF(lx + 4, ly + 4), "bold: tangential · light: sagittal")


class MetricLabel(QLabel):
    def __init__(self, text="", role="secondary"):
        super().__init__(text)
        self.setProperty("role", role)
        self.setTextInteractionFlags(Qt.TextSelectableByMouse)


class CavityCard(QFrame):
    """Summary of one resonator and the mode matching of the beam entering it."""

    def __init__(self, page: "CavityPage", cid: str, cav: dict, mm: dict | None, res):
        super().__init__()
        self.setProperty("role", "card")
        win = page.win
        t = theme.tokens()
        h = QHBoxLayout(self)
        h.setContentsMargins(12, 10, 12, 10)
        h.setSpacing(14)
        col = QVBoxLayout()
        col.setSpacing(3)
        title = QLabel(html.escape(str(cav.get("name", cid))))
        title.setProperty("role", "title")
        col.addWidget(title)
        summ = cav.get("summary")
        if summ is None or not cav.get("stable"):
            msg = MetricLabel(f"<span style='color:{t.error}'><b>Unstable resonator</b></span> – no Gaussian eigenmode"
                              if summ is not None else
                              f"<span style='color:{t.error}'>{html.escape(str(cav.get('error', 'no result')))}</span>")
            msg.setWordWrap(True)
            col.addWidget(msg)
            col.addStretch(1)
            h.addLayout(col)
            h.addStretch(1)
            return
        fsr = summ.get("FSR")
        bits = []
        if fsr:
            bits.append(f"FSR {fsr / 1e6:.2f} MHz")
        if summ.get("finesse"):
            bits.append(f"F = {summ['finesse']:.0f}")
        m = summ["t"].get("m")
        if m is not None:
            bits.append(f"m<sub>t</sub> = {m:.4f}")
        col.addWidget(MetricLabel(" · ".join(bits)))
        if mm:
            cap = MetricLabel("Mode matching (spatial overlap)")
            col.addSpacing(4)
            col.addWidget(cap)
            eta = MetricLabel(f"{mm['eta'] * 100:.2f} %", "metric")
            eta.setStyleSheet(f"color: {eta_color(mm['eta'])};")
            eta.setObjectName("eta")
            col.addWidget(eta)
            col.addWidget(MetricLabel(f"aligned {mm['eta_aligned'] * 100:.2f} % · misalignment ×"
                                      f"{mm['eta_misalignment_factor']:.4f}"))
            col.addWidget(MetricLabel(f"1-D overlap: t {mm['t']['eta_1d'] * 100:.2f} % · s {mm['s']['eta_1d'] * 100:.2f} %"))
            col.addWidget(MetricLabel(f"w<sub>in</sub>/w<sub>cav</sub> (t) = {mm['t']['w_ratio']:.3f} · "
                                      f"Δx {win.fmt(mm['dx'])} · Δθ {mm['dtheta'] * 1e3:.3f} mrad"))
            col.addStretch(1)
            b = QPushButton("Optimise mode matching…")
            b.clicked.connect(lambda: win.optimizer_dialog(cid))
            col.addWidget(b, 0, Qt.AlignLeft)
            h.addLayout(col)
            self.envelope = ModeEnvelope()
            self.envelope.set_report(mm)
            h.addWidget(self.envelope, 1)
            return
        col.addSpacing(4)
        if res.gaussian is None:
            col.addWidget(MetricLabel("Mode matching needs Gaussian propagation of the input beam."))
            b = QPushButton("Enable Gaussian propagation")
            b.setProperty("role", "primary")
            b.clicked.connect(lambda: win.a_gauss.setChecked(True))
            col.addWidget(b, 0, Qt.AlignLeft)
        else:
            col.addWidget(MetricLabel("No beam enters this cavity through its input coupler (from outside)."))
        col.addStretch(1)
        h.addLayout(col)
        h.addStretch(1)


class CavityPage(QWidget):
    """Drawer page: one summary card per resonator above the full detail tables (``browser``)."""

    def __init__(self, win: "MainWindow", browser: QTextBrowser):
        super().__init__()
        self.win = win
        self.browser = browser
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        self.split = QSplitter(Qt.Vertical)
        self.split.setChildrenCollapsible(False)
        self.cards_area = QScrollArea()
        self.cards_area.setWidgetResizable(True)
        self.cards_area.setFrameShape(QFrame.NoFrame)
        self.cards_area.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.split.addWidget(self.cards_area)
        self.split.addWidget(browser)
        self.split.setStretchFactor(0, 0)
        self.split.setStretchFactor(1, 1)
        lay.addWidget(self.split)
        self.cards: list[CavityCard] = []
        self._height_set = False

    def refresh(self, res):
        holder = QWidget()
        h = QHBoxLayout(holder)
        h.setContentsMargins(8, 8, 8, 4)
        h.setSpacing(8)
        self.cards = []
        if res is not None:
            for cid, cav in res.cavities.items():
                card = CavityCard(self, cid, cav, res.mode_matching.get(cid), res)
                card.setMinimumWidth(560 if res.mode_matching.get(cid) else 300)
                self.cards.append(card)
                h.addWidget(card, 1 if res.mode_matching.get(cid) else 0)
        if not self.cards:
            empty = QLabel("No resonator in the setup. Add a Fabry–Pérot, linear, ring or bow-tie cavity from the "
                           "<i>Advanced</i> library section; its eigenmode and the mode matching of the incoming beam "
                           "appear here.")
            empty.setWordWrap(True)
            empty.setProperty("role", "secondary")
            h.addWidget(empty, 1)
        else:
            h.addStretch(0)
        self.cards_area.setWidget(holder)
        self.cards_area.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.browser.setVisible(bool(self.cards))
        if self.cards and not self._height_set:
            self.split.setSizes([210, 200])
            self._height_set = True
        self.cards_area.setMinimumHeight(200 if self.cards else 60)
