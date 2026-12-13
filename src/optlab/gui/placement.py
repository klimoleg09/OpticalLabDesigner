"""Contextual exact-placement bar on the canvas.

Shows, for one component on a traced beam, its distance from the previous
component *along the incoming chief ray*, its lateral offset from that ray and
its angle, and lets the user type exact values (Enter applies, Esc closes).
Moves go through ``MainWindow.mutate`` (one undo step each) and the simulation
then recomputes everything as for any other move.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import TYPE_CHECKING

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QToolButton

from . import icons
from .widgets import ValueEdit

if TYPE_CHECKING:  # pragma: no cover
    from .main_window import MainWindow


@dataclass
class BeamFrame:
    """The incoming chief ray of a component: unit direction ``d`` through ``p0``, from ``prev``."""
    prev: str
    p0: tuple[float, float]
    d: tuple[float, float]


def beam_frame(scene, result, cid: str) -> BeamFrame | None:
    """Incoming chief segment that ends on ``cid`` and starts on another component."""
    if result is None:
        return None
    for s in result.trace.segments:
        if s.chief and s.end_comp == cid and s.start_comp and s.start_comp != cid and scene.get(s.start_comp):
            n = math.hypot(*s.d)
            if n > 0:
                return BeamFrame(s.start_comp, (s.p0[0], s.p0[1]), (s.d[0] / n, s.d[1] / n))
    return None


def frame_values(scene, frame: BeamFrame, cid: str) -> tuple[float, float]:
    """(distance along the beam from the previous component's reference point, lateral offset from the beam).

    Lateral offset is positive to the left of the propagation direction (counter-clockwise)."""
    c, prev = scene.get(cid), scene.get(frame.prev)
    dx, dy = frame.d
    along = (c.x - prev.x) * dx + (c.y - prev.y) * dy
    lateral = dx * (c.y - frame.p0[1]) - dy * (c.x - frame.p0[0])
    return along, lateral


def moved_to(scene, frame: BeamFrame, cid: str, along: float | None = None, lateral: float | None = None):
    """New (x, y) of ``cid`` for a requested along-beam distance and/or lateral offset."""
    c = scene.get(cid)
    a0, l0 = frame_values(scene, frame, cid)
    dx, dy = frame.d
    x, y = c.x, c.y
    if along is not None:
        x += (along - a0) * dx
        y += (along - a0) * dy
    if lateral is not None:
        x += (lateral - l0) * -dy
        y += (lateral - l0) * dx
    return x, y


class PlacementBar(QFrame):
    def __init__(self, win: "MainWindow", parent):
        super().__init__(parent)
        self.win = win
        self.cid: str | None = None
        self.frame: BeamFrame | None = None
        self.setProperty("role", "overlay")
        self.setAttribute(Qt.WA_StyledBackground, True)
        h = QHBoxLayout(self)
        h.setContentsMargins(10, 5, 6, 5)
        h.setSpacing(6)
        self.icon = QLabel()
        h.addWidget(self.icon)
        self.title = QLabel()
        self.title.setProperty("role", "section")
        h.addWidget(self.title)
        self.prev_label = QLabel()
        self.prev_label.setProperty("role", "secondary")
        h.addWidget(self.prev_label)
        unit = win.scene_model.view.units
        dec = win.scene_model.view.decimals
        self.along = ValueEdit("length", 0.0, unit, dec, tooltip="Distance from the previous component's reference "
                               "point, measured along the incoming beam (units may be typed, e.g. 4 in). Enter applies.")
        self.lateral = ValueEdit("length", 0.0, unit, dec, tooltip="Lateral offset of the reference point from the "
                                 "incoming beam (positive = left of the propagation direction). Enter applies.")
        self.angle = ValueEdit("angle", 0.0, decimals=3, tooltip="Component angle, counter-clockwise from +x. "
                               "Enter applies.")
        for w, lab in ((self.along, None), (self.lateral, "lateral"), (self.angle, "angle")):
            if lab:
                l = QLabel(lab)
                l.setProperty("role", "secondary")
                h.addWidget(l)
            w.setFixedWidth(104)
            h.addWidget(w)
        self.along.committed.connect(lambda v: self._move(along=v))
        self.lateral.committed.connect(lambda v: self._move(lateral=v))
        self.angle.committed.connect(self._rotate)
        self.close_btn = QToolButton()
        self.close_btn.setAutoRaise(True)
        self.close_btn.setToolTip("Close (Esc)")
        self.close_btn.clicked.connect(self.close_bar)
        h.addWidget(self.close_btn)
        self.restyle()
        self.hide()

    def restyle(self):
        self.icon.setPixmap(icons.pixmap("place", 16))
        self.close_btn.setIcon(icons.icon("close", 14))

    # ------------------------------------------------------------------ state
    def show_for(self, cid: str) -> bool:
        """Open the bar for ``cid``; returns False if it is not on a traced beam."""
        sc = self.win.scene_model
        frame = beam_frame(sc, self.win.result, cid)
        if frame is None or sc.get(cid) is None:
            self.hide()
            return False
        self.cid, self.frame = cid, frame
        unit, dec = sc.view.units, sc.view.decimals
        for w in (self.along, self.lateral):
            w.unit, w.decimals = unit, dec
        self.sync()
        self.show()
        self.raise_()
        self.win.place_overlays()
        return True

    def sync(self):
        """Refresh the values after a move or a new simulation; hide if the component is gone."""
        if self.cid is None:
            return
        sc = self.win.scene_model
        c = sc.get(self.cid)
        if c is None:
            self.close_bar()
            return
        fr = beam_frame(sc, self.win.result, self.cid)
        if fr is not None:
            self.frame = fr
        if self.frame is None or sc.get(self.frame.prev) is None:
            self.close_bar()
            return
        prev = sc.get(self.frame.prev)
        along, lateral = frame_values(sc, self.frame, self.cid)
        self.title.setText(c.name)
        self.prev_label.setText(f"from {prev.name} along the beam")
        self.along.set_value(along)
        self.lateral.set_value(lateral)
        self.angle.set_value(c.angle)
        self.adjustSize()

    def close_bar(self):
        self.cid, self.frame = None, None
        self.hide()

    # ------------------------------------------------------------------ edits
    def _move(self, along=None, lateral=None):
        sc = self.win.scene_model
        c = sc.get(self.cid) if self.cid else None
        if c is None or self.frame is None:
            return
        if c.locked:
            self.win.message(f"{c.name} is locked - unlock it to move it", 5000)
            self.sync()
            return
        x, y = moved_to(sc, self.frame, self.cid, along, lateral)

        def fn():
            c.x, c.y = x, y
        self.win.mutate(f"Place {c.name}", fn)
        self.sync()

    def _rotate(self, v):
        if self.cid:
            self.win.set_component_attr(self.cid, "angle", ((v + 180) % 360) - 180, "Rotate")
            self.sync()

    # ------------------------------------------------------------------ keyboard
    def keyPressEvent(self, ev):
        if ev.key() == Qt.Key_Escape:
            self.close_bar()
            self.win.view.setFocus()
            return
        super().keyPressEvent(ev)

    def focusNextPrevChild(self, nxt: bool) -> bool:
        """Tab cycles through the three fields (the canvas uses Tab for canvas-only mode)."""
        fields = [self.along, self.lateral, self.angle]
        cur = self.focusWidget()
        i = fields.index(cur) if cur in fields else -1
        fields[(i + (1 if nxt else -1)) % len(fields)].setFocus(Qt.TabFocusReason)
        fields[(i + (1 if nxt else -1)) % len(fields)].selectAll()
        return True
