"""Offscreen GUI tests: window construction, editing with undo/redo, examples,
export (PNG/SVG/PDF), save/load through the window."""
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


def test_window_add_undo_redo(win):
    c = win.add_component_at("laser", (0.1, 0.45))
    assert c.id in win.scene_model.components and c.id in win.items
    l = win.add_component_at("thin_lens_pos", (0.4, 0.45))
    assert l is not None
    win.run_simulation()
    assert win.result is not None and win.result.trace.segments
    # dropping onto the beam snapped the lens onto the chief ray
    assert abs(win.scene_model.components[l.id].y - win.scene_model.components[c.id].y) < 1e-9
    n = len(win.scene_model.components)
    win.undo_stack.undo()
    assert len(win.scene_model.components) == n - 1
    win.undo_stack.redo()
    assert len(win.scene_model.components) == n


def test_move_rotate_delete_copy_paste(win):
    c = win.add_component_at("plane_mirror", (0.3, 0.3))
    win._select_ids([c.id])
    x0 = win.scene_model.get(c.id).x
    win.move_selection(0.01, 0.0)
    assert math.isclose(win.scene_model.get(c.id).x, x0 + 0.01, abs_tol=1e-12)
    win.rotate_selection(45)
    assert math.isclose(win.scene_model.get(c.id).angle, 45.0)
    win.copy()
    win.paste()
    assert len(win.scene_model.components) == 2
    win.select_all()
    win.delete_selection()
    assert not win.scene_model.components
    win.undo_stack.undo()
    assert len(win.scene_model.components) == 2


@pytest.mark.parametrize("key", ["single_lens", "telescope", "mach_zehnder", "mode_matching", "full_table"])
def test_examples_open_and_render(win, key, tmp_path):
    win.open_example(key)
    assert win.result is not None
    from optlab.gui.dialogs import export_image, setup_bounds
    r = setup_bounds(win)
    for ext in ("png", "svg", "pdf"):
        p = str(tmp_path / f"{key}.{ext}")
        export_image(win, p, r, width_px=800 if ext == "png" else None, dpi=150)
        assert os.path.getsize(p) > 500
    win.results.refresh()
    win.plots.refresh()


def test_export_png_dimensions_transparent(win, tmp_path):
    from PySide6.QtCore import QRectF
    from PySide6.QtGui import QImage
    from optlab.gui.dialogs import export_image
    win.open_example("folded_path")
    p = str(tmp_path / "region.png")
    export_image(win, p, QRectF(0, -700, 1000, 600), width_px=1000, transparent=True)
    img = QImage(p)
    assert img.width() == 1000 and img.height() == 600
    assert img.hasAlphaChannel()


def test_save_load_roundtrip_via_window(win, tmp_path):
    win.open_example("linear_fp")
    p = str(tmp_path / "fp.olab")
    win.path = p
    assert win.save_project()
    n = len(win.scene_model.components)
    win.new_project()
    assert not win.scene_model.components
    win.open_project(p)
    assert len(win.scene_model.components) == n
    assert "FPI" in {c.name for c in win.scene_model.components.values()}


def test_constraint_follow_on_move(win):
    win.open_example("telescope")
    sc = win.scene_model
    l1 = next(c for c in sc.components.values() if c.name.startswith("L1"))
    l2 = next(c for c in sc.components.values() if c.name.startswith("L2"))
    win._select_ids([l1.id])
    win.move_selection(0.02, 0.0)
    assert math.isclose(win.scene_model.get(l2.id).x - win.scene_model.get(l1.id).x, 0.2, abs_tol=1e-9)


def test_properties_panel_builds_for_every_type(win):
    from optlab.model.component import REGISTRY
    for tid in REGISTRY:
        c = win.add_component_at(tid, (0.5, 0.5), select=True)
        assert win.props.cid == c.id
    win.set_units("in")
    win.set_units("um")
    win.set_units("mm")


def test_catalogue_panel_insert_part(win, tmp_path):
    """Search a Thorlabs part, insert it, properties show the vendor box, export renders it."""
    win.catalog.search.setText("AC254-100-B")
    assert win.catalog.tree.topLevelItemCount() >= 1
    assert win.catalog.current_part().part_no == "AC254-100-B"
    assert "thorlabs.com/item/AC254-100-B" in win.catalog.details.toHtml()
    n0 = len(win.scene_model.components)
    win.catalog.insert_current()
    assert len(win.scene_model.components) == n0 + 1
    c = [c for c in win.scene_model.components.values() if c.catalog][0]
    assert c.type_id == "catalog_lens" and c.catalog["part"] == "AC254-100-B"
    win._select_ids([c.id])
    win.props.refresh()
    assert win.props.findChildren(type(win.catalog.details))  # vendor-part datasheet box shown
    win.undo_stack.undo()
    assert len(win.scene_model.components) == n0
    win.undo_stack.redo()
    c2 = win.add_catalog_part("CM254-200-P01", (0.3, 0.3))
    assert c2.type_id == "concave_mirror" and c2.params["roc"] == pytest.approx(0.4)
    from optlab.gui.dialogs import export_image, setup_bounds
    p = tmp_path / "cat.png"
    export_image(win, str(p), setup_bounds(win), width_px=800)
    assert p.stat().st_size > 1000


def test_switch_project_with_selection(win):
    """Regression: replacing the scene while items are selected must not query removed components."""
    win.open_example("telescope")
    win.select_all()
    win.open_example("folded_path")
    win.select_all()
    win.new_project()
    assert not win.items


def test_gaussian_toggle_and_scale(win):
    win.open_example("single_lens")
    win.a_gauss.setChecked(False)
    assert win.result.gaussian is None
    win.a_gauss.setChecked(True)
    assert win.result.gaussian is not None
    win.scale_spin.setValue(10.0)
    assert win.scene_model.sim.gaussian_scale == 10.0
