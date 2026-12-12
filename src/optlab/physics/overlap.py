"""Spatial mode overlap of fundamental Gaussian fields.

Power coupling efficiency (PHYSICS.md section 5)::

    eta = |Int E1* E2 dA|^2 / (Int|E1|^2 dA  Int|E2|^2 dA)

Both fields must be given at the *same* plane, in the same medium, with the
same phase convention ``E ~ exp(-i k0 x^2 / (2 qh))``.  For simple-astigmatic
beams whose principal axes coincide (tangential/sagittal) the 2-D integral
separates into ``eta = eta_t * eta_s``.

Closed form (1-D, offset ``dx``, tilt ``dtheta`` of field 2 w.r.t. field 1)::

    E_j(x) = c_j exp(-a_j (x - x_j)^2 + i k0 n theta_j x),  a_j = i k0 / (2 qh_j)

The integral of a Gaussian is evaluated analytically; a brute-force numerical
integrator is provided for validation.
"""
from __future__ import annotations

import cmath
import math

import numpy as np

from .gaussian import w_of


def _a(qh: complex, wavelength: float) -> complex:
    k0 = 2.0 * math.pi / wavelength
    return 1j * k0 / (2.0 * qh)


def overlap_1d(qh1: complex, qh2: complex, wavelength: float, dx: float = 0.0, dtheta: float = 0.0, n: float = 1.0) -> float:
    """1-D power overlap of two Gaussian modes (ideal coherent TEM0 fields).

    ``dx``: lateral offset of mode 2 relative to mode 1 [m];
    ``dtheta``: geometric angle between the axes in the medium [rad].
    """
    a1 = _a(qh1, wavelength)
    a2 = _a(qh2, wavelength)
    if a1.real <= 0 or a2.real <= 0:
        raise ValueError("invalid q (non-positive beam radius)")
    k0 = 2.0 * math.pi / wavelength
    A = a1.conjugate() + a2
    B = 2.0 * a2 * dx + 1j * k0 * n * dtheta
    C = -a2 * dx * dx
    # |c1 c2|^2 = (2/pi) / (w1 w2) with w_j^2 = 1/Re(a_j)
    w1 = 1.0 / math.sqrt(a1.real)
    w2 = 1.0 / math.sqrt(a2.real)
    integral_sq = math.pi / abs(A) * abs(cmath.exp(B * B / (4.0 * A) + C)) ** 2
    eta = (2.0 / math.pi) / (w1 * w2) * integral_sq
    return float(min(max(eta, 0.0), 1.0 + 1e-12))


def overlap_2d(qt1: complex, qs1: complex, qt2: complex, qs2: complex, wavelength: float,
               dx: float = 0.0, dy: float = 0.0, tilt_x: float = 0.0, tilt_y: float = 0.0, n: float = 1.0) -> float:
    """Overlap of two simple-astigmatic Gaussian beams with aligned principal axes."""
    return overlap_1d(qt1, qt2, wavelength, dx, tilt_x, n) * overlap_1d(qs1, qs2, wavelength, dy, tilt_y, n)


def overlap_circular_analytic(w1: float, R1: float, w2: float, R2: float, wavelength: float, n: float = 1.0) -> float:
    """Textbook closed form for two coaxial circular beams at the same plane::

        eta = 4 / [ (w1/w2 + w2/w1)^2 + (pi n w1 w2 / lambda0)^2 (1/R1 - 1/R2)^2 ]
    """
    inv1 = 0.0 if math.isinf(R1) else 1.0 / R1
    inv2 = 0.0 if math.isinf(R2) else 1.0 / R2
    t = (math.pi * n * w1 * w2 / wavelength) ** 2 * (inv1 - inv2) ** 2
    return 4.0 / ((w1 / w2 + w2 / w1) ** 2 + t)


def overlap_numeric_1d(qh1: complex, qh2: complex, wavelength: float, dx: float = 0.0, dtheta: float = 0.0,
                       n: float = 1.0, npts: int = 20001) -> float:
    """Brute-force trapezoidal evaluation of the 1-D overlap integral (validation only)."""
    k0 = 2.0 * math.pi / wavelength
    w1 = float(w_of(qh1, wavelength))
    w2 = float(w_of(qh2, wavelength))
    span = 8.0 * max(w1, w2) + 2.0 * abs(dx)
    x = np.linspace(-span, span, npts)
    e1 = np.exp(-1j * k0 * x * x / (2.0 * qh1))
    e2 = np.exp(-1j * k0 * (x - dx) ** 2 / (2.0 * qh2) + 1j * k0 * n * dtheta * x)
    num = abs(np.trapezoid(np.conj(e1) * e2, x)) ** 2
    den = np.trapezoid(abs(e1) ** 2, x) * np.trapezoid(abs(e2) ** 2, x)
    return float(num / den)


def mismatch_report(qt_in: complex, qs_in: complex, qt_cav: complex, qs_cav: complex, wavelength: float,
                    n: float = 1.0, M2t: float = 1.0, M2s: float = 1.0,
                    dx: float = 0.0, dtheta: float = 0.0) -> dict:
    """Detailed comparison of an incoming beam with a cavity eigenmode at one plane."""
    from .gaussian import R_of, qh_from_w_R, waist_of

    rep: dict = {}
    q_eff: dict[str, complex] = {}
    for plane, qi, qc, M2 in (("t", qt_in, qt_cav, M2t), ("s", qs_in, qs_cav, M2s)):
        w_in = float(w_of(qi, wavelength, M2))
        w_cav = float(w_of(qc, wavelength))
        R_in = R_of(qi, n)
        R_cav = R_of(qc, n)
        w0_in, z_in = waist_of(qi, wavelength, n, M2)
        w0_cav, z_cav = waist_of(qc, wavelength, n)
        # For M2 != 1 the overlap is evaluated for an *ideal TEM00 field having the
        # real radius W and curvature R* of the incoming beam (documented approximation).
        qe = qi if abs(M2 - 1.0) < 1e-12 else qh_from_w_R(w_in, R_in, wavelength, n)
        q_eff[plane] = qe
        rep[plane] = {
            "w_in": w_in, "w_cav": w_cav, "w_ratio": w_in / w_cav,
            "R_in": R_in, "R_cav": R_cav,
            "w0_in": w0_in, "w0_cav": w0_cav,
            "waist_pos_in": z_in, "waist_pos_cav": z_cav,
            "waist_displacement": z_in - z_cav,
            "eta_1d": overlap_1d(qe, qc, wavelength, n=n),
        }
    eta_aligned = rep["t"]["eta_1d"] * rep["s"]["eta_1d"]
    eta_t_mis = overlap_1d(q_eff["t"], qt_cav, wavelength, dx=dx, dtheta=dtheta, n=n)
    rep["eta_aligned"] = eta_aligned
    rep["eta"] = eta_t_mis * rep["s"]["eta_1d"]
    rep["eta_misalignment_factor"] = (eta_t_mis / rep["t"]["eta_1d"]) if rep["t"]["eta_1d"] > 0 else 0.0
    rep["dx"] = dx
    rep["dtheta"] = dtheta
    rep["M2_warning"] = (abs(M2t - 1.0) > 1e-9) or (abs(M2s - 1.0) > 1e-9)
    return rep
