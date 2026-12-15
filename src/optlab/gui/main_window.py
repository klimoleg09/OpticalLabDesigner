"""Main window: the controller between the scene model, the canvas, the
panels and the simulation.

Undo/redo uses whole-scene snapshots (deep copies of the model).  Scenes of a
few hundred components copy in well under a millisecond per component, which
keeps the editing code simple and every operation reliably undoable.
"""
from __future__ import annotations

import html
import json
import math
import os
import time
import traceback
from pathlib import Path

from PySide6.QtCore import QEasingCurve, QLockFile, QPointF, QRectF, QSettings, QSize, QStandardPaths, Qt, QTimer, QVariantAnimation
from PySide6.QtGui import (QAction, QActionGroup, QColor, QGuiApplication, QIcon, QKeySequence, QPainter, QPainterPath,
                           QPainterPathStroker, QPalette,
                           QPixmap, QTransform, QUndoCommand, QUndoStack)
from PySide6.QtWidgets import (QApplication, QComboBox, QDialog, QDialogButtonBox, QDockWidget, QDoubleSpinBox, QFileDialog, QHBoxLayout,
                               QInputDialog, QLabel, QMainWindow, QMenu, QMessageBox, QPushButton, QSizePolicy, QSplitter, QStyle,
                               QTabWidget, QToolBar, QToolButton, QVBoxLayout, QWidget, QWidgetAction)

from . import icons, theme
from .. import APP_NAME, __version__
from ..model import constraints as K
from ..model import project_io
from ..model.component import CATEGORIES, REGISTRY, Component, make_component, new_id
from ..model.scene import Dimension, DistanceConstraint, Scene, TextAnnotation
from ..model.simulation import SimResult, beam_distance, simulate
from ..units import LENGTH_LABELS, LENGTH_UNITS, fmt_length
from .canvas import (DIM_STYLES, MIME_COMPONENT, ComponentItem, DimensionItem, LabelItem, LabScene, LabView,
                     Minimap, RaysItem, RotationHandle, TextItem, Z_TEXT, to_scene, to_world)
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


def _str_list(v) -> list[str]:
    if v is None or v == "":
        return []
    if isinstance(v, str):
        return [v]
    return [str(x) for x in v]


