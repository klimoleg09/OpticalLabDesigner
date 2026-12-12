"""Gaussian beam / ABCD validation against closed-form results."""
import math

import numpy as np
import pytest

from optlab.model import simulation as sim
from optlab.model.component import make_component
from optlab.model.scene import Scene
from optlab.physics import abcd
from optlab.physics.gaussian import (BeamState, GaussianSourceSpec, R_of, qh_from_w_R, qh_from_waist, rayleigh_range,
                                     w_of, waist_of)
from optlab.units import from_si, to_si

WL = 1064e-9


def test_rayleigh_range_and_radius():
    w0 = 0.3e-3
    zR = math.pi * w0 ** 2 / WL
    q = qh_from_waist(w0, 0.0, WL)
    assert math.isclose(rayleigh_range(q), zR, rel_tol=1e-14)
    assert math.isclose(float(w_of(q + zR, WL)), math.sqrt(2) * w0, rel_tol=1e-14)
    for z in (0.01, 0.37, 2.5):
        assert math.isclose(float(w_of(q + z, WL)), w0 * math.sqrt(1 + (z / zR) ** 2), rel_tol=1e-13)
        assert math.isclose(R_of(q + z), z * (1 + (zR / z) ** 2), rel_tol=1e-12)


def test_q_matches_free_space_abcd():
    q0 = qh_from_waist(1e-3, -0.2, WL)
    q1 = abcd.q_transform(q0, abcd.free_space(0.7))
    assert abs(q1 - (q0 + 0.7)) < 1e-15


def test_reduced_q_in_medium():
    """Waist inside glass: geometric Rayleigh range scales with n, w unchanged."""
    n = 1.5
    w0 = 0.2e-3
    q = qh_from_waist(w0, 0.0, WL, n=n)
    zR_geo = math.pi * w0 ** 2 * n / WL
    assert math.isclose(rayleigh_range(q, n), zR_geo, rel_tol=1e-14)
    q2 = abcd.q_transform(q, abcd.free_space(zR_geo, n))
    assert math.isclose(float(w_of(q2, WL)), math.sqrt(2) * w0, rel_tol=1e-13)


def test_thin_lens_focus_formula():
    w0, f = 1e-3, 0.1
    zR = math.pi * w0 ** 2 / WL
    q = abcd.q_transform(qh_from_waist(w0, 0.0, WL), abcd.thin_lens(f))
    w0p, d = waist_of(q, WL)
    assert math.isclose(d, f * zR ** 2 / (zR ** 2 + f ** 2), rel_tol=1e-12)
    assert math.isclose(w0p, w0 * f / math.sqrt(f ** 2 + zR ** 2), rel_tol=1e-12)


def test_4f_system_imaging_exact():
    w0, f1, f2 = 0.4e-3, 0.05, 0.15
    q = qh_from_waist(w0, f1, WL)  # waist at front focal plane of L1
    M = abcd.chain(abcd.thin_lens(f1), abcd.free_space(f1 + f2), abcd.thin_lens(f2), abcd.free_space(f2))
    q_out = abcd.q_transform(q, M)
    w0p, d = waist_of(q_out, WL)
    assert abs(d) < 1e-12
    assert math.isclose(w0p, w0 * f2 / f1, rel_tol=1e-12)


def test_two_lens_telescope_in_scene():
    """Full pipeline (scene -> ray trace -> Gaussian) reproduces the 4f result."""
    w0, f1, f2 = 0.4e-3, 0.05, 0.15
    s = Scene()
    src = s.add(make_component("laser", 0, 0, 0, w0=w0, waist_pos=0.0, wavelength=WL))
    s.add(make_component("thin_lens_pos", f1, 0, 0, focal_length=f1))
    s.add(make_component("thin_lens_pos", 2 * f1 + f2, 0, 0, focal_length=f2))
    det = s.add(make_component("screen", 2 * f1 + 2 * f2, 0, 0))
    s.sim.gaussian = True
    res = sim.simulate(s)
    st = sim.beam_state_at(res, det.id)
    w0p, d = st.waist_t()
    assert abs(d) < 1e-12
    assert math.isclose(st.wt, w0 * f2 / f1, rel_tol=1e-12)


