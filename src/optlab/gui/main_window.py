"""Main window: the controller between the scene model, the canvas, the
panels and the simulation.

Undo/redo uses whole-scene snapshots (deep copies of the model).  Scenes of a
few hundred components copy in well under a millisecond per component, which
keeps the editing code simple and every operation reliably undoable.
"""
from __future__ import annotations

import json
import math
import os
import time
import traceback
from pathlib import Path

from PySide6.QtCore import QPointF, QRectF, QSettings, QStandardPaths, Qt, QTimer
from PySide6.QtGui import (QAction, QActionGroup, QColor, QIcon, QKeySequence, QPainter, QPalette, QPixmap,
                           QUndoCommand, QUndoStack)
from PySide6.QtWidgets import (QApplication, QComboBox, QDockWidget, QDoubleSpinBox, QFileDialog, QInputDialog,
                               QLabel, QMainWindow, QMenu, QMessageBox, QStyle, QTabWidget, QToolBar, QWidget)

from .. import APP_NAME, __version__
from ..model import constraints as K
from ..model import project_io
from ..model.component import CATEGORIES, REGISTRY, Component, make_component, new_id
from ..model.scene import Dimension, DistanceConstraint, Scene, TextAnnotation
from ..model.simulation import SimResult, beam_distance, simulate
from ..units import LENGTH_LABELS, LENGTH_UNITS, fmt_length
from .canvas import (MIME_COMPONENT, ComponentItem, DimensionItem, LabelItem, LabScene, LabView, Minimap,
                     RaysItem, RotationHandle, TextItem, Z_TEXT, to_scene, to_world)
from .render_sim import gaussian_batches, ray_batches
from .symbols import MM

CLIP_MIME = "application/x-optlab-components"
TRANSMISSIVE_CATEGORIES = ("Lenses", "Beam manipulation & measurement")
FILE_FILTER = "Optical Lab project (*.olab *.json);;All files (*)"


def app_data_dir() -> Path:
    """Settings, autosave and crash-recovery folder (``OPTLAB_DATA_DIR`` overrides, e.g. for tests)."""
    base = os.environ.get("OPTLAB_DATA_DIR") or QStandardPaths.writableLocation(QStandardPaths.AppLocalDataLocation)
    if not base:
        base = os.path.join(os.path.expanduser("~"), ".optlab")
    p = Path(base)
    p.mkdir(parents=True, exist_ok=True)
    return p


class SnapshotCommand(QUndoCommand):
    def __init__(self, win: "MainWindow", before: Scene, after: Scene, text: str):
        super().__init__(text)
        self.win = win
        self.before = before
        self.after = after
        self._skip = True

    def redo(self):
        if self._skip:
            self._skip = False
            return
        self.win.restore_snapshot(self.after)

    def undo(self):
        self.win.restore_snapshot(self.before)


