"""Collapsible analysis drawer below the canvas.

Collapsed it is a 30 px tab strip.  Clicking a tab expands the drawer to the
remembered height; clicking the active tab again (or the chevron) collapses
it.  The drawer can also be enlarged or detached into its own window.
"""
from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (QButtonGroup, QHBoxLayout, QLabel, QSplitter, QStackedWidget, QToolButton,
                               QVBoxLayout, QWidget)

from . import icons

if TYPE_CHECKING:  # pragma: no cover
    from .main_window import MainWindow

BAR_H = 30


class AnalysisDrawer(QWidget):
    toggled = Signal(bool)
    pageChanged = Signal(str)

    def __init__(self, win: "MainWindow", splitter: QSplitter):
        super().__init__()
        self.win = win
        self.splitter = splitter
        self.pages: dict[str, QWidget] = {}
        self.buttons: dict[str, QToolButton] = {}
        self.titles: dict[str, str] = {}
        self._expanded = False
        self._detached = None
        self.height_pref = int(win.settings.value("drawer_height", 300) or 300)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        self.bar = QWidget()
        self.bar.setProperty("role", "drawerbar")
        self.bar.setFixedHeight(BAR_H)
        self.bar.setAttribute(Qt.WA_StyledBackground, True)
        hb = QHBoxLayout(self.bar)
        hb.setContentsMargins(6, 0, 6, 0)
        hb.setSpacing(0)
        self.tabs = QHBoxLayout()
        self.tabs.setSpacing(0)
        hb.addLayout(self.tabs)
        hb.addStretch(1)
        self.summary = QLabel("")
        self.summary.setProperty("role", "secondary")
        hb.addWidget(self.summary)
        hb.addSpacing(8)
        self.b_big = self._tool("expand", "Enlarge the analysis drawer", self.enlarge)
        self.b_detach = self._tool("detach", "Open the analysis in its own window", self.detach)
        self.b_toggle = self._tool("chevron_up", "Expand / collapse (Ctrl+J)", self.toggle)
        for b in (self.b_big, self.b_detach, self.b_toggle):
            hb.addWidget(b)
        lay.addWidget(self.bar)
        self.stack = QStackedWidget()
        lay.addWidget(self.stack, 1)
        self._group = QButtonGroup(self)
        self._group.setExclusive(True)
        self.stack.hide()
        self.setFixedHeight(BAR_H)
        splitter.splitterMoved.connect(self._remember)

    def _tool(self, icon_name, tip, slot):
        b = QToolButton()
        b.setIcon(icons.icon(icon_name, 16))
        b.setToolTip(tip)
        b.setAutoRaise(True)
        b.clicked.connect(slot)
        b._icon_name = icon_name
        return b

    def restyle(self):
        for b in (self.b_big, self.b_detach, self.b_toggle):
            b.setIcon(icons.icon(b._icon_name, 16))

    # ----- pages -----
    def add_page(self, key: str, title: str, widget: QWidget):
        b = QToolButton()
        b.setText(title.replace("&", "&&"))
        b.setProperty("role", "tab")
        b.setCheckable(True)
        b.clicked.connect(lambda _=False, k=key: self._tab_clicked(k))
        self._group.addButton(b)
        self.tabs.addWidget(b)
        self.pages[key] = widget
        self.buttons[key] = b
        self.titles[key] = title
        self.stack.addWidget(widget)

    def set_title(self, key: str, title: str):
        if key in self.buttons:
            self.buttons[key].setText(title.replace("&", "&&"))

    def current(self) -> str | None:
        w = self.stack.currentWidget()
        for k, p in self.pages.items():
            if p is w:
                return k
        return None

    def _tab_clicked(self, key):
        if self._expanded and self.current() == key:
            self.collapse()
        else:
            self.open(key)

    # ----- state -----
    @property
    def expanded(self) -> bool:
        return self._expanded or self._detached is not None

    def is_open(self, key: str | None = None) -> bool:
        return self.expanded and (key is None or self.current() == key)

    def open(self, key: str | None = None, height: int | None = None):
        if key is not None and key in self.pages:
            self.stack.setCurrentWidget(self.pages[key])
            self.buttons[key].setChecked(True)
            self.pageChanged.emit(key)
        elif self.current() is not None:
            self.buttons[self.current()].setChecked(True)
        if self._detached is not None:
            self._detached.raise_()
            return
        if not self._expanded:
            self._expanded = True
            self.stack.show()
            self.setMinimumHeight(BAR_H + 120)
            self.setMaximumHeight(16777215)
            self.b_toggle.setIcon(icons.icon("chevron_down", 16))
            self.b_toggle._icon_name = "chevron_down"
            self.toggled.emit(True)
        h = height or self.height_pref
        total = sum(self.splitter.sizes()) or self.splitter.height()
        h = max(BAR_H + 120, min(h, total - 160))
        self.splitter.setSizes([max(total - h, 100), h])
        self.win.settings.setValue("drawer_open", True)

    def collapse(self):
        if self._detached is not None:
            return
        if self._expanded:
            self._remember()
        self._expanded = False
        self.stack.hide()
        self.setFixedHeight(BAR_H)
        total = sum(self.splitter.sizes())
        if total > BAR_H:   # give the freed space back to the canvas immediately
            self.splitter.setSizes([total - BAR_H, BAR_H])
        self._group.setExclusive(False)
        for b in self.buttons.values():
            b.setChecked(False)
        self._group.setExclusive(True)
        self.b_toggle.setIcon(icons.icon("chevron_up", 16))
        self.b_toggle._icon_name = "chevron_up"
        self.win.settings.setValue("drawer_open", False)
        self.toggled.emit(False)

    def toggle(self):
        if self._expanded:
            self.collapse()
        else:
            self.open(self.current() or next(iter(self.pages), None))

    def enlarge(self):
        total = sum(self.splitter.sizes()) or self.splitter.height()
        big = int(0.62 * total)
        if self._expanded and abs(self.height() - big) < 20:
            self.open(height=self.height_pref)      # back to the normal size
        else:
            self.open(self.current() or next(iter(self.pages), None), height=big)

    def _remember(self, *_):
        if self._expanded and self.stack.isVisible():
            h = self.height()
            if h > BAR_H + 60:
                self.height_pref = h
                self.win.settings.setValue("drawer_height", h)

    def detach(self):
        from PySide6.QtWidgets import QDialog
        if self._detached is not None:
            self._detached.close()
            return
        key = self.current() or next(iter(self.pages), None)
        self.collapse()
        dlg = QDialog(self.win, Qt.Window)
        dlg.setWindowTitle("Analysis")
        dlg.resize(1000, 520)
        v = QVBoxLayout(dlg)
        v.setContentsMargins(0, 0, 0, 0)
        self.stack.setParent(dlg)
        v.addWidget(self.stack)
        self.stack.show()
        if key:
            self.stack.setCurrentWidget(self.pages[key])
            self.buttons[key].setChecked(True)
        self._detached = dlg
        self.b_detach.setToolTip("Dock the analysis window back into the main window")

        def back(_=None):
            self.stack.setParent(self)
            self.layout().addWidget(self.stack, 1)
            self.stack.hide()
            self._detached = None
            self.b_detach.setToolTip("Open the analysis in its own window")
        dlg.finished.connect(back)
        dlg.show()
