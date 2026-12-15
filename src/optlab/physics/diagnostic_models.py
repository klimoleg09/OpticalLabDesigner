"""Independent alignment diagnostics. These do not modify the geometric trace."""
from __future__ import annotations

import numpy as np
from scipy.special import jv


def slit_far_field(wavelength, width, radius, distance, samples=8192):
    """Fraunhofer profile of a centred TEM00 field passing an infinite-height slit."""
    if min(wavelength, width, radius, distance) <= 0:
        raise ValueError("Wavelength, slit width, beam radius and distance must be positive.")
    extent = min(width, 12 * radius)
    dx = extent / 256
    x = (np.arange(samples) - samples // 2 + 0.5) * dx
    field = np.where(abs(x) < width / 2, np.exp(-(x / radius)**2), 0.0)
    intensity = abs(np.fft.fftshift(np.fft.fft(field)))**2
    position = wavelength * distance * np.fft.fftshift(np.fft.fftfreq(samples, dx))
    return position, intensity / intensity.max()


def fabry_perot(detuning, fsr, r1_power, r2_power, roundtrip_loss=0.0):
    """Complex reflected and transmitted field amplitudes of a passive two-mirror cavity."""
    if fsr <= 0 or not 0 <= r1_power < 1 or not 0 <= r2_power <= 1 or not 0 <= roundtrip_loss <= 1:
        raise ValueError("Enter a positive FSR and physical mirror reflectivities.")
    phi = 2 * np.pi * np.asarray(detuning) / fsr
    r1, r2 = np.sqrt([r1_power, r2_power])
    a = np.sqrt(1 - roundtrip_loss)
    roundtrip = a * np.exp(1j * phi)
    denominator = 1 - r1 * r2 * roundtrip
    reflected = (r1 - r2 * roundtrip) / denominator
    transmitted = np.sqrt((1 - r1_power) * (1 - r2_power) * a) * np.exp(0.5j * phi) / denominator
    return reflected, transmitted


def pdh_error(detuning, fsr, r1_power, r2_power, roundtrip_loss, rf, modulation_index, phase_deg):
    """Normalised demodulated reflection with carrier and first phase-modulation sidebands."""
    if rf <= 0 or modulation_index < 0:
        raise ValueError("Enter a positive modulation frequency and a nonnegative modulation index.")
    detuning = np.asarray(detuning)
    r0, _ = fabry_perot(detuning, fsr, r1_power, r2_power, roundtrip_loss)
    rp, _ = fabry_perot(detuning + rf, fsr, r1_power, r2_power, roundtrip_loss)
    rm, _ = fabry_perot(detuning - rf, fsr, r1_power, r2_power, roundtrip_loss)
    beat = jv(0, modulation_index) * jv(1, modulation_index) * (rp * r0.conj() - r0 * rm.conj())
    return 2 * np.real(beat * np.exp(-1j * np.deg2rad(phase_deg)))


def wavelength_at_pixel(pixel, pixel_a, wavelength_a, pixel_b, wavelength_b):
    """Two-point linear calibration. Pixels can be fractional and either axis sign is valid."""
    if pixel_a == pixel_b or wavelength_a == wavelength_b:
        raise ValueError("The reference lines must have different pixels and wavelengths.")
    return wavelength_a + (np.asarray(pixel) - pixel_a) * (wavelength_b - wavelength_a) / (pixel_b - pixel_a)
