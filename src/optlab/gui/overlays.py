"""Floating widgets on top of the canvas: navigation controls, empty-state
card.  They are children of the view's viewport and are never part of an
exported image (exports render the scene, not the viewport)."""
from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QMenu, QPushButton, QToolButton, QVBoxLayout, QWidget

from . import icons, theme

if TYPE_CHECKING:  # pragma: no cover
    from .main_window import MainWindow


class NavControls(QFrame):
    """Compact zoom / fit controls (bottom-right corner of the canvas)."""

    def __init__(self, win: "MainWindow", parent: QWidget):
        super().__init__(parent)
        self.win = win
        self.setProperty("role", "overlay")
        self.setAttribute(Qt.WA_StyledBackground, True)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(3, 2, 3, 2)
        lay.setSpacing(1)
        self.btns = {}
        for name, tip, slot in (("zoom_out", "Zoom out (Ctrl+−)", lambda: win.view.zoom_by(0.8)),
                                (None, None, None),
                                ("zoom_in", "Zoom in (Ctrl++)", lambda: win.view.zoom_by(1.25)),
                                ("fit", "Fit setup (F)", win.fit_setup),
                                ("fit_table", "Fit optical table", win.fit_table),
                                ("fit_sel", "Fit selection (Shift+F)", win.zoom_selection),
                                ("prev_view", "Previous view (Backspace)", win.previous_view),
                                ("minimap", "Mini-map", win.toggle_minimap)):
            if name is None:
                self.zoom_btn = QToolButton()
                self.zoom_btn.setToolTip("Zoom level relative to true size on a 96-dpi screen. Click for presets.")
                self.zoom_btn.setMinimumWidth(52)
                self.zoom_btn.clicked.connect(self._zoom_menu)
                lay.addWidget(self.zoom_btn)
                continue
            b = QToolButton()
            b.setIcon(icons.icon(name, 16))
            b.setToolTip(tip)
            b.clicked.connect(slot)
            if name == "minimap":
                b.setCheckable(True)
            lay.addWidget(b)
            self.btns[name] = b
        self.adjustSize()

    def restyle(self):
        for name, b in self.btns.items():
            b.setIcon(icons.icon(name, 16))

    def set_zoom(self, percent: float):
        self.zoom_btn.setText(f"{percent:.3g} %" if percent < 1000 else f"{percent:.0f} %")

    def _zoom_menu(self):
        m = QMenu(self)
        for p in (10, 25, 50, 100, 200, 400, 1000):
            m.addAction(f"{p} % (true size × {p / 100:g})").triggered.connect(
                lambda _=False, p=p: self.win.set_zoom_percent(p))
        m.addSeparator()
        m.addAction("Fit setup").triggered.connect(self.win.fit_setup)
        m.addAction("Fit optical table").triggered.connect(self.win.fit_table)
        m.exec(self.zoom_btn.mapToGlobal(self.zoom_btn.rect().topLeft()))


class EmptyState(QFrame):
    """Unobtrusive first-action hint for an empty project."""

    def __init__(self, win: "MainWindow", parent: QWidget):
        super().__init__(parent)
        self.win = win
        self.setProperty("role", "overlay")
        self.setAttribute(Qt.WA_StyledBackground, True)
        v = QVBoxLayout(self)
        v.setContentsMargins(18, 14, 18, 14)
        v.setSpacing(6)
        t = QLabel("Start an optical setup")
        t.setProperty("role", "title")
        v.addWidget(t)
        s = QLabel("Drag an optical component from the library onto the workspace to begin.\n"
                   "Drop lenses and mirrors onto a beam to align them automatically.")
        s.setProperty("role", "secondary")
        v.addWidget(s)
        row = QHBoxLayout()
        row.setSpacing(6)
        for text, slot in (("Add a laser", lambda: win.insert_entry("type", "laser")),
                           ("Gaussian beam example", lambda: win.open_example("telescope")),
                           ("Cavity mode matching example", lambda: win.open_example("mode_matching")),
                           ("Thorlabs catalogue", lambda: win.show_catalog())):
            b = QPushButton(text)
            if text == "Add a laser":
                b.setProperty("role", "primary")
            b.clicked.connect(slot)
            row.addWidget(b)
        v.addLayout(row)
        more = QPushButton("More examples…")
        more.setProperty("role", "flat")
        more.clicked.connect(self._examples)
        v.addWidget(more, 0, Qt.AlignLeft)
        note = QLabel("Examples open as untitled copies; your own projects are never modified.")
        note.setProperty("role", "tertiary")
        v.addWidget(note)
        self.adjustSize()

    def _examples(self):
        from ..model.examples import EXAMPLES
        m = QMenu(self)
        for key, (title, _fn) in EXAMPLES.items():
            m.addAction(title).triggered.connect(lambda _=False, k=key: self.win.open_example(k))
        m.exec(self.mapToGlobal(self.rect().bottomLeft()))


class ExaggerationBadge(QLabel):
    """'Gaussian envelope ×10' indicator (display-only exaggeration)."""

    def __init__(self, parent: QWidget):
        super().__init__(parent)
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.hide()

    def set_scale(self, scale: float, active: bool):
        t = theme.tokens()
        if active and abs(scale - 1.0) > 1e-9:
            self.setText(f"Gaussian envelope ×{scale:g} (display only)")
            self.setStyleSheet(f"background: rgba(0,0,0,0.55); color: #ffffff; border-radius: 4px; "
                               f"padding: 3px 8px; font-size: 8.5pt;")
            self.adjustSize()
            self.show()
        else:
            self.hide()


class OutdatedBadge(QLabel):
    def __init__(self, parent: QWidget):
        super().__init__(parent)
        self.setText("Results outdated · press F5")
        self.setStyleSheet("background: rgba(80,80,80,0.75); color: #ffffff; border-radius: 4px; "
                           "padding: 3px 8px; font-size: 8.5pt;")
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.adjustSize()
        self.hide()
