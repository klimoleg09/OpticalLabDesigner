import math

import numpy as np
import pytest

from optlab.model.component import make_component
from optlab.model.scene import Scene
from optlab.model.simulation import simulate
from optlab.model.subsetup import feed_fibre_source
from optlab.physics.diagnostic_models import fabry_perot, pdh_error, slit_far_field, wavelength_at_pixel


def test_lossless_airy_and_pdh_symmetry():
    x = np.linspace(-40, 40, 101)
    r, t = fabry_perot(x, 1000, 0.96, 0.96)
    assert np.allclose(abs(r)**2 + abs(t)**2, 1)
    assert abs(r[50]) == pytest.approx(0)
    assert abs(t[50]) == pytest.approx(1)
    error = pdh_error(x, 1000, 0.96, 0.96, 0, 20, 0.2, 90)
    assert error[50] == pytest.approx(0)
    assert np.allclose(error, -error[::-1])
    assert np.max(abs(error)) > 1e-3


def test_slit_first_minimum_and_calibration():
    wavelength, width, distance = 1178e-9, 50e-6, 0.125
    x, intensity = slit_far_field(wavelength, width, 0.01, distance)
    first_minimum = np.argmin(abs(x - wavelength * distance / width))
    assert intensity[first_minimum] < 1e-6
    assert wavelength_at_pixel(50, 25, 1188, 75, 1168) == pytest.approx(1178)
    with pytest.raises(ValueError):
        wavelength_at_pixel(50, 25, 1188, 25, 1168)


def test_fibre_binding_and_optional_angular_loss():
    parent, child = Scene(), Scene()
    parent.add(make_component("collimated_source", 0.02, 0.0007, wavelength=1178e-9, beam_diameter=0.001))
    coupler = parent.add(make_component("fiber_coupler", 0.10, 0, mfd=8e-6))
    emitter = child.add(make_component("fiber_collimator", 0.1, 0, wavelength=1178e-9))
    before = simulate(parent, gaussian=True)
    reference = next(iter(before.fiber_coupling[coupler.id].values()))
    assert math.degrees(abs(reference["angle"])) > 0.1
    parent.sim.fiber_angle_loss = True
    after = simulate(parent, gaussian=True)
    record = next(iter(after.fiber_coupling[coupler.id].values()))
    assert 0 < record["eta"] < reference["eta"]
    assert feed_fibre_source(parent, child, coupler.id, emitter.id) == pytest.approx(record["coupled_power"])
    assert emitter.p("mfd") == 8e-6
    emitter.params["wavelength"] = 1064e-9
    assert feed_fibre_source(parent, child, coupler.id, emitter.id) == 0


def test_spectrometer_scan_tracks_first_order():
    from optlab.model.alignment_analysis import spectrometer_scan

    scene = Scene()
    wavelength = 1178e-9
    scene.add(make_component("collimated_source", 0.02, 0.2, wavelength=wavelength))
    grating = scene.add(make_component("grating", 0.1, 0.2, mode="Transmissive", grooves=300, orders="0:0.1, 1:0.65"))
    beta = math.asin(300e3 * wavelength)
    camera = scene.add(make_component("camera", 0.1 + 0.12 * math.cos(beta), 0.2 + 0.12 * math.sin(beta),
                                      math.degrees(beta), outer=0.0128))
    scan = spectrometer_scan(scene, grating.id, camera.id, wavelength, "angle", [-1, 0, 1])
    assert np.allclose(scan[:, 1], 0.65)
    assert scan[1, 2] == pytest.approx(0, abs=1e-12)
    assert scan[0, 2] * scan[2, 2] < 0
    assert grating.angle == 0


def test_aperture_power_balance_does_not_double_count_losses():
    from optlab.model.alignment_analysis import power_balance

    scene = Scene()
    wl = 1178e-9
    source = scene.add(make_component("collimated_source", 0, 0, wavelength=wl, beam_diameter=0.002))
    scene.add(make_component("slit", 0.1, 0, clear=0.001, name="Slit"))
    scene.add(make_component("camera", 0.2, 0, name="Detector"))
    res = simulate(scene, gaussian=True)
    by_name = {r.component: r for r in power_balance(scene, res, source.id, wl)}
    slit, detector = by_name["Slit"], by_name["Detector"]
    assert detector.captured == pytest.approx(slit.ports["transmit"])
    assert slit.aperture_loss + detector.captured == pytest.approx(slit.incident)
    assert slit.unaccounted == pytest.approx(0)


def test_fibre_alignment_map_peaks_when_offsets_cancel():
    from optlab.model.alignment_analysis import fibre_alignment_map

    wl, mfd = 1178e-9, 8e-6
    q = 1j * math.pi * (mfd / 2)**2 / wl
    values = fibre_alignment_map(q, q, wl, mfd, 4e-6, -0.02, [-4, 0], [0, 20])
    assert values[1, 0] == pytest.approx(1)
    assert values[0, 1] < values[1, 0]
