"""Geometrical optics validation (ray tracer)."""
import math

import pytest

from optlab.model import simulation as sim
from optlab.model.component import make_component
from optlab.model.scene import Scene
from optlab.physics.geometry import angle_of


def scene_with(*comps, multi=False):
    s = Scene()
    for c in comps:
        s.add(c)
    s.sim.multi_ray = multi
    return s


def chief(res, sid):
    return [g for g in res.trace.segments if g.chief and g.source_id == sid]


def test_free_space_straight_line():
    src = make_component("collimated_source", 0.1, 0.2, 30.0)
    res = sim.simulate(scene_with(src))
    segs = chief(res, src.id)
    assert len(segs) == 1 and segs[0].end_event == "escape"
    assert math.isclose(math.degrees(angle_of(segs[0].d)), 30.0, abs_tol=1e-12)


@pytest.mark.parametrize("mirror_angle", [135.0, 140.0, 100.0, 170.0])
def test_law_of_reflection(mirror_angle):
    src = make_component("collimated_source", 0, 0, 0)
    m = make_component("plane_mirror", 0.2, 0, mirror_angle)
    res = sim.simulate(scene_with(src, m))
    seg = chief(res, src.id)[1]
    # incident +x on a mirror with normal at phi: outgoing angle = 2*phi + 180 deg
    expected = (2 * mirror_angle + 180.0) % 360.0
    got = math.degrees(angle_of(seg.d)) % 360.0
    assert math.isclose(got, expected, abs_tol=1e-9) or math.isclose(abs(got - expected), 360.0, abs_tol=1e-9)
    assert math.isclose(seg.p0[0], 0.2, abs_tol=1e-12)


def test_mirror_rotation_doubles_angle():
    src = make_component("collimated_source", 0, 0, 0)
    out = []
    for a in (135.0, 140.0):
        m = make_component("plane_mirror", 0.2, 0, a)
        res = sim.simulate(scene_with(src, m))
        out.append(math.degrees(angle_of(chief(res, src.id)[1].d)))
    assert math.isclose(out[1] - out[0], 10.0, abs_tol=1e-9)


def test_snell_window_lateral_shift():
    n = 1.5
    t = 0.01
    tilt = 30.0
    src = make_component("collimated_source", 0, 0, 0)
    w = make_component("window", 0.1, 0, tilt, thickness=t, diameter=0.05, material="Custom", n_custom=n)
    res = sim.simulate(scene_with(src, w))
    segs = chief(res, src.id)
    assert [g.end_event for g in segs[:2]] == ["refract", "refract"]
    inside = segs[1]
    th1 = math.radians(tilt)
    th2 = math.asin(math.sin(th1) / n)
    # direction inside relative to the plate normal
    ang_in = abs(math.radians(tilt) - angle_of(inside.d))
    assert math.isclose(ang_in, th2, abs_tol=1e-12)
    assert math.isclose(inside.n, n)
    out = segs[2]
    assert math.isclose(angle_of(out.d), 0.0, abs_tol=1e-12)
    shift = t * math.sin(th1 - th2) / math.cos(th2)
    # lateral displacement of the exit ray from the input axis (y = 0), measured perpendicular
    assert math.isclose(abs(out.p0[1]), shift, rel_tol=1e-9)


def test_thin_lens_focus_of_parallel_rays():
    f = 0.1
    src = make_component("collimated_source", 0, 0, 0, beam_diameter=4e-3, n_rays=5)
    L = make_component("thin_lens_pos", 0.05, 0, 0, focal_length=f)
    res = sim.simulate(scene_with(src, L, multi=True))
    aux = [g for g in res.trace.segments if not g.chief and g.start_comp == L.id]
    assert len(aux) == 4
    for g in aux:
        # intersection with y = 0
        t = -g.p0[1] / g.d[1]
        x = g.p0[0] + t * g.d[0]
        assert math.isclose(x, 0.05 + f, abs_tol=1e-12)


def test_first_hit_not_insertion_order():
    src = make_component("collimated_source", 0, 0, 0)
    far = make_component("thin_lens_pos", 0.3, 0, 0, name="far")
    near = make_component("thin_lens_pos", 0.1, 0, 0, name="near")
    s = Scene()
    s.add(src); s.add(far); s.add(near)
    res = sim.simulate(s)
    assert chief(res, src.id)[0].end_comp == near.id


def test_plate_beam_splitter_power():
    src = make_component("collimated_source", 0, 0, 0, power=2.0)
    bs = make_component("plate_bs", 0.1, 0, 135, reflectivity=0.3, transmission=0.7)
    res = sim.simulate(scene_with(src, bs))
    kids = [g for g in chief(res, src.id) if g.parent == 0]
    assert sorted(round(g.power, 12) for g in kids) == [0.6, 1.4]


