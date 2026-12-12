"""ABCD ray-transfer matrices - single, documented convention.

Convention (see PHYSICS.md, section 2)
--------------------------------------
* Paraxial ray vector ``(x, n*u)``: transverse offset ``x`` and *reduced*
  slope ``n*u`` (``n`` = local refractive index, ``u`` = geometric slope).
  With this choice every matrix has determinant 1.
* The Gaussian beam is described by the *reduced* complex beam parameter
  ``qh = q / n`` (``q`` = physical complex radius in the medium), so that
  ``qh_out = (A qh_in + B) / (C qh_in + D)`` holds across interfaces.
* Free propagation over geometric length ``d`` in index ``n``: ``B = d / n``.
* Lens / mirror powers: positive focal length = converging.
  Mirror radius ``R > 0`` = concave (focusing).  Reflection is handled in the
  unfolded picture (mirror = lens with ``f = R/2``).
* Refracting surface radius ``R > 0`` when its centre of curvature lies
  *after* the surface along the propagation direction.
* Tangential ('t') = plane of the optical table (plane of incidence of all
  elements in this 2-D application); sagittal ('s') = perpendicular (vertical).
"""
from __future__ import annotations

import math

import numpy as np

Matrix = np.ndarray


def identity() -> Matrix:
    return np.eye(2)


def free_space(d: float, n: float = 1.0) -> Matrix:
    """Propagation over geometric length ``d`` [m] in a medium of index ``n``."""
    return np.array([[1.0, d / n], [0.0, 1.0]])


def thin_lens(f: float) -> Matrix:
    """Ideal thin lens with focal length ``f`` [m]; ``f = inf`` -> identity."""
    if f == 0.0:
        raise ValueError("focal length must be non-zero")
    if math.isinf(f):
        return identity()
    return np.array([[1.0, 0.0], [-1.0 / f, 1.0]])


def thin_lens_tilted(f: float, theta: float, plane: str) -> Matrix:
    """Thin lens traversed at angle of incidence ``theta`` [rad].

    Standard thin-lens astigmatism approximation (Kogelnik & Li 1966):
    ``f_t = f cos(theta)``, ``f_s = f / cos(theta)``.
    """
    c = math.cos(theta)
    if plane == "t":
        return thin_lens(f * c)
    return thin_lens(f / c)


def mirror(R: float, theta: float = 0.0, plane: str = "t") -> Matrix:
    """Spherical mirror of radius ``R`` [m] (R>0 concave) at incidence ``theta``.

    ``R_eff,t = R cos(theta)``, ``R_eff,s = R / cos(theta)``.
    Identical to ``Mirror(R, theta, horizontal)`` of the reference package
    (horizontal == tangential).
    """
    if math.isinf(R):
        return identity()
    c = math.cos(theta)
    R_eff = R * c if plane == "t" else R / c
    return np.array([[1.0, 0.0], [-2.0 / R_eff, 1.0]])


def interface(n1: float, n2: float, R: float = math.inf, theta1: float = 0.0, plane: str = "t") -> Matrix:
    """Refraction at a (possibly curved, possibly tilted) surface, reduced slopes.

    ``theta1`` is the angle of incidence, ``theta2`` follows from Snell's law.
    Tangential: ``[[c2/c1, 0], [-(n2 c2 - n1 c1)/(R c1 c2), c1/c2]]``
    Sagittal:   ``[[1, 0], [-(n2 c2 - n1 c1)/R, 1]]``
    (normal incidence reduces both to ``[[1,0],[-(n2-n1)/R,1]]``).
    """
    s2 = n1 * math.sin(theta1) / n2
    if abs(s2) >= 1.0:
        raise ValueError("total internal reflection - no transmitted beam")
    c1 = math.cos(theta1)
    c2 = math.sqrt(1.0 - s2 * s2)
    dn = n2 * c2 - n1 * c1
    power = 0.0 if math.isinf(R) else dn / R
    if plane == "t":
        return np.array([[c2 / c1, 0.0], [-power / (c1 * c2), c1 / c2]])
    return np.array([[1.0, 0.0], [-power, 1.0]])


def tilted_anamorphic(c_in: float, c_out: float, plane: str) -> Matrix:
    """Anamorphic magnification e.g. of a diffraction grating (tangential only)."""
    if plane == "t":
        return np.array([[c_out / c_in, 0.0], [0.0, c_in / c_out]])
    return identity()


def q_transform(qh: complex, M: Matrix) -> complex:
    A, B, C, D = M[0, 0], M[0, 1], M[1, 0], M[1, 1]
    return (A * qh + B) / (C * qh + D)


def chain(*mats: Matrix) -> Matrix:
    """Product for elements traversed in the given order: ``chain(M1, M2) = M2 @ M1``."""
    out = identity()
    for m in mats:
        out = m @ out
    return out
