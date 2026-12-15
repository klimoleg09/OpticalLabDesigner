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
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFormLayout, QFrame, QHBoxLayout,
                               QLabel, QLineEdit, QPushButton, QToolButton, QVBoxLayout, QWidget)

from . import icons
from .widgets import ValueEdit, fmt_value, parse_value
from ..model.lens_placement import lens_move_plan, traced_lens_routes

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

class LensGapFields(QWidget):
    """Apply two reference-plane gaps in a single undoable translation."""

    def __init__(self, win: MainWindow, routes):
        super().__init__()
        self.win, self.routes = win, []
        self.scene_model = win.scene_model
        self.unit = self.scene_model.view.units
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 4, 0, 0)
        form = QFormLayout()
        layout.addLayout(form)
        self.branch = QComboBox()
        form.addRow("Traced route", self.branch)
        self.before = QLineEdit()
        self.after = QLineEdit()
        form.addRow(f"Previous optic → lens [{self.unit}]", self.before)
        form.addRow(f"Lens → next optic [{self.unit}]", self.after)
        for field in (self.before, self.after):
            field.setToolTip("Distance along the ray between optical reference points. Type units such as mm or in.")
        self.carry = QCheckBox("Move downstream optics together")
        self.carry.setChecked(True)
        layout.addWidget(self.carry)
        self.status = QLabel()
        self.status.setWordWrap(True)
        layout.addWidget(self.status)
        self.apply_button = QPushButton("Apply distances")
        self.apply_button.clicked.connect(self.apply)
        layout.addWidget(self.apply_button)
        self.branch.currentIndexChanged.connect(self.load_route)
        self.carry.toggled.connect(self.describe_tail)
        self.set_routes(routes)

    def set_routes(self, routes):
        if self.routes == routes and self.branch.count():
            if self.routes[self.branch.currentIndex()].gaps(self.scene_model) != self.original:
                self.load_route()
            return
        current = self.route_key(self.routes[self.branch.currentIndex()]) if self.branch.currentIndex() >= 0 else None
        self.routes = routes
        self.branch.blockSignals(True)
        self.branch.clear()
        for i, route in enumerate(routes):
            a, b = (self.scene_model.components[cid].name for cid in (route.previous, route.following))
            self.branch.addItem(f"{a} → {b} ({route.wavelength * 1e9:g} nm)")
            if self.route_key(route) == current:
                self.branch.setCurrentIndex(i)
        self.branch.blockSignals(False)
        for widget in (self.branch, self.before, self.after, self.carry, self.apply_button):
            widget.setEnabled(bool(routes))
        if not routes:
            self.before.clear()
            self.after.clear()
            self.status.setText("Trace a beam through this lens and both neighbours.")
            return
        self.load_route()

    @staticmethod
    def route_key(route):
        return route.source, route.previous, route.following

    def load_route(self):
        route = self.routes[self.branch.currentIndex()]
        self.original = route.gaps(self.scene_model)
        self.initial_text = tuple(fmt_value("length", gap, self.unit, self.scene_model.view.decimals)
                                  for gap in self.original)
        self.before.setText(self.initial_text[0])
        self.after.setText(self.initial_text[1])
        self.describe_tail()

    def describe_tail(self):
        if self.branch.currentIndex() < 0:
            return
        route = self.routes[self.branch.currentIndex()]
        if self.carry.isChecked():
            self.status.setText(f"{len(route.downstream)} downstream optics · previous optic fixed")
        else:
            self.status.setText("Only the lens and its next optic will move.")

    def apply(self):
        if self.branch.currentIndex() < 0:
            return False
        route = self.routes[self.branch.currentIndex()]
        try:
            route = next((r for r in traced_lens_routes(self.scene_model, route.lens)
                          if self.route_key(r) == self.route_key(route)), None)
            if route is None:
                raise ValueError("This route changed. Run the simulation and choose the route again.")
            gaps = [old if edit.text() == initial else parse_value("length", edit.text(), self.unit)
                    for edit, initial, old in zip((self.before, self.after), self.initial_text, self.original)]
            positions = lens_move_plan(self.scene_model, route, *gaps, self.carry.isChecked())
        except ValueError as exc:
            self.status.setText(str(exc))
            return False

        def place():
            for cid, pos in positions.items():
                c = self.scene_model.components[cid]
                c.x, c.y = pos

        if positions:
            def commit():
                place()
                return True
            return bool(self.win.mutate("Set lens gaps", commit))
        return True


class LensGapsDialog(QDialog):
    def __init__(self, win, routes):
        super().__init__(win)
        self.setWindowTitle("Lens spacing and downstream chain")
        layout = QVBoxLayout(self)
        self.gaps = LensGapFields(win, routes)
        self.gaps.apply_button.hide()
        layout.addWidget(self.gaps)
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.button(QDialogButtonBox.Ok).setText("Apply distances")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def accept(self):
        if self.gaps.apply():
            super().accept()
