"""Graphics-only operations must not change any physical result.

Each test builds a real scene, records a *fingerprint* of the complete
simulation result (every traced segment, every Gaussian beam state at the end
of every chief segment, cavity summaries, mode matching, detectors, fibre
coupling, warnings) and of the physical model (component positions, angles,
parameters), performs one purely graphical operation through the GUI and then
re-runs the simulation. The fingerprints must be *identical* (exact equality:
the operations must not touch the model or the solver at all).

Scenes: the cavity mode-matching example, the full-table example and the
telescope example with the Thorlabs AC254-100-B achromat placed in the beam.
"""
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
    w.resize(1400, 900)
    w.show()
    qapp.processEvents()
    yield w
    w.set_theme("light")
    w.undo_stack.setClean()
    w.close()
    w.dispose()
    w.deleteLater()
    from PySide6.QtCore import QCoreApplication, QEvent
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)   # processEvents() does not delete
    qapp.processEvents()
    import gc
    gc.collect()


def _num(v):
    """Hashable, exactly comparable form of numbers / arrays / containers."""
    try:
        import numpy as np
        if isinstance(v, np.ndarray):
            return tuple(_num(x) for x in v.tolist())
        if isinstance(v, np.generic):
            v = v.item()
    except ImportError:  # pragma: no cover
        pass
    if isinstance(v, dict):
        return tuple(sorted((str(k), _num(x)) for k, x in v.items() if k != "resonator"))
    if isinstance(v, (list, tuple)):
        return tuple(_num(x) for x in v)
    if isinstance(v, float) and math.isnan(v):
        return "nan"
    if isinstance(v, (int, float, complex, str, bool)) or v is None:
        return v
    return repr(v)


def result_fingerprint(res) -> tuple:
    fp = []
    for s in res.trace.segments:
        fp.append(("seg", s.source_id, s.chief, _num(s.p0), _num(s.p1), _num(s.d), s.power, s.wavelength,
                   s.length, s.cum_geom, s.start_comp, s.end_comp, _num(s.end_h), _num(s.end_theta)))
        if res.gaussian is not None and s.chief:
            g = res.gaussian.end_state(s)
            if g is not None:
                fp.append(("gauss", g.qt, g.qs, g.wavelength, g.n, g.M2t, g.M2s))
    for cid in sorted(res.cavities):
        fp.append(("cav", cid, _num(res.cavities[cid])))
    for cid in sorted(res.mode_matching):
        fp.append(("mm", cid, _num(res.mode_matching[cid])))
    for cid in sorted(res.detectors):
        fp.append(("det", cid, _num(res.detectors[cid])))
    for cid in sorted(res.fiber_coupling):
        fp.append(("fib", cid, _num(res.fiber_coupling[cid])))
    fp.append(("warn", tuple(str(w) for w in res.warnings)))
    return tuple(fp)


# simulation settings that feed the solver (the others - envelope scale, beam opacity, colours,
# arrows, waist markers - are display settings stored alongside them)
SOLVER_SETTINGS = ("rays", "multi_ray", "gaussian", "max_interactions", "max_segments", "min_relative_power")


def model_fingerprint(scene) -> tuple:
    return tuple((c.id, c.type_id, c.x, c.y, c.angle, c.simulate, _num(c.params))
                 for c in sorted(scene.components.values(), key=lambda c: c.id)) + (
        tuple((k, getattr(scene.sim, k)) for k in SOLVER_SETTINGS),)


def _prepare(win, which):
    if which == "ac254":
        win.open_example("telescope")
        win.run_simulation()
        comps = sorted(win.scene_model.components.values(), key=lambda c: c.x)
        lenses = [c for c in comps if c.ctype.category == "Lenses"]
        c = win.add_catalog_part("AC254-100-B", ((lenses[-1].x + comps[-1].x) / 2, lenses[-1].y))
        assert c is not None and c.catalog.get("part") == "AC254-100-B"
        win.set_sim("gaussian", True)
    else:
        win.open_example(which)
    win.run_simulation()
    assert win.result is not None and win.result.trace.segments
    if which == "ac254":
        # the doublet is really in the beam (the regression covers its surfaces)
        assert any(s.end_comp == c.id for s in win.result.trace.segments if s.chief)
    if which == "mode_matching":
        assert win.result.mode_matching
    return result_fingerprint(win.result), model_fingerprint(win.scene_model)


