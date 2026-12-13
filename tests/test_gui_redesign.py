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
