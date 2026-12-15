"""Folded standing-wave cavity (X/Z fold, OPO) - component type 'folded_cavity'.

Reference: the bachelor-thesis OPO model (knife_edge_vs_simulation_full_system_F5.py), re-expressed
through package_style_resonator exactly as in test_package_regression.py (no package needed here).
"""
import math

import numpy as np
import pytest

from optlab.model import simulation as sim
from optlab.model.component import make_component
from optlab.model.components import folded_geometry, folded_resonator
from optlab.model.scene import Scene
from optlab.physics import abcd
from optlab.physics.gaussian import w_of
from optlab.physics.resonator import Element, Resonator, folded_cavity, folded_output_q, package_style_resonator
from optlab.units import C_LIGHT

D1, DC, DN = 11.3e-2, 11.7e-2, 1.0e-2
DEND = {"IR": 12.9e-2, "VIS": 10.1e-2}
WL = {"IR": 1178e-9, "VIS": 588e-9}
THESIS = dict(d_in=D1, d_curved=DC, d_end=DEND["IR"], d_end_short=DEND["VIS"], split_wavelength=800e-9,
              R_curved=0.1, aoi=10.0, crystal_length=DN, crystal_n=2.2259, crystal_index_in_mode=False)


def _package(kind):
    d2 = (DC - DN) / 2.0
    d = [D1, d2, DN, d2, DEND[kind], DEND[kind], d2, DN, d2, D1]
    R = [math.inf, 0.1, math.inf, math.inf, 0.1, math.inf, 0.1, math.inf, math.inf, 0.1]
    th = [0, 10, 0, 0, 10, 0, 10, 0, 0, 10]
    return package_style_resonator(WL[kind], d, R, th)


@pytest.mark.parametrize("kind", ["IR", "VIS"])
@pytest.mark.parametrize("plane", ["t", "s"])
def test_thesis_model_eigenmode_and_output(kind, plane):
    ref = _package(kind)
    ours = folded_cavity(D1, DC, DEND[kind], 0.1, math.radians(10.0), WL[kind], DN, 1.0)
    assert np.allclose(ours.roundtrip(plane), ref.roundtrip(plane), rtol=1e-12, atol=1e-14)
    q_ref = ref.eigen_qh(plane)
    assert abs(ours.eigen_qh(plane) - q_ref) <= 1e-12 * abs(q_ref)
    q_out_ref = q_ref
    for e in ref.elements[:9]:          # beam arriving at the end mirror (package convention)
        q_out_ref = abcd.q_transform(q_out_ref, e.matrix(plane))
    q_out = folded_output_q(ours, plane)
    assert abs(q_out - q_out_ref) <= 1e-10 * abs(q_out_ref)
    assert abs(q_out.real) < 1e-12      # flat end mirror of a standing-wave cavity: waist on the mirror


def test_thesis_numbers_fig_5_3():
    """Beam radii quoted from the thesis figure (tangential, um)."""
    expect = {"IR": (224.26, 195.74), "VIS": (136.92, 148.65)}
    for kind, (w_ic, w_end) in expect.items():
        r = folded_cavity(D1, DC, DEND[kind], 0.1, math.radians(10.0), WL[kind], DN, 1.0)
        assert w_of(r.eigen_qh("t"), WL[kind]) * 1e6 == pytest.approx(w_ic, abs=0.01)
        assert w_of(folded_output_q(r, "t"), WL[kind]) * 1e6 == pytest.approx(w_end, abs=0.01)


def test_crystal_index_matches_explicit_element_list():
    n = 2.2259
    d2 = (DC - DN) / 2.0
    seq = [(D1, 0.1, 10), (d2, None, 0), (DN, None, 0), (d2, 0.1, 10), (DEND["IR"], math.inf, 0),
           (DEND["IR"], 0.1, 10), (d2, None, 0), (DN, None, 0), (d2, 0.1, 10), (D1, math.inf, 0)]
    els = []
    for j, (dist, R, th) in enumerate(seq):
        els.append(Element("space", d=dist, n=n if j in (2, 7) else 1.0))
        if R is not None:
            els.append(Element("mirror", R=R, theta=math.radians(th)))
    ref = Resonator(els, WL["IR"])
    ours = folded_cavity(D1, DC, DEND["IR"], 0.1, math.radians(10.0), WL["IR"], DN, n)
    for p in ("t", "s"):
        assert abs(ours.eigen_qh(p) - ref.eigen_qh(p)) <= 1e-12 * abs(ref.eigen_qh(p))
    air = folded_cavity(D1, DC, DEND["IR"], 0.1, math.radians(10.0), WL["IR"], DN, 1.0)
    assert not math.isclose(w_of(ours.eigen_qh(), WL["IR"]), w_of(air.eigen_qh(), WL["IR"]), rel_tol=1e-3)
    # optical round trip includes (n - 1) L_crystal twice
    L_geo = 2 * (D1 + DC + DEND["IR"])
    assert ours.geometric_roundtrip_length() == pytest.approx(L_geo, rel=1e-12)
    assert ours.fsr() == pytest.approx(C_LIGHT / (L_geo + 2 * (n - 1) * DN), rel=1e-12)


