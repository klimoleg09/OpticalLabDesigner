"""GUI tests for the redesigned interface (offscreen): placement bar, catalogue
browser, inspector, drawer, themes, gallery."""
import math
import os

import pytest

pytestmark = pytest.mark.gui


@pytest.fixture(scope="module")
def qapp():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    yield app


@pytest.fixture
def win(qapp, tmp_path, monkeypatch):
    monkeypatch.setenv("OPTLAB_DATA_DIR", str(tmp_path / "appdata"))
    from optlab.gui.main_window import MainWindow
    w = MainWindow(restore_prompt=False)
    w.animations = False
    w.show()
    qapp.processEvents()
    yield w
    w.undo_stack.setClean()
    w.close()
    w.dispose()
    w.deleteLater()
    from PySide6.QtCore import QCoreApplication, QEvent
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)   # processEvents() does not delete
    qapp.processEvents()
    import gc
    gc.collect()


def _by_name(win, name):
    return next(c for c in win.scene_model.components.values() if c.name == name)


# ---------------------------------------------------------------------------- placement bar

def test_placement_bar_reads_and_sets_distance_along_beam(win, qapp):
    from optlab.gui.placement import beam_frame, frame_values
    win.open_example("telescope")
    win.run_simulation()
    l1, l2 = _by_name(win, "L1 f=50"), _by_name(win, "L2 f=150")
    win._select_ids([l2.id])
    win.exact_placement()
    bar = win.placement
    assert bar.isVisible() and bar.cid == l2.id and bar.frame.prev == l1.id
    along, lateral = frame_values(win.scene_model, bar.frame, l2.id)
    assert math.isclose(along, math.dist((l1.x, l1.y), (l2.x, l2.y)), rel_tol=1e-12)
    assert abs(lateral) < 1e-12
    y0 = l2.y
    n_undo = win.undo_stack.index()
    bar._move(along=0.1234)          # what typing "123.4 mm" + Enter does
    l2 = win.scene_model.get(l2.id)
    assert math.isclose(l2.x - l1.x, 0.1234, abs_tol=1e-12) and math.isclose(l2.y, y0, abs_tol=1e-12)
    assert win.undo_stack.index() == n_undo + 1
    # the re-traced beam still ends on L2 and the bar shows the new value
    assert beam_frame(win.scene_model, win.result, l2.id) is not None
    assert math.isclose(frame_values(win.scene_model, bar.frame, l2.id)[0], 0.1234, abs_tol=1e-12)
    bar._move(lateral=0.002)
    assert math.isclose(win.scene_model.get(l2.id).y - y0, 0.002, abs_tol=1e-12)
    win.undo_stack.undo()
    win.undo_stack.undo()
    assert math.isclose(win.scene_model.get(l2.id).x - l1.x, 0.2, abs_tol=1e-12)


def test_placement_bar_closes_on_selection_change_and_refuses_off_beam(win, qapp):
    win.open_example("telescope")
    win.run_simulation()
    l2 = _by_name(win, "L2 f=150")
    win._select_ids([l2.id])
    win.exact_placement()
    assert win.placement.isVisible()
    win._select_ids([])
    assert not win.placement.isVisible() and win.placement.cid is None
    m = win.add_component_at("plane_mirror", (0.05, 0.05))
    win.run_simulation()
    win._select_ids([m.id])
    win.exact_placement()
    assert not win.placement.isVisible()


def test_placement_bar_respects_lock(win, qapp):
    win.open_example("telescope")
    win.run_simulation()
    l2 = _by_name(win, "L2 f=150")
    win.set_component_attr(l2.id, "locked", True)
    x0 = win.scene_model.get(l2.id).x
    win._select_ids([l2.id])
    win.exact_placement()
    win.placement._move(along=0.3)
    assert win.scene_model.get(l2.id).x == x0


# ---------------------------------------------------------------------------- export preview

def _mean_diff(a, b, n=40):
    from PySide6.QtGui import QImage
    a = a.convertToFormat(QImage.Format_ARGB32)
    b = b.convertToFormat(QImage.Format_ARGB32)
    w, h = min(a.width(), b.width()), min(a.height(), b.height())
    tot, cnt = 0.0, 0
    for i in range(n):
        for j in range(n):
            x, y = int((i + 0.5) * w / n), int((j + 0.5) * h / n)
            ca, cb = a.pixelColor(x, y), b.pixelColor(x, y)
            tot += abs(ca.red() - cb.red()) + abs(ca.green() - cb.green()) + abs(ca.blue() - cb.blue())
            cnt += 3
    return tot / cnt


def test_export_preview_is_the_exported_image(win, qapp, tmp_path):
    from PySide6.QtCore import QSize
    from PySide6.QtGui import QImage
    from optlab.gui.dialogs import export_image, render_preview, setup_bounds
    win.open_example("four_f")
    win.run_simulation()
    r = setup_bounds(win)
    path = str(tmp_path / "x.png")
    export_image(win, path, r, width_px=480)
    out = QImage(path)
    prev = render_preview(win, r, QSize(480, 100000), 1.0)
    assert abs(prev.width() - out.width()) <= 1 and abs(prev.height() - out.height()) <= 1
    assert _mean_diff(prev, out) < 3.0
    # content toggles reach the preview: without the table the background is plain white
    bare = render_preview(win, r, QSize(480, 100000), 1.0, table=False, rays=False, gaussian=False,
                          labels=False, annotations=False)
    assert _mean_diff(bare, out) > 3.0


