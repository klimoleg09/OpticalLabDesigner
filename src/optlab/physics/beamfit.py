"""Fit of the Gaussian beam caustic w(z) to measured beam radii.

Model (1/e^2 intensity radius, embedded-Gaussian M^2)::

    w(z) = w0 sqrt(1 + ((z - z0) / zR)^2),   zR = pi w0^2 / (M2 lambda)   (in air, n = 1)

This is NEW functionality: the reference package evaluates single knife-edge
radii and combines them per z, but explicitly performs no divergence fit.

Uncertainties: covariance ``(J^T W J)^-1`` from the weighted Jacobian.  If
``scale_by_chi2`` is True (default) the covariance is multiplied by the
reduced chi^2 when it exceeds 1 (conservative, as for scipy ``curve_fit``
with ``absolute_sigma=False`` only when the scatter is larger than the
quoted errors).
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np
from scipy.optimize import least_squares


@dataclass
class CausticFit:
    w0: float
    z0: float
    M2: float
    zR: float
    wavelength: float
    cov: np.ndarray
    names: list[str]
    chi2: float
    ndof: int
    success: bool
    message: str
    fixed_M2: bool
    errors: dict[str, float] = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)

    @property
    def chi2_red(self) -> float:
        return self.chi2 / self.ndof if self.ndof > 0 else math.nan

    def w(self, z):
        z = np.asarray(z, dtype=float)
        return self.w0 * np.sqrt(1.0 + ((z - self.z0) / self.zR) ** 2)

    def to_dict(self) -> dict:
        return {"w0": self.w0, "z0": self.z0, "M2": self.M2, "zR": self.zR, "wavelength": self.wavelength,
                "errors": self.errors, "chi2": self.chi2, "ndof": self.ndof, "fixed_M2": self.fixed_M2,
                "cov": self.cov.tolist(), "names": self.names, "warnings": self.warnings}


def caustic(z, w0, z0, M2, wavelength):
    zR = math.pi * w0 * w0 / (M2 * wavelength)
    return w0 * np.sqrt(1.0 + ((np.asarray(z) - z0) / zR) ** 2)


def fit_caustic(z, w, sigma=None, wavelength: float = 1064e-9, fit_M2: bool = False, M2_fixed: float = 1.0,
                scale_by_chi2: bool = True, w0_guess: float | None = None, z0_guess: float | None = None) -> CausticFit:
    z = np.asarray(z, dtype=float)
    w = np.asarray(w, dtype=float)
    if sigma is None:
        sigma = np.full_like(w, max(1e-12, 0.02 * float(np.median(w))))
    sigma = np.asarray(sigma, dtype=float)
    if len(z) < (3 if fit_M2 else 2):
        raise ValueError("not enough data points for a caustic fit")
    warnings: list[str] = []
    i_min = int(np.argmin(w))
    w0_g = w0_guess if w0_guess is not None else float(w[i_min])
    z0_g = z0_guess if z0_guess is not None else float(z[i_min])

    def model(p):
        if fit_M2:
            w0, z0, M2 = p
        else:
            w0, z0 = p
            M2 = M2_fixed
        return caustic(z, w0, z0, M2, wavelength)

    def resid(p):
        return (model(p) - w) / sigma

    span = float(np.ptp(z)) if len(z) > 1 else 1.0
    starts = [z0_g, z0_g - 2 * span, z0_g + 2 * span, z0_g - 20 * span, z0_g + 20 * span]
    best = None
    for z0s in starts:
        p0 = [w0_g, z0s] + ([1.2] if fit_M2 else [])
        lb = [1e-9, -np.inf] + ([1.0] if fit_M2 else [])
        ub = [np.inf, np.inf] + ([100.0] if fit_M2 else [])
        try:
            r = least_squares(resid, p0, bounds=(lb, ub), x_scale="jac", max_nfev=20000)
        except Exception as exc:  # pragma: no cover
            warnings.append(str(exc))
            continue
        if best is None or r.cost < best.cost:
            best = r
    if best is None:
        raise RuntimeError("caustic fit failed")
    J = best.jac
    try:
        cov = np.linalg.inv(J.T @ J)
    except np.linalg.LinAlgError:
        cov = np.full((len(best.x), len(best.x)), np.nan)
        warnings.append("singular Jacobian - parameters not determined by the data")
    chi2 = float(np.sum(best.fun ** 2))
    ndof = len(z) - len(best.x)
    if scale_by_chi2 and ndof > 0 and chi2 / ndof > 1.0:
        cov = cov * (chi2 / ndof)
    names = ["w0", "z0"] + (["M2"] if fit_M2 else [])
    errs = {n: float(math.sqrt(cov[i, i])) if np.isfinite(cov[i, i]) and cov[i, i] >= 0 else math.nan
            for i, n in enumerate(names)}
    w0, z0 = float(best.x[0]), float(best.x[1])
    M2 = float(best.x[2]) if fit_M2 else M2_fixed
    zR = math.pi * w0 * w0 / (M2 * wavelength)
    if span < 0.5 * zR:
        warnings.append(f"Measured z-range ({span * 1e3:.1f} mm) is small compared with the fitted Rayleigh range "
                        f"({zR * 1e3:.0f} mm): waist position and size are weakly constrained.")
    if ndof > 0 and chi2 / ndof > 4:
        warnings.append(f"chi²/ndof = {chi2 / ndof:.1f}: scatter exceeds the quoted uncertainties.")
    return CausticFit(w0, z0, M2, zR, wavelength, cov, names, chi2, ndof, bool(best.success), str(best.message),
                      not fit_M2, errs, warnings)


def sample_q_uncertainty(fit: CausticFit, n: int = 1000, seed: int = 1) -> np.ndarray:
    """Monte-Carlo samples (w0, z0, M2) from the fit covariance (for tolerance analysis)."""
    rng = np.random.default_rng(seed)
    mean = [fit.w0, fit.z0] + ([fit.M2] if not fit.fixed_M2 else [])
    cov = np.nan_to_num(fit.cov)
    smp = rng.multivariate_normal(mean, cov, size=n)
    if fit.fixed_M2:
        smp = np.column_stack([smp, np.full(n, fit.M2)])
    smp[:, 0] = np.abs(smp[:, 0])
    smp[:, 2] = np.maximum(smp[:, 2], 1.0)
    return smp
