"""Regression against the reference implementation knife_edge_multi_radius_F5_package.

The package is used read-only through optlab.integration.knife_edge_adapter.
Skipped automatically if the package is not available on this machine.
"""
import json
import math
from pathlib import Path

import numpy as np
import pytest

from conftest import requires_package
from optlab.integration import knife_edge_adapter as ka
from optlab.model import simulation as sim
from optlab.model.component import make_component
from optlab.model.scene import Scene
from optlab.physics import abcd
from optlab.physics.gaussian import w_of
from optlab.physics.resonator import Element, Resonator, linear_cavity, package_style_resonator

REF = Path(__file__).parent / "reference" / "knife_edge_reference.json"

pytestmark = [pytest.mark.package, requires_package]


@pytest.mark.parametrize("wl", [588e-9, 1178e-9])
def test_fpi_eigenmode_identical(wl):
    q_pkg = ka.reference_fpi_eigen(wl, 4.9, 5.0, 5.0)
    q_new = linear_cavity(4.9e-2, 5e-2, 5e-2, wl).eigen_qh()
    assert abs(q_new - q_pkg) <= 1e-12 * abs(q_pkg)


@pytest.mark.parametrize("kind", ["IR", "VIS"])
def test_opo_roundtrip_and_eigenmode(kind):
    simmod = ka.load_sim_module()
    opo = simmod.make_opo_resonator(kind)
    # re-express the package's input lists in our element convention
    d1, dn = 11.3e-2, 1.0e-2
    d2 = (11.7e-2 - dn) / 2.0
    dend = 12.9e-2 if kind == "IR" else 10.1e-2
    d = [d1, d2, dn, d2, dend, dend, d2, dn, d2, d1]
    R = [math.inf, 0.1, math.inf, math.inf, 0.1, math.inf, 0.1, math.inf, math.inf, 0.1]
    th = [0, 10, 0, 0, 10, 0, 10, 0, 0, 10]
    ours = package_style_resonator(opo.wavelength_m, d, R, th)
    assert np.allclose(ours.roundtrip("t"), opo.M, rtol=1e-12, atol=1e-14)
    q = ours.eigen_qh("t")
    assert abs(q - opo.q0) <= 1e-10 * abs(opo.q0)
    # output plane = beam arriving at mirror index 5
    ref = ka.reference_opo_output(kind)
    q_out = q
    for e in ours.elements[:9]:  # 5 spaces + 4 mirrors
        q_out = abcd.q_transform(q_out, e.matrix("t"))
    assert abs(q_out - ref["q_out"]) <= 1e-10 * abs(ref["q_out"])


@pytest.mark.parametrize("kind", ["IR", "VIS"])
def test_external_propagation_full_pipeline(kind):
    """Package: OPO output -> L1 -> L2 -> FPI (thin lenses, free space).
    Ours: the same geometry built as a scene and run through ray tracer + Gaussian engine."""
    r = ka.reference_external_trace(kind)
    res = r["res"]
    wl = res["wavelength"]
    q_start = res["q_ext"][0]
    out_abs_cm = res["output_abs_cm"]
    s = Scene()
    w = float(w_of(q_start, wl))
    Rc = math.inf if abs((1 / q_start).real) < 1e-14 else 1 / (1 / q_start).real
    src = s.add(make_component("custom_source", 0, 0, 0, wavelength=wl, w=w, R=Rc))
    for lens in r["lenses_abs_cm"]:
        x = (lens["z_abs_cm"] - out_abs_cm) * 1e-2
        if x > 0:
            s.add(make_component("thin_lens_pos", x, 0, 0, focal_length=lens["f_cm"] * 1e-2, diameter=0.05))
    s.sim.gaussian = True
    out = sim.simulate(s)
    path = out.trace.leaf_paths(src.id)[0]
    z_pkg_cm = res["z_ext_abs_cm"]
    w_pkg = r["w_from_q"](res["q_ext"], wl)
    # evaluate our beam at the package sample points (exclude the exact lens planes: package stores q after the lens)
    z_rel = (z_pkg_cm - out_abs_cm) * 1e-2
    errs = []
    for z, wp in zip(z_rel, w_pkg):
        for seg in path:
            if seg.cum_geom - 1e-12 <= z <= seg.cum_geom + seg.length + 1e-12:
                st = out.gaussian.start[seg.id]
                wo = float(w_of(st.qt + (z - seg.cum_geom), wl))
                errs.append(abs(wo - wp) / wp)
                break
    assert len(errs) > 100
    assert max(errs) < 1e-9


def test_knife_edge_fits_reproduce_package():
    cfg = ka.default_config()
    res = ka.run_knife_edge(cfg)
    assert not res.failed
    ref = json.loads(REF.read_text())
    by_file = {r["file"]: r for r in res.per_file}
    for row in ref["per_file"]:
        got = by_file[row["file"]]
        assert math.isclose(got["w_um"], row["w_um"], rel_tol=1e-6)
        assert math.isclose(got["w_err_um_total"], row["w_err_um_total"], rel_tol=1e-4)
    comb = {round(r["z_mm"], 6): r for r in res.combined}
    for row in ref["combined"]:
        got = comb[round(row["z_mm"], 6)]
        assert math.isclose(got["w_mean_um"], row["w_mean_um"], rel_tol=1e-6)
        assert math.isclose(got["w_mean_err_um"], row["w_mean_err_um"], rel_tol=1e-4)


def test_package_ignores_crystal_index_documented():
    """The package's Resonator stores the crystal index list 'nc' but does not use it in the
    round trip.  Including the 1 cm crystal (n = 2.2259) as reduced distance changes the mode.
    This test documents the discrepancy (see PHYSICS.md, 'Reference package notes')."""
    simmod = ka.load_sim_module()
    opo = simmod.make_opo_resonator("IR")
    d1, dn = 11.3e-2, 1.0e-2
    d2 = (11.7e-2 - dn) / 2.0
    dend = 12.9e-2
    nb = 2.2259
    seq = [(d1, math.inf, 0), (d2, 0.1, 10), (dn, math.inf, 0), (d2, math.inf, 0), (dend, 0.1, 10),
           (dend, math.inf, 0), (d2, 0.1, 10), (dn, math.inf, 0), (d2, math.inf, 0), (d1, 0.1, 10)]
    # package convention: radii rotated (radii[0] applied last); here built explicitly with the crystal index
    rad = [s[1] for s in seq]
    th = [s[2] for s in seq]
    R_rot = rad[1:] + rad[:1]
    th_rot = th[1:] + th[:1]
    els = []
    for j, (dist, _, _) in enumerate(seq):
        n = nb if j in (2, 7) else 1.0
        els.append(Element("space", d=dist, n=n))
        els.append(Element("mirror", R=R_rot[j], theta=math.radians(th_rot[j])))
    with_index = Resonator(els, opo.wavelength_m)
    w_pkg = float(w_of(opo.q0, opo.wavelength_m))
    w_idx = float(w_of(with_index.eigen_qh(), opo.wavelength_m))
    assert not math.isclose(w_pkg, w_idx, rel_tol=1e-3)