def test_export_dialog_builds_preview_and_keeps_selection(win, qapp):
    from optlab.gui.dialogs import ExportDialog
    win.open_example("four_f")
    win.run_simulation()
    cid = next(iter(win.scene_model.components))
    win._select_ids([cid])
    dlg = ExportDialog(win, None)
    assert dlg.preview.pixmap() is not None and not dlg.preview.pixmap().isNull()
    dlg.cb["table"].setChecked(False)
    dlg.update_preview()
    assert not dlg.preview.pixmap().isNull()
    dlg.fmt.setCurrentIndex(dlg.fmt.findData("svg"))
    assert "true scale" in dlg.size_label.text() and not dlg.preset.isEnabled()
    dlg.reject()
    qapp.processEvents()
    assert win.selected_ids() == [cid]


# ---------------------------------------------------------------------------- theme

def test_theme_switching_restyles_app_and_keeps_canvas_look(win, qapp):
    from PySide6.QtGui import QPalette
    from optlab.gui import theme
    from optlab.gui.canvas import canvas_look
    table_before = canvas_look(win.scene_model.table, False, False)
    win.set_theme("dark")
    qapp.processEvents()
    assert theme.tokens().name == "dark"
    assert qapp.palette().color(QPalette.Window).lightness() < 100
    assert win.settings.value("theme") == "dark"
    # the optical-table look is independent of the application theme
    assert canvas_look(win.scene_model.table, False, False) == table_before
    win.set_theme("light")
    qapp.processEvents()
    assert theme.tokens().name == "light"
    assert qapp.palette().color(QPalette.Window).lightness() > 150


# ---------------------------------------------------------------------------- panels and layout

def test_drawer_collapse_and_reopen(win, qapp):
    from optlab.gui.drawer import BAR_H
    d = win.drawer
    d.open("cavities")
    qapp.processEvents()
    assert d.is_open("cavities") and d.height() > BAR_H
    d.collapse()
    qapp.processEvents()
    assert not d.expanded and d.height() == BAR_H
    assert win.vsplit.sizes()[1] == BAR_H          # the canvas got the space back
    d.toggle()
    assert d.is_open("cavities")                    # reopens on the last page
    d._tab_clicked("cavities")                      # clicking the active tab collapses
    assert not d.expanded


def test_canvas_only_mode_hides_and_restores_panels(win, qapp):
    win.toggle_canvas_only(True)
    qapp.processEvents()
    assert not win.dock_library.isVisible() and not win.dock_props.isVisible() and not win.drawer.isVisible()
    win.toggle_canvas_only(False)
    qapp.processEvents()
    assert win.dock_library.isVisible() and win.dock_props.isVisible() and win.drawer.isVisible()


def test_panel_layout_persists_between_sessions(win, qapp):
    from optlab.gui.main_window import MainWindow
    win.dock_layers.hide()
    win.drawer.open("detectors")
    qapp.processEvents()
    win.save_layout()
    win.settings.sync()
    w2 = MainWindow(restore_prompt=False)
    w2.show()
    for _ in range(5):
        qapp.processEvents()
    try:
        assert not w2.dock_layers.isVisible()
        assert w2.dock_props.isVisible() and w2.dock_library.isVisible()
        assert w2.drawer.is_open("detectors")
    finally:
        w2.undo_stack.setClean()
        w2.close()
        w2.dispose()
        w2.deleteLater()


def test_inspector_sections_collapse_and_remember(win, qapp):
    from optlab.gui.panels import Section
    win.open_example("telescope")
    lens = next(c for c in win.scene_model.components.values() if c.ctype.category == "Lenses")
    win._select_ids([lens.id])
    secs = {s.title: s for s in win.props.widget().findChildren(Section)}
    assert {"Placement", "Beam at this component"} <= set(secs)
    secs["Placement"].head.setChecked(False)
    assert not secs["Placement"].body.isVisibleTo(win.props.widget())
    win._select_ids([])
    win._select_ids([lens.id])
    secs = {s.title: s for s in win.props.widget().findChildren(Section)}
    assert not secs["Placement"].head.isChecked()          # remembered
    secs["Placement"].head.setChecked(True)
    # the beam readout shows the traced beam at the lens
    win.run_simulation()
    win.props.refresh_readouts()
    assert "Path from source" in win.props.readout.text()


# ---------------------------------------------------------------------------- library gallery