def test_aperture_clipping_of_rays():
    src = make_component("collimated_source", 0, 0, 0, beam_diameter=6e-3, n_rays=7)
    ir = make_component("iris", 0.1, 0, 0, clear=2e-3)
    res = sim.simulate(scene_with(src, ir, multi=True))
    blocked = [g for g in res.trace.segments if g.end_event == "block"]
    passed = [g for g in res.trace.segments if g.start_comp == ir.id]
    assert len(blocked) == 4 and len(passed) == 3  # |h| = 1 mm passes, 2 and 3 mm blocked (both sides)


def test_closed_path_detection_ring():
    src = make_component("collimated_source", -0.1, 0, 0)
    ring = make_component("ring_cavity", 0, 0, 0, base=0.1, height=0.05, R_curved=0.2)
    res = sim.simulate(scene_with(src, ring))
    events = [g.end_event for g in res.trace.segments]
    assert "loop" in events
    assert "limit" not in events


def test_pbs_and_half_wave_plate():
    srcH = make_component("collimated_source", 0, 0, 0, polarization=0.0)
    pbs = make_component("pbs", 0.1, 0, 0, glass=False)
    res = sim.simulate(scene_with(srcH, pbs))
    kids = [g for g in chief(res, srcH.id) if g.parent == 0]
    trans = [g for g in kids if abs(g.d[1]) < 1e-9]
    refl = [g for g in kids if abs(g.d[1]) > 0.5]
    assert math.isclose(sum(g.power for g in trans), 1 - 1e-3, rel_tol=1e-12)
    assert math.isclose(sum(g.power for g in refl), 1e-3, rel_tol=1e-9)
    # HWP at 22.5 deg rotates H by 45 deg -> 50/50 split
    hwp = make_component("hwp", 0.05, 0, 0, axis_angle=22.5)
    res = sim.simulate(scene_with(srcH, hwp, pbs))
    kids = [g for g in chief(res, srcH.id) if g.parent == 1]
    trans = sum(g.power for g in kids if abs(g.d[1]) < 1e-9)
    refl = sum(g.power for g in kids if abs(g.d[1]) > 0.5)
    leak = 1e-3
    assert math.isclose(trans, 0.5 * (1 - leak), rel_tol=1e-12)
    assert math.isclose(refl, 0.5 * leak + 0.5, rel_tol=1e-12)


def test_total_internal_reflection_right_angle_prism():
    # right-angle prism (apex 90 deg): beam enters a leg normally, TIR at the hypotenuse
    src = make_component("collimated_source", 0, -0.002, 90.0)
    pr = make_component("prism", 0.0, 0.02, 0.0, apex=90.0, side=0.03, material="Custom", n_custom=1.5)
    res = sim.simulate(scene_with(src, pr))
    assert "tir" in [g.end_event for g in res.trace.segments]


def test_grating_equation():
    wl = 1064e-9
    G = 1200e3
    src = make_component("collimated_source", 0, 0, 0, wavelength=wl)
    gr = make_component("grating", 0.1, 0, 140.0, grooves=1200.0, orders="1:1.0, -1:1.0", mode="Reflective")
    res = sim.simulate(scene_with(src, gr))
    kids = [g for g in chief(res, src.id) if g.parent == 0]
    assert len(kids) == 1  # order -1 is evanescent for this geometry
    seg = kids[0]
    n = (math.cos(math.radians(140)), math.sin(math.radians(140)))
    t = (-n[1], n[0])
    dt_in = t[0]
    dt_out = seg.d[0] * t[0] + seg.d[1] * t[1]
    assert math.isclose(dt_out, dt_in + wl * G, abs_tol=1e-12)
    # near-Littrow: diffracted beam almost anti-parallel to the incident beam
    assert seg.d[0] < -0.99


@pytest.mark.parametrize("rotation, sign", [(0, 1), (180, -1)])
def test_transmission_grating_first_order_goes_forward_and_flips_with_orientation(rotation, sign):
    wavelength = 1178e-9
    source = make_component("collimated_source", 0.0, 0.0, wavelength=wavelength)
    grating = make_component("grating", 0.1, 0.0, rotation, mode="Transmissive", grooves=300, orders="1:0.65")
    beta = math.asin(wavelength * 300e3)
    camera = make_component("camera", 0.1 + 0.1 * math.cos(beta), sign * 0.1 * math.sin(beta),
                            sign * math.degrees(beta), outer=0.0128)
    result = sim.simulate(scene_with(source, grating, camera))
    diffracted, = [segment for segment in chief(result, source.id) if segment.start_comp == grating.id]
    assert diffracted.d == pytest.approx((math.cos(beta), sign * math.sin(beta)))
    assert diffracted.end_comp == camera.id
    assert result.detectors[camera.id][0]["offset"] == pytest.approx(0.0, abs=1e-12)