def test_finesse_counts_fold_mirrors_twice():
    r = folded_cavity(D1, DC, DEND["IR"], 0.1, math.radians(10.0), WL["IR"], 0.0, 1.0, 0.98, 0.999, 0.97)
    rho = math.sqrt(0.98 * 0.999 ** 4 * 0.97)
    assert r.finesse() == pytest.approx(math.pi * math.sqrt(rho) / (1 - rho), rel=1e-12)


@pytest.mark.parametrize("fold", ["X (arms cross)", "Z (arms parallel)"])
@pytest.mark.parametrize("side", ["+y (left of the input beam)", "−y (right of the input beam)"])
def test_geometry_distances_and_angles(fold, side):
    g = folded_geometry({**THESIS, "fold": fold, "fold_side": side})
    assert math.dist(g["IC"], g["M1"]) == pytest.approx(D1)
    assert math.dist(g["M1"], g["M2"]) == pytest.approx(DC)
    assert math.dist(g["M2"], g["E"]) == pytest.approx(DEND["IR"])
    assert math.dist(g["M2"], g["E_short"]) == pytest.approx(DEND["VIS"])
    for din, dout in ((g["u_in"], g["u1"]), (g["u1"], g["u2"])):
        aoi = 0.5 * math.acos(-(din[0] * dout[0] + din[1] * dout[1]))
        assert math.degrees(aoi) == pytest.approx(10.0)
    if fold.startswith("Z"):
        assert g["u2"][0] == pytest.approx(1.0) and g["u2"][1] == pytest.approx(0.0, abs=1e-12)
    else:  # X: output arm crosses the input arm between IC and M1
        t = -g["M2"][1] / g["u2"][1]
        x_cross = g["M2"][0] + t * g["u2"][0]
        assert 0.0 < x_cross < D1


def _opo_scene(**over):
    s = Scene()
    s.sim.gaussian = True
    s.add(make_component("laser", -0.3, 0.0, 0, "Pump", wavelength=588e-9, w0=0.4e-3))
    c = s.add(make_component("folded_cavity", 0.0, 0.0, 0, "OPO", **{**THESIS, **over}))
    return s, c


def test_short_end_mirror_for_pump_wavelength():
    s, c = _opo_scene()
    assert folded_resonator(c, 588e-9).geometric_roundtrip_length() == pytest.approx(2 * (D1 + DC + DEND["VIS"]))
    assert folded_resonator(c, 1178e-9).geometric_roundtrip_length() == pytest.approx(2 * (D1 + DC + DEND["IR"]))
    out = sim.simulate(s)
    entry = out.cavities[c.id]
    assert entry["stable"] and entry["beam_hits"] >= 1 and entry["wavelength"] == pytest.approx(588e-9)
    rep = out.mode_matching[c.id]
    ref = _package("VIS")
    assert abs(rep["q_cav_t"] - ref.eigen_qh("t")) <= 1e-12 * abs(ref.eigen_qh("t"))
    assert 0.0 < rep["eta"] <= 1.0


def test_emitted_output_beams_are_the_eigenmodes():
    s, c = _opo_scene(emit=True, emit_wavelengths="1178, 588")
    out = sim.simulate(s)
    g = folded_geometry(c.params)
    found = {}
    for src in out.sources:
        if not src.comp_id.startswith(c.id + "@"):
            continue
        assert s.get(src.comp_id) is c
        kind = "IR" if src.wavelength > 800e-9 else "VIS"
        end = g["E"] if kind == "IR" else g["E_short"]
        assert math.dist(src.origin, c.to_world(end)) < 1e-6
        path = out.trace.leaf_paths(c.id)
        found[kind] = src
    assert set(found) == {"IR", "VIS"}
    for kind, src in found.items():
        q_ref = _package(kind).eigen_qh("t")
        for e in _package(kind).elements[:9]:
            q_ref = abcd.q_transform(q_ref, e.matrix("t"))
        # the emitted beam, sampled 5 cm after the end mirror
        seg = next(sg for sg in out.trace.segments if sg.source_id == src.comp_id
                   and sg.parent is None and sg.chief)
        st = out.gaussian.start[seg.id]
        w_app = float(w_of(st.qt + 0.05, src.wavelength))
        w_ref = float(w_of(q_ref + 0.05 + 1e-7, src.wavelength))
        assert w_app == pytest.approx(w_ref, rel=1e-9)


def test_unstable_cavity_reports_error():
    s, c = _opo_scene(R_curved=0.02)
    out = sim.simulate(s)
    assert not out.cavities[c.id]["stable"]
