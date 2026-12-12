"""Application model: persistence, constraints, positioning, optimisation, fitting."""
import json
import math

import numpy as np
import pytest

from optlab.model import constraints as K
from optlab.model import optimize as O
from optlab.model import project_io as io
from optlab.model import simulation as sim
from optlab.model.component import REGISTRY, make_component
from optlab.model.scene import DistanceConstraint, Scene
from optlab.physics.beamfit import caustic, fit_caustic

WL = 1064e-9


def demo_scene():
    s = Scene()
    s.add(make_component("laser", 0.0, 0.1, 0, w0=0.4e-3, wavelength=WL, waist_pos=-0.1))
    s.add(make_component("thin_lens_pos", 0.15, 0.1, 0, focal_length=0.1, name="L1"))
    s.add(make_component("plane_mirror", 0.3, 0.1, 135))
    s.add(make_component("fabry_perot", 0.3, 0.3, 90, length=0.049, R1=0.05, R2=0.05, substrate_lens=False))
    return s


def test_every_component_type_builds():
    s = Scene()
    for i, tid in enumerate(REGISTRY):
        s.add(make_component(tid, 0.1 * (i % 10), 0.1 * (i // 10), 0))
    elements, sources, warnings, _ = sim.build(s)
    assert not [w for w in warnings if "cannot build" in w]
    res = sim.simulate(s)
    assert res.trace.segments


def test_save_load_roundtrip(tmp_path):
    s = demo_scene()
    s.constraints.append(DistanceConstraint("k1", list(s.components)[1], list(s.components)[2], 0.15))
    p = tmp_path / "t.optlab.json"
    io.save(s, p)
    s2 = io.load(p)
    assert s2.to_dict() == s.to_dict()
    # float values exactly preserved
    for cid, c in s.components.items():
        c2 = s2.components[cid]
        assert (c.x, c.y, c.angle) == (c2.x, c2.y, c2.angle)
        assert c.params == c2.params


def test_infinite_values_serialise(tmp_path):
    s = Scene()
    s.add(make_component("curved_mirror", 0, 0, 0, roc=math.inf))
    p = tmp_path / "inf.json"
    io.save(s, p)
    txt = p.read_text()
    assert '"inf"' in txt
    assert math.isinf(io.load(p).components[list(s.components)[0]].params["roc"])


def test_validation_and_migration():
    bad = {"format": "optlab-project", "format_version": 2, "scene": {"components": [{"id": "a", "type": "nope", "x": 0, "y": 0}]}}
    assert any("unknown type" in e for e in io.validate(bad))
    with pytest.raises(io.ProjectError):
        io.document_to_scene(bad)
    v1 = {"format": "optlab-project", "format_version": 1,
          "scene": {"components": [{"id": "a", "type": "thin_lens_pos", "x": 100.0, "y": 50.0, "rotation": 45.0, "_units": "mm"}]}}
    s = io.document_to_scene(v1)
    c = s.components["a"]
    assert (c.x, c.y, c.angle) == (0.1, 0.05, 45.0)
    newer = {"format": "optlab-project", "format_version": 99, "scene": {}}
    assert any("newer" in e for e in io.validate(newer))


def test_ref_constraint_maintained():
    s = demo_scene()
    ids = list(s.components)
    s.constraints.append(DistanceConstraint("k", ids[1], ids[2], 0.15))
    lens = s.get(ids[1])
    lens.x -= 0.02  # user drags the lens
    rep = K.solve(s, {ids[1]})
    assert rep.ok, rep
    assert math.isclose(K.measure(s, ids[1], ids[2], "ref"), 0.15, rel_tol=1e-12)


def test_overconstrained_conflict_reported():
    s = demo_scene()
    a, b, c = list(s.components)[1:4]
    s.constraints += [DistanceConstraint("k1", a, b, 0.15), DistanceConstraint("k2", b, c, 0.2),
                      DistanceConstraint("k3", a, c, 0.05)]
    s.get(a).x += 0.01
    rep = K.solve(s, {a})
    assert not rep.ok
    assert rep.conflicts or rep.violations


def test_beam_constraint_moves_along_beam():
    s = demo_scene()
    src, lens = list(s.components)[0:2]
    s.constraints.append(DistanceConstraint("k", src, lens, 0.2, mode="beam"))
    s.get(src).x -= 0.0  # trigger solve without motion
    rep = K.solve(s, {src})
    assert math.isclose(K.measure(s, src, lens, "beam"), 0.2, rel_tol=1e-9)
    assert math.isclose(s.get(lens).y, 0.1, abs_tol=1e-12)


def test_measure_modes_differ():
    s = Scene()
    m1 = s.add(make_component("plane_mirror", 0, 0, 0))
    m2 = s.add(make_component("plane_mirror", 0.1, 0, 180))
    ref = K.measure(s, m1.id, m2.id, "ref")
    mount = K.measure(s, m1.id, m2.id, "mount")
    assert math.isclose(ref, 0.1)
    assert not math.isclose(ref, mount)


def test_place_relative_along_beam():
    s = demo_scene()
    lens = list(s.components)[1]
    x, y, ang = K.place_relative(s, lens, 0.05)
    assert math.isclose(x, 0.2, abs_tol=1e-12) and math.isclose(y, 0.1, abs_tol=1e-12)


def test_mode_matching_reported_and_bounded():
    s = demo_scene()
    s.sim.gaussian = True
    r = sim.simulate(s)
    mm = list(r.mode_matching.values())[0]
    assert 0.0 <= mm["eta"] <= 1.0


def test_optimiser_reaches_high_overlap():
    s = Scene()
    s.add(make_component("laser", 0.0, 0.0, 0, w0=0.5e-3, wavelength=WL))
    L1 = s.add(make_component("thin_lens_pos", 0.2, 0, 0, focal_length=0.3, name="L1"))
    L2 = s.add(make_component("thin_lens_pos", 0.45, 0, 0, focal_length=0.5, name="L2"))
    cav = s.add(make_component("fabry_perot", 0.7, 0, 0, length=0.1, R1=0.25, R2=0.25, substrate_lens=False, diameter=0.0254))
    st = O.OptSettings(cav.id, maxiter=40, popsize=10, table_bounds=False, min_clearance=0.01)
    vars_ = [O.OptVariable(L1.id, "axial", lower=-0.19, upper=0.25), O.OptVariable(L2.id, "axial", lower=-0.2, upper=0.2)]
    r = O.optimise(s, vars_, st)
    # reference: brute-force grid (penalty-free points only: lenses >= clearance apart)
    a = np.linspace(-0.19, 0.25, 23)
    b = np.linspace(-0.2, 0.2, 21)
    Z = O.sweep_2d(s, vars_[0], vars_[1], a, b, cav.id)
    best_grid = max(Z[j, i] for j in range(len(b)) for i in range(len(a))
                    if abs((0.45 + b[j]) - (0.2 + a[i])) >= 0.01 and 0.7 - (0.45 + b[j]) >= 0.01)
    assert r.eta_best >= best_grid - 1e-3
    assert r.eta_best >= r.eta0
    # original scene untouched
    assert s.get(L1.id).x == 0.2


def test_coincident_thin_elements_all_applied():
    """Two thin lenses at the same plane act as one lens with 1/f = 1/f1 + 1/f2."""
    s = Scene()
    s.add(make_component("collimated_source", 0, 0, 0, n_rays=3, beam_diameter=2e-3))
    s.add(make_component("thin_lens_pos", 0.1, 0, 0, focal_length=0.2))
    s.add(make_component("thin_lens_pos", 0.1, 0, 0, focal_length=0.2))
    s.sim.multi_ray = True
    res = sim.simulate(s)
    aux = [g for g in res.trace.segments if not g.chief and g.depth == 2]
    assert aux
    for g in aux:
        x = g.p0[0] - g.p0[1] / g.d[1] * g.d[0]
        # marginal rays reach the 2nd lens slightly oblique (theta ~ 5 mrad): the
        # Coddington tilt correction of the ideal lens is O(theta^2) ~ 1e-5 relative
        assert math.isclose(x, 0.2, rel_tol=1e-4)


def test_discrete_inventory_optimisation():
    s = Scene()
    s.add(make_component("laser", 0.0, 0.0, 0, w0=0.5e-3, wavelength=WL))
    L1 = s.add(make_component("thin_lens_pos", 0.2, 0, 0, focal_length=0.1, name="L1"))
    cav = s.add(make_component("fabry_perot", 0.6, 0, 0, length=0.1, R1=0.25, R2=0.25, substrate_lens=False))
    st = O.OptSettings(cav.id, table_bounds=False, min_clearance=0.01)
    vars_ = [O.OptVariable(L1.id, "axial", lower=-0.15, upper=0.3),
             O.OptVariable(L1.id, "param", key="focal_length", discrete=[0.05, 0.1, 0.2, 0.3])]
    r = O.optimise(s, vars_, st)
    assert r.ranking and r.ranking[0]["combo"][0] in (0.05, 0.1, 0.2, 0.3)
    assert r.eta_best >= max(x["eta"] for x in r.ranking) - 1e-9 or r.eta_best > 0.9


def test_monte_carlo_seeded_and_bounded():
    s = demo_scene()
    lens = list(s.components)[1]
    cav = list(s.components)[3]
    r1 = O.monte_carlo(s, [O.ToleranceSpec(lens, "axial", sigma=1e-3)], cav, n=40, seed=5)
    r2 = O.monte_carlo(s, [O.ToleranceSpec(lens, "axial", sigma=1e-3)], cav, n=40, seed=5)
    assert np.array_equal(r1["eta"], r2["eta"])
    assert np.all((r1["eta"] >= 0) & (r1["eta"] <= 1))


def test_caustic_fit_recovers_parameters():
    rng = np.random.default_rng(0)
    w0, z0, M2 = 0.25e-3, 0.12, 1.3
    z = np.linspace(-0.2, 0.4, 25)
    w = caustic(z, w0, z0, M2, WL)
    sig = 0.01 * w
    wn = w + rng.normal(0, sig)
    f = fit_caustic(z, wn, sig, WL, fit_M2=True)
    assert abs(f.w0 - w0) < 4 * f.errors["w0"]
    assert abs(f.z0 - z0) < 4 * f.errors["z0"]
    assert abs(f.M2 - M2) < 4 * f.errors["M2"]
    f1 = fit_caustic(z, w, sig, WL, fit_M2=True)
    assert math.isclose(f1.w0, w0, rel_tol=1e-6) and math.isclose(f1.M2, M2, rel_tol=1e-6)
