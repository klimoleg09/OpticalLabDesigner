"""Beam splitters and dichroics send light only into their two physical ports.

For every input side a splitter must give exactly the transmitted beam (unchanged direction) and the
specularly reflected beam off its coating, with the input power shared between them; a dichroic
must reflect only in-band light.  These guard against stray, unphysical beams.
"""
import math

import pytest

from optlab.model import components  # noqa: F401  (registers component types)
from optlab.model import simulation as sim
from optlab.model.component import make_component
from optlab.model.scene import Scene


def ports(type_id, travel_deg, comp_angle=0.0, wavelength=588e-9, **params):
    """Escaping chief-ray power per outgoing direction (degrees) for one input beam."""
    s = Scene()
    d = (math.cos(math.radians(travel_deg)), math.sin(math.radians(travel_deg)))
    s.add(make_component("collimated_source", -0.2 * d[0], -0.2 * d[1], travel_deg, "src",
                         wavelength=wavelength, beam_diameter=1e-3))
    s.add(make_component(type_id, 0.0, 0.0, comp_angle, "X", **params))
    out = sim.simulate(s)
    res = {}
    for seg in out.trace.segments:
        if seg.chief and seg.end_event == "escape":
            a = round(math.degrees(math.atan2(seg.d[1], seg.d[0]))) % 360
            res[a] = res.get(a, 0.0) + seg.power
    return res


def reflect_dir(travel_deg, normal_deg):
    a = (2 * normal_deg - travel_deg + 180) % 360
    return round(a) % 360


@pytest.mark.parametrize("glass", [True, False])
@pytest.mark.parametrize("comp_angle", [0.0, 90.0])
@pytest.mark.parametrize("travel", [0, 90, 180, 270])
def test_cube_bs_two_ports_per_input(glass, comp_angle, travel):
    out = ports("cube_bs", travel, comp_angle, glass=glass)
    # coating normal of a cube at angle 0 is along -45 deg: +x transmits and reflects into +y
    r = reflect_dir(travel, comp_angle - 45)
    assert set(out) == {travel % 360, r}, out
    assert sum(out.values()) == pytest.approx(1.0, abs=1e-6)
    assert out[travel % 360] == pytest.approx(0.5, abs=1e-6)


def test_cube_bs_rotated_matches_setup_convention():
    # BS (FPI)/BS (PDH) convention: at 90 deg, +y reflects to -x and -x reflects to +y
    assert set(ports("cube_bs", 90, 90.0)) == {90, 180}
    assert set(ports("cube_bs", 180, 90.0)) == {180, 90}


@pytest.mark.parametrize("travel", [45, 225])
def test_plate_bs_two_ports(travel):
    out = ports("plate_bs", travel)
    assert set(out) == {travel, reflect_dir(travel, 0)}
    assert sum(out.values()) == pytest.approx(1.0, abs=1e-6)


@pytest.mark.parametrize("travel", [45, 225])
def test_dichroic_reflects_only_in_band_light(travel):
    kw = dict(cutoff=800e-9, R_band=0.9, T_band=1.0)
    vis = ports("dichroic_mirror", travel, wavelength=588e-9, **kw)
    ir = ports("dichroic_mirror", travel, wavelength=1178e-9, **kw)
    assert set(vis) == {travel, reflect_dir(travel, 0)}
    assert vis[reflect_dir(travel, 0)] == pytest.approx(0.9, abs=1e-6)
    assert vis[travel] == pytest.approx(0.1, abs=1e-6)
    assert ir == pytest.approx({travel: 1.0}, abs=1e-6)          # IR: no reflected beam at all