LAYOUT_VERSION = 2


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
                 settings_path: str | None = None, *, embedded: bool = False):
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
        self._recovery_root = data_dir / "autosave"
        self.autosave_dir = self._recovery_root / new_id("session")
        self._session_lock = None
        if not embedded:
            self.autosave_dir.mkdir(parents=True)
            self._session_lock = QLockFile(str(self.autosave_dir / "owner.lock"))
            self._session_lock.setStaleLockTime(0)
            if not self._session_lock.tryLock(0):
                raise OSError("Could not lock this window's recovery directory")
        self.theme_mode = self.settings.value("theme", "light") or "light"
        theme.apply_theme(self.theme_mode)
        self.favorites: list[str] = _str_list(self.settings.value("favorites", []))
        self.recent_types: list[str] = _str_list(self.settings.value("recent_types", []))
        self.favorite_parts: list[str] = _str_list(self.settings.value("favorite_parts", []))
        self.recent_parts: list[str] = _str_list(self.settings.value("recent_parts", []))
        try:
            self.type_counts: dict[str, int] = dict(json.loads(self.settings.value("type_counts", "{}") or "{}"))
        except (TypeError, ValueError):
            self.type_counts = {}
        self._canvas_only_state = None
        self._view_history: list[tuple[float, QPointF]] = []
        self._anim: QVariantAnimation | None = None
        self.animations = QGuiApplication.platformName() not in ("offscreen", "minimal")

        self.undo_stack = QUndoStack(self)
        self.undo_stack.setUndoLimit(300)
        self.undo_stack.cleanChanged.connect(lambda _c: self.update_title())

        self.lab = LabScene(self)
        self.view = LabView(self.lab, self)
        self.rays_item = RaysItem("rays")
        self.gauss_item = RaysItem("gaussian")
        self.lab.addItem(self.rays_item)
        self.lab.addItem(self.gauss_item)
        self.handle = RotationHandle(self)
        self.lab.addItem(self.handle)
        self.minimap = Minimap(self.lab, self.view, self)
        self.minimap.setParent(self.view.viewport())
        self.view.cursorMoved.connect(self.on_cursor_moved)
        self.view.zoomChanged.connect(self._on_zoom_changed)

        self.sim_timer = QTimer(self)
        self.sim_timer.setSingleShot(True)
        self.sim_timer.timeout.connect(self.run_simulation)
        self._navigation_timer = QTimer(self)
        self._navigation_timer.setSingleShot(True)
        self._navigation_timer.timeout.connect(self.finish_navigation)
        self.sel_timer = QTimer(self)
        self.sel_timer.setSingleShot(True)
        self.sel_timer.timeout.connect(self.on_selection_changed)
        self.autosave_timer = QTimer(self)
        self.autosave_timer.timeout.connect(self.autosave)
        if not embedded:
            self.autosave_timer.start(60_000)

        self._build_panels()
        self._build_actions()
        self._build_menus()
        self._build_toolbars()
        self._build_statusbar()
        self.apply_theme()
        scr = QGuiApplication.primaryScreen()
        av = scr.availableGeometry() if scr is not None else None
        if av is not None:
            self.resize(min(1600, av.width() - 40), min(960, av.height() - 40))
        else:
            self.resize(1500, 920)
        self._restore_layout()
        self.nav.btns["minimap"].setChecked(self.a_minimap.isChecked())
        self.full_sync()
        self.run_simulation()
        QTimer.singleShot(0, lambda: self.fit_all(animate=False))
        self.update_title()
        if embedded:
            for action in (self.a_new, self.a_open, self.a_save, self.a_save_as, self.a_quit,
                           self.m_examples.menuAction(), self.m_recent.menuAction()):
                action.setEnabled(False)
        elif restore_prompt:
            QTimer.singleShot(300, self.offer_crash_recovery)

    # ------------------------------------------------------------------ setup
    @staticmethod
    def default_scene() -> Scene:
        s = Scene()
        s.metadata["title"] = "Untitled setup"
        return s

    def _build_panels(self):
        from .catalog_panel import CatalogPanel
        from .drawer import AnalysisDrawer
        from .library import LeftSidebar, LibraryPanel, MyPartsPanel
        from .overlays import EmptyState, ExaggerationBadge, NavControls, OutdatedBadge
        from .panels import LayersPanel, PropertiesPanel, ResultsPanel
        from .plots import PlotPanel
        self.library = LibraryPanel(self)
        self.catalog = CatalogPanel(self)
        self.my_parts = MyPartsPanel(self)
        self.sidebar = LeftSidebar(self, self.library, self.catalog, self.my_parts)
        self.props = PropertiesPanel(self)
        self.layers_panel = LayersPanel(self)
        self.results = ResultsPanel(self)
        self.plots = PlotPanel(self)

        # central area: vertical tool strip | canvas over the collapsible analysis drawer
        central = QWidget()
        hl = QHBoxLayout(central)
        hl.setContentsMargins(0, 0, 0, 0)
        hl.setSpacing(0)
        self.tool_strip = QToolBar("Tools")
        self.tool_strip.setObjectName("tool_strip")
        self.tool_strip.setOrientation(Qt.Vertical)
        self.tool_strip.setProperty("role", "tools")
        self.tool_strip.setIconSize(QSize(20, 20))
        self.tool_strip.setMovable(False)
        hl.addWidget(self.tool_strip)
        self.vsplit = QSplitter(Qt.Vertical)
        self.vsplit.setChildrenCollapsible(False)
        self.vsplit.setHandleWidth(1)
        self.vsplit.addWidget(self.view)
        self.drawer = AnalysisDrawer(self, self.vsplit)
        self.vsplit.addWidget(self.drawer)
        self.vsplit.setStretchFactor(0, 1)
        self.vsplit.setStretchFactor(1, 0)
        hl.addWidget(self.vsplit, 1)
        self.setCentralWidget(central)
        self.drawer.add_page("plots", "Beam plots", self.plots)
        self.drawer.add_page("cavities", "Mode matching", self.results.cav_page)
        self.drawer.add_page("warnings", "Diagnostics", self.results.warn)
        self.drawer.add_page("detectors", "Detectors & fibres", self.results.det)
        self.drawer.add_page("constraints", "Constraints", self.results.con)
        self.drawer.pageChanged.connect(lambda k: self.plots.refresh_if_dirty() if k == "plots" else None)
        self.drawer.toggled.connect(lambda v: self.plots.refresh_if_dirty() if v and self.drawer.current() == "plots"
                                    else None)

        def dock(title, w, area, name):
            d = QDockWidget(title, self)
            d.setObjectName(name)
            d.setWidget(w)
            d.setFeatures(QDockWidget.DockWidgetMovable | QDockWidget.DockWidgetFloatable |
                          QDockWidget.DockWidgetClosable)
            self.addDockWidget(area, d)
            return d

        self.dock_library = dock("Library", self.sidebar, Qt.LeftDockWidgetArea, "library_v2")
        self.dock_catalog = self.dock_library          # the catalogue is a page of the library sidebar
        self.dock_props = dock("Inspector", self.props, Qt.RightDockWidgetArea, "inspector_v2")
        self.dock_layers = dock("Layers", self.layers_panel, Qt.RightDockWidgetArea, "layers_v2")
        self.tabifyDockWidget(self.dock_props, self.dock_layers)
        self.dock_props.raise_()
        self.resizeDocks([self.dock_library], [300], Qt.Horizontal)
        self.resizeDocks([self.dock_props], [320], Qt.Horizontal)

        vp = self.view.viewport()
        self.nav = NavControls(self, vp)
        self.empty_state = EmptyState(self, vp)
        self.badge = ExaggerationBadge(vp)
        self.outdated = OutdatedBadge(vp)
        from .placement import PlacementBar
        self.placement = PlacementBar(self, vp)

    def _act(self, text, slot=None, shortcut=None, checkable=False, checked=False, tip="", icon=None):
        a = QAction(text, self)
        if shortcut:
            a.setShortcut(QKeySequence(shortcut))
            a.setShortcutContext(Qt.WindowShortcut)
        if checkable:
            a.setCheckable(True)
            a.setChecked(checked)
        if tip or shortcut:
            sc = a.shortcut().toString(QKeySequence.NativeText) if shortcut else ""
            full = (tip or text.replace("&", "").replace("…", "")) + (f"  ({sc})" if sc else "")
            a.setToolTip(full)
            a.setStatusTip(tip or full)
        if icon is not None:
            a.setIcon(icons.icon(icon))
            self._icon_actions[a] = icon
        if slot is not None:
            (a.toggled if checkable else a.triggered).connect(slot)
        self.addAction(a)
        return a

    def _build_actions(self):
        sim = self.scene_model.sim
        A = self._act
        self._icon_actions = {}
        self.a_new = A("&New", self.new_project, "Ctrl+N", tip="New project", icon="new")
        self.a_open = A("&Open…", self.open_project, "Ctrl+O", tip="Open project", icon="open")
        self.a_save = A("&Save", self.save_project, "Ctrl+S", tip="Save project", icon="save")
        self.a_save_as = A("Save &as…", self.save_project_as, "Ctrl+Shift+S")
        self.a_export = A("&Export image…", self.export_dialog, "Ctrl+E", tip="Export PNG / SVG / PDF", icon="export")
        self.a_export_data = A("Export simulation data (CSV/JSON)…", self.export_data)
        self.a_quit = A("&Quit", self.close, "Ctrl+Q")
        self.a_undo = self.undo_stack.createUndoAction(self, "&Undo")
        self.a_undo.setShortcut(QKeySequence.Undo)
        self.a_undo.setIcon(icons.icon("undo"))
        self._icon_actions[self.a_undo] = "undo"
        self.a_redo = self.undo_stack.createRedoAction(self, "&Redo")
        self.a_redo.setShortcuts([QKeySequence("Ctrl+Y"), QKeySequence("Ctrl+Shift+Z")])
        self.a_redo.setIcon(icons.icon("redo"))
        self._icon_actions[self.a_redo] = "redo"
        self.addAction(self.a_undo)
        self.addAction(self.a_redo)
        self.a_cut = A("Cu&t", self.cut, "Ctrl+X")
        self.a_copy = A("&Copy", self.copy, "Ctrl+C")
        self.a_paste = A("&Paste", lambda: self.paste(), "Ctrl+V")
        self.a_dup = A("&Duplicate", self.duplicate, "Ctrl+D")
        self.a_del = A("De&lete", self.delete_selection, "Del")
        self.a_selall = A("Select &all", self.select_all, "Ctrl+A")
        self.a_group = A("&Group", self.group_selection, "Ctrl+G")
        self.a_ungroup = A("&Ungroup", self.ungroup_selection, "Ctrl+Shift+G")
        self.a_lock = A("Lock / unlock", self.toggle_lock, "Ctrl+L", icon="lock")
        self.a_front = A("Bring to front", lambda: self.z_order(+1), "Ctrl+]")
        self.a_back = A("Send to back", lambda: self.z_order(-1), "Ctrl+[")
        self.a_place = A("Place relative to…", self.place_relative_dialog, "Ctrl+P", icon="place",
                         tip="Position the selection at a distance from another component (absolute direction or "
                             "along the beam)")
        self.a_exact = A("Exact placement on the beam", self.exact_placement, "E", icon="place",
                         tip="Type the distance from the previous component along the beam, the lateral offset "
                             "and the angle of the selected component (E)")
        self.a_replace_lens = A("Replace lens from catalogue…", lambda: self.replace_lens_dialog())
        self.a_lens_gaps = A("Set lens distances…", lambda: self.lens_gaps_dialog())
        self.a_constraint = A("Add distance constraint…", self.constraint_dialog, "Ctrl+K", icon="constraint")
        self.a_assembly = A("Save selection as assembly…", self.save_assembly)
        # tools (vertical strip)
        self.tool_group = QActionGroup(self)
        self.tool_actions = {}
        for name, label, key, tip, ic in (
                ("select", "Select", "V", "Select, move (drag) and rubber-band select", "select"),
                ("pan", "Pan", "H", "Pan the view (also: right- or middle-drag, Space+drag, W A S D keys)", "pan"),
                ("measure", "Measure distance", "M", "Click two components or points to add a dimension", "measure"),
                ("angle", "Measure angle", "Shift+M", "Click three points (vertex second) to measure an angle",
                 "angle"),
                ("constraint", "Distance constraint", "C", "Click two components to add a distance constraint",
                 "constraint"),
                ("text", "Text", "T", "Click to place a text annotation", "text"),
                ("refpoint", "Reference point", "P", "Click to place a labelled reference marker", "refpoint"),
                ("export_region", "Export region", "X", "Drag a rectangle to export exactly that region", "region")):
            a = A(label, (lambda _=False, n=name: self.set_tool(n)), key, checkable=True, checked=(name == "select"),
                  tip=tip, icon=ic)
            self.tool_group.addAction(a)
            self.tool_actions[name] = a
        self.measure_mode_key = "ref"
        # simulation toggles
        self.a_simulate = A("Simulate now", self.run_simulation, "F5", tip="Run ray tracing and Gaussian propagation",
                            icon="simulate")
        self.a_auto = A("Automatic simulation", self.set_auto, checkable=True, checked=sim.auto,
                        tip="Recalculate after every change", icon="auto")
        self.a_rays = A("Rays", lambda v: self.set_sim("rays", v), "Ctrl+1", True, sim.rays,
                        tip="Show the traced central rays", icon="rays")
        self.a_multi = A("Multi-ray bundle", lambda v: self.set_sim("multi_ray", v), "Ctrl+2", True, sim.multi_ray,
                         tip="Trace auxiliary rays of each source (geometric bundle)", icon="multiray")
        self.a_gauss = A("Gaussian", lambda v: self.set_sim("gaussian", v), "Ctrl+3", True, sim.gaussian,
                         tip="Gaussian beam propagation (ABCD, q parameter) along all chief rays", icon="gaussian")
        self.a_sag = A("Show sagittal plane", lambda v: self.set_sim("gaussian_sagittal", v), None, True,
                       sim.gaussian_sagittal,
                       tip="Draw the sagittal (vertical) instead of the tangential (table-plane) beam radius")
        self.a_int = A("Intensity gradient", lambda v: self.set_sim("intensity", v), None, True, sim.intensity)
        self.a_waist = A("Waist markers", lambda v: self.set_sim("show_waists", v), None, True, sim.show_waists)
        self.a_useful = A("Hide stray returns (display only)", lambda v: self.set_sim("hide_return_beams", v),
                          "Ctrl+4", True, sim.hide_return_beams,
                          tip="Hide unwanted returns on the canvas. Detector powers and diagnostics use the physical trace.")
        self.a_arrows = A("Direction arrows", lambda v: self.set_sim("show_arrows", v), None, True, sim.show_arrows)
        self.a_cavmode = A("Cavity eigenmodes", lambda v: self.set_sim("show_cavity_modes", v), None, True,
                           sim.show_cavity_modes)
        # view
        self.a_fit = A("Fit setup", self.fit_setup, "F", tip="Fit the components and beams into the view", icon="fit")
        self.a_fit_table = A("Fit optical table", self.fit_table, "Ctrl+0", icon="fit_table")
        self.a_zoom_sel = A("Fit selection", self.zoom_selection, "Shift+F", icon="fit_sel")
        self.a_prev_view = A("Previous view", self.previous_view, icon="prev_view")
        self.a_zoom_in = A("Zoom in", lambda: self.view.zoom_by(1.25), "Ctrl++", icon="zoom_in")
        self.a_zoom_out = A("Zoom out", lambda: self.view.zoom_by(0.8), "Ctrl+-", icon="zoom_out")
        # G, not S: W A S D pan the canvas
        self.a_snap = A("Snapping", lambda v: self.set_snap("enabled", v), "G", True, self.scene_model.snap.enabled,
                        tip="Snap to holes, beams and components (hold Alt while dragging to suspend)", icon="magnet")
        self.a_minimap = A("Mini-map", self.set_minimap, None, True,
                           self.settings.value("minimap", "true") in (True, "true"), icon="minimap")
        self.a_smooth_navigation = A("Smooth navigation", self.set_smooth_navigation, None, True,
                                     self.scene_model.view.smooth_navigation,
                                     tip="Simplify the table and Gaussian drawing while panning or zooming")
        self.a_canvas_only = A("Canvas only\tTab", self.toggle_canvas_only, None, True, False,
                               tip="Hide sidebars, toolbars and the analysis drawer (Tab on the canvas)",
                               icon="canvas_only")
        self.a_drawer = A("Analysis drawer", lambda: self.drawer.toggle(), "Ctrl+J",
                          tip="Expand or collapse the analysis drawer", icon="analysis")
        self.a_left = A("Library sidebar", None, "Ctrl+Shift+L", True, True, icon="panel_left")
        self.a_right = A("Inspector sidebar", None, "Ctrl+Shift+I", True, True, icon="panel_right")
        self.a_table = A("Table && workspace settings…", self.table_dialog, icon="settings")
        self.a_simset = A("Simulation settings…", self.sim_settings_dialog, icon="settings")
        # theme (application) - independent of the table appearance
        self.theme_group = QActionGroup(self)
        self.theme_actions = {}
        for key, label in (("light", "Light"), ("dark", "Dark"), ("system", "Follow system")):
            a = QAction(label, self, checkable=True, checked=(self.theme_mode == key))
            a.triggered.connect(lambda _=False, k=key: self.set_theme(k))
            self.theme_group.addAction(a)
            self.theme_actions[key] = a
        self.a_dark = A("Dark interface", lambda v: self.set_theme("dark" if v else "light"), None, True, self.dark,
                        tip="Toggle the dark application theme (the optical table keeps its own appearance)",
                        icon="theme")
        # representation of components
        self.rep_group = QActionGroup(self)
        self.rep_actions = {}
        for key, label, tip in (("schematic", "Schematic symbols", "Clean symbols with a minimum visible size"),
                                ("laboratory", "Laboratory (true scale + mounts)",
                                 "True-scale components with posts and mounts"),
                                ("scaled", "Physical geometry", "True-scale optical surfaces, apertures and thicknesses")):
            a = QAction(label, self, checkable=True, checked=(self.scene_model.view.representation == key))
            a.setStatusTip(tip)
            a.triggered.connect(lambda _=False, k=key: self.set_representation(k))
            self.rep_group.addAction(a)
            self.rep_actions[key] = a
        # analysis
        self.a_opt = A("Optimise mode matching…", self.optimizer_dialog, "Ctrl+Shift+O")
        self.a_tol = A("Tolerance analysis…", self.tolerance_dialog)
        self.a_knife = A("Import knife-edge measurement…", self.knife_edge_dialog)
        self.a_find_part = A("Find vendor part…", lambda: self.show_catalog(), "Ctrl+Shift+F", icon="catalog")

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
        for a in (self.a_exact, self.a_place, self.a_replace_lens, self.a_lens_gaps, self.a_constraint, self.a_assembly):
            m.addAction(a)
        m = mb.addMenu("&View")
        for a in (self.a_fit, self.a_fit_table, self.a_zoom_sel, self.a_prev_view, self.a_zoom_in, self.a_zoom_out):
            m.addAction(a)
        m.addSeparator()
        mr = m.addMenu("Component &representation")
        for a in self.rep_actions.values():
            mr.addAction(a)
        self.m_table_look = m.addMenu("&Table appearance")
        self._fill_table_menu(self.m_table_look)
        mt = m.addMenu("Interface &theme")
        for a in self.theme_actions.values():
            mt.addAction(a)
        mu = m.addMenu("Display &units")
        g = QActionGroup(self)
        for u in LENGTH_UNITS:
            a = QAction(LENGTH_LABELS[u], self, checkable=True, checked=(u == self.scene_model.view.units))
            a.triggered.connect(lambda _=False, u=u: self.set_units(u))
            g.addAction(a)
            mu.addAction(a)
        m.addSeparator()
        for a in (self.a_left, self.a_right, self.a_drawer, self.a_minimap, self.a_smooth_navigation, self.a_canvas_only):
            m.addAction(a)
        m.addAction(self.dock_layers.toggleViewAction())
        m.addSeparator()
        m.addAction(self.a_table)
        m = mb.addMenu("&Insert")
        for tid in ("laser", "thin_lens_pos", "plano_convex", "achromat", "plane_mirror", "concave_mirror",
                    "cube_bs", "pbs", "hwp", "iris", "screen", "camera", "fabry_perot"):
            if tid in REGISTRY:
                m.addAction(REGISTRY[tid].name).triggered.connect(lambda _=False, t=tid: self.insert_entry("type", t))
        m.addSeparator()
        m.addAction(self.a_find_part)
        a = QAction("Search component library…", self, shortcut="Ctrl+Shift+K")
        a.triggered.connect(self.focus_library_search)
        self.addAction(a)
        m.addAction(a)
        m.addSeparator()
        for k in ("text", "refpoint", "measure", "angle"):
            m.addAction(self.tool_actions[k])
        m.addAction(self.a_constraint)
        m = mb.addMenu("&Tools")
        for a in self.tool_actions.values():
            m.addAction(a)
        self.m_measure_mode = m.addMenu("Distance definition for measurements")
        self._fill_measure_menu(self.m_measure_mode)
        m.addSeparator()
        m.addAction(self.a_snap)
        ms = m.addMenu("Snap targets")
        self._fill_snap_menu(ms)
        m = mb.addMenu("&Simulation")
        for a in (self.a_simulate, self.a_auto, None, self.a_rays, self.a_multi, self.a_useful, self.a_arrows, None,
                  self.a_gauss,
                  self.a_sag, self.a_int, self.a_waist, self.a_cavmode, None, self.a_simset):
            m.addSeparator() if a is None else m.addAction(a)
        m = mb.addMenu("&Analysis")
        for key, title in (("plots", "Beam plots"), ("cavities", "Resonators && mode matching"),
                           ("warnings", "Diagnostics && warnings"), ("detectors", "Detectors && fibres"),
                           ("constraints", "Constraints")):
            a = QAction(title, self)
            a.triggered.connect(lambda _=False, k=key: self.drawer.open(k))
            m.addAction(a)
        m.addAction(self.a_drawer)
        m.addSeparator()
        for a in (self.a_opt, self.a_tol, self.a_knife):
            m.addAction(a)
        m.addAction("Optional optical diagnostics…").triggered.connect(self.optical_diagnostics)
        m.addAction("Alignment and power balance…").triggered.connect(lambda: self.optical_diagnostics(3))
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
        self.a_left.toggled.connect(lambda v: self.dock_library.setVisible(v))
        self.a_right.toggled.connect(lambda v: (self.dock_props.setVisible(v), self.dock_layers.setVisible(v)))
        self.dock_library.visibilityChanged.connect(lambda v: self._sync_check(self.a_left, self.dock_library))
        self.dock_props.visibilityChanged.connect(lambda v: self._sync_check(self.a_right, self.dock_props,
                                                                             self.dock_layers))

    def _sync_check(self, action, *docks):
        if self._canvas_only_state is not None:
            return
        v = any(not d.isHidden() for d in docks)
        if action.isChecked() != v:
            action.blockSignals(True)
            action.setChecked(v)
            action.blockSignals(False)

    def _fill_table_menu(self, m: QMenu):
        if hasattr(self, "table_style_actions"):
            for action in self.table_style_actions.values():
                m.addAction(action)
            m.addSeparator()
            for action in (self.a_table_visible, self.a_axes, self.a_grid):
                m.addAction(action)
            m.addSeparator()
            m.addAction(self.a_table)
            return
        g = QActionGroup(self)
        self.table_style_actions = {}
        for key, label in (("optical_table", "Light stainless optical table"), ("dark", "Dark optical table"),
                           ("breadboard", "Aluminium breadboard"), ("grid", "Engineering grid"),
                           ("white", "Plain schematic (white)")):
            a = QAction(label, self, checkable=True, checked=(self.scene_model.table.style == key))
            a.triggered.connect(lambda _=False, k=key: self.set_table_style(k))
            g.addAction(a)
            m.addAction(a)
            self.table_style_actions[key] = a
        m.addSeparator()
        a = QAction("Show optical table", self, checkable=True, checked=self.scene_model.table.enabled)
        a.toggled.connect(lambda v: self.set_table_attr("enabled", v))
        m.addAction(a)
        self.a_table_visible = a
        a = QAction("Coordinate axes", self, checkable=True, checked=self.scene_model.table.show_axes)
        a.toggled.connect(lambda v: self.set_table_attr("show_axes", v))
        m.addAction(a)
        self.a_axes = a
        a = QAction("Grid overlay", self, checkable=True, checked=self.scene_model.table.show_grid)
        a.toggled.connect(lambda v: self.set_table_attr("show_grid", v))
        m.addAction(a)
        self.a_grid = a
        m.addSeparator()
        m.addAction(self.a_table)

    def _fill_snap_menu(self, ms: QMenu):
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

    def _fill_measure_menu(self, m: QMenu):
        g = QActionGroup(self)
        for k, v in K.MODE_LABELS.items():
            a = QAction(v, self, checkable=True, checked=(k == self.measure_mode_key))
            a.triggered.connect(lambda _=False, k=k: self.set_measure_mode(k))
            g.addAction(a)
            m.addAction(a)

    def set_measure_mode(self, key: str):
        self.measure_mode_key = key
        self.message(f"Measurements use: {K.MODE_LABELS.get(key, key)}", 4000)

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

    def _menu_button(self, tb: QToolBar, action: QAction, menu: QMenu, text: bool = False):
        # The menu belongs to the tool button, never to the action: the same action also sits in the menu
        # bar (and inside this very menu), and a QAction carrying a menu turns into an empty submenu there.
        tb.addAction(action)
        b = tb.widgetForAction(action)
        if isinstance(b, QToolButton):
            b.setMenu(menu)
            b.setPopupMode(QToolButton.MenuButtonPopup)
            if text:
                b.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        return b

    def _build_toolbars(self):
        tb = QToolBar("Main", self)
        tb.setObjectName("tb_main_v2")
        tb.setMovable(False)
        tb.setIconSize(QSize(20, 20))
        tb.setToolButtonStyle(Qt.ToolButtonIconOnly)
        self.addToolBar(tb)
        self.main_toolbar = tb
        for a in (self.a_new, self.a_open, self.a_save, None, self.a_undo, self.a_redo, None):
            tb.addSeparator() if a is None else tb.addAction(a)
        ms = QMenu(self)
        self._fill_snap_menu(ms)
        self._menu_button(tb, self.a_snap, ms)
        mf = QMenu(self)
        for a in (self.a_fit, self.a_fit_table, self.a_zoom_sel, self.a_prev_view):
            mf.addAction(a)
        self._menu_button(tb, self.a_fit, mf)
        mt = QMenu(self)
        self._fill_table_menu(mt)
        self.a_table_btn = QAction(icons.icon("table"), "Table", self)
        self._icon_actions[self.a_table_btn] = "table"
        self.a_table_btn.setToolTip("Optical table appearance and settings")
        self.a_table_btn.triggered.connect(self.table_dialog)
        self._menu_button(tb, self.a_table_btn, mt)
        tb.addSeparator()
        for a in (self.a_simulate, self.a_auto):
            tb.addAction(a)
        mr = QMenu(self)
        for a in (self.a_multi, self.a_useful, self.a_arrows):
            mr.addAction(a)
        self._menu_button(tb, self.a_rays, mr, text=True)
        mg = QMenu(self)
        for a in (self.a_int, self.a_waist, self.a_cavmode, None, self.a_sag):
            mg.addSeparator() if a is None else mg.addAction(a)
        mg.addSeparator()
        wa = QWidgetAction(self)
        w = QWidget()
        hl = QHBoxLayout(w)
        hl.setContentsMargins(24, 2, 10, 2)
        hl.addWidget(QLabel("Envelope drawn ×"))
        self.scale_spin = QDoubleSpinBox()
        self.scale_spin.setDecimals(1)
        self.scale_spin.setRange(1.0, 1000.0)
        self.scale_spin.setValue(self.scene_model.sim.gaussian_scale)
        self.scale_spin.setToolTip("Visual exaggeration of the drawn Gaussian beam radius (display only, never used "
                                   "in calculations). 1 = true scale.")
        self.scale_spin.valueChanged.connect(lambda v: self.set_sim("gaussian_scale", float(v)))
        hl.addWidget(self.scale_spin)
        wa.setDefaultWidget(w)
        mg.addAction(wa)
        mg.addSeparator()
        mg.addAction(self.a_simset)
        self._menu_button(tb, self.a_gauss, mg, text=True)
        tb.addSeparator()
        ma = QMenu(self)
        for key, title in (("plots", "Beam plots"), ("cavities", "Mode matching"), ("warnings", "Diagnostics"),
                           ("detectors", "Detectors && fibres"), ("constraints", "Constraints")):
            ma.addAction(title).triggered.connect(lambda _=False, k=key: self.drawer.open(k))
        ma.addSeparator()
        for a in (self.a_opt, self.a_tol):
            ma.addAction(a)
        self.a_drawer.setIconText("Analysis")
        self._menu_button(tb, self.a_drawer, ma, text=True)
        me = QMenu(self)
        me.addAction(self.a_export)
        me.addAction(self.tool_actions["export_region"])
        me.addAction(self.a_export_data)
        self.a_export.setIconText("Export")
        self._menu_button(tb, self.a_export, me, text=True)
        spacer = QWidget()
        spacer.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        tb.addWidget(spacer)
        tb.addAction(self.a_find_part)
        tb.addSeparator()
        for a in (self.a_left, self.a_right, self.a_canvas_only, self.a_dark):
            tb.addAction(a)
        # vertical tool strip
        for name, a in self.tool_actions.items():
            self.tool_strip.addAction(a)
            if name == "pan":
                self.tool_strip.addSeparator()
            if name == "measure":
                b = self.tool_strip.widgetForAction(a)
                mm = QMenu(self)
                mm.addSection("Distance definition")
                self._fill_measure_menu(mm)
                b.setMenu(mm)
                b.setPopupMode(QToolButton.DelayedPopup)
                b.setToolTip(b.toolTip() + "\nHold the button to choose the distance definition")
            if name == "refpoint":
                self.tool_strip.addSeparator()
        self.tool_strip.addSeparator()
        self.tool_strip.addAction(self.a_place)

    def _build_statusbar(self):
        sb = self.statusBar()
        sb.setSizeGripEnabled(False)
        self.pos_label = QLabel("x —   y —")
        self.pos_label.setMinimumWidth(210)
        self.pos_label.setToolTip("Cursor position in table coordinates")
        self.zoom_label = QLabel("")
        self.sel_label = QLabel("")
        self.units_combo = QComboBox()
        for u in LENGTH_UNITS:
            self.units_combo.addItem(LENGTH_LABELS[u], u)
        self.units_combo.setCurrentIndex(list(LENGTH_UNITS).index(self.scene_model.view.units))
        self.units_combo.currentIndexChanged.connect(lambda i: self.set_units(self.units_combo.itemData(i)))
        self.units_combo.setToolTip("Display units (the model is always stored in metres)")
        self.sim_label = QLabel("")
        self.warn_label = QLabel("")
        self.warn_label.setCursor(Qt.PointingHandCursor)
        self.warn_label.setToolTip("Open the diagnostics")
        self.warn_label.mousePressEvent = lambda ev: self.drawer.open("warnings")
        sb.addWidget(self.pos_label)
        sb.addWidget(self.units_combo)
        sb.addWidget(self.zoom_label)
        sb.addWidget(self.sel_label)
        sb.addPermanentWidget(self.warn_label)
        sb.addPermanentWidget(self.sim_label)

    # ------------------------------------------------------------------ theme
    @property
    def dark(self) -> bool:
        """True if the *application* theme is dark (independent of the table appearance)."""
        return theme.tokens().dark

    def canvas_dark(self) -> bool:
        """True if the canvas background is dark (drives label and symbol outline colours)."""
        from .canvas import canvas_look
        return canvas_look(self.scene_model.table, export=self.lab.export_mode, layer_hidden=self.layer_hidden("table")).dark

    def apply_theme(self):
        if QApplication.instance() is None:
            return
        theme.apply_theme(self.theme_mode)
        for a, name in list(self._icon_actions.items()):
            try:
                a.setIcon(icons.icon(name))
            except RuntimeError:
                pass
        for w in (self.sidebar, self.drawer, self.nav, self.placement):
            w.restyle()
        self.library.refresh_icons()
        self.my_parts.refresh()
        if hasattr(self.catalog, "restyle"):
            self.catalog.restyle()
        self.minimap.restyle()
        self.lab.update()
        self.plots.restyle()
        self.plots.redraw()
        self.props.refresh()
        if self.result is not None:
            self.results.refresh()
            self._update_status()

    def set_theme(self, mode: str):
        self.theme_mode = mode
        self.settings.setValue("theme", mode)
        for k, a in self.theme_actions.items():
            a.setChecked(k == mode)
        self.apply_theme()
        self.a_dark.blockSignals(True)
        self.a_dark.setChecked(self.dark)
        self.a_dark.blockSignals(False)

    def set_dark(self, v: bool):  # compatibility
        self.set_theme("dark" if v else "light")

    def set_table_style(self, key: str):
        t = self.scene_model.table
        if t.style == key and t.enabled:
            return

        def fn():
            t.style = key
            t.enabled = True
        self.mutate("Table appearance", fn)
        self._sync_table_actions()
        self.after_canvas_look_changed()

    def set_table_attr(self, key: str, value):
        t = self.scene_model.table
        if getattr(t, key) == value:
            return
        self.mutate("Table settings", lambda: setattr(t, key, value))
        self._sync_table_actions()
        self.after_canvas_look_changed()

    def _sync_table_actions(self):
        t = self.scene_model.table
        for k, a in self.table_style_actions.items():
            a.setChecked(k == t.style)
        for a, v in ((self.a_table_visible, t.enabled), (self.a_axes, t.show_axes), (self.a_grid, t.show_grid)):
            a.blockSignals(True)
            a.setChecked(v)
            a.blockSignals(False)

    def after_canvas_look_changed(self):
        """Purely graphical: no simulation is re-run."""
        for it in self.items.values():
            it.update()
        self.refresh_labels()
        self.update_beam_graphics()
        self.lab.update()
        self.view.viewport().update()
        self.minimap_update()

    def set_representation(self, key: str):
        self.scene_model.view.representation = key
        for k, a in self.rep_actions.items():
            a.setChecked(k == key)
        for it in self.items.values():
            it.prepareGeometryChange()
            it.update()
        self.lab.update()

    def set_scaled(self, v: bool):  # compatibility
        self.set_representation("scaled" if v else "schematic")

    # ------------------------------------------------------------------ panels / modes
    def set_minimap(self, v: bool):
        self.settings.setValue("minimap", bool(v))
        if hasattr(self, "nav"):
            self.nav.btns["minimap"].setChecked(bool(v))
        self.update_minimap_visibility()

    def toggle_minimap(self):
        self.a_minimap.setChecked(not self.a_minimap.isChecked())

    def update_minimap_visibility(self):
        """Show the mini-map only if enabled and the setup is not already entirely visible."""
        if not hasattr(self, "minimap"):
            return
        want = self.a_minimap.isChecked() and self._canvas_only_state is None
        if want:
            vr = self.view.mapToScene(self.view.viewport().rect()).boundingRect()
            want = not vr.contains(self.minimap.content_rect())
        self.minimap.setVisible(want)
        if want:
            self.minimap.viewport().update()

    def toggle_canvas_only(self, on: bool | None = None):
        if on is None:
            on = self._canvas_only_state is None
        if on and self._canvas_only_state is None:
            st = {w: w.isVisible() for w in (self.dock_library, self.dock_props, self.dock_layers, self.main_toolbar,
                                             self.tool_strip, self.drawer)}
            self._canvas_only_state = st
            for w in st:
                w.hide()
            self.message("Canvas only - press Tab on the canvas (or View → Canvas only) to restore the panels", 6000)
        elif not on and self._canvas_only_state is not None:
            st = self._canvas_only_state
            self._canvas_only_state = None
            for w, v in st.items():
                w.setVisible(v)
        self.a_canvas_only.blockSignals(True)
        self.a_canvas_only.setChecked(self._canvas_only_state is not None)
        self.a_canvas_only.blockSignals(False)
        QTimer.singleShot(0, self.place_overlays)

    def focus_library_search(self):
        self.dock_library.show()
        self.dock_library.raise_()
        self.sidebar.show_page("components")
        self.library.search.setFocus()
        self.library.search.selectAll()

    def place_overlays(self):
        if not hasattr(self, "nav"):
            return
        vp = self.view.viewport()
        W, H = vp.width(), vp.height()
        self.nav.adjustSize()
        self.nav.move(W - self.nav.width() - 10, H - self.nav.height() - 10)
        self.minimap.move(W - self.minimap.width() - 10, H - self.nav.height() - self.minimap.height() - 16)
        self.empty_state.adjustSize()
        self.empty_state.move(max(10, (W - self.empty_state.width()) // 2), max(10, int(H * 0.38) - self.empty_state.height() // 2))
        y = 10
        left = 10
        for b in (self.badge, self.outdated):
            if b.isVisible():
                b.move(10, y)
                y += b.height() + 6
                left = max(left, 10 + b.width() + 10)
        if self.placement.isVisible():
            self.placement.adjustSize()
            pw = self.placement.width()
            if left + pw + 10 <= W:     # top centre, clear of the badges
                self.placement.move(max(left, (W - pw) // 2), 10)
            else:                        # narrow canvas: below the badges
                self.placement.move(10, y)
        self.update_minimap_visibility()

    def update_overlays(self):
        if not hasattr(self, "empty_state"):
            return
        self.empty_state.setVisible(not self.scene_model.components and self._canvas_only_state is None)
        sim = self.scene_model.sim
        self.badge.set_scale(sim.gaussian_scale, sim.gaussian)
        self.outdated.setVisible(self.sim_outdated)
        self.placement.sync()
        self.place_overlays()

    def _update_status(self):
        res = self.result
        if res is None:
            return
        t = theme.tokens()
        n_w = len(res.warnings)
        self.warn_label.setText(f"{n_w} warning{'s' if n_w != 1 else ''}" if n_w else "No warnings")
        self.warn_label.setStyleSheet(f"color:{t.warning};" if n_w else f"color:{t.success};")
        self.drawer.set_title("warnings", f"Diagnostics ({n_w})" if n_w else "Diagnostics")
        segs = len(res.trace.segments)
        self.sim_label.setText(f"{segs} ray segments · {self.sim_time_ms:.0f} ms" +
                               (" · Gaussian" if res.gaussian is not None else "") +
                               (f" · {res.trace.hidden_back_reflections} back-reflected hidden"
                                if res.trace.hidden_back_reflections else ""))
        mm = next(iter(res.mode_matching.values()), None) if res.mode_matching else None
        self.drawer.summary.setText(f"Mode overlap {mm['eta'] * 100:.1f} %" if mm else "")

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
        self._sync_table_actions()
        self.layers_panel.refresh()
        self.on_model_changed()

    def mutate(self, text: str, fn, ids=None):
        """Run ``fn()`` that changes the model as one undoable step."""
        before = self.snapshot()
        try:
            out = fn()
            self.expand_table(before)
        except Exception as exc:
            self.scene_model = before
            self.full_sync()
            QMessageBox.warning(self, "Operation failed", f"{text}: {exc}")
            return None
        self.push_snapshot(before, text)
        self.full_sync() if ids is None else self.sync_items(ids)
        self.on_model_changed()
        return out

    def expand_table(self, before: Scene):
        table = self.scene_model.table
        pitch = table.hole_spacing
        if not table.enabled or pitch <= 0:
            return
        corners = []
        for cid, component in self.scene_model.components.items():
            old = before.components.get(cid)
            footprint = component.world_corners()
            if old is None or footprint != old.world_corners():
                corners.extend(footprint)
        if not corners:
            return
        xs, ys = zip(*corners)
        left, bottom = table.origin_x, table.origin_y
        right, top = left + table.width, bottom + table.height
        # Whole pitches preserve the positions of all existing mounting holes.
        dl = max(0, math.ceil((left - min(xs)) / pitch - 1e-10)) * pitch
        db = max(0, math.ceil((bottom - min(ys)) / pitch - 1e-10)) * pitch
        dr = max(0, math.ceil((max(xs) - right) / pitch - 1e-10)) * pitch
        dt = max(0, math.ceil((max(ys) - top) / pitch - 1e-10)) * pitch
        table.origin_x -= dl
        table.origin_y -= db
        table.width += dl + dr
        table.height += db + dt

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
        named_f = "f=" in c.name.replace(" ", "")
        if isinstance(f, (int, float)) and c.ctype.category == "Lenses" and math.isfinite(f) and not named_f:
            t += f"\nf = {self.fmt(f)}"
        R = c.params.get("R")
        if self.scene_model.sim.show_radius_labels and isinstance(R, (int, float)) and math.isfinite(R):
            t += f"\nR = {self.fmt(R)}"
        return t

    def refresh_labels(self, ids=None):
        sc = self.scene_model
        hidden = self.layer_hidden("text")
        light_text = self.canvas_dark()
        for cid in (ids if ids is not None else list(sc.components)):
            c = sc.components.get(cid)
            if c is None:
                continue
            lab = self.labels.get(cid)
            if lab is None:
                lab = LabelItem(cid=cid)
                self.labels[cid] = lab
                self.lab.addItem(lab)
            lab.set_label(self.label_text(c), light_text)
            layer = sc.layer(c.layer)
            lab.wanted = c.show_label and c.visible and not hidden and (layer is None or layer.visible)
        self.refresh_label_lod()

    def _labels_lod_ok(self) -> bool:
        """Level of detail: hide name labels when the view is zoomed far out (they would overlap)."""
        n = len(self.scene_model.components)
        s = self.view.scale_factor()
        return s > 0.35 or (n <= 12 and s > 0.12)

    def refresh_label_lod(self):
        scale = self.view.scale_factor()
        if not self._labels_lod_ok():
            for label in self.labels.values():
                label.hide()
            return
        obstacles = []
        stroker = QPainterPathStroker()
        for beam in (self.rays_item, self.gauss_item):
            if not beam.isVisible():
                continue
            for path, pen, brush in beam.batches:
                if brush is not None:
                    obstacles.append(path)
                if pen.style() != Qt.NoPen:
                    stroker.setWidth((pen.widthF() + 4) / scale if pen.isCosmetic() else pen.widthF() + 4 / scale)
                    obstacles.append(stroker.createStroke(path))
            for polygon, _ in beam.gradients:
                path = QPainterPath()
                path.addPolygon(polygon)
                path.closeSubpath()
                obstacles.append(path)
        beam_bounds = [(path.boundingRect(), path) for path in obstacles]
        occupied = []
        for cid, label in self.labels.items():
            component = self.scene_model.components.get(cid)
            label.hide()
            if not label.wanted or component is None:
                continue
            bounds = label.boundingRect()
            rect = QRectF(bounds.x() / scale, bounds.y() / scale, bounds.width() / scale, bounds.height() / scale)
            preferred = to_scene(component.x + component.label_offset[0], component.y + component.label_offset[1])
            centre = to_scene(component.x, component.y)
            candidates = [preferred]
            for distance in (8, 24, 48, 80, 120):
                gap = distance / scale
                candidates.extend((
                    QPointF(centre.x() - rect.left() + gap, preferred.y()),
                    QPointF(centre.x() - rect.right() - gap, preferred.y()),
                    QPointF(centre.x() - rect.left() + gap, centre.y() - rect.center().y()),
                    QPointF(centre.x() - rect.right() - gap, centre.y() - rect.center().y()),
                    QPointF(preferred.x(), centre.y() - rect.bottom() - gap),
                    QPointF(preferred.x(), centre.y() - rect.top() + gap),
                ))
            for position in candidates:
                area = rect.translated(position)
                if any(area.intersects(other) for other in occupied):
                    continue
                if any(area.intersects(box) and path.intersects(area) for box, path in beam_bounds):
                    continue
                label.setPos(position)
                label.show()
                occupied.append(area)
                break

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
                kind_style = "opl" if obj.mode == "opl" else ("beam" if obj.mode == "beam" else "measure")
                col, dashed = DIM_STYLES[kind_style]
                editable = bool(obj.a and obj.b and obj.mode in ("ref", "mount", "center"))
                it.set_geometry(to_scene(*pa), to_scene(*pb), obj.offset * MM, txt, col, dashed=dashed,
                                editable=editable)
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
                col, dashed = DIM_STYLES[("locked" if obj.locked else "constraint") if ok else "violated"]
                txt = self.fmt(obj.target) + f" [{obj.mode}]"
                if not ok:
                    txt += f" ≠ {self.fmt(cur)}" if cur is not None else " (unresolved)"
                it.set_geometry(to_scene(*pa), to_scene(*pb), -0.012 * MM, txt, col, dashed=dashed,
                                locked=obj.locked, editable=True)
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
            if self.canvas_dark() and col.lightness() < 80:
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
        if hasattr(self, "nav"):
            self.update_minimap_visibility()

    def begin_navigation(self):
        if not hasattr(self, "_navigation_timer") or not self.scene_model.view.smooth_navigation:
            return
        self.lab.navigation_preview = True
        self._navigation_timer.start(125)

    def finish_navigation(self):
        self._navigation_timer.stop()
        if self.lab.navigation_preview:
            self.lab.navigation_preview = False
            self.refresh_label_lod()
            self.view.viewport().update()

    def set_smooth_navigation(self, enabled):
        if self.scene_model.view.smooth_navigation != enabled:
            self.undo_stack.resetClean()
        self.scene_model.view.smooth_navigation = enabled
        if not enabled:
            self.finish_navigation()

    def showEvent(self, ev):
        super().showEvent(ev)
        QTimer.singleShot(0, self.place_overlays)

    def _on_zoom_changed(self, s: float):
        # 100 % = true size on a 96-dpi screen (1 mm = 3.78 px)
        if hasattr(self, "nav"):
            self.nav.set_zoom(s * 100 / 3.78)
        self.update_minimap_visibility()
        if self.scene_model.view.smooth_navigation:
            self.begin_navigation()
        else:
            self.refresh_label_lod()

    def set_zoom_percent(self, p: float):
        self.push_view()
        c = self.view.mapToScene(self.view.viewport().rect().center())
        self.view.setTransform(QTransform.fromScale(p / 100 * 3.78, p / 100 * 3.78))
        self.view.centerOn(c)
        self.view.zoomChanged.emit(self.view.scale_factor())

    def default_dock_widths(self):
        """Side panels sized to the window: generous on large screens, compact on laptops."""
        W = self.width()
        left = int(min(360, max(250, 0.2 * W)))
        right = int(min(380, max(260, 0.2 * W)))
        self.resizeDocks([self.dock_library, self.dock_props], [left, right], Qt.Horizontal)

    def resizeEvent(self, ev):
        super().resizeEvent(ev)
        if not self._layout_restored and ev.oldSize().width() > 0 and \
                abs(ev.size().width() - ev.oldSize().width()) > 100:
            self.default_dock_widths()

    _layout_restored = False

    def _restore_layout(self):
        if int(self.settings.value("layout_version", 0) or 0) == LAYOUT_VERSION:
            st = self.settings.value("window_state")
            if st is not None and self.restoreState(st, LAYOUT_VERSION):
                self._layout_restored = True
        if not self._layout_restored:
            self.default_dock_widths()
        if self.settings.value("drawer_open", False) in (True, "true"):
            QTimer.singleShot(0, lambda: self.drawer.open(self.settings.value("drawer_page", "plots") or "plots"))

    def save_layout(self):
        self.settings.setValue("layout_version", LAYOUT_VERSION)
        st = self._canvas_only_state
        if st is not None:
            self.toggle_canvas_only(False)
        self.settings.setValue("window_state", self.saveState(LAYOUT_VERSION))
        self.settings.setValue("drawer_open", self.drawer.expanded)
        self.settings.setValue("drawer_page", self.drawer.current() or "plots")

    # ------------------------------------------------------------------ inserting from the library
    def insert_entry(self, kind: str, key: str, world_pt=None):
        p = world_pt if world_pt is not None else self.view_center_world()
        if kind == "type":
            return self.add_component_at(key, p)
        if kind == "part":
            return self.add_catalog_part(key, p)
        if kind == "template":
            return self.insert_template(int(key), p)
        return None

    def toggle_favorite(self, kind: str, key: str):
        lst, skey = (self.favorites, "favorites") if kind == "type" else (self.favorite_parts, "favorite_parts")
        if key in lst:
            lst.remove(key)
        else:
            lst.append(key)
        self.settings.setValue(skey, lst)
        self.library.refresh()
        self.my_parts.refresh()
        if hasattr(self.catalog, "refresh_favorites"):
            self.catalog.refresh_favorites()

    def _count_use(self, tid: str):
        self.type_counts[tid] = self.type_counts.get(tid, 0) + 1
        self.settings.setValue("type_counts", json.dumps(self.type_counts))

    # ------------------------------------------------------------------ model changes / simulation
    def on_model_changed(self, ids=None, light: bool = False):
        self.minimap.invalidate_map()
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
        self.update_overlays()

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
        self._update_status()
        self.results.refresh()
        if self.drawer.is_open("plots"):
            self.plots.refresh()
        else:
            self.plots.mark_dirty()
        self.props.refresh_readouts()
        self.update_overlays()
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
            b, g = gaussian_batches(res, sim, res.overlays, self.canvas_dark())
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
        self.minimap.invalidate_map()
        self.refresh_label_lod()

    def set_sim(self, key: str, value):
        if key == "hide_return_beams" and self.scene_model.sim.hide_return_beams != value:
            self.undo_stack.resetClean()
        setattr(self.scene_model.sim, key, value)
        if key in ("rays", "multi_ray", "gaussian", "useful_beams_only"):
            self.run_simulation()
        else:   # purely graphical setting: no recalculation
            self.update_beam_graphics()
            self.view.viewport().update()
        if key == "gaussian" and self.drawer.is_open("plots"):
            self.plots.refresh()
        self.update_overlays()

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

    # ------------------------------------------------------------------ insert preview (drag from the library)
    plot_marker = None          # ((x, y), label) highlighted on the canvas from a plot hover
    preview_info = ""

    def begin_insert_preview(self):
        self.preview_info = ""

    def insert_preview(self, c: Component, wpt):
        """Where a dragged part would land: (component, point, snap kind, beam segment, angle)."""
        ct = c.ctype
        (x, y), how = self.snap_point(wpt[0], wpt[1], c) if self.scene_model.snap.enabled else (wpt, "")
        seg, angle = None, c.angle
        self.preview_info = ""
        if how == "beam":
            seg = min(self._chief_segments(), key=lambda s: _dist_to_seg(s, x, y), default=None)
            faces = ct.category in TRANSMISSIVE_CATEGORIES or c.type_id in (
                "hwp", "qwp", "polarizer", "faraday", "isolator", "cube_bs", "pbs")
            if seg is not None:
                if faces:
                    angle = math.degrees(math.atan2(seg.d[1], seg.d[0]))
                prev = self.scene_model.get(seg.start_comp) if seg.start_comp else None
                if prev is not None:
                    d = math.hypot(x - seg.p0[0], y - seg.p0[1])
                    self.preview_info = f"{self.fmt(d)} from {prev.name} along the beam"
        return (c, (x, y), how, seg, angle)

    def component_tooltip(self, c: Component) -> str:
        cap = {"full": "Ray + Gaussian model", "geometric": "Ray model only", "visual": "Drawing only (no optical model)"}
        lines = [f"<b>{html.escape(c.name)}</b> — {html.escape(c.ctype.name)}"]
        if c.catalog:
            vendor = html.escape(str(c.catalog.get("vendor", "")))
            part = html.escape(str(c.catalog.get("part", c.name)))
            lines.append(f"{vendor} {part}".strip())
        f = c.params.get("focal_length")
        if isinstance(f, (int, float)) and math.isfinite(f):
            lines.append(f"f = {self.fmt(f)}")
        R = c.params.get("R")
        if isinstance(R, (int, float)) and math.isfinite(R):
            lines.append(f"R = {self.fmt(R)}")
        lines.append(f"x = {self.fmt(c.x)}, y = {self.fmt(c.y)}, θ = {c.angle:.2f}°")
        lines.append(cap.get(c.ctype.capability, ""))
        if c.locked:
            lines.append("Locked")
        if not c.simulate:
            lines.append("Excluded from the simulation")
        return "<br>".join(x for x in lines if x)

    def edit_dimension(self, key: str, screen_pos=None):
        """Double-click on a dimension value: type the new distance; the second component moves."""
        sc = self.scene_model
        kind, oid = key.split(":", 1)
        if kind == "k":
            k = next((x for x in sc.constraints if x.id == oid), None)
            if k is None:
                return
            u = sc.view.units
            v, ok = QInputDialog.getDouble(self, "Constraint distance", f"Target distance [{LENGTH_LABELS[u]}]:",
                                           k.target / LENGTH_UNITS[u], -1e9, 1e9, sc.view.decimals)
            if not ok:
                return

            def fn():
                k.target = v * LENGTH_UNITS[u]
                K.solve(sc, set())
            self.mutate("Edit constraint", fn)
            return
        d = next((x for x in sc.dimensions if x.id == oid), None)
        if d is None or not (d.a and d.b) or d.mode not in ("ref", "mount", "center"):
            return
        ca, cb = sc.get(d.a), sc.get(d.b)
        if ca is None or cb is None:
            return
        mover, fixed = (cb, ca) if not cb.locked else (ca, cb)
        if mover.locked:
            self.message("Both components are locked - unlock one to edit the distance", 5000)
            return
        pa = self._anchor(fixed.id, None, d.mode)
        pb = self._anchor(mover.id, None, d.mode)
        cur = math.dist(pa, pb)
        u = sc.view.units
        v, ok = QInputDialog.getDouble(self, "Distance", f"Distance [{LENGTH_LABELS[u]}] - {mover.name} moves, "
                                       f"{fixed.name} stays:", cur / LENGTH_UNITS[u], 0.0, 1e9, sc.view.decimals)
        if not ok or cur <= 0:
            return
        new = v * LENGTH_UNITS[u]
        ux, uy = (pb[0] - pa[0]) / cur, (pb[1] - pa[1]) / cur

        def fn():
            mover.x += ux * (new - cur)
            mover.y += uy * (new - cur)
        self.mutate(f"Move {mover.name}", fn)
        self.message(f"{mover.name} moved by {self.fmt(new - cur)} ({fixed.name} unchanged)", 6000)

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
            self.expand_table(self._drag_before)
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
        if self.placement.cid is not None and ids != [self.placement.cid]:
            self.placement.close_bar()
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
        self.pos_label.setText(f"x {wx / k:,.3f}   y {wy / k:,.3f} {LENGTH_LABELS[u]}")

    # ------------------------------------------------------------------ keyboard
    def handle_key(self, ev) -> bool:
        key = ev.key()
        mods = ev.modifiers()
        if key == Qt.Key_Backspace and not mods:
            if not ev.isAutoRepeat():
                if self.lab.selectedItems():
                    self.delete_selection()
                else:
                    self.previous_view()
            return True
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
    def show_catalog(self, part_no: str | None = None):
        if self._canvas_only_state is not None:
            self.toggle_canvas_only(False)
        self.dock_library.show()
        self.dock_library.raise_()
        self.sidebar.show_page("thorlabs")
        if part_no:
            self.catalog.search.setText(part_no)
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
        c = self.add_component_at(tid, world_pt, name=part.part_no, catalog=part.catalog_record(), **prm)
        self._remember_catalog_part(part.part_no)
        return c

    def _remember_catalog_part(self, part_no: str):
        if part_no in self.recent_parts:
            self.recent_parts.remove(part_no)
        self.recent_parts.insert(0, part_no)
        self.recent_parts = self.recent_parts[:12]
        self.settings.setValue("recent_parts", self.recent_parts)
        if self.sidebar.current() == "mine":
            self.my_parts.refresh()

    def _target_lens(self, cid=None):
        if cid is None:
            selection = self.selected_components()
            candidate = selection[0] if len(selection) == 1 else None
        else:
            candidate = self.scene_model.get(cid)
        if candidate is None or candidate.ctype.category != "Lenses":
            self.message("Select one lens first.", 4000)
            return None
        layer = self.scene_model.layer(candidate.layer)
        if candidate.locked or (layer and layer.locked):
            self.message(f"{candidate.name} is locked.", 4000)
            return None
        return candidate

    def replace_lens_from_catalogue(self, cid, part) -> bool:
        lens = self._target_lens(cid)
        tid, params = part.component()
        if lens is None or REGISTRY[tid].category != "Lenses":
            return False
        replacement = make_component(tid, name=part.part_no, **params)

        def replace_at_reference():
            lens.type_id = replacement.type_id
            lens.name = replacement.name
            lens.params = replacement.params
            lens.catalog = part.catalog_record()
            return True

        if not self.mutate("Replace lens from catalogue", replace_at_reference):
            return False
        self._remember_catalog_part(part.part_no)
        return True

    def replace_lens_dialog(self, cid=None):
        from .catalog_panel import CatalogPanel

        lens = self._target_lens(cid)
        if lens is None:
            return
        dialog = QDialog(self)
        dialog.setWindowTitle(f"Replace lens — {lens.name}")
        dialog.resize(640, 740)
        layout = QVBoxLayout(dialog)
        note = QLabel("Choose a catalogue lens. The optical reference point, orientation and annotations stay attached.")
        note.setWordWrap(True)
        layout.addWidget(note)

        def replace_with(part):
            if self.replace_lens_from_catalogue(lens.id, part):
                dialog.accept()

        picker = CatalogPanel(self, lens_picker=replace_with)
        layout.addWidget(picker)
        buttons = QDialogButtonBox(QDialogButtonBox.Cancel)
        buttons.rejected.connect(dialog.reject)
        layout.addWidget(buttons)
        if lens.catalog and lens.catalog.get("part"):
            picker.select_part(lens.catalog["part"])
        picker.search.setFocus()
        picker.search.selectAll()
        dialog.exec()

    def lens_gaps_dialog(self, cid=None):
        from ..model.lens_placement import traced_lens_routes
        from .placement import LensGapsDialog

        lens = self._target_lens(cid)
        if lens is None:
            return
        routes = traced_lens_routes(self.scene_model, lens.id)
        if not routes:
            self.message("A traced beam must hit the previous optic, this lens, and the next optic.", 7000)
            return
        LensGapsDialog(self, routes).exec()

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
        self._count_use(type_id)
        if not self.library.search.text():
            self.library.refresh_recent()
        if select:
            self._select_ids([c.id])
        self.after_insert(c, how)
        return c

    def after_insert(self, c: Component, how: str):
        """Hook for the contextual placement bar (shown when a part lands on a beam)."""
        if hasattr(self, "placement") and how == "beam":
            self.placement.show_for(c.id)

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
        if md is None:                       # empty / unavailable clipboard
            return
        raw = bytes(md.data(CLIP_MIME)).decode() if md.hasFormat(CLIP_MIME) else md.text()
        try:
            d = json.loads(raw)
            if d.get("format") != "optlab-clipboard":
                return
            comps = [Component.from_dict(x) for x in d["components"]]
        except Exception:
            return
        if not comps:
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
        self.view.angle_points = []
        cursors = {"select": Qt.ArrowCursor, "pan": Qt.OpenHandCursor, "measure": Qt.CrossCursor,
                   "angle": Qt.CrossCursor, "refpoint": Qt.CrossCursor,
                   "constraint": Qt.CrossCursor, "text": Qt.IBeamCursor, "export_region": Qt.CrossCursor}
        self.view.viewport().setCursor(cursors.get(name, Qt.ArrowCursor))
        self.view.setDragMode(LabView.RubberBandDrag if name == "select" else LabView.NoDrag)
        hints = {"measure": f"Measure ({K.MODE_LABELS.get(self.measure_mode_key, '')}): click the first component "
                            "or point - Esc cancels",
                 "angle": "Measure angle: click the first point, the vertex, then the second point - Esc cancels",
                 "constraint": "Constraint: click the first component",
                 "text": "Click where the text should be placed",
                 "refpoint": "Click to place a reference marker (snaps like components)",
                 "export_region": "Drag a rectangle around the region to export"}
        if name in hints:
            self.message(hints[name], 8000)
        self.view.viewport().update()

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
        if tool == "refpoint":
            p, _how = self.snap_point(*wpt)
            n = 1 + sum(1 for t in self.scene_model.texts if t.text.startswith("⊕ Ref"))
            self.mutate("Add reference point", lambda: self.scene_model.texts.append(
                TextAnnotation(new_id("t"), p[0], p[1], f"⊕ Ref {n}")))
            self.message(f"Reference point {n} at x = {self.fmt(p[0])}, y = {self.fmt(p[1])}", 8000)
            return
        if tool == "angle":
            p = ci.comp.pos if ci is not None else self.snap_point(*wpt)[0]
            pts = self.view.angle_points
            if len(pts) >= 3:
                pts.clear()
            pts.append(p)
            if len(pts) == 3:
                a, v, b = pts
                ang = math.degrees(abs(math.atan2((a[0] - v[0]) * (b[1] - v[1]) - (a[1] - v[1]) * (b[0] - v[0]),
                                                  (a[0] - v[0]) * (b[0] - v[0]) + (a[1] - v[1]) * (b[1] - v[1]))))
                self.view.angle_value = ang
                self.message(f"Angle at the vertex: {ang:.3f}°  (click again to start a new measurement)", 15000)
            else:
                self.message(("Click the vertex" if len(pts) == 1 else "Click the second point"), 8000)
            self.view.viewport().update()
            return
        if tool == "measure":
            anchor = ("c", ci.cid) if ci is not None else ("p", self.snap_point(*wpt)[0])
            self._tool_anchor.append(anchor)
            if len(self._tool_anchor) == 1:
                self.message("Measure: click the second component or point", 8000)
                return
            (ka, va), (kb, vb) = self._tool_anchor
            mode = self.measure_mode_key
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
    @staticmethod
    def has_internal_setup(component: Component) -> bool:
        return component.internal_setup is not None or (
            component.type_id == "custom_mech" and (
                "spectrometer" in component.name.casefold()
                or (component.catalog or {}).get("family") == "mini_spectrometer"
            )
        )

    def edit_internal_setup(self, cid: str):
        from ..model.subsetup import align_folded_layout, feed_fibre_source
        component = self.scene_model.get(cid)
        if component is None:
            return
        setup = component.internal_setup
        try:
            scene = Scene.from_dict(setup).clone() if setup is not None else self.default_scene()
        except (KeyError, TypeError, ValueError) as exc:
            QMessageBox.warning(self, "Internal setup could not be opened", str(exc))
            return
        if setup is None:
            scene.metadata["title"] = f"Inside {component.name}"
        dialog = QDialog(self)
        dialog.setWindowTitle(f"Internal setup — {component.name}")
        dialog.resize(self.size())
        layout = QVBoxLayout(dialog)
        if component.type_id == "folded_cavity":
            layout.addWidget(QLabel("Internal alignment layout. Use the OPO properties on the main table "
                                    "to change its resonator parameters and emitted beams."))
        editor = MainWindow(scene=scene, embedded=True)
        layout.addWidget(editor, 1)
        options = QHBoxLayout()
        layout.addLayout(options)
        if component.type_id == "folded_cavity":
            sync = QPushButton("Optics from main OPO")

            def refresh_geometry():
                editor.mutate("Sync OPO optics", lambda: align_folded_layout(component, editor.scene_model))

            sync.clicked.connect(refresh_geometry)
            options.addWidget(sync)
        else:
            couplers = QComboBox()
            couplers.addItem("Independent optical source", None)
            for other in self.scene_model.components.values():
                if other.type_id == "fiber_coupler":
                    couplers.addItem(f"Input from {other.name}", other.id)
            emitters = QComboBox()

            def list_emitters():
                previous = emitters.currentData()
                emitters.clear()
                for other in editor.scene_model.components.values():
                    if other.type_id in ("fiber_output", "fiber_collimator"):
                        emitters.addItem(other.name, other.id)
                index = emitters.findData(previous)
                if index >= 0:
                    emitters.setCurrentIndex(index)

            def update_feed():
                def change():
                    metadata = editor.scene_model.metadata
                    prior = metadata.pop("fibre_feed", None)
                    if prior:
                        previous_source = editor.scene_model.get(prior["emitter"])
                        if previous_source is not None:
                            previous_source.params.update(prior["manual"])
                    if couplers.currentData() is None:
                        return
                    emitter = editor.scene_model.get(emitters.currentData())
                    if emitter is None:
                        raise ValueError("Add or select a fibre emitter inside this setup.")
                    manual = {key: emitter.p(key) for key in ("power", "mfd")}
                    power = feed_fibre_source(self.scene_model, editor.scene_model, couplers.currentData(), emitter.id)
                    metadata["fibre_feed"] = {"coupler": couplers.currentData(), "emitter": emitter.id, "manual": manual}
                    editor.message(f"Fibre input updated: P = {power:.5g} at {emitter.p('wavelength') * 1e9:g} nm")
                editor.mutate("Update internal fibre input", change)

            list_emitters()
            editor.undo_stack.indexChanged.connect(lambda _: list_emitters())
            stored = scene.metadata.get("fibre_feed")
            if stored:
                couplers.setCurrentIndex(max(0, couplers.findData(stored["coupler"])))
                emitters.setCurrentIndex(max(0, emitters.findData(stored["emitter"])))
                if couplers.currentData() is not None and emitters.currentData() == stored["emitter"]:
                    update_feed()
            update = QPushButton("Apply / refresh fibre input")
            update.clicked.connect(update_feed)
            for widget in (couplers, emitters, update):
                options.addWidget(widget)
        buttons = QDialogButtonBox(QDialogButtonBox.Cancel)
        apply_button = buttons.addButton("Apply to component", QDialogButtonBox.AcceptRole)
        apply_button.clicked.connect(dialog.accept)
        save_project_result = int(QDialog.Accepted) + 1
        save_button = buttons.addButton("Save into project…", QDialogButtonBox.ActionRole)
        save_button.clicked.connect(lambda: dialog.done(save_project_result))
        editor.a_save.setEnabled(True)
        editor.a_save.triggered.disconnect()
        editor.a_save.triggered.connect(save_button.click)
        buttons.rejected.connect(dialog.reject)
        layout.addWidget(buttons)
        try:
            result = dialog.exec()
            if result in (QDialog.Accepted, save_project_result):
                updated = editor.scene_model.to_dict()
                if updated != setup:
                    self.mutate("Edit internal setup", lambda: setattr(component, "internal_setup", updated))
                if result == save_project_result:
                    self.save_project()
        finally:
            editor.dispose()
            dialog.deleteLater()

    def show_context_menu(self, global_pos, item, scene_pt):
        ci = self._comp_at(item)
        m = QMenu(self)
        wpt = to_world(scene_pt)
        if ci is not None:
            if not ci.isSelected():
                self._select_ids([ci.cid])
            c = ci.comp
            m.addSection(c.name)
            label = "Open internal setup…" if self.has_internal_setup(c) else "Create internal setup…"
            m.addAction(label).triggered.connect(lambda: self.edit_internal_setup(c.id))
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
            m.addAction(self.a_exact)
            m.addAction(self.a_place)
            if c.ctype.category == "Lenses":
                m.addAction("Replace lens from catalogue…", lambda: self.replace_lens_dialog(c.id))
                m.addAction("Set lens distances…", lambda: self.lens_gaps_dialog(c.id))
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
    def table_rect(self) -> QRectF:
        t = self.scene_model.table
        return QRectF(t.origin_x * MM, -(t.origin_y + t.height) * MM, t.width * MM, t.height * MM)

    def setup_rect(self) -> QRectF | None:
        """Components plus the beams between them (rays escaping to infinity are ignored)."""
        b = self.scene_model.bounds()
        if b is None:
            return None
        r = QRectF(QPointF(b[0] * MM, -b[3] * MM), QPointF(b[2] * MM, -b[1] * MM))
        if self.result is not None:
            for s in self.result.trace.segments:
                if s.chief and s.end_comp is not None:
                    r = r.united(QRectF(to_scene(*s.p0), to_scene(*s.p1)).normalized())
        for t in self.scene_model.texts:
            r = r.united(QRectF(to_scene(t.x, t.y), QSize(1, 1).toSizeF()))
        return r

    def push_view(self):
        s = self.view.scale_factor()
        c = self.view.mapToScene(self.view.viewport().rect().center())
        if self._view_history and abs(self._view_history[-1][0] - s) < 1e-9 and \
                (self._view_history[-1][1] - c).manhattanLength() < 1e-6:
            return
        self._view_history.append((s, c))
        self._view_history = self._view_history[-30:]

    def previous_view(self):
        if not self._view_history:
            self.message("No previous view", 2000)
            return
        s, c = self._view_history.pop()
        self._go_to(s, c, record=False)

    def _go_to(self, scale: float, center: QPointF, record=True, animate=True):
        if record:
            self.push_view()
        if self._anim is not None:
            self._anim.stop()
            self._anim = None
        s0 = self.view.scale_factor()
        c0 = self.view.mapToScene(self.view.viewport().rect().center())
        if not (animate and self.animations and self.isVisible()):
            self.view.setTransform(QTransform.fromScale(scale, scale))
            self.view.centerOn(center)
            self.view.zoomChanged.emit(scale)
            return
        anim = QVariantAnimation(self)
        anim.setStartValue(0.0)
        anim.setEndValue(1.0)
        anim.setDuration(220)
        anim.setEasingCurve(QEasingCurve.OutCubic)
        ls0, ls1 = math.log(max(s0, 1e-9)), math.log(max(scale, 1e-9))

        def step(v):
            v = float(v)
            s = math.exp(ls0 + (ls1 - ls0) * v)
            self.view.setTransform(QTransform.fromScale(s, s))
            self.view.centerOn(c0 + (center - c0) * v)
            self.view.zoomChanged.emit(s)
        anim.valueChanged.connect(step)
        anim.finished.connect(lambda: step(1.0))
        self._anim = anim
        anim.start()

    def _fit_rect(self, r: QRectF, margin: float = 0.06, animate=True):
        r = r.adjusted(-margin * r.width() - 15, -margin * r.height() - 15, margin * r.width() + 15,
                       margin * r.height() + 15)
        vp = self.view.viewport().rect()
        if r.width() <= 0 or r.height() <= 0 or vp.width() < 10 or vp.height() < 10:
            return
        # keep clear of the overlay controls (badges at the top, navigation at the bottom)
        uw, uh = max(vp.width() - 48, 10), max(vp.height() - 110, 10)
        s = min(uw / r.width(), uh / r.height())
        s = max(min(s, 2000.0), 0.0005)
        self._go_to(s, r.center(), animate=animate)
        self.minimap.refit(self.table_rect().united(r) if self.scene_model.table.enabled else r)

    def fit_setup(self, animate=True):
        """Fit the components and beams (not the empty table); an empty project fits the table."""
        r = self.setup_rect()
        if r is None:
            return self.fit_table(animate=animate)
        self._fit_rect(r, animate=animate)

    def fit_all(self, animate=False):  # compatibility name used by file and example loading
        self.fit_setup(animate=animate)

    def fit_table(self, animate=True):
        r = self.table_rect()
        sr = self.setup_rect()
        if not self.scene_model.table.enabled and sr is not None:
            r = sr
        self._fit_rect(r, margin=0.03, animate=animate)

    def zoom_selection(self):
        its = [self.items[i] for i in self.selected_ids() if i in self.items]
        if not its:
            self.message("Nothing selected", 2000)
            return
        r = QRectF()
        for it in its:
            r = r.united(it.sceneBoundingRect())
        self._fit_rect(r, margin=0.25)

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
        self._clear_recovery_snapshot()
        if hasattr(self, "placement"):
            self.placement.close_bar()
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
        self._view_history.clear()
        self.fit_all()
        self.update_title()
        self.update_overlays()

    def _sync_toggles(self):
        s = self.scene_model.sim
        for a, v in ((self.a_auto, s.auto), (self.a_rays, s.rays), (self.a_multi, s.multi_ray), (self.a_gauss, s.gaussian),
                     (self.a_useful, s.hide_return_beams),
                     (self.a_sag, s.gaussian_sagittal), (self.a_int, s.intensity), (self.a_waist, s.show_waists),
                     (self.a_arrows, s.show_arrows), (self.a_cavmode, s.show_cavity_modes),
                     (self.a_snap, self.scene_model.snap.enabled)):
            a.blockSignals(True)
            a.setChecked(v)
            a.blockSignals(False)
        self.scale_spin.blockSignals(True)
        self.scale_spin.setValue(s.gaussian_scale)
        self.scale_spin.blockSignals(False)
        for k, a in self.rep_actions.items():
            a.setChecked(k == self.scene_model.view.representation)
        self.a_smooth_navigation.blockSignals(True)
        self.a_smooth_navigation.setChecked(self.scene_model.view.smooth_navigation)
        self.a_smooth_navigation.blockSignals(False)
        self._sync_table_actions()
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
        self._clear_recovery_snapshot()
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
    def _clear_recovery_snapshot(self):
        if self._session_lock is None:
            return
        try:
            (self.autosave_dir / "autosave.olab").unlink(missing_ok=True)
            (self.autosave_dir / "autosave.meta.json").unlink(missing_ok=True)
        except OSError as exc:
            self.message(f"Could not clear previous recovery snapshot: {exc}")

    def autosave(self):
        if self._session_lock is None or self.undo_stack.isClean():
            return
        try:
            project_io.save(self.scene_model, self.autosave_dir / "autosave.olab")
            (self.autosave_dir / "autosave.meta.json").write_text(
                json.dumps({"path": self.path, "time": time.time()}), encoding="utf-8")
        except Exception as exc:  # pragma: no cover
            self.message(f"Autosave failed: {exc}")

    def offer_crash_recovery(self):
        candidates = []
        for auto in self._recovery_root.glob("session_*/autosave.olab"):
            try:
                candidates.append((auto.stat().st_mtime, auto))
            except OSError:
                continue
        for _, auto in sorted(candidates, reverse=True):
            if auto.parent == self.autosave_dir:
                continue
            lock = QLockFile(str(auto.parent / "owner.lock"))
            lock.setStaleLockTime(0)
            if not lock.tryLock(0):
                continue
            try:
                if auto.is_file():
                    self._offer_recovery_file(auto)
                    return
            finally:
                lock.unlock()

    def _offer_recovery_file(self, auto):
        meta = {}
        try:
            meta = json.loads(auto.with_name("autosave.meta.json").read_text(encoding="utf-8"))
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
                # Preserve the old recovery point until the new copy is safely written.
                self.autosave()
                if (self.autosave_dir / "autosave.olab").exists():
                    auto.unlink(missing_ok=True)
                    auto.with_name("autosave.meta.json").unlink(missing_ok=True)
            except Exception as exc:
                QMessageBox.warning(self, "Recovery failed", str(exc))

    def closeEvent(self, ev):
        if not self.confirm_discard():
            ev.ignore()
            return
        if self._session_lock is not None:
            self._clear_recovery_snapshot()
            self._session_lock.unlock()
            try:
                self.autosave_dir.rmdir()
            except OSError:
                pass
        for t in (self.sim_timer, self.sel_timer, self.autosave_timer, self._navigation_timer):
            t.stop()
        try:
            self.save_layout()
        except RuntimeError:
            pass
        super().closeEvent(ev)

    def dispose(self):
        """Release graphics items in a defined order (avoids crashes at interpreter exit)."""
        for t in (self.sim_timer, self.sel_timer, self.autosave_timer, self._navigation_timer):
            t.stop()
        if self._anim is not None:
            self._anim.stop()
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
        if not isinstance(region, QRectF):     # QAction.triggered passes its 'checked' bool
            region = None
        dlg = ExportDialog(self, region)
        dlg.exec()

    def export_region_selected(self, rect: QRectF):
        self.set_tool("select")
        self.export_dialog(rect)

    def export_data(self):
        from .dialogs import export_simulation_data
        export_simulation_data(self)

    # ------------------------------------------------------------------ dialogs
    def exact_placement(self):
        ids = self.selected_ids()
        if len(ids) != 1:
            self.message("Select one component for exact placement", 4000)
            return
        if not self.placement.show_for(ids[0]):
            c = self.scene_model.get(ids[0])
            self.message(f"{c.name} is not on a traced beam - use Place relative to… (Ctrl+P) instead", 6000)
            return
        self.placement.along.setFocus(Qt.ShortcutFocusReason)
        self.placement.along.selectAll()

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

    def optical_diagnostics(self, page=0):
        from .diagnostic_dialog import DiagnosticDialog
        dialog = DiagnosticDialog(self)
        dialog.tabs.setCurrentIndex(int(page))
        dialog.exec()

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
                 ("Rotate selection by the angle step", "R / Shift+R"),
                 ("Pan (hold; Shift: faster)", "W A S D, or arrow keys when nothing is selected"),
                 ("Pan with the mouse", "Right- or middle-drag, Space + drag, Shift + wheel"),
                 ("Context menu", "Right click (without dragging)"),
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