def test_folded_path_equals_unfolded():
    w0 = 0.5e-3
    straight = Scene()
    straight.add(make_component("laser", 0, 0, 0, w0=w0, wavelength=WL, waist_pos=-0.3))
    straight.add(make_component("thin_lens_pos", 0.25, 0, 0, focal_length=0.2))
    d1 = straight.add(make_component("screen", 0.6, 0, 0))
    folded = Scene()
    folded.add(make_component("laser", 0, 0, 0, w0=w0, wavelength=WL, waist_pos=-0.3))
    folded.add(make_component("thin_lens_pos", 0.25, 0, 0, focal_length=0.2))
    folded.add(make_component("plane_mirror", 0.4, 0, 135))
    folded.add(make_component("plane_mirror", 0.4, 0.1, -45))
    d2 = folded.add(make_component("screen", 0.4 + 0.1, 0.1, 0))
    for s in (straight, folded):
        s.sim.gaussian = True
    a = sim.beam_state_at(sim.simulate(straight), d1.id)
    b = sim.beam_state_at(sim.simulate(folded), d2.id)
    # path length of the folded version: 0.4 + 0.1 + 0.1 = 0.6
    assert math.isclose(a.wt, b.wt, rel_tol=1e-12)
    assert math.isclose(a.Rt, b.Rt, rel_tol=1e-9)


def test_tilted_spherical_mirror_astigmatism():
    R, th = 0.2, math.radians(20)
    Mt = abcd.mirror(R, th, "t")
    Ms = abcd.mirror(R, th, "s")
    assert math.isclose(-1 / Mt[1, 0], R * math.cos(th) / 2, rel_tol=1e-14)
    assert math.isclose(-1 / Ms[1, 0], R / (2 * math.cos(th)), rel_tol=1e-14)


def test_tilted_curved_mirror_in_scene_gives_astigmatism():
    s = Scene()
    s.add(make_component("laser", 0, 0, 0, w0=1e-3, wavelength=WL))
    s.add(make_component("concave_mirror", 0.2, 0, 160, roc=0.2))
    s.sim.gaussian = True
    res = sim.simulate(s)
    seg = [g for g in res.trace.segments if g.chief][1]
    st = res.gaussian.start[seg.id]
    assert not math.isclose(st.qt.real, st.qs.real, rel_tol=1e-3)
    # incidence angle 20 deg -> compare to the analytic matrices
    q0 = GaussianSourceSpec(WL, 1e-3, 1e-3).state().qt + 0.2
    th = math.radians(20)
    assert abs(st.qt - abcd.q_transform(q0, abcd.mirror(0.2, th, "t"))) < 1e-9
    assert abs(st.qs - abcd.q_transform(q0, abcd.mirror(0.2, th, "s"))) < 1e-9


def test_plano_convex_thick_lens_efl():
    """Thick lens built from real surfaces: Gaussian ABCD equals the analytic thick-lens matrix."""
    from optlab.physics.materials import refractive_index
    s = Scene()
    s.add(make_component("laser", 0, 0, 0, w0=1e-3, wavelength=587.6e-9))
    lens = s.add(make_component("plano_convex", 0.1, 0, 0, focal_length=0.1, thickness=5e-3, material="N-BK7"))
    det = s.add(make_component("screen", 0.3, 0, 0))
    s.sim.gaussian = True
    res = sim.simulate(s)
    st = sim.beam_state_at(res, det.id)
    n = refractive_index("N-BK7", 587.6e-9)
    R = 0.1 * (n - 1)
    tc = 5e-3
    M = abcd.chain(abcd.free_space(0.1 - tc / 2), abcd.interface(1, n, R), abcd.free_space(tc, n),
                   abcd.interface(n, 1, math.inf), abcd.free_space(0.2 - tc / 2))
    q_ref = abcd.q_transform(GaussianSourceSpec(587.6e-9, 1e-3, 1e-3).state().qt, M)
    assert abs(st.qt - q_ref) < 1e-10
    # effective focal length of the matrix
    Ml = abcd.chain(abcd.interface(1, n, R), abcd.free_space(tc, n), abcd.interface(n, 1, math.inf))
    assert math.isclose(-1 / Ml[1, 0], 0.1, rel_tol=1e-12)


def test_unit_conversions():
    assert to_si(325.0, "mm") == pytest.approx(0.325, rel=1e-15)
    assert from_si(0.0254, "in") == pytest.approx(1.0, rel=1e-15)
    assert to_si(1.0, "um") == 1e-6
    assert from_si(1.0, "cm") == pytest.approx(100.0)


def test_m2_embedded_gaussian():
    w0, M2 = 0.5e-3, 1.5
    q = qh_from_waist(w0, 0.0, WL, M2=M2)
    zR = math.pi * w0 ** 2 / (M2 * WL)
    assert math.isclose(float(w_of(q + zR, WL, M2)), math.sqrt(2) * w0, rel_tol=1e-13)


def test_qh_from_w_R_roundtrip():
    q = qh_from_w_R(1.2e-3, -0.8, WL)
    assert math.isclose(float(w_of(q, WL)), 1.2e-3, rel_tol=1e-13)
    assert math.isclose(R_of(q), -0.8, rel_tol=1e-12)
