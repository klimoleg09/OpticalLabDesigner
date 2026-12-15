"""Vendor parts catalogue: transcription checks against the published values,
and the simulation of catalogue parts (real surfaces, cemented doublets)."""
import math
import statistics

import pytest

from optlab.catalog import all_parts, find, search
from optlab.catalog.paraxial import efl_bfl, system_matrix
from optlab.model import simulation as sim
from optlab.model.component import Component, make_component
from optlab.model.components import lens_surfaces
from optlab.model.scene import Scene
from optlab.physics import abcd
from optlab.physics.gaussian import GaussianSourceSpec
from optlab.physics.materials import CATALOG_ND, refractive_index

LENS_FAMILIES = ("plano_convex", "plano_concave", "biconvex", "biconcave", "meniscus", "achromat")


def _lens(p):
    tid, prm = p.component()
    return make_component(tid, **prm)


def test_catalogue_loads_with_unique_part_numbers():
    parts = all_parts()
    assert len(parts) >= 500
    nums = [p.part_no for p in parts]
    assert len(nums) == len(set(nums))
    for p in parts:
        if p.vendor != "Thorlabs":
            continue
        assert p.url == f"https://www.thorlabs.com/item/{p.part_no}"
        assert p.source_url.startswith("https://www.thorlabs.com/")
        tid, prm = p.component()
        assert tid in ("catalog_lens", "concave_mirror", "dielectric_mirror", "metallic_mirror")
        assert prm["diameter"] > 0


def test_hamamatsu_models_are_searchable_and_insertable():
    parts = search("", vendor="Hamamatsu")
    assert len(parts) == 7
    for part in parts:
        assert part.url.startswith("https://www.hamamatsu.com/")
        tid, params = part.component()
        assert make_component(tid, **params).ctype is not None
    assert [part.part_no for part in search("1178 nm", vendor="Hamamatsu")] == ["C11482GA"]
    assert search("C12880MA", vendor="Thorlabs") == []


def test_glass_dispersion_reproduces_catalogue_nd():
    """Every transcribed glass formula must give the catalogue n_d (587.56 nm)."""
    for glass, nd in CATALOG_ND.items():
        assert refractive_index(glass, 587.5618e-9) == pytest.approx(nd, abs=1e-5), glass


def test_all_lens_glasses_have_dispersion_data():
    from optlab.physics.materials import POLYNOMIAL, SELLMEIER
    for p in all_parts():
        if p.family in LENS_FAMILIES:
            for m in p.specs["materials"]:
                assert m in SELLMEIER or m in POLYNOMIAL, (p.part_no, m)


def test_published_focal_lengths_follow_from_the_surfaces():
    """EFL and BFL computed from radii, thicknesses and glasses agree with the
    published values.  Tolerance: 2 % (focal-length tolerance ±1 % plus design
    wavelength choice) plus the rounding of the published radii (±0.05 mm)."""
    rel = []
    for p in all_parts():
        if p.family not in LENS_FAMILIES:
            continue
        s = p.specs
        radii, thick, mats = lens_surfaces(_lens(p))
        f, bfl, _ = efl_bfl(radii, thick, mats, s["design_wavelength"])
        rounding = sum(0.05e-3 / abs(R) for R in radii if not math.isinf(R))
        tol = 0.02 + rounding
        assert abs(f / s["f"] - 1) <= tol, (p.part_no, f, s["f"])
        if s.get("bfl") is not None:
            assert abs(bfl - s["bfl"]) <= tol * abs(s["f"]) + 0.15e-3, (p.part_no, bfl, s["bfl"])
        rel.append(abs(f / s["f"] - 1))
    assert len(rel) > 400
    assert statistics.median(rel) < 2e-3


def test_lookup_and_coated_variants():
    p = find("la1509")
    assert p.part_no == "LA1509"
    assert p.specs["R1"] == pytest.approx(51.5e-3) and math.isinf(p.specs["R2"])
    assert p.specs["tc1"] == pytest.approx(3.6e-3) and p.specs["diameter"] == pytest.approx(25.4e-3)
    v = find("LA1509-C")
    assert v.base_part == "LA1509" and v.specs["band"] == pytest.approx((1050e-9, 1700e-9))
    assert v.component()[1]["fresnel"] is False and p.component()[1]["fresnel"] is True
    assert find("LC1060-AB") is None          # plano-concave lenses have no -AB coating
    assert find("XX123") is None
    a = find("AC254-100-B")
    assert a.specs["materials"] == ["N-LAK22", "N-SF6HT"]
    assert a.specs["R3"] == pytest.approx(-259.41e-3)
    assert math.isinf(find("ACT508-750-B").specs["R3"])          # 'Plano'
    assert find("CM254-100-E03").component() == ("concave_mirror", pytest.approx(
        {"roc": 0.2, "reflectivity": 0.99, "diameter": 0.0254, "thickness": 0.006, "clear_aperture": 0.02286}))


def test_search_by_number_and_text():
    assert search("AC254-100")[0].part_no.startswith("AC254-100")
    res = search("plano convex 100")
    assert res and all(abs(abs(p.specs["f"]) * 1e3 - 100) <= 1.0 for p in res)
    assert {p.family for p in search("protected silver")} == {"flat_mirror", "concave_mirror"}


def _scene_with(part_no, wl, x_lens=0.1, det=0.3, w0=1e-3):
    s = Scene()
    s.add(make_component("laser", 0, 0, 0, w0=w0, wavelength=wl))
    p = find(part_no)
    tid, prm = p.component()
    lens = make_component(tid, x_lens, 0, 0, part_no, **prm)
    lens.catalog = p.catalog_record()
    s.add(lens)
    d = s.add(make_component("screen", det, 0, 0))
    s.sim.gaussian = True
    return s, lens, d


