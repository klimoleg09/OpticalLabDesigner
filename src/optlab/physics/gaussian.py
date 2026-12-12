"""Fundamental Gaussian beam helpers (reduced q convention, see abcd.py).

Definitions (PHYSICS.md section 3)
---------------------------------
* ``w``  : 1/e^2 *intensity* radius (beam diameter = 2 w).
* ``q``  : physical complex radius in a medium of index n,
           ``1/q = 1/R - i lambda0 / (pi n w^2)``  (``q = z + i z_R`` at a waist).
* ``qh`` : reduced parameter ``q / n``;  ``1/qh = n/R - i lambda0/(pi w^2)``.
* ``z_R = pi w0^2 n / lambda0`` (geometric Rayleigh range in the medium).
* Non-ideal beams use the *embedded Gaussian* model: the same ``qh`` is
  propagated, and the real radius is ``W = M * w_embedded`` i.e.
  ``W^2 = -M2 lambda0 / (pi Im(1/qh))``.  ``M2 = 1`` is an ideal TEM00 mode.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np

from . import abcd


def qh_from_waist(w0: float, z_from_waist: float, wavelength: float, n: float = 1.0, M2: float = 1.0) -> complex:
    """Reduced q at geometric distance ``z_from_waist`` *after* a waist of radius ``w0``.

    Negative ``z_from_waist`` means the waist lies ahead (converging beam).
    """
    if w0 <= 0:
        raise ValueError("waist radius must be positive")
    return complex(z_from_waist / n, math.pi * w0 * w0 / (M2 * wavelength))


def qh_from_w_R(w: float, R: float, wavelength: float, n: float = 1.0, M2: float = 1.0) -> complex:
    """Reduced q from radius ``w`` and wavefront curvature ``R`` (inf = flat)."""
    inv = (0.0 if math.isinf(R) else n / R) - 1j * M2 * wavelength / (math.pi * w * w)
    return 1.0 / inv


def w_of(qh, wavelength: float, M2: float = 1.0):
    """Beam radius (scalar or array)."""
    inv_im = np.imag(1.0 / np.asarray(qh))
    w2 = -M2 * wavelength / (math.pi * inv_im)
    return np.sqrt(np.maximum(w2, 0.0))


def R_of(qh: complex, n: float = 1.0) -> float:
    """Wavefront radius of curvature (inf for a flat wavefront).

    Sign: R > 0 for a diverging beam (waist behind), R < 0 converging.
    """
    re = (1.0 / qh).real
    if abs(re) < 1e-15:
        return math.inf
    return n / re


def waist_of(qh: complex, wavelength: float, n: float = 1.0, M2: float = 1.0) -> tuple[float, float]:
    """Return ``(w0, z_to_waist)``: waist radius and geometric distance from the
    current plane to the waist (positive = waist lies ahead)."""
    w0 = math.sqrt(max(M2 * wavelength * qh.imag / math.pi, 0.0))
    return w0, -n * qh.real


def rayleigh_range(qh: complex, n: float = 1.0) -> float:
    return n * qh.imag


def divergence_half_angle(w0: float, wavelength: float, n: float = 1.0, M2: float = 1.0) -> float:
    """Far-field 1/e^2 half-angle divergence in the medium [rad]."""
    return M2 * wavelength / (math.pi * n * w0)


def gouy_phase(qh: complex) -> float:
    """Gouy phase arctan(z/z_R) at this plane (relative to the waist)."""
    return math.atan2(qh.real, qh.imag)


@dataclass
class BeamState:
    """Gaussian beam at one plane: independent tangential / sagittal parameters."""

    qt: complex
    qs: complex
    wavelength: float
    n: float = 1.0
    M2t: float = 1.0
    M2s: float = 1.0

    @property
    def wt(self) -> float:
        return float(w_of(self.qt, self.wavelength, self.M2t))

    @property
    def ws(self) -> float:
        return float(w_of(self.qs, self.wavelength, self.M2s))

    @property
    def Rt(self) -> float:
        return R_of(self.qt, self.n)

    @property
    def Rs(self) -> float:
        return R_of(self.qs, self.n)

    def propagated(self, d: float) -> "BeamState":
        return BeamState(self.qt + d / self.n, self.qs + d / self.n, self.wavelength, self.n, self.M2t, self.M2s)

    def transformed(self, Mt, Ms, n_out: float | None = None) -> "BeamState":
        return BeamState(
            abcd.q_transform(self.qt, Mt),
            abcd.q_transform(self.qs, Ms),
            self.wavelength,
            self.n if n_out is None else n_out,
            self.M2t,
            self.M2s,
        )

    def waist_t(self) -> tuple[float, float]:
        return waist_of(self.qt, self.wavelength, self.n, self.M2t)

    def waist_s(self) -> tuple[float, float]:
        return waist_of(self.qs, self.wavelength, self.n, self.M2s)

    def to_dict(self) -> dict:
        return {
            "qt": [self.qt.real, self.qt.imag],
            "qs": [self.qs.real, self.qs.imag],
            "wavelength": self.wavelength,
            "n": self.n,
            "M2t": self.M2t,
            "M2s": self.M2s,
        }


@dataclass
class GaussianSourceSpec:
    """Initial beam definition of a laser source (all SI).

    ``waist_pos`` is the signed geometric distance from the source output plane
    to the waist along the propagation direction (negative = waist lies behind
    the output plane, i.e. the beam is already diverging).
    """

    wavelength: float = 1064e-9
    w0_t: float = 0.5e-3
    w0_s: float = 0.5e-3
    waist_pos_t: float = 0.0
    waist_pos_s: float = 0.0
    M2_t: float = 1.0
    M2_s: float = 1.0
    extra: dict = field(default_factory=dict)

    def state(self, n: float = 1.0) -> BeamState:
        qt = qh_from_waist(self.w0_t, -self.waist_pos_t, self.wavelength, n, self.M2_t)
        qs = qh_from_waist(self.w0_s, -self.waist_pos_s, self.wavelength, n, self.M2_s)
        return BeamState(qt, qs, self.wavelength, n, self.M2_t, self.M2_s)
