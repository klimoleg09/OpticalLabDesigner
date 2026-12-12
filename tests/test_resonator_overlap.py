"""Resonator eigenmodes and mode overlap validation."""
import math
import random

import numpy as np
import pytest

from optlab.physics import abcd
from optlab.physics.gaussian import R_of, qh_from_waist, w_of, waist_of
from optlab.physics.overlap import (overlap_1d, overlap_2d, overlap_circular_analytic, overlap_numeric_1d)
from optlab.physics.resonator import (analytic_two_mirror, bowtie_cavity, linear_cavity, ring_cavity,
                                      UnstableResonatorError)
from optlab.units import C_LIGHT

WL = 1064e-9


@pytest.mark.parametrize("L,R1,R2", [(0.1, 0.25, 0.25), (0.049, 0.05, 0.05), (0.2, math.inf, 0.5),
                                     (0.3, 0.2, 1.0), (0.15, -0.5, 0.2)])
def test_two_mirror_vs_analytic(L, R1, R2):
    a = analytic_two_mirror(L, R1, R2, WL)
    cav = linear_cavity(L, R1, R2, WL)
    assert cav.is_stable() == a["stable"]
    if not a["stable"]:
        return
    q = cav.eigen_qh()
    assert math.isclose(float(w_of(q, WL)), a["w1"], rel_tol=1e-10)
    w0, z = waist_of(q, WL)
    assert math.isclose(w0, a["w0"], rel_tol=1e-10)
    assert math.isclose(z, a["z1"], rel_tol=1e-9, abs_tol=1e-12)
    # mode at mirror 2
    q2 = q + L
    assert math.isclose(float(w_of(q2, WL)), a["w2"], rel_tol=1e-10)
    # self-consistency
    q_rt = abcd.q_transform(q, cav.roundtrip())
    assert abs(q_rt - q) < 1e-12 * abs(q)
    # Gouy phase / transverse mode spacing
    assert math.isclose(cav.gouy_roundtrip(), 2 * a["gouy_oneway"], rel_tol=1e-10)
    assert math.isclose(cav.transverse_mode_spacing(), a["tms"], rel_tol=1e-10)
    assert math.isclose(cav.fsr(), C_LIGHT / (2 * L), rel_tol=1e-14)


def test_symmetric_waist_in_centre():
    cav = linear_cavity(0.1, 0.1, 0.1, WL)  # confocal is marginal -> use slightly shorter
    assert not cav.is_stable()
    cav = linear_cavity(0.09, 0.1, 0.1, WL)
    w0, z = waist_of(cav.eigen_qh(), WL)
    assert math.isclose(z, 0.045, rel_tol=1e-12)


def test_unstable_detected():
    cav = linear_cavity(0.6, 0.25, 0.25, WL)
    assert not cav.is_stable()
    with pytest.raises(UnstableResonatorError):
        cav.eigen_qh()


def test_finesse_and_linewidth():
    cav = linear_cavity(0.05, 0.1, 0.1, WL, refl1=0.99, refl2=0.99)
    rho = 0.99
    F = math.pi * math.sqrt(rho) / (1 - rho)
    assert math.isclose(cav.finesse(), F, rel_tol=1e-12)
    assert math.isclose(cav.linewidth(), cav.fsr() / F, rel_tol=1e-12)
    assert linear_cavity(0.05, 0.1, 0.1, WL).finesse() is None  # no silent defaults


def test_ring_cavity_astigmatism_and_selfconsistency():
    # stable range for the short arm: R < L_s < R + R^2/(L_l - R)  ->  (0.100, 0.133) m
    cav = bowtie_cavity(0.115, 0.4, 0.1, math.radians(8), WL)
    assert cav.is_stable()
    qt, qs = cav.eigen_qh("t"), cav.eigen_qh("s")
    assert not math.isclose(qt.imag, qs.imag, rel_tol=1e-4)
    for p, q in (("t", qt), ("s", qs)):
        assert abs(abcd.q_transform(q, cav.roundtrip(p)) - q) < 1e-12 * abs(q)


def test_overlap_identical_is_one():
    q = qh_from_waist(0.3e-3, 0.12, WL)
    assert math.isclose(overlap_1d(q, q, WL), 1.0, rel_tol=1e-14)
    assert math.isclose(overlap_2d(q, q, q, q, WL), 1.0, rel_tol=1e-14)


def test_overlap_size_mismatch():
    w1, w2 = 0.3e-3, 0.45e-3
    q1, q2 = qh_from_waist(w1, 0, WL), qh_from_waist(w2, 0, WL)
    expected = (2 * w1 * w2 / (w1 ** 2 + w2 ** 2)) ** 2
    assert math.isclose(overlap_2d(q1, q1, q2, q2, WL), expected, rel_tol=1e-13)


def test_overlap_curvature_mismatch_closed_form():
    q1 = qh_from_waist(0.3e-3, 0.0, WL)
    q2 = qh_from_waist(0.2e-3, -0.08, WL)
    w1, w2 = float(w_of(q1, WL)), float(w_of(q2, WL))
    ref = overlap_circular_analytic(w1, R_of(q1), w2, R_of(q2), WL)
    assert math.isclose(overlap_2d(q1, q1, q2, q2, WL), ref, rel_tol=1e-12)


def test_offset_and_tilt_closed_forms():
    w0 = 0.25e-3
    q = qh_from_waist(w0, 0.0, WL)
    dx = 0.1e-3
    assert math.isclose(overlap_1d(q, q, WL, dx=dx), math.exp(-dx ** 2 / w0 ** 2), rel_tol=1e-12)
    th = 0.5e-3
    assert math.isclose(overlap_1d(q, q, WL, dtheta=th), math.exp(-(th * math.pi * w0 / WL) ** 2), rel_tol=1e-12)


def test_overlap_numeric_agrees():
    rnd = random.Random(4)
    for _ in range(12):
        q1 = qh_from_waist(rnd.uniform(0.1e-3, 1e-3), rnd.uniform(-0.3, 0.3), WL)
        q2 = qh_from_waist(rnd.uniform(0.1e-3, 1e-3), rnd.uniform(-0.3, 0.3), WL)
        dx = rnd.uniform(-0.2e-3, 0.2e-3)
        th = rnd.uniform(-1e-3, 1e-3)
        a = overlap_1d(q1, q2, WL, dx, th)
        b = overlap_numeric_1d(q1, q2, WL, dx, th, npts=200001)
        assert 0.0 <= a <= 1.0 + 1e-12
        assert math.isclose(a, b, rel_tol=1e-6, abs_tol=1e-9)


def test_overlap_propagation_invariance():
    """Overlap of two beams is invariant under common free-space propagation."""
    q1 = qh_from_waist(0.3e-3, 0.0, WL)
    q2 = qh_from_waist(0.35e-3, 0.05, WL)
    e0 = overlap_1d(q1, q2, WL)
    for d in (0.1, 0.5, 3.0):
        assert math.isclose(overlap_1d(q1 + d, q2 + d, WL), e0, rel_tol=1e-10)
    M = abcd.thin_lens(0.1)
    assert math.isclose(overlap_1d(abcd.q_transform(q1, M), abcd.q_transform(q2, M), WL), e0, rel_tol=1e-10)
