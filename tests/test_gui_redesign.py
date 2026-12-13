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