@pytest.mark.parametrize("part_no,wl", [("LA1509", 587.6e-9), ("AC254-100-B", 855e-9), ("LE1234", 633e-9),
                                        ("LC1120", 587.6e-9)])
def test_gaussian_through_catalogue_lens_equals_surface_matrix(part_no, wl):
    """q after the lens (incl. cemented interface) equals the ABCD product of the datasheet surfaces."""
    s, lens, det = _scene_with(part_no, wl)
    res = sim.simulate(s)
    st = sim.beam_state_at(res, det.id)
    radii, thick, mats = lens_surfaces(lens)
    T = sum(thick)
    M = abcd.chain(abcd.free_space(0.1 - T / 2), system_matrix(radii, thick, mats, wl), abcd.free_space(0.2 - T / 2))
    q_ref = abcd.q_transform(GaussianSourceSpec(wl, 1e-3, 1e-3).state().qt, M)
    assert abs(st.qt - q_ref) < 1e-9
    assert abs(st.qs - q_ref) < 1e-9


def test_ray_trace_focus_of_achromat_matches_paraxial_bfl():
    """A near-axis ray through the real AC254-100-B surfaces crosses the axis at the paraxial BFL."""
    from optlab.model.simulation import build
    from optlab.physics.raytrace import Tracer, TraceSettings
    from optlab.physics.elements import Source
    s, lens, _ = _scene_with("AC254-100-B", 855e-9)
    elements, _, _, _ = build(s)
    els = [e for e in elements if e.comp_id == lens.id]
    h = 0.2e-3
    tr = Tracer(els, TraceSettings(escape_length=1.0)).trace([Source("src", (0.0, h), (1.0, 0.0), 855e-9, 1.0)])
    last = tr.segments[-1]
    t = -last.p0[1] / last.d[1]
    x_cross = last.p0[0] + t * last.d[0]
    radii, thick, mats = lens_surfaces(lens)
    _, bfl, _ = efl_bfl(radii, thick, mats, 855e-9)
    x_back = lens.x + 0.5 * sum(thick) + 0.0
    assert x_cross - x_back == pytest.approx(bfl, rel=2e-4)
    # published BFL 97.1 mm
    assert x_cross - x_back == pytest.approx(97.1e-3, abs=1.5e-3)


def test_reversed_lens_swaps_front_and_back_focal_lengths():
    lens = _lens(find("LA1509"))
    radii, thick, mats = lens_surfaces(lens)
    f, bfl, ffl = efl_bfl(radii, thick, mats, 587.6e-9)
    lens.params["reversed"] = True
    r2, t2, m2 = lens_surfaces(lens)
    f2, bfl2, ffl2 = efl_bfl(r2, t2, m2, 587.6e-9)
    assert f2 == pytest.approx(f, rel=1e-12)
    assert bfl2 == pytest.approx(ffl, rel=1e-12)


def test_catalogue_record_saved_with_project(tmp_path):
    from optlab.model import project_io
    s, lens, _ = _scene_with("LA1509-C", 1064e-9)
    path = tmp_path / "p.olab"
    project_io.save(s, str(path))
    s2 = project_io.load(str(path))
    c = s2.components[lens.id]
    assert c.catalog["part"] == "LA1509-C"
    assert c.catalog["url"].endswith("/item/LA1509-C")
    assert c.catalog["band"] == pytest.approx([1050e-9, 1700e-9])
    assert math.isinf(c.params["R2"])
    assert isinstance(Component.from_dict(c.to_dict()).catalog, dict)


def test_out_of_band_warnings():
    s, lens, _ = _scene_with("LA1509-C", 633e-9)           # -C coating: 1050-1700 nm
    w = sim.simulate(s).warnings
    assert any("outside the specified coating band" in x for x in w)
    s, lens, _ = _scene_with("LA1509-C", 1310e-9)
    assert not any("outside" in x for x in sim.simulate(s).warnings)
    s, lens, _ = _scene_with("LA1509", 3.0e-6)             # N-BK7 data valid to 2.5 um
    assert any("valid range of the N-BK7" in x for x in sim.simulate(s).warnings)


def test_mirror_part_reflects_with_published_values():
    s = Scene()
    s.add(make_component("laser", 0, 0, 0, w0=1e-3, wavelength=800e-9))
    p = find("BB1-E03")
    tid, prm = p.component()
    m = make_component(tid, 0.1, 0, 135.0, "BB1-E03", **prm)
    m.catalog = p.catalog_record()
    s.add(m)
    s.add(make_component("screen", 0.1, 0.2, -90.0))
    res = sim.simulate(s)
    seg = [x for x in res.trace.segments if x.parent is not None and x.chief][0]
    assert seg.d[1] == pytest.approx(1.0, abs=1e-9)
    assert seg.power == pytest.approx(0.99, rel=1e-12)
    assert not any("outside" in x for x in res.warnings)


def test_fibre_collimator_emits_at_lens_plane():
    import math
    import pytest
    from optlab.model.component import make_component
    from optlab.model.scene import Scene
    from optlab.model.simulation import simulate

    scene = Scene()
    wavelength, mfd, f = 1178e-9, 8e-6, 0.011
    component = scene.add(make_component("fiber_collimator", 0.2, 0.3, 90,
                                         wavelength=wavelength, mfd=mfd, focal_length=f))
    source, = simulate(scene).sources
    assert source.comp_id == component.id
    assert source.origin == pytest.approx((0.2, 0.3))
    assert source.direction == pytest.approx((0, 1))
    state = source.gaussian.state(1.0)
    q_in = complex(f, math.pi * (mfd / 2)**2 / wavelength)
    assert state.qt == pytest.approx(1 / (1 / q_in - 1 / f))