def test_gallery_search_finds_components_and_parts(win, qapp):
    lib = win.library
    lib.search.setText("mirror")
    qapp.processEvents()
    groups = {g.key: g for g in lib.gallery.groups}
    from optlab.model.component import REGISTRY
    names = [e.name.lower() for e in groups["results"].entries]
    assert "plane mirror" in names and "concave mirror" in names
    assert len(names) < len(REGISTRY) / 2               # a real filter, not the whole library
    assert "positive thin lens" not in names
    lib.search.setText("AC254-100-B")
    qapp.processEvents()
    groups = {g.key: g for g in lib.gallery.groups}
    assert "parts" in groups and groups["parts"].entries[0].key == "AC254-100-B"
    lib.search.clear()
    qapp.processEvents()
    keys = [g.key for g in lib.gallery.groups]
    assert "results" not in keys and "Light sources" in keys and "Lenses" in keys   # full categorised view again


def test_gallery_insert_and_favourite(win, qapp):
    c = win.insert_entry("type", "thin_lens_pos", (0.3, 0.3))
    assert c is not None and c.id in win.scene_model.components
    win.toggle_favorite("type", "thin_lens_pos")
    assert "thin_lens_pos" in win.favorites
    win.library.refresh()
    fav = next(g for g in win.library.gallery.groups if g.key == "favorites")
    assert any(e.key == "thin_lens_pos" for e in fav.entries)
    win.toggle_favorite("type", "thin_lens_pos")
    assert "thin_lens_pos" not in win.favorites


def test_drag_and_drop_part_onto_canvas(win, qapp):
    from PySide6.QtCore import QByteArray, QMimeData, QPoint, QPointF, Qt
    from PySide6.QtGui import QDropEvent
    from optlab.gui.canvas import MIME_PART
    md = QMimeData()
    md.setData(MIME_PART, QByteArray(b"LA1509"))
    vp = win.view.viewport()
    pos = QPointF(vp.width() / 2, vp.height() / 2)
    n = len(win.scene_model.components)
    ev = QDropEvent(pos, Qt.CopyAction, md, Qt.LeftButton, Qt.NoModifier)
    win.view.dropEvent(ev)
    qapp.processEvents()
    assert len(win.scene_model.components) == n + 1
    c = list(win.scene_model.components.values())[-1]
    assert (c.catalog or {}).get("part") == "LA1509"
    assert "LA1509" in win.recent_parts


# ---------------------------------------------------------------------------- catalogue browser

def test_catalogue_filters(win, qapp):
    cat = win.catalog
    win.show_catalog()
    cat.search.setText("")
    cat.diameter.setCurrentIndex(cat.diameter.findData(25.4))
    parts = cat._filtered()
    assert parts and all(abs(p.specs["diameter"] * 1e3 - 25.4) < 0.05 for p in parts)
    cat.sign.setCurrentIndex(cat.sign.findData(-1))
    assert all(p.specs["f"] < 0 for p in cat._filtered())
    cat.reset_filters()
    cat.wavelength.setValue(780)
    cat.family.setCurrentIndex(cat.family.findData("flat_mirror"))
    parts = cat._filtered()
    assert parts and all(p.specs["band"][0] <= 780e-9 <= p.specs["band"][1] for p in parts)
    cat.reset_filters()
    cat.f_min.setValue(90)
    cat.f_max.setValue(110)
    assert all(90 <= abs(p.specs["f"]) * 1e3 <= 110 for p in cat._filtered())
    assert cat.active_filter_count() == 2
    cat.reset_filters()
    assert cat.active_filter_count() == 0
    n_all = cat.tree.topLevelItemCount()
    cat.material.setCurrentIndex(cat.material.findData("N-BK7"))
    assert 0 < cat.tree.topLevelItemCount() < n_all
    cat.reset_filters()


def test_catalogue_select_favourite_copy_and_preview(win, qapp):
    cat = win.catalog
    win.show_catalog()
    cat.search.setText("100 mm achromat")
    assert cat.select_part("AC254-100-B")
    p = cat.current_part()
    assert p.part_no == "AC254-100-B" and cat.preview.part is p or cat.preview.part.part_no == "AC254-100-B"
    cat.toggle_favorite()
    assert "AC254-100-B" in win.favorite_parts and cat.btn_fav.isChecked()
    cat.copy_part_no()
    assert qapp.clipboard().text() == "AC254-100-B"
    cat.toggle_favorite()
    assert "AC254-100-B" not in win.favorite_parts
    # search text that matches nothing shows the explanation instead of an empty list
    cat.search.setText("no such part zzz")
    assert cat.tree.topLevelItemCount() == 0 and "No part found" in cat.details.toPlainText()
    assert not cat.btn_insert.isEnabled()


# ---------------------------------------------------------------------------- canvas navigation

