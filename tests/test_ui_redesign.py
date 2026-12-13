"""UI redesign: catalogue query parsing and analysis-card data (no GUI needed)."""
import math

import pytest

from optlab.catalog import parts as P
from optlab.model import simulation as sim
from optlab.model.component import make_component
from optlab.model.scene import Scene

WL = 1064e-9


@pytest.mark.parametrize("query, must_include, family", [
    ("100 mm achromat", "AC254-100-B", "achromat"),
    ("25.4 mm plano convex", "LA1509", "plano_convex"),
    ("780 nm mirror", None, None),
    ("N-BK7", "LA1509", None),
    ("UV fused silica", None, "plano_convex"),
    ("f=100", "AC254-100-B", None),
    ("AC254-100-B", "AC254-100-B", "achromat"),
])
def test_spec_example_queries(query, must_include, family):
    res = P.search(query)
    assert res, query
    nos = [p.part_no for p in res]
    if must_include:
        assert must_include in nos
    if family == "achromat":
        assert all(p.family == "achromat" for p in res)
    if query == "780 nm mirror":
        # every hit is a mirror whose published coating band contains 780 nm
        for p in res:
            assert "mirror" in p.family
            lo, hi = p.specs["band"]
            assert lo <= 780e-9 <= hi
    if query == "25.4 mm plano convex":
        assert all(p.family == "plano_convex" for p in res)
        assert all(abs(p.specs["diameter"] - 0.0254) < 1e-6 or abs(abs(p.specs["f"]) - 0.0254) < 1e-3 for p in res)
    if query == "UV fused silica":
        assert all("fused silica" in " ".join(p.specs.get("materials", [])).lower() for p in res)


def test_query_tokens_units():
    toks = P.query_tokens("1\" achromat 780 nm f=100")
    kinds = {k for k, _ in toks}
    assert {"mm_d", "nm", "f", "word"} <= kinds
    assert ("word", "n-bk7") in P.query_tokens("bk7")
    assert ("word", "n-bk7") in P.query_tokens("n-bk7")     # digits inside a glass name are not numbers


def test_search_does_not_change_catalogue_values():
    before = P.find("AC254-100-B").specs.copy()
    P.search("100 mm achromat 780 nm")
    assert P.find("AC254-100-B").specs == before


def _mm_scene():
    s = Scene()
    s.add(make_component("laser", 0.0, 0.1, 0, w0=0.4e-3, wavelength=WL, waist_pos=-0.1))
    s.add(make_component("thin_lens_pos", 0.15, 0.1, 0, focal_length=0.1, name="L1"))
    s.add(make_component("plane_mirror", 0.3, 0.1, 135))
    s.add(make_component("fabry_perot", 0.3, 0.3, 90, length=0.049, R1=0.05, R2=0.05, substrate_lens=False))
    s.sim.gaussian = True
    return s


def test_mode_envelope_reproduces_reported_radii():
    """The card's w(z) plot re-evaluates stored q values; at the HR plane it must equal the report."""
    from optlab.gui.analysis_cards import envelope_data
    r = sim.simulate(_mm_scene())
    mm = list(r.mode_matching.values())[0]
    d = envelope_data(mm)
    assert d is not None
    assert math.isclose(d["wavelength"], WL, rel_tol=1e-9)
    i0 = len(d["z"]) // 2
    assert abs(d["z"][i0]) < 1e-15
    for p in ("t", "s"):
        assert math.isclose(float(d[f"w_in_{p}"][i0]), mm[p]["w_in"], rel_tol=1e-9)
        assert math.isclose(float(d[f"w_cav_{p}"][i0]), mm[p]["w_cav"], rel_tol=1e-9)
        assert math.isclose(d[f"waist_cav_{p}"], mm[p]["waist_pos_cav"], rel_tol=1e-9, abs_tol=1e-15)
        # the cavity eigenmode is narrowest at its reported waist
        assert min(d[f"w_cav_{p}"]) >= mm[p]["w0_cav"] * (1 - 1e-9)
