import math

import pytest

from optlab.model.component import make_component
from optlab.model.scene import Scene
from optlab.model.simulation import simulate


@pytest.mark.parametrize("kind", ["slit", "iris"])
def test_opening_attenuates_gaussian_detector_power(kind):
    scene = Scene()
    source = scene.add(make_component("collimated_source", 0.1, 0.2, wavelength=1178e-9,
                                      beam_diameter=0.002, power=0.8))
    opening = scene.add(make_component(kind, 0.2, 0.2, clear=0.001))
    detector = scene.add(make_component("photodiode", 0.3, 0.2))

    result = simulate(scene, gaussian=True, aux=True)
    segment = next(s for s in result.trace.chief_segments(source.id) if s.end_comp == opening.id)
    note = result.gaussian.notes[segment.id]
    radius = note["w_t"]
    half_width = 0.0005
    fraction = (math.erf(math.sqrt(2) * half_width / radius) if kind == "slit"
                else 1 - math.exp(-2 * (half_width / radius)**2))
    assert note["clip_transmission"] == pytest.approx(fraction)
    detected = next(d for d in result.detectors[detector.id] if d["chief"])
    assert detected["power"] == pytest.approx(0.8 * fraction)
    assert any(s.end_event == "block" for s in result.trace.segments if s.end_comp == opening.id)

    geometric = simulate(scene, gaussian=False, aux=False)
    assert geometric.detectors[detector.id][0]["power"] == pytest.approx(0.8)


def test_offset_slit_and_zero_width():
    scene = Scene()
    scene.add(make_component("collimated_source", 0, 0, beam_diameter=0.002))
    slit = scene.add(make_component("slit", 0.1, 0.0003, clear=0.001))
    detector = scene.add(make_component("screen", 0.2, 0))
    result = simulate(scene, gaussian=True)
    hit = next(s for s in result.trace.chief_segments() if s.end_comp == slit.id)
    radius = result.gaussian.notes[hit.id]["w_t"]
    expected = 0.5 * (math.erf(math.sqrt(2) * 0.0008 / radius) +
                      math.erf(math.sqrt(2) * 0.0002 / radius))
    assert result.detectors[detector.id][0]["power"] == pytest.approx(expected)

    slit.params["clear"] = 0.0
    slit.y = 0.0
    result = simulate(scene, gaussian=True)
    assert detector.id not in result.detectors
    assert any(s.end_comp == slit.id and s.end_event == "block" for s in result.trace.chief_segments())