def _centre(view):
    vp = view.viewport()
    from PySide6.QtCore import QPoint
    return view.mapToScene(QPoint(vp.width() // 2, vp.height() // 2))


def _focus_view(win, qapp, scale=50.0):
    v = win.view
    win.activateWindow()
    v.setFocus()
    v.set_scale(scale)
    v.centerOn(500.0, -300.0)
    qapp.processEvents()
    return v


def test_wasd_pans_continuously_and_stops_on_release(win, qapp):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from optlab.gui.canvas import KEY_PAN_TAP
    v = _focus_view(win, qapp)
    c0 = _centre(v)
    QTest.keyPress(v, Qt.Key_D)
    c1 = _centre(v)
    assert c1.x() - c0.x() == pytest.approx(KEY_PAN_TAP / 50.0, abs=0.03)   # immediate step, in scene mm
    QTest.qWait(250)                                    # held: keeps moving
    c2 = _centre(v)
    assert c2.x() > c1.x() + 1.0 and c2.y() == pytest.approx(c0.y(), abs=1e-6)
    QTest.keyRelease(v, Qt.Key_D)
    c3 = _centre(v)
    QTest.qWait(120)
    assert _centre(v).x() == pytest.approx(c3.x(), abs=1e-9)                # stopped
    assert not v._pan_timer.isActive()
    QTest.keyPress(v, Qt.Key_W)                         # W shows what lies above: scene y decreases
    QTest.keyRelease(v, Qt.Key_W)
    assert _centre(v).y() < c3.y() - 0.5
    # Shift: three times the step
    c4 = _centre(v)
    QTest.keyPress(v, Qt.Key_A, Qt.ShiftModifier)
    QTest.keyRelease(v, Qt.Key_A, Qt.ShiftModifier)
    assert c4.x() - _centre(v).x() == pytest.approx(3 * KEY_PAN_TAP / 50.0, abs=0.05)


def test_pan_speed_is_constant_on_screen_at_any_zoom(win, qapp):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    for s in (0.3, 20.0, 1500.0):
        v = _focus_view(win, qapp, s)
        c0 = _centre(v)
        QTest.keyPress(v, Qt.Key_S)
        QTest.keyRelease(v, Qt.Key_S)
        assert (_centre(v).y() - c0.y()) * s == pytest.approx(40.0, abs=1.0)


def test_s_and_a_pan_instead_of_toggling_snap_or_angle_tool(win, qapp):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    assert win.a_snap.shortcut().toString() == "G"
    assert win.tool_actions["angle"].shortcut().toString() == "Shift+M"
    v = _focus_view(win, qapp)
    snap = win.a_snap.isChecked()
    c0 = _centre(v)
    for k in (Qt.Key_S, Qt.Key_A):
        QTest.keyPress(v, k)
        QTest.keyRelease(v, k)
    assert win.a_snap.isChecked() == snap and v.tool == "select"
    c1 = _centre(v)
    assert c1.y() > c0.y() and c1.x() < c0.x()


def test_arrow_keys_pan_without_selection_and_nudge_with_selection(win, qapp):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    win.open_example("telescope")
    v = _focus_view(win, qapp)
    v.scene().clearSelection()
    c0 = _centre(v)
    QTest.keyPress(v, Qt.Key_Right)
    QTest.keyRelease(v, Qt.Key_Right)
    assert _centre(v).x() > c0.x()
    lens = _by_name(win, "L1 f=50")
    x0 = lens.x
    win._select_ids([lens.id])
    qapp.processEvents()
    c1 = _centre(v)
    QTest.keyClick(v, Qt.Key_Right)
    assert _by_name(win, "L1 f=50").x == pytest.approx(x0 + win.nudge_step)
    assert _centre(v).x() == pytest.approx(c1.x())


def test_focus_loss_stops_keyboard_panning(win, qapp):
    from PySide6.QtCore import QEvent, Qt
    from PySide6.QtGui import QFocusEvent
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication
    v = _focus_view(win, qapp)
    QTest.keyPress(v, Qt.Key_D)
    assert v._pan_timer.isActive()
    QApplication.sendEvent(v, QFocusEvent(QEvent.FocusOut, Qt.OtherFocusReason))
    assert not v._pan_timer.isActive() and not v._pan_keys
    c = _centre(v)
    QTest.qWait(80)
    assert _centre(v).x() == pytest.approx(c.x())


def _mouse(v, kind, pos, button, buttons):
    from PySide6.QtCore import QPointF
    from PySide6.QtGui import QMouseEvent
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QApplication
    p = QPointF(*pos)
    ev = QMouseEvent(kind, p, v.viewport().mapToGlobal(p), button, buttons, Qt.NoModifier)
    QApplication.sendEvent(v.viewport(), ev)


def test_right_drag_pans_and_right_click_opens_context_menu(win, qapp, monkeypatch):
    from PySide6.QtCore import QEvent, QPoint, Qt
    from PySide6.QtGui import QContextMenuEvent
    from PySide6.QtWidgets import QApplication
    calls = []
    monkeypatch.setattr(win, "show_context_menu", lambda *a: calls.append(a))
    v = _focus_view(win, qapp, 10.0)
    c0 = _centre(v)
    R, N = Qt.RightButton, Qt.NoButton
    _mouse(v, QEvent.MouseButtonPress, (300, 200), R, R)
    for x in (305, 330, 400):
        _mouse(v, QEvent.MouseMove, (x, 200), N, R)
    _mouse(v, QEvent.MouseButtonRelease, (400, 200), R, N)
    # dragging the table 100 px to the right shows what lay 10 mm further left; no menu after a drag
    assert c0.x() - _centre(v).x() == pytest.approx(100 / 10.0, abs=0.15)
    # Qt's own context-menu event after a mouse release is swallowed (the release decides)
    QApplication.sendEvent(v.viewport(), QContextMenuEvent(QContextMenuEvent.Mouse, QPoint(400, 200), QPoint(400, 200)))
    assert calls == []
    # a click without movement opens the menu at the press position
    _mouse(v, QEvent.MouseButtonPress, (250, 150), R, R)
    _mouse(v, QEvent.MouseMove, (251, 151), N, R)       # below the drag threshold
    _mouse(v, QEvent.MouseButtonRelease, (251, 151), R, N)
    assert len(calls) == 1
    # the keyboard menu key still works
    QApplication.sendEvent(v.viewport(), QContextMenuEvent(QContextMenuEvent.Keyboard, QPoint(10, 10), QPoint(10, 10)))
    assert len(calls) == 2

def test_panning_repaints_whole_viewport_so_scale_bar_leaves_no_trail(win, qapp, monkeypatch):
    """Regression: Qt scrolls by shifting the drawn pixels; the screen-space scale bar was shifted along
    and left copies behind while panning. Every scroll must now schedule a full viewport repaint."""
    v = win.view
    vp = v.viewport()
    calls = []
    orig = vp.update
    monkeypatch.setattr(vp, "update", lambda *a: (calls.append(a), orig(*a)))
    v.pan_pixels(-37, 23)
    assert calls and calls[-1] == ()          # whole viewport, not a region
    calls.clear()
    v.pan_pixels(0.2, 0.2)                    # sub-pixel step: no scroll, no extra repaint needed
    assert not calls


def test_overlays_stay_in_their_corners_while_panning(win, qapp):
    """Regression: the mini-map, zoom bar and badges are children of the viewport; Qt's default
    pixel-scroll moved them with the table.  They must keep their positions while panning."""
    from PySide6.QtWidgets import QGraphicsView
    v = win.view
    win.place_overlays()
    qapp.processEvents()
    before = {w: w.pos() for w in (win.minimap, win.nav, win.badge)}
    for _ in range(12):
        v.pan_pixels(-29, 17)
        qapp.processEvents()
    v.horizontalScrollBar().setValue(v.horizontalScrollBar().value() + 80)   # mouse-wheel / middle-drag path
    qapp.processEvents()
    for w, p in before.items():
        assert w.pos() == p, type(w).__name__
    assert v.viewportUpdateMode() == QGraphicsView.SmartViewportUpdate   # mode restored after scrolling


def test_useful_beams_toggle_changes_only_the_drawing(win, qapp):
    from optlab.model.component import make_component
    s = win.scene_model
    s.add(make_component("collimated_source", 0.0, 0.0, 0.0, "src", wavelength=1064e-9, beam_diameter=1e-3))
    s.add(make_component("plane_mirror", 0.3, 0.0, 180.0, "retro"))
    win.run_simulation()
    full = win.result
    drawing = sum(path.elementCount() for path, _, _ in win.rays_item.batches)
    win.a_useful.trigger()
    qapp.processEvents()
    assert s.sim.hide_return_beams is True
    assert win.result is full
    assert sum(path.elementCount() for path, _, _ in win.rays_item.batches) < drawing
    win.a_useful.trigger()
    assert s.sim.hide_return_beams is False and win.result is full
    assert sum(path.elementCount() for path, _, _ in win.rays_item.batches) == drawing


def test_toolbar_dropdown_actions_stay_plain_commands_in_the_menu_bar(win):
    """Regression: the split buttons attached their menu to the shared QAction, so 'Export image…',
    'Snapping', 'Fit setup', 'Rays' and 'Gaussian' turned into empty/self-referencing submenus in the
    menu bar and in their own dropdowns, where they could no longer be clicked."""
    from PySide6.QtWidgets import QToolButton
    for a in (win.a_export, win.a_snap, win.a_fit, win.a_rays, win.a_gauss, win.a_drawer, win.a_table_btn):
        assert a.menu() is None, a.text()
        b = win.main_toolbar.widgetForAction(a)
        assert isinstance(b, QToolButton) and b.menu() is not None and b.popupMode() == QToolButton.MenuButtonPopup


def test_export_button_opens_dialog_and_writes_png(win, qapp, tmp_path, monkeypatch):
    from PySide6.QtCore import QPoint, Qt
    from PySide6.QtGui import QImage
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QDialog, QFileDialog
    from optlab.model.component import make_component
    win.scene_model.add(make_component("collimated_source", 0.1, 0.2, 0.0, "src", wavelength=633e-9, beam_diameter=1e-3))
    win.scene_model.add(make_component("plane_mirror", 0.3, 0.2, 135.0, "M"))
    win.run_simulation()
    out = tmp_path / "setup.png"
    monkeypatch.setattr(QFileDialog, "getSaveFileName", staticmethod(lambda *a, **k: (str(out), "PNG (*.png)")))
    seen = []

    def fake_exec(dlg):
        seen.append(type(dlg).__name__)
        dlg.preset.setCurrentIndex(0)          # smallest preset keeps the test fast
        dlg.accept()
        return 1
    monkeypatch.setattr(QDialog, "exec", fake_exec)
    b = win.main_toolbar.widgetForAction(win.a_export)
    QTest.mouseClick(b, Qt.LeftButton, Qt.NoModifier, QPoint(8, b.height() // 2))   # main part of the split button
    qapp.processEvents()
    assert seen == ["ExportDialog"]
    img = QImage(str(out))
    assert out.exists() and not img.isNull() and img.width() > 100


def test_backspace_deletes_selected_component_and_undo_restores_it(win, qapp):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest

    win.add_component_at("thin_lens_pos", (0.5, 0.3))
    cid, = win.selected_ids()
    view = _focus_view(win, qapp)
    QTest.keyClick(view, Qt.Key_Backspace)
    assert cid not in win.scene_model.components
    win.undo_stack.undo()
    assert cid in win.scene_model.components


def test_right_click_hits_selected_component_under_beams(win, qapp, monkeypatch):
    from PySide6.QtCore import QEvent, Qt
    from optlab.gui.canvas import RaysItem

    win.add_component_at("collimated_source", (0.35, 0.3))
    win.add_component_at("thin_lens_pos", (0.5, 0.3))
    cid, = win.selected_ids()
    win.run_simulation()
    view = _focus_view(win, qapp, 2.0)
    component = win.items[cid]
    point = view.mapFromScene(component.scenePos())
    assert isinstance(view.itemAt(point), RaysItem)
    calls = []
    monkeypatch.setattr(win, "show_context_menu", lambda *args: calls.append(args))
    pos = (point.x(), point.y())
    _mouse(view, QEvent.MouseButtonPress, pos, Qt.RightButton, Qt.RightButton)
    _mouse(view, QEvent.MouseButtonRelease, pos, Qt.RightButton, Qt.NoButton)
    assert len(calls) == 1 and calls[0][1] is component
    assert win.selected_ids() == [cid]


def test_component_label_moves_away_from_vertical_beam(win, qapp):
    from PySide6.QtCore import QRectF
    from optlab.gui.canvas import to_scene

    win.add_component_at("collimated_source", (0.5, 0.1))
    source, = win.selected_ids()
    win.scene_model.components[source].angle = 90.0
    win.add_component_at("thin_lens_pos", (0.5, 0.4))
    cid, = win.selected_ids()
    win.scene_model.components[cid].angle = 90.0
    win.full_sync()
    win.run_simulation()
    view = _focus_view(win, qapp, 2.0)
    label = win.labels[cid]
    assert label.isVisible()
    label_rect = label.deviceTransform(view.viewportTransform()).mapRect(label.boundingRect())
    beam_x = view.mapFromScene(to_scene(0.5, 0.4)).x()
    assert not label_rect.intersects(QRectF(beam_x - 2, label_rect.y(), 4, label_rect.height()))


def test_table_grows_around_footprint_with_undo(win):
    table = win.scene_model.table
    original = (table.origin_x, table.origin_y, table.width, table.height)
    win.add_component_at("thin_lens_pos", (-0.08, table.height + 0.02))
    cid, = win.selected_ids()
    corners = win.scene_model.components[cid].world_corners()
    assert all(table.origin_x <= x <= table.origin_x + table.width and
               table.origin_y <= y <= table.origin_y + table.height for x, y in corners)
    assert (original[0] - table.origin_x) % table.hole_spacing == pytest.approx(0)
    grown = win.table_rect()
    win.undo_stack.undo()
    table = win.scene_model.table
    assert (table.origin_x, table.origin_y, table.width, table.height) == original
    win.undo_stack.redo()
    assert win.table_rect() == grown


def test_internal_setup_edit_and_project_roundtrip(win, qapp, tmp_path, monkeypatch):
    from PySide6.QtWidgets import QDialog
    from optlab.gui.main_window import MainWindow
    from optlab.model import project_io
    from optlab.model.scene import Scene

    win.add_component_at("custom_mech", (0.4, 0.3), "Spectrometer")
    path = tmp_path / "nested.olab"
    win.path = str(path)
    cid, = win.selected_ids()
    component = win.scene_model.components[cid]
    assert win.has_internal_setup(component)

    def apply_edit(dialog):
        editor = dialog.findChild(MainWindow)
        assert editor is not None and not editor.autosave_timer.isActive()
        editor.add_component_at("thin_lens_pos", (0.2, 0.3))
        qapp.processEvents()
        editor.a_save.trigger()
        return dialog.result()

    monkeypatch.setattr(QDialog, "exec", apply_edit)
    win.edit_internal_setup(cid)
    assert [c.type_id for c, _ in win.items[cid]._preview_components] == ["thin_lens_pos"]
    reopened = project_io.load(path)
    stored = reopened.components[cid].internal_setup
    assert [c.type_id for c in Scene.from_dict(stored).components.values()] == ["thin_lens_pos"]
    win.undo_stack.undo()
    assert win.scene_model.components[cid].internal_setup is None
    assert not win.items[cid]._preview_components
    win.set_scene(reopened, str(path))
    assert [c.type_id for c, _ in win.items[cid]._preview_components] == ["thin_lens_pos"]


def test_paste_action_uses_automatic_position(win, qapp, monkeypatch):
    from PySide6.QtCore import QMimeData
    from PySide6.QtWidgets import QApplication

    win.scene_model.snap.enabled = False
    win.add_component_at("thin_lens_pos", (0.25, 0.30))
    source_id, = win.selected_ids()
    clipboard = QMimeData()
    import json
    from optlab.gui.main_window import CLIP_MIME
    source = win.scene_model.components[source_id]
    clipboard.setData(CLIP_MIME, json.dumps({"format": "optlab-clipboard",
                                           "components": [source.to_dict()]}).encode())
    monkeypatch.setattr(QApplication, "clipboard",
                        staticmethod(lambda: type("Clipboard", (), {"mimeData": lambda self: clipboard})()))
    win.a_paste.trigger()
    pasted, = [c for c in win.scene_model.components.values() if c.id != source_id]
    assert pasted.pos == pytest.approx((0.275, 0.275))


def test_table_menu_state_is_shared_and_restored_by_undo(win):
    table_menu = win.main_toolbar.widgetForAction(win.a_table_btn).menu()
    assert win.a_grid in table_menu.actions() and win.a_grid in win.m_table_look.actions()
    before = win.scene_model.table.show_grid
    win.a_grid.trigger()
    assert win.scene_model.table.show_grid != before
    assert win.a_grid.isChecked() != before
    win.undo_stack.undo()
    assert win.scene_model.table.show_grid == before
    assert win.a_grid.isChecked() == before


def test_csv_exports_measured_gaussian_power_alongside_ray_power(win, tmp_path):
    import csv
    from optlab.gui.dialogs import export_simulation_data
    from optlab.model.component import make_component

    scene = win.scene_model
    scene.sim.gaussian = True
    scene.add(make_component("collimated_source", 0.1, 0.2, beam_diameter=0.002))
    scene.add(make_component("slit", 0.2, 0.2, clear=0.001))
    camera = scene.add(make_component("camera", 0.3, 0.2))
    win.run_simulation()
    path = tmp_path / "rays.csv"
    export_simulation_data(win, str(path))
    with path.open(newline="", encoding="utf-8") as file:
        row, = [r for r in csv.DictReader(file) if r["end_component"] == camera.id]
    assert float(row["power"]) == pytest.approx(1.0)
    assert float(row["gaussian_power"]) == pytest.approx(win.result.detectors[camera.id][0]["power"])
    assert float(row["gaussian_power"]) < 1


def test_recovery_files_are_isolated_between_open_windows(win, qapp):
    from optlab.gui.main_window import MainWindow

    other = MainWindow(restore_prompt=False)
    try:
        for window in (win, other):
            window.add_component_at("thin_lens_pos", (0.25, 0.30))
            window.autosave()
        own = win.autosave_dir / "autosave.olab"
        second = other.autosave_dir / "autosave.olab"
        assert own != second and own.exists() and second.exists()
        other.undo_stack.setClean()
        other.close()
        qapp.processEvents()
        assert own.exists() and not second.exists()
    finally:
        other.dispose()


def test_optional_diagnostics_dialog_calculations(win, qapp):
    from PySide6.QtWidgets import QPushButton
    from optlab.gui.diagnostic_dialog import DiagnosticDialog

    dialog = DiagnosticDialog(win)
    assert dialog.tabs.count() == 6
    for i in (0, 1, 2, 4):
        page = dialog.tabs.widget(i)
        calculate, = [b for b in page.findChildren(QPushButton) if b.text() == "Calculate"]
        calculate.click()
    qapp.processEvents()
    dialog.close()


def test_smooth_navigation_is_visual_and_restores_detail(win, qapp):
    win.run_simulation()
    full = win.result
    win.set_smooth_navigation(True)
    win.begin_navigation()
    assert win.lab.navigation_preview
    win.finish_navigation()
    assert not win.lab.navigation_preview and win.result is full
    win.set_smooth_navigation(False)
    win.begin_navigation()
    assert not win.lab.navigation_preview


def test_minimap_caches_its_own_background(win):
    from PySide6.QtWidgets import QGraphicsView

    assert win.minimap.scene() is not win.lab
    assert win.minimap.cacheMode() == QGraphicsView.CacheBackground
    first = win.minimap.content_rect()
    assert win.minimap.content_rect() is first
    win.minimap.invalidate_map()
    assert win.minimap.content_rect() == first


def test_alignment_dialog_runs_worker_and_populates_power_table(win, qapp):
    import math
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QPushButton, QTableWidget
    from optlab.gui.diagnostic_dialog import DiagnosticDialog
    from optlab.model.component import make_component

    s = win.scene_model
    s.add(make_component("collimated_source", 0.02, 0.2, wavelength=1178e-9))
    s.add(make_component("grating", 0.1, 0.2, mode="Transmissive", grooves=300, orders="1:0.65"))
    beta = math.asin(300e3 * 1178e-9)
    s.add(make_component("camera", 0.1 + 0.12 * math.cos(beta), 0.2 + 0.12 * math.sin(beta),
                         math.degrees(beta), outer=0.0128))
    win.run_simulation()
    dialog = DiagnosticDialog(win)

    def button(tab, text):
        result, = [b for b in dialog.tabs.widget(tab).findChildren(QPushButton) if b.text() == text]
        return result

    button(3, "Run scan").click()
    for _ in range(80):
        qapp.processEvents()
        if dialog._scan_worker is None:
            break
        QTest.qWait(20)
    if dialog._scan_worker is not None:
        dialog._scan_worker.cancelled = True
        dialog._scan_worker.wait(2000)
        qapp.processEvents()
    assert button(3, "Export scan CSV…").isEnabled()
    button(5, "Recalculate full trace").click()
    table = dialog.tabs.widget(5).findChild(QTableWidget)
    assert table.rowCount() == 2
    assert float(table.item(1, 4).text()) == pytest.approx(0.65)
    dialog.close()


def test_replace_selected_lens_via_catalogue_preserves_reference_and_undo(win, monkeypatch):
    from PySide6.QtWidgets import QDialog
    from optlab.gui.catalog_panel import CatalogPanel
    from optlab.model.scene import Dimension

    win.scene_model.snap.enabled = False
    lens = win.add_component_at("thin_lens_pos", (0.25, 0.30), name="L1")
    lens.angle = 12.0
    lens.mount_offset = (0.004, 0.0)
    anchor = win.add_component_at("plane_mirror", (0.40, 0.30), select=False)
    win.scene_model.dimensions.append(Dimension("distance", lens.id, anchor.id))
    win._select_ids([lens.id])

    def pick(dialog):
        panel = dialog.findChild(CatalogPanel)
        assert panel is not None
        assert all(part.family != "flat_mirror" for part in panel._filtered())
        assert panel.select_part("AC254-100-B")
        panel.btn_insert.click()
        return dialog.result()

    monkeypatch.setattr(QDialog, "exec", pick)
    win.a_replace_lens.trigger()
    changed = win.scene_model.components[lens.id]
    assert changed.type_id == "catalog_lens" and changed.catalog["part"] == "AC254-100-B"
    assert changed.pos == (0.25, 0.30)
    assert changed.angle == 12.0 and changed.mount_offset == (0.004, 0.0)
    assert win.scene_model.dimensions[0].a == lens.id
    win.undo_stack.undo()
    assert win.scene_model.components[lens.id].type_id == "thin_lens_pos"


def test_lens_spacing_dialog_applies_two_gaps_in_one_undo_step(win, monkeypatch):
    from PySide6.QtWidgets import QDialog
    from optlab.model.component import make_component

    s = win.scene_model
    s.add(make_component("collimated_source", 0.1, 0.2))
    lens = s.add(make_component("thin_lens_pos", 0.25, 0.2))
    mirror = s.add(make_component("plane_mirror", 0.4, 0.2, 135))
    detector = s.add(make_component("camera", 0.4, 0.42, 90))
    win.full_sync()
    win._select_ids([lens.id])

    def set_distances(dialog):
        assert dialog.gaps.carry.isChecked()
        dialog.gaps.before.setText("170 mm")
        dialog.gaps.after.setText("180 mm")
        dialog.accept()
        return dialog.result()

    monkeypatch.setattr(QDialog, "exec", set_distances)
    before = win.undo_stack.count()
    win.a_lens_gaps.trigger()
    assert win.undo_stack.count() == before + 1
    assert win.scene_model.components[mirror.id].pos == pytest.approx((0.45, 0.2))
    assert win.scene_model.components[detector.id].pos == pytest.approx((0.45, 0.42))
    win.undo_stack.undo()
    assert win.scene_model.components[lens.id].pos == (0.25, 0.2)
    assert win.scene_model.components[detector.id].pos == (0.4, 0.42)


def test_lens_gap_controls_in_inspector_move_downstream_chain(win):
    from optlab.model.component import make_component

    s = win.scene_model
    s.add(make_component("collimated_source", 0.1, 0.2, name="Input"))
    lens = s.add(make_component("thin_lens_pos", 0.25, 0.2))
    mirror = s.add(make_component("plane_mirror", 0.4, 0.2, 135, "Fold mirror"))
    camera = s.add(make_component("camera", 0.4, 0.42, 90))
    win.full_sync()
    win._select_ids([lens.id])
    win.props.refresh()
    assert not win.props.lens_gaps.apply_button.isEnabled()
    win.run_simulation()
    gaps = win.props.lens_gaps
    assert "Input → Fold mirror" in gaps.branch.currentText()
    assert gaps.carry.isChecked()
    gaps.before.setText("170 mm")
    gaps.after.setText("180 mm")
    gaps.apply_button.click()
    assert s.components[mirror.id].pos == pytest.approx((0.45, 0.2))
    assert s.components[camera.id].pos == pytest.approx((0.45, 0.42))
