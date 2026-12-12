"""Regression tests for the issues found by the independent physics review
(see VALIDATION_REPORT.md, section "Review findings")."""
import math

import numpy as np

from optlab.physics import abcd
from optlab.physics.elements import Hit, RayState, RefractiveSolid, ThinLens
from optlab.physics.gaussian import R_of, w_of
from optlab.physics.resonator import analytic_two_mirror, linear_cavity


def test_cavity_in_medium_uses_geometric_g():
    """Mirror in index n: C = -2n/R.  The mode equals the vacuum mode at lambda/n."""
    L, R, wl, n = 0.2, 0.25, 1064e-9, 2.0
    reso = linear_cavity(L, R, R, wl, n=n)
    g = 1 - L / R
    assert abs(reso.m("t") - (2 * g * g - 1)) < 1e-12
    q = reso.eigen_qh("t")
    ref = analytic_two_mirror(L, R, R, wl / n)
    assert abs(w_of(q, wl) - ref["w1"]) / ref["w1"] < 1e-9
    # wavefront radius at the mirror equals the mirror radius (sign: diverging towards M2 -> R<0 here)
    assert abs(abs(R_of(q, n)) - R) < 1e-9


def _convex_surface_body(r=0.1, n=1.5):
    body = RefractiveSolid("x", (0.0, 0.0), (1.0, 0.0), 0.02, lambda wl: n, fresnel=True)
    # convex front surface at x = 0, centre at (r, 0) inside the glass (to the right)
    body.add_arc((r, 0.0), r, math.pi - 0.2, math.pi + 0.2, convex=True)
    return body


def test_fresnel_reflection_from_convex_surface_diverges():
    r = 0.1
    body = _convex_surface_body(r)
    s = body.surfaces[0]
    ray = RayState((-0.05, 0.0), (1.0, 0.0), 1.0, 1.0, 633e-9, (0j, 1 + 0j))
    inter = body.interact(ray, Hit(0.05, (0.0, 0.0), s))
    refl = [o for o in inter.outs if o.kind == "reflect"][0]
    # convex mirror of radius r: C = +2/r (diverging)
    assert abs(refl.Mt[1, 0] - 2.0 / r) < 1e-9
    assert abs(refl.Ms[1, 0] - 2.0 / r) < 1e-9


def test_tir_curved_surface_inside_glass_focuses_with_index():
    """Concave-from-inside surface, TIR at 60 deg in glass n=1.5:
    reduced C = -2 n / (r cos 60deg) tangential."""
    r, n = 0.1, 1.5
    body = RefractiveSolid("x", (0.0, 0.0), (1.0, 0.0), 0.05, lambda wl: n)
    # circle centred at origin; glass inside (convex outward normals); hit at angle 0
    body.add_arc((0.0, 0.0), r, -0.5, 0.5, convex=True)
    s = body.surfaces[0]
    th = math.radians(60)
    d = (math.cos(th), math.sin(th))  # normal at hit point (r,0) is +x -> AOI 60 deg
    ray = RayState((r - 0.01 * d[0], -0.01 * d[1]), d, n, 1.0, 633e-9)
    inter = body.interact(ray, Hit(0.01, (r, 0.0), s))
    assert inter.event == "tir"
    o = inter.outs[0]
    assert abs(o.Mt[1, 0] - (-2 * n / (r * math.cos(th)))) < 1e-9
    assert abs(o.Ms[1, 0] - (-2 * n * math.cos(th) / r)) < 1e-9


def test_tilted_lens_coddington_values():
    ft, fs = abcd.tilted_lens_focals(0.1, math.radians(30), 1.5)
    assert abs(ft - 0.0684) < 2e-4 and abs(fs - 0.0912) < 2e-4
    assert abcd.tilted_lens_focals(0.1, 0.0) == (0.1, 0.1)


def test_tilted_thin_lens_rays_match_matrix():
    """Two parallel rays through a 30-deg tilted ideal lens cross where the
    Gaussian tangential matrix puts the focus."""
    f = 0.1
    th = math.radians(30)
    lens = ThinLens("L", (0.0, 0.0), (1.0, 0.0), 0.05, f, f)
    s = lens.surfaces[0]
    d = (math.cos(th), math.sin(th))
    perp = (-d[1], d[0])
    outs = []
    for x in (0.0, 1e-5):
        # ray offset x perpendicular to its direction; find hit on the lens plane x=0
        p0 = (perp[0] * x - d[0], perp[1] * x - d[1])
        t = -p0[0] / d[0]
        hp = (0.0, p0[1] + t * d[1])
        o = lens.interact(RayState(p0, d, 1.0, 1.0, 633e-9), Hit(t, hp, s)).outs[0]
        outs.append((hp, o.d))
    (p_a, d_a), (p_b, d_b) = outs
    # transverse separation x, angle change -> effective f = x / dangle
    dang = math.atan2(d_b[1], d_b[0]) - math.atan2(d_a[1], d_a[0])
    f_rays = -1e-5 / dang
    Mt = outs and lens.interact(RayState((-1.0, 0.0), d, 1.0, 1.0, 633e-9), Hit(1.0, (0.0, 0.0), s)).outs[0].Mt
    f_matrix = -1.0 / Mt[1, 0]
    assert abs(f_rays - f_matrix) / f_matrix < 1e-3


def test_substrate_lens_deflects_offset_chief_ray():
    """The misalignment angle passed to the overlap includes the HR-surface lens."""
    from optlab.model.simulation import input_substrate_matrices
    from optlab.model.component import make_component
    c = make_component("linear_cavity", 0, 0, 0, length=0.2, R1=0.25, R2=0.25, n_sub=1.45, t_sub=6.35e-3)
    Mt, _, _ = input_substrate_matrices(c)
    v = Mt @ np.array([1e-4, 0.0])
    assert abs(v[1] - 1.8e-4) < 2e-6