class MainWindow(QMainWindow):
    def __init__(self, scene: Scene | None = None, path: str | None = None, restore_prompt: bool = True,
                 settings_path: str | None = None):
        super().__init__()
        self.scene_model: Scene = scene or self.default_scene()
        self.path: str | None = path
        self.result: SimResult | None = None
        self.sim_outdated = False
        self.sim_time_ms = 0.0
        self.live_sim_ok = True
        self.items: dict[str, ComponentItem] = {}
        self.labels: dict[str, LabelItem] = {}
        self.dim_items: dict[str, DimensionItem] = {}
        self.text_items: dict[str, TextItem] = {}
        self._drag_before: Scene | None = None
        self._drag_moved: set[str] = set()
        self._snap_segments: list = []
        self._selection_guard = False
        self._tool_anchor: list = []
        self.nudge_step = 1e-3
        self.preview_backup: Scene | None = None
        data_dir = app_data_dir()
        self.settings = QSettings(settings_path or str(data_dir / "settings.ini"), QSettings.IniFormat)
        self.autosave_dir = data_dir / "autosave"
        self.autosave_dir.mkdir(exist_ok=True)
        self.dark = self.settings.value("theme", "light") == "dark"
        self.favorites: list[str] = list(self.settings.value("favorites", []) or [])
        self.recent_types: list[str] = list(self.settings.value("recent_types", []) or [])

        self.undo_stack = QUndoStack(self)
        self.undo_stack.setUndoLimit(300)
        self.undo_stack.cleanChanged.connect(lambda _c: self.update_title())

        self.lab = LabScene(self)
        self.view = LabView(self.lab, self)
        self.setCentralWidget(self.view)
        self.rays_item = RaysItem("rays")
        self.gauss_item = RaysItem("gaussian")
        self.lab.addItem(self.rays_item)
        self.lab.addItem(self.gauss_item)
        self.handle = RotationHandle(self)
        self.lab.addItem(self.handle)
        self.minimap = Minimap(self.lab, self.view)
        self.minimap.setParent(self.view)
        self.minimap.setStyleSheet("border: 1px solid #888;")
        self.view.cursorMoved.connect(self.on_cursor_moved)
        # 100 % = true size on a 96-dpi screen (1 mm = 3.78 px)
        self.view.zoomChanged.connect(lambda s: self.zoom_label.setText(f"zoom {s * 100 / 3.78:.3g} % of true size"))

        self.sim_timer = QTimer(self)
        self.sim_timer.setSingleShot(True)
        self.sim_timer.timeout.connect(self.run_simulation)
        self.sel_timer = QTimer(self)
        self.sel_timer.setSingleShot(True)
        self.sel_timer.timeout.connect(self.on_selection_changed)
        self.autosave_timer = QTimer(self)
        self.autosave_timer.timeout.connect(self.autosave)
        self.autosave_timer.start(60_000)

        self._build_panels()
        self._build_actions()
        self._build_menus()
        self._build_toolbars()
        self._build_statusbar()
        self.apply_theme()
        self.resize(1500, 920)
        self.full_sync()
        self.run_simulation()
        QTimer.singleShot(0, self.fit_all)
        self.update_title()
        self._lock_file = self.autosave_dir / "session.lock"
        if restore_prompt:
            QTimer.singleShot(300, self.offer_crash_recovery)
        else:
            self._write_lock()

    # ------------------------------------------------------------------ setup
    @staticmethod
    def default_scene() -> Scene:
        s = Scene()
        s.metadata["title"] = "Untitled setup"
        return s

    def _build_panels(self):
        from .catalog_panel import CatalogPanel
        from .panels import LayersPanel, LibraryPanel, PropertiesPanel, ResultsPanel
        from .plots import PlotPanel
        self.library = LibraryPanel(self)
        self.catalog = CatalogPanel(self)
        self.props = PropertiesPanel(self)
        self.layers_panel = LayersPanel(self)
        self.results = ResultsPanel(self)
        self.plots = PlotPanel(self)

        def dock(title, w, area, name):
            d = QDockWidget(title, self)
            d.setObjectName(name)
            d.setWidget(w)
            d.setFeatures(QDockWidget.DockWidgetMovable | QDockWidget.DockWidgetFloatable |
                          QDockWidget.DockWidgetClosable)
            self.addDockWidget(area, d)
            return d

        self.dock_library = dock("Component library", self.library, Qt.LeftDockWidgetArea, "library")
        self.dock_catalog = dock("Parts catalogue (Thorlabs)", self.catalog, Qt.LeftDockWidgetArea, "catalog")
        self.tabifyDockWidget(self.dock_library, self.dock_catalog)
        self.dock_library.raise_()
        self.dock_props = dock("Properties", self.props, Qt.RightDockWidgetArea, "properties")
        self.dock_layers = dock("Layers", self.layers_panel, Qt.RightDockWidgetArea, "layers")
        self.tabifyDockWidget(self.dock_props, self.dock_layers)
        self.dock_props.raise_()
        self.dock_results = dock("Analysis results", self.results, Qt.BottomDockWidgetArea, "results")
        self.dock_plots = dock("Beam plots", self.plots, Qt.BottomDockWidgetArea, "plots")
        self.tabifyDockWidget(self.dock_results, self.dock_plots)
        self.dock_results.raise_()
        self.dock_plots.visibilityChanged.connect(lambda v: v and self.plots.refresh())
        self.resizeDocks([self.dock_library], [260], Qt.Horizontal)
        self.resizeDocks([self.dock_props], [340], Qt.Horizontal)
        self.resizeDocks([self.dock_results], [250], Qt.Vertical)

    def _act(self, text, slot=None, shortcut=None, checkable=False, checked=False, tip="", icon=None):
        a = QAction(text, self)
        if shortcut:
            a.setShortcut(QKeySequence(shortcut))
            a.setShortcutContext(Qt.WindowShortcut)
        if checkable:
            a.setCheckable(True)
            a.setChecked(checked)
        if tip:
            a.setToolTip(tip)
            a.setStatusTip(tip)
        if icon is not None:
            a.setIcon(self.style().standardIcon(icon))
        if slot is not None:
            (a.toggled if checkable else a.triggered).connect(slot)
        self.addAction(a)
        return a

    def _build_actions(self):
        sim = self.scene_model.sim
        A = self._act
        self.a_new = A("&New", self.new_project, "Ctrl+N", icon=QStyle.SP_FileIcon)
        self.a_open = A("&Open…", self.open_project, "Ctrl+O", icon=QStyle.SP_DialogOpenButton)
        self.a_save = A("&Save", self.save_project, "Ctrl+S", icon=QStyle.SP_DialogSaveButton)
        self.a_save_as = A("Save &as…", self.save_project_as, "Ctrl+Shift+S")
        self.a_export = A("&Export image…", self.export_dialog, "Ctrl+E", tip="PNG / SVG / PDF export")
        self.a_export_data = A("Export simulation data (CSV/JSON)…", self.export_data)
        self.a_quit = A("&Quit", self.close, "Ctrl+Q")
        self.a_undo = self.undo_stack.createUndoAction(self, "&Undo")
        self.a_undo.setShortcut(QKeySequence.Undo)
        self.a_undo.setIcon(self.style().standardIcon(QStyle.SP_ArrowBack))
        self.a_redo = self.undo_stack.createRedoAction(self, "&Redo")
        self.a_redo.setShortcuts([QKeySequence("Ctrl+Y"), QKeySequence("Ctrl+Shift+Z")])
        self.a_redo.setIcon(self.style().standardIcon(QStyle.SP_ArrowForward))
        self.addAction(self.a_undo)
        self.addAction(self.a_redo)
        self.a_cut = A("Cu&t", self.cut, "Ctrl+X")
        self.a_copy = A("&Copy", self.copy, "Ctrl+C")
        self.a_paste = A("&Paste", self.paste, "Ctrl+V")
        self.a_dup = A("&Duplicate", self.duplicate, "Ctrl+D")
        self.a_del = A("De&lete", self.delete_selection, "Del")
        self.a_selall = A("Select &all", self.select_all, "Ctrl+A")
        self.a_group = A("&Group", self.group_selection, "Ctrl+G")
        self.a_ungroup = A("&Ungroup", self.ungroup_selection, "Ctrl+Shift+G")
        self.a_lock = A("Lock / unlock", self.toggle_lock, "Ctrl+L")
        self.a_front = A("Bring to front", lambda: self.z_order(+1), "Ctrl+]")
        self.a_back = A("Send to back", lambda: self.z_order(-1), "Ctrl+[")
        self.a_place = A("Place relative to…", self.place_relative_dialog, "Ctrl+P",
                         tip="Position the selection at a distance from another component (absolute direction or along the beam)")
        self.a_constraint = A("Add distance constraint…", self.constraint_dialog, "Ctrl+K")
        self.a_assembly = A("Save selection as assembly…", self.save_assembly)
        # tools
        self.tool_group = QActionGroup(self)
        self.tool_actions = {}
        for name, label, key, tip in (("select", "Select", "V", "Select / move (drag), rubber band selection"),
                                      ("pan", "Pan", "H", "Pan the view (also: middle mouse, Space+drag)"),
                                      ("measure", "Measure", "M", "Click two components or points to add a dimension"),
                                      ("constraint", "Constraint", "C", "Click two components to add a distance constraint"),
                                      ("text", "Text", "T", "Click to place a text annotation"),
                                      ("export_region", "Export region", "X", "Drag a rectangle to export exactly that region")):
            a = A(label, (lambda _=False, n=name: self.set_tool(n)), key, checkable=True, checked=(name == "select"), tip=tip)
            self.tool_group.addAction(a)
            self.tool_actions[name] = a
        # simulation toggles
        self.a_simulate = A("Simulate now", self.run_simulation, "F5", tip="Run ray tracing and Gaussian propagation",
                            icon=QStyle.SP_BrowserReload)
        self.a_auto = A("Automatic simulation", self.set_auto, checkable=True, checked=sim.auto,
                        tip="Recalculate after every change")
        self.a_rays = A("Show rays", lambda v: self.set_sim("rays", v), "Ctrl+1", True, sim.rays)
        self.a_multi = A("Multi-ray bundle", lambda v: self.set_sim("multi_ray", v), "Ctrl+2", True, sim.multi_ray,
                         tip="Trace auxiliary rays of each source (geometric bundle)")
        self.a_gauss = A("Gaussian beam propagation", lambda v: self.set_sim("gaussian", v), "Ctrl+3", True, sim.gaussian,
                         tip="Propagate Gaussian beams (ABCD, q parameter) along all chief rays")
        self.a_sag = A("Show sagittal envelope", lambda v: self.set_sim("gaussian_sagittal", v), None, True,
                       sim.gaussian_sagittal, tip="Draw the sagittal (vertical) instead of the tangential (table-plane) beam radius")
        self.a_int = A("Intensity gradient", lambda v: self.set_sim("intensity", v), None, True, sim.intensity)
        self.a_waist = A("Mark waists", lambda v: self.set_sim("show_waists", v), None, True, sim.show_waists)
        self.a_arrows = A("Direction arrows", lambda v: self.set_sim("show_arrows", v), None, True, sim.show_arrows)
        self.a_cavmode = A("Show cavity eigenmodes", lambda v: self.set_sim("show_cavity_modes", v), None, True,
                           sim.show_cavity_modes)
        # view
        self.a_fit = A("Fit all", self.fit_all, "F", icon=QStyle.SP_DesktopIcon)
        self.a_zoom_in = A("Zoom in", lambda: self.view.zoom_by(1.25), "Ctrl++")
        self.a_zoom_out = A("Zoom out", lambda: self.view.zoom_by(0.8), "Ctrl+-")
        self.a_zoom_sel = A("Zoom to selection", self.zoom_selection, "Shift+F")
        self.a_dark = A("Dark theme", self.set_dark, None, True, self.dark)
        self.a_scaled = A("True-scale component outlines", self.set_scaled, None, True,
                          self.scene_model.view.representation == "scaled",
                          tip="Off: schematic symbols with minimum visible size; on: mechanical outlines to scale")
        self.a_snap = A("Snapping", lambda v: self.set_snap("enabled", v), "S", True, self.scene_model.snap.enabled,
                        tip="Snap to holes, beams and components (hold Alt while dragging to suspend)")
        self.a_minimap = A("Mini-map", lambda v: self.minimap.setVisible(v), None, True, True)
        # analysis
        self.a_opt = A("Optimise mode matching…", self.optimizer_dialog, "Ctrl+Shift+O")
        self.a_tol = A("Tolerance analysis…", self.tolerance_dialog)
        self.a_knife = A("Import knife-edge measurement…", self.knife_edge_dialog)
        self.a_table = A("Table && workspace settings…", self.table_dialog)
        self.a_simset = A("Simulation settings…", self.sim_settings_dialog)

    def _build_menus(self):
        mb = self.menuBar()
        m = mb.addMenu("&File")
        for a in (self.a_new, self.a_open):
            m.addAction(a)
        self.m_examples = m.addMenu("Open &example")
        self.m_examples.aboutToShow.connect(self._fill_examples)
        self.m_recent = m.addMenu("Open &recent")
        self.m_recent.aboutToShow.connect(self._fill_recent)
        m.addSeparator()
        for a in (self.a_save, self.a_save_as):
            m.addAction(a)
        m.addSeparator()
        for a in (self.a_export, self.a_export_data, self.a_knife):
            m.addAction(a)
        m.addSeparator()
        m.addAction(self.a_quit)
        m = mb.addMenu("&Edit")
        for a in (self.a_undo, self.a_redo, None, self.a_cut, self.a_copy, self.a_paste, self.a_dup, self.a_del,
                  self.a_selall, None, self.a_group, self.a_ungroup, self.a_lock, self.a_front, self.a_back, None):
            m.addSeparator() if a is None else m.addAction(a)
        self._align_menu(m.addMenu("&Align / distribute"))
        self._rotate_menu(m.addMenu("&Rotate"))
        m.addSeparator()
        for a in (self.a_place, self.a_constraint, self.a_assembly):
            m.addAction(a)
        m = mb.addMenu("&View")
        for a in (self.a_fit, self.a_zoom_sel, self.a_zoom_in, self.a_zoom_out, None, self.a_dark, self.a_scaled,
                  self.a_minimap, None, self.a_table):
            m.addSeparator() if a is None else m.addAction(a)
        mu = m.addMenu("Display &units")
        g = QActionGroup(self)
        for u in LENGTH_UNITS:
            a = QAction(LENGTH_LABELS[u], self, checkable=True, checked=(u == self.scene_model.view.units))
            a.triggered.connect(lambda _=False, u=u: self.set_units(u))
            g.addAction(a)
            mu.addAction(a)
        m.addSeparator()
        for d in (self.dock_library, self.dock_catalog, self.dock_props, self.dock_layers, self.dock_results,
                  self.dock_plots):
            m.addAction(d.toggleViewAction())
        m = mb.addMenu("&Tools")
        for a in self.tool_actions.values():
            m.addAction(a)
        m.addSeparator()
        a = QAction("Find vendor part (Thorlabs)…", self, shortcut="Ctrl+Shift+F")
        a.triggered.connect(self.show_catalog)
        m.addAction(a)
        m.addSeparator()
        m.addAction(self.a_snap)
        ms = m.addMenu("Snap targets")
        for key, label in (("holes", "Table holes"), ("grid", "Grid"), ("beam", "Beam paths"),
                           ("components", "Component axes (align x / y)")):
            a = QAction(label, self, checkable=True, checked=getattr(self.scene_model.snap, key))
            a.toggled.connect(lambda v, k=key: self.set_snap(k, v))
            ms.addAction(a)
        mp = ms.addMenu("Point snapped to holes")
        g2 = QActionGroup(self)
        for key, label in (("mount", "Mechanical mount point"), ("ref", "Optical reference point")):
            a = QAction(label, self, checkable=True, checked=self.scene_model.snap.snap_point == key)
            a.triggered.connect(lambda _=False, k=key: self.set_snap("snap_point", k))
            g2.addAction(a)
            mp.addAction(a)
        m = mb.addMenu("&Simulation")
        for a in (self.a_simulate, self.a_auto, None, self.a_rays, self.a_multi, None, self.a_gauss, self.a_sag,
                  self.a_int, self.a_waist, self.a_arrows, self.a_cavmode, None, self.a_simset):
            m.addSeparator() if a is None else m.addAction(a)
        m = mb.addMenu("&Analysis")
        a = QAction("Beam plots", self)
        a.triggered.connect(lambda: (self.dock_plots.show(), self.dock_plots.raise_()))
        m.addAction(a)
        a = QAction("Resonators && mode matching", self)
        a.triggered.connect(lambda: (self.dock_results.show(), self.dock_results.raise_(), self.results.show_tab("cavities")))
        m.addAction(a)
        m.addSeparator()
        for a in (self.a_opt, self.a_tol, self.a_knife):
            m.addAction(a)
        m = mb.addMenu("&Help")
        a = QAction("Keyboard shortcuts", self)
        a.triggered.connect(self.show_shortcuts)
        m.addAction(a)
        a = QAction("Simulation capabilities", self)
        a.triggered.connect(self.show_capabilities)
        m.addAction(a)
        a = QAction("About", self)
        a.triggered.connect(self.show_about)
        m.addAction(a)

    def _align_menu(self, m: QMenu):
        for key, label in (("left", "Align left"), ("right", "Align right"), ("top", "Align top"),
                           ("bottom", "Align bottom"), ("hcenter", "Align on common horizontal axis (same y)"),
                           ("vcenter", "Align on common vertical axis (same x)"), (None, None),
                           ("dist_h", "Distribute horizontally"), ("dist_v", "Distribute vertically")):
            if key is None:
                m.addSeparator()
                continue
            a = QAction(label, self)
            a.triggered.connect(lambda _=False, k=key: self.align(k))
            m.addAction(a)

    def _rotate_menu(self, m: QMenu):
        for label, val, absolute in (("Rotate +90°", 90, False), ("Rotate −90°", -90, False), ("Rotate 180°", 180, False),
                                     ("Rotate +45°", 45, False), ("Rotate −45°", -45, False), (None, 0, False),
                                     ("Set angle 0°", 0, True), ("Set angle 45°", 45, True), ("Set angle 90°", 90, True),
                                     ("Set angle 135°", 135, True), ("Set angle 180°", 180, True),
                                     ("Set angle −45°", -45, True), ("Set angle −90°", -90, True)):
            if label is None:
                m.addSeparator()
                continue
            a = QAction(label, self)
            a.triggered.connect(lambda _=False, v=val, ab=absolute: self.rotate_selection(v, absolute=ab))
            m.addAction(a)
        a = QAction("Set angle…", self)
        a.triggered.connect(self.set_angle_dialog)
        m.addAction(a)

    def _build_toolbars(self):
        tb = QToolBar("Main", self)
        tb.setObjectName("tb_main")
        tb.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        self.addToolBar(tb)
        for a in (self.a_new, self.a_open, self.a_save, None, self.a_undo, self.a_redo, None):
            tb.addSeparator() if a is None else tb.addAction(a)
        for a in self.tool_actions.values():
            tb.addAction(a)
        tb.addSeparator()
        tb.addAction(self.a_snap)
        tb.addAction(self.a_fit)
        tb2 = QToolBar("Simulation", self)
        tb2.setObjectName("tb_sim")
        self.addToolBar(tb2)
        for a in (self.a_simulate, self.a_auto, None, self.a_rays, self.a_multi, self.a_gauss):
            tb2.addSeparator() if a is None else tb2.addAction(a)
        tb2.addWidget(QLabel(" envelope ×"))
        self.scale_spin = QDoubleSpinBox()
        self.scale_spin.setDecimals(1)
        self.scale_spin.setRange(1.0, 1000.0)
        self.scale_spin.setValue(self.scene_model.sim.gaussian_scale)
        self.scale_spin.setToolTip("Visual exaggeration of the drawn Gaussian beam radius (display only, "
                                   "never used in calculations). 1 = true scale.")
        self.scale_spin.valueChanged.connect(lambda v: self.set_sim("gaussian_scale", float(v)))
        tb2.addWidget(self.scale_spin)
        tb2.addAction(self.a_sag)
        tb2.addAction(self.a_int)
        tb2.addSeparator()
        tb2.addWidget(QLabel(" Units "))
        self.units_combo = QComboBox()
        for u in LENGTH_UNITS:
            self.units_combo.addItem(LENGTH_LABELS[u], u)
        self.units_combo.setCurrentIndex(list(LENGTH_UNITS).index(self.scene_model.view.units))
        self.units_combo.currentIndexChanged.connect(lambda i: self.set_units(self.units_combo.itemData(i)))
        tb2.addWidget(self.units_combo)
        tb2.addWidget(QLabel(" Measure "))
        self.measure_mode = QComboBox()
        for k, v in K.MODE_LABELS.items():
            self.measure_mode.addItem(v, k)
        self.measure_mode.setToolTip("Distance definition used by the measurement tool")
        tb2.addWidget(self.measure_mode)

    def _build_statusbar(self):
        sb = self.statusBar()
        self.pos_label = QLabel("x = —, y = —")
        self.pos_label.setMinimumWidth(230)
        self.zoom_label = QLabel("")
        self.sel_label = QLabel("")
        self.sim_label = QLabel("")
        self.warn_label = QLabel("")
        self.warn_label.setCursor(Qt.PointingHandCursor)
        self.warn_label.mousePressEvent = lambda ev: (self.dock_results.show(), self.dock_results.raise_(),
                                                      self.results.show_tab("warnings"))
        for w in (self.pos_label, self.zoom_label, self.sel_label):
            sb.addWidget(w)
        sb.addPermanentWidget(self.warn_label)
        sb.addPermanentWidget(self.sim_label)

    # ------------------------------------------------------------------ theme
    def apply_theme(self):
        app = QApplication.instance()
        if app is None:
            return
        app.setStyle("Fusion")
        pal = QPalette()
        if self.dark:
            c = {QPalette.Window: "#2b2f34", QPalette.WindowText: "#e6e9ec", QPalette.Base: "#22262a",
                 QPalette.AlternateBase: "#2f343a", QPalette.ToolTipBase: "#353b41", QPalette.ToolTipText: "#e6e9ec",
                 QPalette.Text: "#e6e9ec", QPalette.Button: "#353b41", QPalette.ButtonText: "#e6e9ec",
                 QPalette.BrightText: "#ff6b6b", QPalette.Highlight: "#2e86de", QPalette.HighlightedText: "#ffffff",
                 QPalette.PlaceholderText: "#8a9299"}
            for role, col in c.items():
                pal.setColor(role, QColor(col))
            pal.setColor(QPalette.Disabled, QPalette.Text, QColor("#6c7278"))
            pal.setColor(QPalette.Disabled, QPalette.ButtonText, QColor("#6c7278"))
        else:  # explicit light palette (the Fusion default follows the system colour scheme)
            c = {QPalette.Window: "#f0f1f3", QPalette.WindowText: "#1d2329", QPalette.Base: "#ffffff",
                 QPalette.AlternateBase: "#f5f6f8", QPalette.ToolTipBase: "#ffffe8", QPalette.ToolTipText: "#1d2329",
                 QPalette.Text: "#1d2329", QPalette.Button: "#e9ebee", QPalette.ButtonText: "#1d2329",
                 QPalette.BrightText: "#c0392b", QPalette.Highlight: "#2e86de", QPalette.HighlightedText: "#ffffff",
                 QPalette.PlaceholderText: "#8a9299", QPalette.Link: "#2471a3"}
            for role, col in c.items():
                pal.setColor(role, QColor(col))
            pal.setColor(QPalette.Disabled, QPalette.Text, QColor("#9aa0a6"))
            pal.setColor(QPalette.Disabled, QPalette.ButtonText, QColor("#9aa0a6"))
        app.setPalette(pal)
        self.lab.update()
        self.library.refresh_icons()

    def set_dark(self, v: bool):
        self.dark = bool(v)
        self.settings.setValue("theme", "dark" if v else "light")
        self.apply_theme()
        for it in self.items.values():
            it.update()
        self.refresh_labels()

    # ------------------------------------------------------------------ helpers
    def layer_hidden(self, lid: str) -> bool:
        l = self.scene_model.layer(lid)
        return l is not None and not l.visible

    def selected_ids(self) -> list[str]:
        return [it.cid for it in self.lab.selectedItems() if isinstance(it, ComponentItem)]

    def selected_components(self) -> list[Component]:
        return [self.scene_model.components[i] for i in self.selected_ids() if i in self.scene_model.components]

    def fmt(self, v: float | None) -> str:
        if v is None:
            return "—"
        return fmt_length(v, self.scene_model.view.units, self.scene_model.view.decimals)

    def world_tolerance(self) -> float:
        return self.scene_model.snap.tolerance_px / max(self.view.scale_factor(), 1e-9) / MM

    def view_center_world(self) -> tuple[float, float]:
        return to_world(self.view.mapToScene(self.view.viewport().rect().center()))

    def update_title(self):
        name = os.path.basename(self.path) if self.path else self.scene_model.metadata.get("title", "Untitled setup")
        dirty = "" if self.undo_stack.isClean() else " *"
        self.setWindowTitle(f"{name}{dirty} — {APP_NAME} {__version__}")

    def message(self, text: str, ms: int = 6000):
        self.statusBar().showMessage(text, ms)

    # ------------------------------------------------------------------ undo / snapshots
    def snapshot(self) -> Scene:
        return self.scene_model.clone()

    def push_snapshot(self, before: Scene, text: str):
        self.undo_stack.push(SnapshotCommand(self, before, self.scene_model.clone(), text))

    def restore_snapshot(self, snap: Scene):
        sel = set(self.selected_ids())
        sim, view = self.scene_model.sim, self.scene_model.view
        self.scene_model = snap.clone()
        self.scene_model.sim, self.scene_model.view = sim, view
        self.full_sync()
        self._select_ids(sel)
        self.layers_panel.refresh()
        self.on_model_changed()

    def mutate(self, text: str, fn, ids=None):
        """Run ``fn()`` that changes the model as one undoable step."""
        before = self.snapshot()
        try:
            out = fn()
        except Exception as exc:
            self.scene_model = before
            self.full_sync()
            QMessageBox.warning(self, "Operation failed", f"{text}: {exc}")
            return None
        self.push_snapshot(before, text)
        self.full_sync() if ids is None else self.sync_items(ids)
        self.on_model_changed()
        return out

    # ------------------------------------------------------------------ item sync
    def full_sync(self):
        sc = self.scene_model
        for cid in list(self.items):
            if cid not in sc.components:
                it = self.items.pop(cid)
                self.lab.removeItem(it)
                lab = self.labels.pop(cid, None)
                if lab is not None:
                    self.lab.removeItem(lab)
        for cid, c in sc.components.items():
            if cid not in self.items:
                it = ComponentItem(self, c)
                self.items[cid] = it
                self.lab.addItem(it)
            else:
                self.items[cid].sync()
        self.refresh_labels()
        self.refresh_annotations()
        self.update_handle()

    def sync_items(self, ids):
        for cid in ids:
            it = self.items.get(cid)
            if it is not None and cid in self.scene_model.components:
                it.sync()
        self.refresh_labels(ids)
        self.refresh_annotations()
        self.update_handle()

    def label_text(self, c: Component) -> str:
        t = c.name
        f = c.params.get("focal_length")
        if isinstance(f, (int, float)) and c.ctype.category == "Lenses" and math.isfinite(f):
            t += f"\nf = {self.fmt(f)}"
        R = c.params.get("R")
        if self.scene_model.sim.show_radius_labels and isinstance(R, (int, float)) and math.isfinite(R):
            t += f"\nR = {self.fmt(R)}"
        return t

    def refresh_labels(self, ids=None):
        sc = self.scene_model
        hidden = self.layer_hidden("text")
        light_text = self.dark or (sc.table.enabled and sc.table.style in ("optical_table", "dark"))
        for cid in (ids if ids is not None else list(sc.components)):
            c = sc.components.get(cid)
            if c is None:
                continue
            lab = self.labels.get(cid)
            if lab is None:
                lab = LabelItem("")
                self.labels[cid] = lab
                self.lab.addItem(lab)
            lab.setText(self.label_text(c))
            lab.setBrush(QColor("#eef1f4") if light_text else QColor("#1d2329"))
            br = lab.boundingRect()
            p = to_scene(c.x + c.label_offset[0], c.y + c.label_offset[1])
            lab.setPos(p.x() - br.width() / 2, p.y())
            layer = sc.layer(c.layer)
            lab.setVisible(c.show_label and c.visible and not hidden and (layer is None or layer.visible))

    def refresh_annotations(self):
        sc = self.scene_model
        res = self.result
        want = {}
        for d in sc.dimensions:
            want["d:" + d.id] = ("dim", d)
        for k in sc.constraints:
            if k.show:
                want["k:" + k.id] = ("con", k)
        for key in list(self.dim_items):
            if key not in want:
                self.lab.removeItem(self.dim_items.pop(key))
        hidden = self.layer_hidden("measure")
        for key, (kind, obj) in want.items():
            it = self.dim_items.get(key)
            if it is None:
                it = DimensionItem(key)
                self.dim_items[key] = it
                self.lab.addItem(it)
            if kind == "dim":
                pa = self._anchor(obj.a, obj.pa, obj.mode)
                pb = self._anchor(obj.b, obj.pb, obj.mode)
                if pa is None or pb is None:
                    it.setVisible(False)
                    continue
                val = None
                if obj.a and obj.b:
                    try:
                        val = K.measure(sc, obj.a, obj.b, obj.mode, res)
                    except Exception:
                        val = None
                if val is None and obj.mode in ("ref", "mount", "center"):
                    val = math.dist(pa, pb)
                txt = (self.fmt(val) if val is not None else "not on beam") + ("" if obj.mode == "ref" else f" ({obj.mode})")
                it.set_geometry(to_scene(*pa), to_scene(*pb), obj.offset * MM, txt, QColor("#d35400"))
                it.setVisible(obj.show and not hidden)
            else:
                ca, cb = sc.get(obj.a), sc.get(obj.b)
                if ca is None or cb is None:
                    it.setVisible(False)
                    continue
                pa = ca.mount_point() if obj.mode == "mount" else ca.pos
                pb = cb.mount_point() if obj.mode == "mount" else cb.pos
                try:
                    cur = K.measure(sc, obj.a, obj.b, obj.mode, res)
                except Exception:
                    cur = None
                ok = cur is not None and abs(cur - obj.target) < 1e-7
                col = QColor("#2471a3") if ok else QColor("#c0392b")
                txt = ("🔒 " if obj.locked else "") + self.fmt(obj.target) + f" [{obj.mode}]"
                if not ok:
                    txt += f" ≠ {self.fmt(cur)}" if cur is not None else " (unresolved)"
                it.set_geometry(to_scene(*pa), to_scene(*pb), -0.012 * MM, txt, col, dashed=True)
                it.setVisible(not hidden)
        # texts
        want_t = {t.id: t for t in sc.texts}
        for tid in list(self.text_items):
            if tid not in want_t:
                self.lab.removeItem(self.text_items.pop(tid))
        for tid, t in want_t.items():
            it = self.text_items.get(tid)
            if it is None:
                it = TextItem(tid)
                self.text_items[tid] = it
                self.lab.addItem(it)
            it.setText(t.text)
            f = it.font()
            f.setPointSizeF(max(0.5, t.size * 1000 * 0.75))
            it.setFont(f)
            col = QColor(t.color)
            if self.dark and col.lightness() < 80:
                col = QColor("#e6e9ec")
            it.setBrush(col)
            it.setPos(to_scene(t.x, t.y))
            it.setVisible(not self.layer_hidden(t.layer))

    def _anchor(self, cid, p, mode):
        if cid:
            c = self.scene_model.get(cid)
            if c is None:
                return None
            if mode == "mount":
                return c.mount_point()
            if mode == "center":
                return c.footprint_center_world()
            return c.pos
        return p

    def update_handle(self):
        ids = self.selected_ids()
        self.handle.attach(self.items.get(ids[0]) if len(ids) == 1 else None)

    def minimap_update(self):
        self.minimap.viewport().update()

    def resizeEvent(self, ev):
        super().resizeEvent(ev)
        self._place_minimap()

    def _place_minimap(self):
        vw = self.view.viewport()
        self.minimap.move(vw.width() - self.minimap.width() - 10, vw.height() - self.minimap.height() - 10)

    def showEvent(self, ev):
        super().showEvent(ev)
        QTimer.singleShot(0, self._place_minimap)

    # ------------------------------------------------------------------ model changes / simulation
    def on_model_changed(self, ids=None, light: bool = False):
        if ids is not None:
            self.sync_items(ids)
        if light:
            self.props.refresh_values()
        else:
            self.props.refresh()
        if self.scene_model.sim.auto:
            if light and not self.live_sim_ok:
                self.sim_outdated = True
            else:
                self.sim_timer.start(10 if light else 0)
        else:
            self.sim_outdated = True
        self.view.viewport().update()
        self.update_title()

    def run_simulation(self):
        self.sim_timer.stop()
        t0 = time.perf_counter()
        try:
            res = simulate(self.scene_model)
        except Exception as exc:  # never crash the editor because of a physics error
            traceback.print_exc()
            self.sim_label.setText("simulation error")
            self.message(f"Simulation failed: {exc}", 10000)
            return
        self.result = res
        self.sim_time_ms = (time.perf_counter() - t0) * 1e3
        self.live_sim_ok = self.sim_time_ms < 250
        self.sim_outdated = False
        self.update_beam_graphics()
        self.refresh_annotations()
        n_w = len(res.warnings)
        self.warn_label.setText(f"⚠ {n_w} warning{'s' if n_w != 1 else ''}" if n_w else "✓ no warnings")
        self.warn_label.setStyleSheet("color:#d35400;" if n_w else "color:#27ae60;")
        segs = len(res.trace.segments)
        self.sim_label.setText(f"{segs} segments · {self.sim_time_ms:.0f} ms" +
                               (" · Gaussian" if res.gaussian is not None else ""))
        self.results.refresh()
        if self.dock_plots.isVisible():
            self.plots.refresh()
        self.props.refresh_readouts()
        self.view.viewport().update()

    def update_beam_graphics(self):
        sim = self.scene_model.sim
        res = self.result
        if res is None:
            return
        if sim.rays and not self.layer_hidden("rays"):
            self.rays_item.set_batches(ray_batches(res, sim, sim.multi_ray))
            self.rays_item.show()
        else:
            self.rays_item.hide()
        if res.gaussian is not None and not self.layer_hidden("gaussian"):
            b, g = gaussian_batches(res, sim, res.overlays)
            self.gauss_item.set_batches(b, g)
            self.gauss_item.show()
        else:
            self.gauss_item.set_batches([], [])
            # cavity eigenmodes are useful even without propagation of the input beam
            if sim.show_cavity_modes and res.cavities and not self.layer_hidden("gaussian"):
                from ..physics.raytrace import GaussianResult  # noqa: F401
                b, g = _cavity_only_batches(res, sim)
                self.gauss_item.set_batches(b, g)
                self.gauss_item.show()

    def set_sim(self, key: str, value):
        setattr(self.scene_model.sim, key, value)
        if key in ("rays", "multi_ray", "gaussian"):
            self.run_simulation()
        else:
            self.update_beam_graphics()
            self.view.viewport().update()
        if key == "gaussian":
            self.plots.refresh()

    def set_auto(self, v: bool):
        self.scene_model.sim.auto = bool(v)
        if v:
            self.run_simulation()

    def set_snap(self, key, v):
        setattr(self.scene_model.snap, key, v)

    def set_units(self, u: str):
        self.scene_model.view.units = u
        i = list(LENGTH_UNITS).index(u)
        if self.units_combo.currentIndex() != i:
            self.units_combo.setCurrentIndex(i)
        self.props.refresh()
        self.refresh_labels()
        self.refresh_annotations()
        self.results.refresh()
        self.plots.refresh()

    def set_scaled(self, v: bool):
        self.scene_model.view.representation = "scaled" if v else "schematic"
        for it in self.items.values():
            it.prepareGeometryChange()
            it.update()

    # ------------------------------------------------------------------ snapping & dragging
    def snap_item_position(self, item: ComponentItem, value: QPointF) -> QPointF:
        sn = self.scene_model.snap
        if (not sn.enabled or QApplication.keyboardModifiers() & Qt.AltModifier
                or len(self.lab.selectedItems()) > 1):
            return value
        c = item.comp
        wx, wy = to_world(value)
        snapped, how = self.snap_point(wx, wy, c)
        if how:
            self.message(f"snapped to {how}", 1200)
        return to_scene(*snapped)

    def snap_point(self, wx: float, wy: float, c: Component | None = None) -> tuple[tuple[float, float], str]:
        sn = self.scene_model.snap
        tol = self.world_tolerance()
        best, how, bd = (wx, wy), "", tol
        if sn.beam:
            for seg in self._snap_segments or self._chief_segments(exclude=c.id if c else None):
                ax, ay = seg.p0
                dx, dy = seg.d
                t = (wx - ax) * dx + (wy - ay) * dy
                if t < 0 or t > seg.length:
                    continue
                px, py = ax + dx * t, ay + dy * t
                dd = math.hypot(px - wx, py - wy)
                if dd < bd:
                    best, how, bd = (px, py), "beam", dd
            if how:
                return best, how
        if sn.holes and self.scene_model.table.enabled:
            t = self.scene_model.table
            off = (0.0, 0.0)
            if c is not None and sn.snap_point == "mount":
                mo = c.effective_mount_offset()
                ca, sa = math.cos(c.rad), math.sin(c.rad)
                off = (mo[0] * ca - mo[1] * sa, mo[0] * sa + mo[1] * ca)
            px, py = wx + off[0], wy + off[1]
            gx0, gy0 = t.origin_x + t.first_hole_offset, t.origin_y + t.first_hole_offset
            hx = gx0 + round((px - gx0) / t.hole_spacing) * t.hole_spacing
            hy = gy0 + round((py - gy0) / t.hole_spacing) * t.hole_spacing
            dd = math.hypot(hx - px, hy - py)
            if dd < bd:
                best, how, bd = (hx - off[0], hy - off[1]), "hole", dd
        if sn.grid:
            g = self.scene_model.table.minor_grid
            gx, gy = round(wx / g) * g, round(wy / g) * g
            dd = math.hypot(gx - wx, gy - wy)
            if dd < bd:
                best, how, bd = (gx, gy), "grid", dd
        if sn.components and not how:
            bx, by = wx, wy
            for o in self.scene_model.components.values():
                if c is not None and o.id == c.id:
                    continue
                if abs(o.y - wy) < tol and abs(o.y - wy) <= abs(by - wy) + 1e-15:
                    by = o.y
                    how = "axis"
                if abs(o.x - wx) < tol:
                    bx = o.x
                    how = "axis"
            best = (bx, by)
        return best, how

    def _chief_segments(self, exclude=None):
        if self.result is None:
            return []
        return [s for s in self.result.trace.segments if s.chief and s.start_comp != exclude and s.length < 50]

    def begin_drag(self):
        self._drag_before = self.snapshot()
        self._drag_moved = set()
        ids = self.selected_ids()
        self._snap_segments = self._chief_segments(exclude=ids[0] if len(ids) == 1 else None)

    def on_item_dragged(self, item: ComponentItem):
        c = item.comp
        wx, wy = to_world(item.pos())
        if (wx, wy) == (c.x, c.y):
            return
        c.x, c.y = wx, wy
        self._drag_moved.add(c.id)
        self.refresh_labels([c.id])
        self.update_handle()
        if self.scene_model.constraints:
            rep = K.solve(self.scene_model, set(self._drag_moved) | set(self.selected_ids()))
            if rep.moved:
                self.sync_items(list(rep.moved))
        self.on_model_changed(light=True)

    def end_drag(self):
        moved_texts = False
        for tid, it in self.text_items.items():
            t = next((x for x in self.scene_model.texts if x.id == tid), None)
            if t is not None:
                wx, wy = to_world(it.pos())
                if abs(wx - t.x) > 1e-12 or abs(wy - t.y) > 1e-12:
                    t.x, t.y = wx, wy
                    moved_texts = True
        if (self._drag_moved or moved_texts) and self._drag_before is not None:
            rep = K.solve(self.scene_model, set(self._drag_moved)) if self.scene_model.constraints else None
            if rep is not None:
                self.sync_items(list(rep.moved))
                if rep.conflicts:
                    self.message("Constraint conflict: " + "; ".join(rep.conflicts), 12000)
            self.push_snapshot(self._drag_before, "Move" if self._drag_moved else "Move text")
            self.on_model_changed()
        self._drag_before = None
        self._drag_moved = set()
        self._snap_segments = []

    def schedule_selection_changed(self):
        self.sel_timer.start(0)

    def on_selection_changed(self):
        if self._selection_guard:
            return
        # expand groups
        groups = {c.group for c in self.selected_components() if c.group}
        if groups:
            self._selection_guard = True
            for c in self.scene_model.components.values():
                if c.group in groups and c.id in self.items:
                    self.items[c.id].setSelected(True)
            self._selection_guard = False
        ids = self.selected_ids()
        self.update_handle()
        self.props.refresh()
        self.sel_label.setText(f"{len(ids)} selected" if ids else "")

    def _select_ids(self, ids):
        self._selection_guard = True
        self.lab.clearSelection()
        for cid in ids:
            if cid in self.items:
                self.items[cid].setSelected(True)
        self._selection_guard = False
        self.on_selection_changed()

    def focus_properties(self):
        self.dock_props.show()
        self.dock_props.raise_()
        self.props.focus_first()

    def on_cursor_moved(self, wx, wy):
        u = self.scene_model.view.units
        k = LENGTH_UNITS[u]
        self.pos_label.setText(f"x = {wx / k:.3f} {LENGTH_LABELS[u]}, y = {wy / k:.3f} {LENGTH_LABELS[u]}")

    # ------------------------------------------------------------------ keyboard
    def handle_key(self, ev) -> bool:
        key = ev.key()
        mods = ev.modifiers()
        ids = self.selected_ids()
        if key in (Qt.Key_Left, Qt.Key_Right, Qt.Key_Up, Qt.Key_Down) and ids:
            step = self.nudge_step
            if mods & Qt.ShiftModifier:
                step = self.scene_model.table.hole_spacing
            elif mods & Qt.ControlModifier:
                step = 0.1e-3
            dx = {Qt.Key_Left: -step, Qt.Key_Right: step}.get(key, 0.0)
            dy = {Qt.Key_Up: step, Qt.Key_Down: -step}.get(key, 0.0)
            self.move_selection(dx, dy)
            return True
        if key == Qt.Key_R and ids and not (mods & Qt.ControlModifier):
            step = self.scene_model.snap.angle_step or 15.0
            self.rotate_selection(-step if mods & Qt.ShiftModifier else step)
            return True
        return False

    def move_selection(self, dx, dy):
        comps = [c for c in self.selected_components() if not c.locked]
        if not comps:
            return

        def fn():
            for c in comps:
                c.x += dx
                c.y += dy
            if self.scene_model.constraints:
                rep = K.solve(self.scene_model, {c.id for c in comps})
                if rep.conflicts:
                    self.message("Constraint conflict: " + "; ".join(rep.conflicts), 12000)
        self.mutate("Nudge", fn)

    def rotate_selection(self, deg: float, absolute: bool = False):
        comps = [c for c in self.selected_components() if not c.locked]
        if not comps:
            return

        def fn():
            if absolute:
                for c in comps:
                    c.angle = deg
                return
            if len(comps) > 1:  # rotate the selection rigidly about its centroid
                cx = sum(c.x for c in comps) / len(comps)
                cy = sum(c.y for c in comps) / len(comps)
                a = math.radians(deg)
                ca, sa = math.cos(a), math.sin(a)
                for c in comps:
                    rx, ry = c.x - cx, c.y - cy
                    c.x, c.y = cx + rx * ca - ry * sa, cy + rx * sa + ry * ca
            for c in comps:
                c.angle = ((c.angle + deg + 180.0) % 360.0) - 180.0
        self.mutate("Rotate", fn)

    def set_angle_dialog(self):
        comps = self.selected_components()
        if not comps:
            return
        v, ok = QInputDialog.getDouble(self, "Set angle", "Angle of the optical axis [°] (counter-clockwise from +x):",
                                       comps[0].angle, -360, 360, 4)
        if ok:
            self.rotate_selection(v, absolute=True)

    # ------------------------------------------------------------------ editing commands
    def show_catalog(self):
        self.dock_catalog.show()
        self.dock_catalog.raise_()
        self.catalog.search.setFocus()
        self.catalog.search.selectAll()

    def add_catalog_part(self, part_no: str, world_pt=None) -> Component | None:
        """Insert a vendor part with its datasheet values (at the view centre if no point is given)."""
        from ..catalog import find
        part = find(part_no)
        if part is None:
            self.statusBar().showMessage(f"Unknown part number: {part_no}", 4000)
            return None
        tid, prm = part.component()
        if world_pt is None:
            world_pt = to_world(self.view.mapToScene(self.view.viewport().rect().center()))
        return self.add_component_at(tid, world_pt, name=part.part_no, catalog=part.catalog_record(), **prm)

    def add_component_at(self, type_id: str, world_pt, name=None, select=True, catalog=None,
                         **params) -> Component | None:
        if type_id not in REGISTRY:
            return None
        ct = REGISTRY[type_id]
        c = make_component(type_id, world_pt[0], world_pt[1], 0.0, name, **params)
        c.catalog = catalog
        # auto-place on a nearby beam: snap onto the chief ray; transmissive parts face along it
        snapped, how = self.snap_point(c.x, c.y, c) if self.scene_model.snap.enabled else ((c.x, c.y), "")
        c.x, c.y = snapped
        faces_beam = ct.category in TRANSMISSIVE_CATEGORIES or type_id in ("hwp", "qwp", "polarizer", "faraday",
                                                                          "isolator", "cube_bs", "pbs")
        if how == "beam" and faces_beam:
            seg = min(self._chief_segments(), key=lambda s: _dist_to_seg(s, c.x, c.y), default=None)
            if seg is not None:
                c.angle = math.degrees(math.atan2(seg.d[1], seg.d[0]))
        c.name = self._unique_name(c.name)

        def fn():
            self.scene_model.add(c)
        self.mutate(f"Add {ct.name}", fn)
        if type_id in self.recent_types:
            self.recent_types.remove(type_id)
        self.recent_types.insert(0, type_id)
        self.recent_types = self.recent_types[:10]
        self.settings.setValue("recent_types", self.recent_types)
        self.library.refresh_recent()
        if select:
            self._select_ids([c.id])
        return c

    def _unique_name(self, base: str) -> str:
        names = {c.name for c in self.scene_model.components.values()}
        if base not in names:
            return base
        i = 2
        while f"{base} {i}" in names:
            i += 1
        return f"{base} {i}"

    def insert_template(self, idx: int, world_pt):
        from ..model.examples import builtin_assemblies
        temps = builtin_assemblies() + list(self.scene_model.templates)
        if not (0 <= idx < len(temps)):
            return
        t = temps[idx]
        comps = [Component.from_dict(d) for d in t["components"]]
        self._paste_components(comps, world_pt, f"Insert {t['name']}", constraints=t.get("constraints", []))

    def _paste_components(self, comps: list[Component], world_pt, text: str, constraints=()):
        if not comps:
            return
        cx = sum(c.x for c in comps) / len(comps)
        cy = sum(c.y for c in comps) / len(comps)
        idmap = {}
        gmap = {}
        new = []
        for c in comps:
            n = c.copy(new_id_=True)
            idmap[c.id] = n.id
            if c.group:
                n.group = gmap.setdefault(c.group, new_id("g"))
            n.x += world_pt[0] - cx
            n.y += world_pt[1] - cy
            n.z = 0
            n.name = c.name
            new.append(n)

        def fn():
            for n in new:
                n.name = self._unique_name(n.name)
                self.scene_model.add(n)
            for k in constraints:
                a, b = idmap.get(k["a"]), idmap.get(k["b"])
                if a and b:
                    self.scene_model.constraints.append(DistanceConstraint(new_id("k"), a, b, float(k["target"]),
                                                                           k.get("mode", "ref"), k.get("locked", True)))
        self.mutate(text, fn)
        self._select_ids([n.id for n in new])

    def set_component_attr(self, cid: str, attr: str, value, text: str | None = None):
        c = self.scene_model.get(cid)
        if c is None:
            return
        if getattr(c, attr) == value:
            return

        def fn():
            setattr(c, attr, value)
            if attr in ("x", "y") and self.scene_model.constraints:
                rep = K.solve(self.scene_model, {cid})
                if rep.conflicts:
                    self.message("Constraint conflict: " + "; ".join(rep.conflicts), 12000)
        self.mutate(text or f"Change {attr}", fn)

    def set_param(self, cid: str, key: str, value):
        c = self.scene_model.get(cid)
        if c is None:
            return
        if c.params.get(key) == value:
            return

        def fn():
            c.params[key] = value
        pd = c.ctype.param(key)
        self.mutate(f"Change {pd.label if pd else key}", fn, ids=[cid])

    def set_params_many(self, cids, key, value):
        def fn():
            for cid in cids:
                c = self.scene_model.get(cid)
                if c is not None:
                    setattr(c, key, value)
        self.mutate(f"Change {key}", fn)

    def delete_selection(self):
        ids = [c.id for c in self.selected_components() if not c.locked]
        dims = [it.did for it in self.lab.selectedItems() if isinstance(it, DimensionItem)]
        texts = [it.tid for it in self.lab.selectedItems() if isinstance(it, TextItem)]
        if not ids and not dims and not texts:
            return

        def fn():
            for cid in ids:
                self.scene_model.remove(cid)
            for key in dims:
                kind, _, oid = key.partition(":")
                if kind == "d":
                    self.scene_model.dimensions = [d for d in self.scene_model.dimensions if d.id != oid]
                else:
                    self.scene_model.constraints = [k for k in self.scene_model.constraints if k.id != oid]
            self.scene_model.texts = [t for t in self.scene_model.texts if t.id not in texts]
        self.mutate("Delete", fn)

    def select_all(self):
        self._select_ids(list(self.items))

    def copy(self):
        comps = self.selected_components()
        if not comps:
            return
        ids = {c.id for c in comps}
        cons = [{"a": k.a, "b": k.b, "target": k.target, "mode": k.mode, "locked": k.locked}
                for k in self.scene_model.constraints if k.a in ids and k.b in ids]
        payload = json.dumps({"format": "optlab-clipboard", "components": [c.to_dict() for c in comps],
                              "constraints": cons})
        # plain JSON text (a Python-owned QMimeData given to the clipboard crashes PySide6 at exit)
        QApplication.clipboard().setText(payload)
        self.message(f"Copied {len(comps)} component(s)")

    def cut(self):
        self.copy()
        self.delete_selection()

    def paste(self, at=None):
        md = QApplication.clipboard().mimeData()
        raw = bytes(md.data(CLIP_MIME)).decode() if md.hasFormat(CLIP_MIME) else md.text()
        try:
            d = json.loads(raw)
            if d.get("format") != "optlab-clipboard":
                return
            comps = [Component.from_dict(x) for x in d["components"]]
        except Exception:
            return
        if at is None:
            cx = sum(c.x for c in comps) / len(comps)
            cy = sum(c.y for c in comps) / len(comps)
            at = (cx + 0.025, cy - 0.025)
        self._paste_components(comps, at, "Paste", d.get("constraints", []))

    def duplicate(self):
        comps = self.selected_components()
        if not comps:
            return
        cx = sum(c.x for c in comps) / len(comps)
        cy = sum(c.y for c in comps) / len(comps)
        ids = {c.id for c in comps}
        cons = [{"a": k.a, "b": k.b, "target": k.target, "mode": k.mode, "locked": k.locked}
                for k in self.scene_model.constraints if k.a in ids and k.b in ids]
        step = self.scene_model.table.hole_spacing
        self._paste_components([c.copy(new_id_=False) for c in comps], (cx + step, cy - step), "Duplicate", cons)

    def group_selection(self):
        comps = self.selected_components()
        if len(comps) < 2:
            return
        gid = new_id("g")

        def fn():
            for c in comps:
                c.group = gid
        self.mutate("Group", fn)

    def ungroup_selection(self):
        comps = [c for c in self.selected_components() if c.group]
        if not comps:
            return

        def fn():
            for c in comps:
                c.group = None
        self.mutate("Ungroup", fn)

    def toggle_lock(self):
        comps = self.selected_components()
        if not comps:
            return
        new = not all(c.locked for c in comps)

        def fn():
            for c in comps:
                c.locked = new
        self.mutate("Lock" if new else "Unlock", fn)

    def z_order(self, direction: int):
        comps = self.selected_components()
        if not comps:
            return
        zs = [c.z for c in self.scene_model.components.values()]

        def fn():
            base = (max(zs) + 1) if direction > 0 else (min(zs) - len(comps))
            for i, c in enumerate(sorted(comps, key=lambda c: c.z)):
                c.z = base + i
        self.mutate("Bring to front" if direction > 0 else "Send to back", fn)

    def align(self, mode: str):
        comps = [c for c in self.selected_components() if not c.locked]
        if len(comps) < 2:
            return

        def fn():
            xs = [c.x for c in comps]
            ys = [c.y for c in comps]
            if mode == "left":
                for c in comps:
                    c.x = min(xs)
            elif mode == "right":
                for c in comps:
                    c.x = max(xs)
            elif mode == "top":
                for c in comps:
                    c.y = max(ys)
            elif mode == "bottom":
                for c in comps:
                    c.y = min(ys)
            elif mode == "hcenter":
                m = sum(ys) / len(ys)
                for c in comps:
                    c.y = m
            elif mode == "vcenter":
                m = sum(xs) / len(xs)
                for c in comps:
                    c.x = m
            elif mode in ("dist_h", "dist_v"):
                key = "x" if mode == "dist_h" else "y"
                cs = sorted(comps, key=lambda c: getattr(c, key))
                a, b = getattr(cs[0], key), getattr(cs[-1], key)
                for i, c in enumerate(cs):
                    setattr(c, key, a + (b - a) * i / (len(cs) - 1))
        self.mutate("Align", fn)

    def save_assembly(self):
        comps = self.selected_components()
        if not comps:
            QMessageBox.information(self, "Assembly", "Select the components that form the assembly first.")
            return
        name, ok = QInputDialog.getText(self, "Save assembly", "Name of the assembly:")
        if not ok or not name:
            return
        ids = {c.id for c in comps}
        cons = [{"a": k.a, "b": k.b, "target": k.target, "mode": k.mode, "locked": k.locked}
                for k in self.scene_model.constraints if k.a in ids and k.b in ids]

        def fn():
            self.scene_model.templates.append({"name": name, "components": [c.to_dict() for c in comps],
                                               "constraints": cons})
        self.mutate("Save assembly", fn)
        self.library.refresh()

    # ------------------------------------------------------------------ tools
    def set_tool(self, name: str):
        self.view.tool = name
        self._tool_anchor = []
        a = self.tool_actions.get(name)
        if a is not None and not a.isChecked():
            a.setChecked(True)
        cursors = {"select": Qt.ArrowCursor, "pan": Qt.OpenHandCursor, "measure": Qt.CrossCursor,
                   "constraint": Qt.CrossCursor, "text": Qt.IBeamCursor, "export_region": Qt.CrossCursor}
        self.view.viewport().setCursor(cursors.get(name, Qt.ArrowCursor))
        self.view.setDragMode(LabView.RubberBandDrag if name == "select" else LabView.NoDrag)
        hints = {"measure": "Measure: click the first component or point (Esc cancels)",
                 "constraint": "Constraint: click the first component",
                 "text": "Click where the text should be placed",
                 "export_region": "Drag a rectangle around the region to export"}
        if name in hints:
            self.message(hints[name], 8000)

    def _comp_at(self, item):
        while item is not None and not isinstance(item, ComponentItem):
            item = item.parentItem()
        return item

    def tool_click(self, tool: str, sp: QPointF, item):
        ci = self._comp_at(item)
        wpt = to_world(sp)
        if tool == "text":
            text, ok = QInputDialog.getMultiLineText(self, "Text annotation", "Text:")
            if ok and text.strip():
                self.mutate("Add text", lambda: self.scene_model.texts.append(
                    TextAnnotation(new_id("t"), wpt[0], wpt[1], text)))
            self.set_tool("select")
            return
        if tool == "measure":
            anchor = ("c", ci.cid) if ci is not None else ("p", self.snap_point(*wpt)[0])
            self._tool_anchor.append(anchor)
            if len(self._tool_anchor) == 1:
                self.message("Measure: click the second component or point", 8000)
                return
            (ka, va), (kb, vb) = self._tool_anchor
            mode = self.measure_mode.currentData()
            if (ka == "p" or kb == "p") and mode not in ("ref",):
                mode = "ref"
            d = Dimension(new_id("d"), a=va if ka == "c" else None, b=vb if kb == "c" else None,
                          pa=va if ka == "p" else None, pb=vb if kb == "p" else None, mode=mode)
            self.mutate("Add dimension", lambda: self.scene_model.dimensions.append(d))
            self._tool_anchor = []
            val = None
            if d.a and d.b:
                val = K.measure(self.scene_model, d.a, d.b, mode, self.result)
            elif d.pa or d.pb:
                pa = self._anchor(d.a, d.pa, mode)
                pb = self._anchor(d.b, d.pb, mode)
                val = math.dist(pa, pb)
            self.message(f"{K.MODE_LABELS.get(mode, mode)}: {self.fmt(val) if val is not None else 'not on a common beam path'}",
                         12000)
            return
        if tool == "constraint":
            if ci is None:
                self.message("Constraints connect two components - click a component", 6000)
                return
            self._tool_anchor.append(ci.cid)
            if len(self._tool_anchor) == 1:
                self.message("Constraint: click the second component", 8000)
                return
            a, b = self._tool_anchor
            self._tool_anchor = []
            self.set_tool("select")
            self.constraint_dialog(a, b)
            return

    # ------------------------------------------------------------------ context menu
    def show_context_menu(self, global_pos, item, scene_pt):
        ci = self._comp_at(item)
        m = QMenu(self)
        wpt = to_world(scene_pt)
        if ci is not None:
            if not ci.isSelected():
                self._select_ids([ci.cid])
            c = ci.comp
            m.addSection(c.name)
            for a in (self.a_cut, self.a_copy, self.a_dup, self.a_del, None, self.a_lock, self.a_group, self.a_ungroup,
                      self.a_front, self.a_back):
                m.addSeparator() if a is None else m.addAction(a)
            self._rotate_menu(m.addMenu("Rotate"))
            self._align_menu(m.addMenu("Align / distribute"))
            m.addSeparator()
            a = m.addAction("Simulate this component")
            a.setCheckable(True)
            a.setChecked(c.simulate)
            a.toggled.connect(lambda v, ids=self.selected_ids(): self.set_params_many(ids, "simulate", v))
            a = m.addAction("Show label")
            a.setCheckable(True)
            a.setChecked(c.show_label)
            a.toggled.connect(lambda v, ids=self.selected_ids(): self.set_params_many(ids, "show_label", v))
            ml = m.addMenu("Move to layer")
            for l in self.scene_model.layers:
                if l.id in ("table", "rays", "gaussian", "measure"):
                    continue
                act = ml.addAction(l.name)
                act.triggered.connect(lambda _=False, lid=l.id, ids=self.selected_ids(): self.set_params_many(ids, "layer", lid))
            m.addSeparator()
            m.addAction(self.a_place)
            m.addAction(self.a_constraint)
            if c.ctype.is_cavity:
                a = m.addAction("Optimise mode matching into this cavity…")
                a.triggered.connect(lambda: self.optimizer_dialog(c.id))
            a = m.addAction("Plot beam through this component")
            a.triggered.connect(lambda: self.plots.focus_component(c.id))
            m.addAction(self.a_assembly)
        elif isinstance(item, (DimensionItem, TextItem)):
            item.setSelected(True)
            m.addAction(self.a_del)
        else:
            a = m.addAction("Paste here")
            a.triggered.connect(lambda: self.paste(at=wpt))
            a = m.addAction("Add text here")
            a.triggered.connect(lambda: self.tool_click("text", scene_pt, None))
            m.addSeparator()
            mq = m.addMenu("Quick add")
            for tid in (self.recent_types[:6] or ["laser", "thin_lens_pos", "plane_mirror", "cube_bs", "screen"]):
                if tid in REGISTRY:
                    act = mq.addAction(REGISTRY[tid].name)
                    act.triggered.connect(lambda _=False, t=tid: self.add_component_at(t, wpt))
            m.addSeparator()
            for a in (self.a_selall, self.a_fit, self.a_table):
                m.addAction(a)
        m.exec(global_pos)

    # ------------------------------------------------------------------ view
    def fit_all(self):
        b = self.scene_model.bounds()
        t = self.scene_model.table
        if b is None:
            r = QRectF(t.origin_x * MM, -(t.origin_y + t.height) * MM, t.width * MM, t.height * MM)
        else:
            r = QRectF(QPointF(b[0] * MM, -b[3] * MM), QPointF(b[2] * MM, -b[1] * MM))
            if self.result is not None:  # beams between components (not rays escaping to infinity)
                for s in self.result.trace.segments:
                    if s.chief and s.end_comp is not None:
                        r = r.united(QRectF(to_scene(*s.p0), to_scene(*s.p1)).normalized())
        r = r.adjusted(-0.06 * r.width() - 20, -0.06 * r.height() - 20, 0.06 * r.width() + 20, 0.06 * r.height() + 20)
        self.view.fitInView(r, Qt.KeepAspectRatio)
        self.view.zoomChanged.emit(self.view.scale_factor())
        if t.enabled:
            tr = QRectF(t.origin_x * MM, -(t.origin_y + t.height) * MM, t.width * MM, t.height * MM)
            self.minimap.refit(tr.united(r))
        else:
            self.minimap.refit(r)

    def zoom_selection(self):
        its = [self.items[i] for i in self.selected_ids()]
        if not its:
            return
        r = QRectF()
        for it in its:
            r = r.united(it.sceneBoundingRect())
        self.view.fitInView(r.adjusted(-30, -30, 30, 30), Qt.KeepAspectRatio)
        self.view.zoomChanged.emit(self.view.scale_factor())

    # ------------------------------------------------------------------ files
    def confirm_discard(self) -> bool:
        if self.undo_stack.isClean():
            return True
        r = QMessageBox.question(self, "Unsaved changes", "Save changes to the current project?",
                                 QMessageBox.Save | QMessageBox.Discard | QMessageBox.Cancel)
        if r == QMessageBox.Save:
            return self.save_project()
        return r == QMessageBox.Discard

    def set_scene(self, scene: Scene, path: str | None):
        self._selection_guard = True
        self.lab.clearSelection()
        self._selection_guard = False
        for it in list(self.items.values()) + list(self.labels.values()) + list(self.dim_items.values()) + list(self.text_items.values()):
            self.lab.removeItem(it)
        self.scene_model = scene
        self.path = path
        self.items.clear()
        self.labels.clear()
        self.dim_items.clear()
        self.text_items.clear()
        self.undo_stack.clear()
        self._sync_toggles()
        self.full_sync()
        self.layers_panel.refresh()
        self.library.refresh()
        self.run_simulation()
        self.props.refresh()
        self.fit_all()
        self.update_title()

    def _sync_toggles(self):
        s = self.scene_model.sim
        for a, v in ((self.a_auto, s.auto), (self.a_rays, s.rays), (self.a_multi, s.multi_ray), (self.a_gauss, s.gaussian),
                     (self.a_sag, s.gaussian_sagittal), (self.a_int, s.intensity), (self.a_waist, s.show_waists),
                     (self.a_arrows, s.show_arrows), (self.a_cavmode, s.show_cavity_modes),
                     (self.a_snap, self.scene_model.snap.enabled),
                     (self.a_scaled, self.scene_model.view.representation == "scaled")):
            a.blockSignals(True)
            a.setChecked(v)
            a.blockSignals(False)
        self.scale_spin.blockSignals(True)
        self.scale_spin.setValue(s.gaussian_scale)
        self.scale_spin.blockSignals(False)
        u = self.scene_model.view.units if self.scene_model.view.units in LENGTH_UNITS else "mm"
        self.units_combo.blockSignals(True)
        self.units_combo.setCurrentIndex(list(LENGTH_UNITS).index(u))
        self.units_combo.blockSignals(False)

    def new_project(self):
        if not self.confirm_discard():
            return
        self.set_scene(self.default_scene(), None)

    def open_project(self, path: str | None = None):
        if not self.confirm_discard():
            return
        if not path:
            path, _ = QFileDialog.getOpenFileName(self, "Open project", self.settings.value("last_dir", ""), FILE_FILTER)
            if not path:
                return
        try:
            scene = project_io.load(path)
        except Exception as exc:
            QMessageBox.critical(self, "Cannot open project", f"{path}\n\n{exc}")
            return
        self.settings.setValue("last_dir", os.path.dirname(path))
        self._add_recent(path)
        self.set_scene(scene, path)
        self.message(f"Opened {path}")

    def open_example(self, key: str):
        from ..model.examples import EXAMPLES
        if not self.confirm_discard():
            return
        scene = EXAMPLES[key][1]()
        self.set_scene(scene, None)
        self.undo_stack.setClean()

    def save_project(self) -> bool:
        if not self.path:
            return self.save_project_as()
        try:
            project_io.save(self.scene_model, self.path)
        except Exception as exc:
            QMessageBox.critical(self, "Save failed", str(exc))
            return False
        self.undo_stack.setClean()
        self._add_recent(self.path)
        self.message(f"Saved {self.path}")
        return True

    def save_project_as(self) -> bool:
        path, _ = QFileDialog.getSaveFileName(self, "Save project", self.path or os.path.join(
            self.settings.value("last_dir", ""), "setup.olab"), FILE_FILTER)
        if not path:
            return False
        if not os.path.splitext(path)[1]:
            path += ".olab"
        self.path = path
        self.settings.setValue("last_dir", os.path.dirname(path))
        return self.save_project()

    def _add_recent(self, path):
        rec = [p for p in (self.settings.value("recent_files", []) or []) if p != path]
        rec.insert(0, path)
        self.settings.setValue("recent_files", rec[:10])

    def _fill_recent(self):
        self.m_recent.clear()
        rec = self.settings.value("recent_files", []) or []
        if isinstance(rec, str):
            rec = [rec]
        for p in rec:
            a = self.m_recent.addAction(p)
            a.triggered.connect(lambda _=False, p=p: self.open_project(p))
        if not rec:
            self.m_recent.addAction("(none)").setEnabled(False)

    def _fill_examples(self):
        from ..model.examples import EXAMPLES
        self.m_examples.clear()
        for key, (title, _fn) in EXAMPLES.items():
            a = self.m_examples.addAction(title)
            a.triggered.connect(lambda _=False, k=key: self.open_example(k))

    # ------------------------------------------------------------------ autosave / crash recovery
    def _write_lock(self):
        try:
            self._lock_file.write_text(json.dumps({"pid": os.getpid(), "time": time.time()}), encoding="utf-8")
        except OSError:
            pass

    def autosave(self):
        if self.undo_stack.isClean():
            return
        try:
            project_io.save(self.scene_model, self.autosave_dir / "autosave.olab")
            (self.autosave_dir / "autosave.meta.json").write_text(
                json.dumps({"path": self.path, "time": time.time()}), encoding="utf-8")
        except Exception as exc:  # pragma: no cover
            self.message(f"Autosave failed: {exc}")

    def offer_crash_recovery(self):
        auto = self.autosave_dir / "autosave.olab"
        crashed = self._lock_file.exists()
        self._write_lock()
        if not (crashed and auto.exists()):
            return
        meta = {}
        try:
            meta = json.loads((self.autosave_dir / "autosave.meta.json").read_text(encoding="utf-8"))
        except Exception:
            pass
        when = time.strftime("%Y-%m-%d %H:%M", time.localtime(meta.get("time", auto.stat().st_mtime)))
        r = QMessageBox.question(self, "Recover unsaved work",
                                 f"The previous session did not end normally.\nAn autosave from {when} exists"
                                 f"{' for ' + meta['path'] if meta.get('path') else ''}.\n\nRestore it?")
        if r == QMessageBox.Yes:
            try:
                scene = project_io.load(auto)
                self.set_scene(scene, None)
                self.push_snapshot(Scene(), "Recovered autosave")
            except Exception as exc:
                QMessageBox.warning(self, "Recovery failed", str(exc))

    def closeEvent(self, ev):
        if not self.confirm_discard():
            ev.ignore()
            return
        try:
            self._lock_file.unlink(missing_ok=True)
            (self.autosave_dir / "autosave.olab").unlink(missing_ok=True)
        except OSError:
            pass
        for t in (self.sim_timer, self.sel_timer, self.autosave_timer):
            t.stop()
        super().closeEvent(ev)

    def dispose(self):
        """Release graphics items in a defined order (avoids crashes at interpreter exit)."""
        for t in (self.sim_timer, self.sel_timer, self.autosave_timer):
            t.stop()
        self.minimap.setScene(None)
        self.view.setScene(None)
        for it in list(self.lab.items()):
            if it.parentItem() is None:
                self.lab.removeItem(it)
        self.items.clear()
        self.labels.clear()
        self.dim_items.clear()
        self.text_items.clear()
        self.rays_item = self.gauss_item = self.handle = None
        self.lab.deleteLater()

    # ------------------------------------------------------------------ export
    def export_dialog(self, region: QRectF | None = None):
        from .dialogs import ExportDialog
        dlg = ExportDialog(self, region)
        dlg.exec()

    def export_region_selected(self, rect: QRectF):
        self.set_tool("select")
        self.export_dialog(rect)

    def export_data(self):
        from .dialogs import export_simulation_data
        export_simulation_data(self)

    # ------------------------------------------------------------------ dialogs
    def place_relative_dialog(self):
        from .dialogs import PlaceRelativeDialog
        comps = self.selected_components()
        if not comps:
            QMessageBox.information(self, "Place relative", "Select the component(s) to place first.")
            return
        PlaceRelativeDialog(self, comps).exec()

    def constraint_dialog(self, a: str | None = None, b: str | None = None):
        from .dialogs import ConstraintDialog
        if a is None or b is None:
            ids = self.selected_ids()
            if len(ids) != 2:
                QMessageBox.information(self, "Distance constraint",
                                        "Select exactly two components (or use the Constraint tool, key C).")
                return
            a, b = ids
        ConstraintDialog(self, a, b).exec()

    def optimizer_dialog(self, cavity_id: str | None = None):
        from .dialogs import OptimizerDialog
        OptimizerDialog(self, cavity_id if isinstance(cavity_id, str) else None).exec()

    def tolerance_dialog(self):
        from .dialogs import ToleranceDialog
        ToleranceDialog(self).exec()

    def knife_edge_dialog(self):
        from .dialogs import KnifeEdgeDialog
        KnifeEdgeDialog(self).exec()

    def table_dialog(self):
        from .dialogs import TableDialog
        TableDialog(self).exec()

    def sim_settings_dialog(self):
        from .dialogs import SimSettingsDialog
        SimSettingsDialog(self).exec()

    def show_shortcuts(self):
        rows = []
        for a in self.findChildren(QAction):
            if a.shortcut().toString():
                rows.append((a.text().replace("&", ""), a.shortcut().toString()))
        rows += [("Nudge selection", "Arrow keys (Ctrl: 0.1 mm, Shift: one hole spacing)"),
                 ("Rotate selection by the angle step", "R / Shift+R"), ("Pan", "Middle mouse, Space + drag, Shift + wheel"),
                 ("Zoom at cursor", "Mouse wheel / pinch"), ("Suspend snapping while dragging", "Alt"),
                 ("Cancel tool", "Esc")]
        txt = "<table>" + "".join(f"<tr><td>{n}</td><td>&nbsp;&nbsp;<b>{k}</b></td></tr>" for n, k in sorted(set(rows))) + "</table>"
        QMessageBox.information(self, "Keyboard shortcuts", txt)

    def show_capabilities(self):
        from ..model.components import capability_text
        groups: dict[str, list[str]] = {}
        for ct in REGISTRY.values():
            groups.setdefault(ct.capability, []).append(ct.name)
        txt = ""
        for cap in ("full", "geometric", "visual"):
            txt += f"<h4>{capability_text(cap)}</h4><p>{', '.join(sorted(groups.get(cap, [])))}</p>"
        txt += ("<p><b>Not simulated:</b> interference, diffraction beyond the grating equation, polarisation-dependent "
                "coatings beyond the given R/T values, thermal effects, nonlinear conversion. See PHYSICS.md.</p>")
        QMessageBox.information(self, "Simulation capabilities", txt)

    def show_about(self):
        QMessageBox.about(self, f"About {APP_NAME}",
                          f"<h3>{APP_NAME} {__version__}</h3><p>2-D optical table designer with geometric ray "
                          "tracing, Gaussian ABCD propagation, resonator analysis, mode matching and optimisation.</p>"
                          "<p>Component artwork: original drawings, style inspired by the Inkscape ComponentLibrary "
                          "by Alexander Franzen (CC BY-NC 3.0, not redistributed).</p>")


def _dist_to_seg(s, x, y):
    t = max(0.0, min(s.length, (x - s.p0[0]) * s.d[0] + (y - s.p0[1]) * s.d[1]))
    return math.hypot(s.p0[0] + s.d[0] * t - x, s.p0[1] + s.d[1] * t - y)


def _cavity_only_batches(res, sim):
    """Draw cavity eigenmodes even when Gaussian propagation of the sources is off."""
    class _Shim:
        pass
    shim = _Shim()
    shim.gaussian = object()
    shim.trace = type("T", (), {"segments": []})()
    shim.cavities = res.cavities
    from . import render_sim
    sim2 = type("S", (), dict(vars(sim)))()
    for k, v in vars(sim).items():
        setattr(sim2, k, v)
    sim2.show_waists = False
    out, grads = [], []
    try:
        out, grads = render_sim.gaussian_batches(shim, sim2, res.overlays)
    except Exception:
        pass
    return out, grads