def _check(win, base):
    win.run_simulation()
    res_fp, model_fp = base
    assert model_fingerprint(win.scene_model) == model_fp
    assert result_fingerprint(win.result) == res_fp


SCENES = ["mode_matching", "full_table", "ac254"]


def _op_theme(win, tmp_path):
    win.set_theme("dark")
    win.set_theme("light")
    win.set_theme("dark")


def _op_table_styles(win, tmp_path):
    for st in ("breadboard", "dark", "grid", "white", "optical_table"):
        win.set_table_style(st)
    win.set_table_attr("hole_contrast", 0.4)
    win.set_table_attr("show_ruler", False)
    win.set_table_attr("show_origin", False)


def _op_representation(win, tmp_path):
    for rep in ("laboratory", "scaled", "schematic", "laboratory"):
        win.set_representation(rep)


def _op_zoom(win, tmp_path):
    for p in (5, 30, 250, 800):
        win.set_zoom_percent(p)
    win.fit_table(animate=False) if "animate" in win.fit_table.__code__.co_varnames else win.fit_table()
    win.fit_setup(animate=False)
    win._select_ids([next(iter(win.scene_model.components))])
    win.zoom_selection()
    win.previous_view()


def _op_envelope_scale(win, tmp_path):
    for v in (1, 10, 50):
        win.scale_spin.setValue(v)


def _op_hide_layers(win, tmp_path):
    for layer in win.scene_model.layers:
        layer.visible = False
    win.full_sync()
    win.update_beam_graphics()
    for layer in win.scene_model.layers:
        layer.visible = True
    win.full_sync()


def _op_panels(win, tmp_path):
    win.drawer.open("plots")
    win.drawer.open("cavities")
    win.drawer.collapse()
    win.toggle_canvas_only(True)
    win.toggle_canvas_only(False)
    win.dock_library.hide()
    win.dock_props.hide()
    win.dock_library.show()
    win.dock_props.show()


def _op_export(win, tmp_path):
    from optlab.gui.dialogs import ExportDialog, export_image, setup_bounds
    r = setup_bounds(win)
    export_image(win, str(tmp_path / "a.png"), r, width_px=600)
    export_image(win, str(tmp_path / "a.svg"), r)
    export_image(win, str(tmp_path / "b.png"), r, width_px=300, transparent=True, table=False, labels=False)
    dlg = ExportDialog(win, r)
    dlg.update_preview()
    dlg.reject()


OPS = {"theme": _op_theme, "table_style": _op_table_styles, "representation": _op_representation,
       "zoom": _op_zoom, "envelope_scale": _op_envelope_scale, "hide_layers": _op_hide_layers,
       "panels": _op_panels, "export": _op_export}


@pytest.mark.parametrize("scene", SCENES)
@pytest.mark.parametrize("op", list(OPS))
def test_graphics_operation_does_not_change_results(win, qapp, tmp_path, scene, op):
    base = _prepare(win, scene)
    OPS[op](win, tmp_path)
    qapp.processEvents()
    _check(win, base)


def test_envelope_scale_is_display_only(win, qapp):
    """The Gaussian exaggeration scales the drawing, never the computed radii."""
    _prepare(win, "mode_matching")
    seg = next(s for s in win.result.trace.segments if s.chief)
    w1 = win.result.gaussian.end_state(seg).wt
    win.scale_spin.setValue(25)
    win.run_simulation()
    seg = next(s for s in win.result.trace.segments if s.chief)
    assert win.result.gaussian.end_state(seg).wt == w1
    assert win.scene_model.sim.gaussian_scale == 25


def test_ac254_readouts_match_datasheet_after_graphics_changes(win, qapp, tmp_path):
    """The inserted catalogue doublet keeps its datasheet surfaces through every graphics operation."""
    base = _prepare(win, "ac254")
    c = next(c for c in win.scene_model.components.values() if (c.catalog or {}).get("part") == "AC254-100-B")
    before = dict(c.params)
    for op in OPS.values():
        op(win, tmp_path)
    qapp.processEvents()
    _check(win, base)
    assert dict(win.scene_model.get(c.id).params) == before
