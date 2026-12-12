"""Paraxial (ABCD) evaluation of a catalogue lens from its surfaces.

Used to cross-check the published EFL / BFL against the radii, thicknesses and
glasses of the datasheet, and to show the computed values at the user's
wavelength.  Convention: lens-maker radii (R > 0 = centre on the +x side),
reduced-slope matrices as in ``physics.abcd``.
"""
from __future__ import annotations

import math

import numpy as np

from ..physics.materials import refractive_index


def system_matrix(radii, thick, mats, wavelength, n_custom=1.5):
    """Matrix from the first vertex to the last vertex (air on both sides)."""
    ns = [1.0] + [refractive_index(m, wavelength, n_custom) for m in mats] + [1.0]
    M = np.eye(2)
    for i, R in enumerate(radii):
        n1, n2 = ns[i], ns[i + 1]
        P = 0.0 if math.isinf(R) else (n2 - n1) / R
        M = np.array([[1.0, 0.0], [-P, 1.0]]) @ M
        if i < len(thick):
            M = np.array([[1.0, thick[i] / ns[i + 1]], [0.0, 1.0]]) @ M
    return M


def efl_bfl(radii, thick, mats, wavelength, n_custom=1.5) -> tuple[float, float, float]:
    """(effective focal length, back focal length, front focal length) in metres."""
    (A, B), (C, D) = system_matrix(radii, thick, mats, wavelength, n_custom)
    if abs(C) < 1e-15:
        return math.inf, math.inf, math.inf
    f = -1.0 / C
    bfl = -A / C
    ffl = -D / C
    return f, bfl, ffl
