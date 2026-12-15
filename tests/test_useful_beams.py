"""'Useful beams only' idealisation: back-reflected beams are dropped unless they reach a detector."""
import math

from optlab.model import components  # noqa: F401  (registers component types)
from optlab.model import simulation as sim
from optlab.model.component import make_component
from optlab.model.scene import Scene


def retro_scene(with_detector: bool) -> Scene:
    """Source -> cube BS -> plane mirror at normal incidence (retro-reflection) -> back into the BS.

    The returning beam splits at the BS: its reflected part goes down (-y) to an optional photodiode,
    its transmitted part travels back towards the source and escapes."""
    s = Scene()
    s.add(make_component("collimated_source", 0.0, 0.0, 0.0, "src", wavelength=1064e-9, beam_diameter=1e-3))
    s.add(make_component("cube_bs", 0.1, 0.0, 0.0, "BS"))                   # transmits +x, reflects +y
    s.add(make_component("plane_mirror", 0.3, 0.0, 180.0, "retro mirror"))  # sends +x back to -x
    if with_detector:
        s.add(make_component("photodiode", 0.1, -0.15, -90.0, "PD"))
    return s


def _escaping_dirs(out):
    return {(round(g.d[0], 6), round(g.d[1], 6)) for g in out.trace.segments if g.chief and g.end_event == "escape"}


def _check_tree(trace):
    for g in trace.segments:
        assert trace.segments[g.id] is g
        if g.parent is not None:
            assert g.id in trace.segments[g.parent].children
        for k in g.children:
            assert trace.segments[k].parent == g.id
        assert trace.path_to(g.id)[0].parent is None


def test_back_reflection_without_detector_is_removed():
    s = retro_scene(with_detector=False)
    full = sim.simulate(s)
    assert (-1.0, 0.0) in _escaping_dirs(full)          # the retro beam really leaves towards the source
    s.sim.useful_beams_only = True
    out = sim.simulate(s)
    dirs = _escaping_dirs(out)
    assert (-1.0, 0.0) not in dirs and (0.0, -1.0) not in dirs
    assert (0.0, 1.0) in dirs                            # forward reflected splitter port stays
    assert out.trace.hidden_back_reflections > 0
    assert len(out.trace.segments) + out.trace.hidden_back_reflections == len(full.trace.segments)
    _check_tree(out.trace)


def test_back_reflection_reaching_a_detector_is_kept():
    s = retro_scene(with_detector=True)
    full = sim.simulate(s)
    s.sim.useful_beams_only = True
    out = sim.simulate(s)
    pd = next(c.id for c in s.components.values() if c.name == "PD")
    p_full = [d["power"] for d in full.detectors[pd] if d["chief"]]
    p_useful = [d["power"] for d in out.detectors[pd] if d["chief"]]
    assert p_useful == p_full and p_useful[0] > 0.2      # PDH-like signal survives
    assert (-1.0, 0.0) not in _escaping_dirs(out)        # but the part heading back to the source is gone
    _check_tree(out.trace)


def test_fold_mirror_is_not_a_back_reflection():
    # 10 deg angle of incidence turns the beam by 160 deg: a fold, not a back-reflection
    s = Scene()
    s.add(make_component("collimated_source", 0.0, 0.0, 0.0, "src", wavelength=1064e-9, beam_diameter=1e-3))
    s.add(make_component("plane_mirror", 0.2, 0.0, 180.0 - 10.0, "fold"))
    s.sim.useful_beams_only = True
    out = sim.simulate(s)
    assert out.trace.hidden_back_reflections == 0
    esc = [g for g in out.trace.segments if g.end_event == "escape"]
    assert esc and math.degrees(math.acos(-esc[0].d[0])) == pytest_approx(20.0)


def pytest_approx(v):
    import pytest
    return pytest.approx(v, abs=1e-6)


def test_setting_is_saved_with_the_setup():
    s = retro_scene(with_detector=False)
    s.sim.useful_beams_only = True
    assert Scene.from_dict(s.to_dict()).sim.useful_beams_only is True
    assert Scene().sim.useful_beams_only is False        # off by default: full physics
