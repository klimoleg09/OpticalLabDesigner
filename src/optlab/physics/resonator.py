"""Optical resonator analysis based on the round-trip ABCD matrix.

A resonator is an ordered list of elements traversed during one round trip,
starting at a *reference plane*.  The eigenmode satisfies the self-consistency
condition ``qh = (A qh + B) / (C qh + D)``; the physical solution is the one
with ``Im(1/qh) < 0`` (finite beam radius), see PHYSICS.md section 4::

    1/qh = (D - A) / (2 B) - i sqrt(1 - m^2) / |B|,     m = (A + D) / 2

Stability requires ``|m| < 1`` (``|m| == 1`` is marginal and has no finite
Gaussian eigenmode).  For a linear two-mirror cavity ``m = 2 g1 g2 - 1``.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Sequence

import numpy as np

from . import abcd
from .gaussian import R_of, w_of, waist_of
from ..units import C_LIGHT


@dataclass
class Element:
    """One element of a round trip.

    kind: 'space' (d, n), 'mirror' (R, theta, n = index of the medium it reflects in),
          'interface' (n1, n2, R, theta),
          'lens' (f, theta)
    """

    kind: str
    d: float = 0.0
    n: float = 1.0
    R: float = math.inf
    theta: float = 0.0
    n1: float = 1.0
    n2: float = 1.0
    f: float = math.inf
    reflectivity: float | None = None  # only meaningful for mirrors
    label: str = ""

    def matrix(self, plane: str) -> np.ndarray:
        if self.kind == "space":
            return abcd.free_space(self.d, self.n)
        if self.kind == "mirror":
            return abcd.mirror(self.R, self.theta, plane, self.n)  # n = medium in front of the mirror
        if self.kind == "interface":
            return abcd.interface(self.n1, self.n2, self.R, self.theta, plane)
        if self.kind == "lens":
            return abcd.thin_lens_tilted(self.f, self.theta, plane)
        raise ValueError(f"unknown element kind {self.kind!r}")


class UnstableResonatorError(ValueError):
    pass


@dataclass
class Resonator:
    elements: list[Element]
    wavelength: float
    name: str = "resonator"
    extra_roundtrip_loss: float = 0.0  # fractional power loss per round trip besides mirror transmission
    n_ref: float = 1.0                 # refractive index at the reference plane
    notes: list[str] = field(default_factory=list)

    # ---------- matrices / stability ----------
    def roundtrip(self, plane: str = "t") -> np.ndarray:
        return abcd.chain(*(e.matrix(plane) for e in self.elements))

    def m(self, plane: str = "t") -> float:
        M = self.roundtrip(plane)
        return 0.5 * (M[0, 0] + M[1, 1])

    def is_stable(self, plane: str | None = None, tol: float = 1e-12) -> bool:
        planes = ("t", "s") if plane is None else (plane,)
        return all(abs(self.m(p)) < 1.0 - tol for p in planes)

    # ---------- eigenmode ----------
    def eigen_qh(self, plane: str = "t") -> complex:
        M = self.roundtrip(plane)
        A, B, C, D = M[0, 0], M[0, 1], M[1, 0], M[1, 1]
        m = 0.5 * (A + D)
        if not abs(m) < 1.0:
            raise UnstableResonatorError(f"{self.name}: unstable in plane {plane} (|m| = {abs(m):.6f} >= 1)")
        if abs(B) < 1e-300:
            raise UnstableResonatorError(f"{self.name}: degenerate round trip (B = 0)")
        inv = (D - A) / (2.0 * B) - 1j * math.sqrt(1.0 - m * m) / abs(B)
        return 1.0 / inv

    def gouy_roundtrip(self, plane: str = "t") -> float:
        """Round-trip Gouy phase in [0, 2 pi): cos = m, sign(sin) = sign(B)."""
        M = self.roundtrip(plane)
        m = 0.5 * (M[0, 0] + M[1, 1])
        if not abs(m) < 1.0:
            return math.nan
        s = math.copysign(math.sqrt(1.0 - m * m), M[0, 1])
        return math.atan2(s, m) % (2.0 * math.pi)

    # ---------- longitudinal quantities ----------
    def optical_roundtrip_length(self) -> float:
        return sum(e.d * e.n for e in self.elements if e.kind == "space")

    def geometric_roundtrip_length(self) -> float:
        return sum(e.d for e in self.elements if e.kind == "space")

    def fsr(self) -> float:
        return C_LIGHT / self.optical_roundtrip_length()

    def mirror_reflectivities(self) -> list[float]:
        return [e.reflectivity for e in self.elements if e.kind == "mirror" and e.reflectivity is not None]

    def finesse(self) -> float | None:
        """Finesse from entered mirror reflectivities and extra round-trip loss.

        Assumes all mirrors carry an entered reflectivity; returns ``None``
        otherwise (no silent defaults).  ``F = pi rho^(1/2) / (1 - rho)`` with
        ``rho = sqrt(prod(R_i) (1 - loss))`` the round-trip amplitude factor.
        """
        mirrors = [e for e in self.elements if e.kind == "mirror"]
        if not mirrors or any(e.reflectivity is None for e in mirrors):
            return None
        prod = 1.0
        for e in mirrors:
            prod *= float(e.reflectivity)
        prod *= (1.0 - self.extra_roundtrip_loss)
        rho = math.sqrt(max(prod, 0.0))
        if rho >= 1.0:
            return math.inf
        return math.pi * math.sqrt(rho) / (1.0 - rho)

    def linewidth(self) -> float | None:
        F = self.finesse()
        if F is None or F == 0:
            return None
        return self.fsr() / F

    def transverse_mode_spacing(self, plane: str = "t") -> float:
        """Frequency spacing between TEM_{m,n} families (per unit of m in this plane)."""
        return self.fsr() * self.gouy_roundtrip(plane) / (2.0 * math.pi)

    # ---------- field tracking ----------
    def track(self, dz: float = 2e-4, plane: str = "t") -> dict:
        """Sample the eigenmode along one round trip (unfolded coordinate)."""
        q = self.eigen_qh(plane)
        s_list: list[float] = []
        q_list: list[complex] = []
        n_list: list[float] = []
        marks: list[tuple[float, str, complex]] = [(0.0, "reference", q)]
        s0 = 0.0
        n = self.n_ref
        for e in self.elements:
            if e.kind == "space":
                steps = max(2, int(math.ceil(e.d / dz)))
                for k in range(steps + 1):
                    s = e.d * k / steps
                    s_list.append(s0 + s)
                    q_list.append(q + s / e.n)
                    n_list.append(e.n)
                q = q + e.d / e.n
                n = e.n
                s0 += e.d
            else:
                marks.append((s0, e.label or e.kind, q))
                q = abcd.q_transform(q, e.matrix(plane))
                if e.kind == "interface":
                    n = e.n2
        s_arr = np.array(s_list)
        q_arr = np.array(q_list)
        n_arr = np.array(n_list)
        return {"s": s_arr, "q": q_arr, "n": n_arr, "w": w_of(q_arr, self.wavelength), "marks": marks}

    def summary(self) -> dict:
        out: dict = {"name": self.name, "wavelength": self.wavelength,
                     "L_rt_geom": self.geometric_roundtrip_length(),
                     "L_rt_opt": self.optical_roundtrip_length(),
                     "FSR": self.fsr()}
        for p in ("t", "s"):
            M = self.roundtrip(p)
            d: dict = {"M": M.tolist(), "m": 0.5 * (M[0, 0] + M[1, 1]), "stable": self.is_stable(p)}
            if d["stable"]:
                q = self.eigen_qh(p)
                w0, zw = waist_of(q, self.wavelength, self.n_ref)
                d.update({"qh": q, "w_ref": float(w_of(q, self.wavelength)), "R_ref": R_of(q, self.n_ref),
                          "w0": w0, "waist_from_ref": zw, "zR": self.n_ref * q.imag,
                          "gouy_rt": self.gouy_roundtrip(p),
                          "tms": self.transverse_mode_spacing(p)})
            out[p] = d
        F = self.finesse()
        out["finesse"] = F
        out["linewidth"] = self.linewidth()
        return out


# --------------------------------------------------------------------------
# factories
# --------------------------------------------------------------------------

def linear_cavity(L: float, R1: float, R2: float, wavelength: float, n: float = 1.0,
                  refl1: float | None = None, refl2: float | None = None,
                  extra_loss: float = 0.0, name: str = "linear cavity") -> Resonator:
    """Two-mirror Fabry-Perot.  Reference plane: HR surface of mirror 1, beam
    travelling towards mirror 2 (the plane where an input beam must match)."""
    els = [
        Element("space", d=L, n=n, label="M1->M2"),
        Element("mirror", R=R2, n=n, reflectivity=refl2, label="M2"),
        Element("space", d=L, n=n, label="M2->M1"),
        Element("mirror", R=R1, n=n, reflectivity=refl1, label="M1"),
    ]
    return Resonator(els, wavelength, name, extra_loss, n_ref=n)


def ring_cavity(lengths: Sequence[float], radii: Sequence[float], aoi: Sequence[float], wavelength: float,
                reflectivities: Sequence[float | None] | None = None, extra_loss: float = 0.0,
                name: str = "ring cavity") -> Resonator:
    """General planar ring (triangle, bow-tie ...).

    ``lengths[i]`` is the distance from mirror i to mirror i+1, ``radii[i]`` and
    ``aoi[i]`` refer to mirror i+1 (the mirror at the end of segment i), so that
    the reference plane lies just after mirror 0 (= the last mirror in the list).
    """
    if not (len(lengths) == len(radii) == len(aoi)):
        raise ValueError("lengths, radii and aoi must have equal length")
    refl = list(reflectivities) if reflectivities is not None else [None] * len(lengths)
    els: list[Element] = []
    for i, (d, R, th, rf) in enumerate(zip(lengths, radii, aoi, refl)):
        els.append(Element("space", d=d, label=f"seg{i}"))
        els.append(Element("mirror", R=R, theta=th, reflectivity=rf, label=f"M{(i + 1) % len(lengths)}"))
    return Resonator(els, wavelength, name, extra_loss)


def folded_cavity(d_in: float, d_curved: float, d_end: float, R_curved: float, fold_aoi: float, wavelength: float,
                  crystal_length: float = 0.0, crystal_n: float = 1.0, refl_in: float | None = None,
                  refl_curved: float | None = None, refl_end: float | None = None, extra_loss: float = 0.0,
                  name: str = "folded cavity") -> Resonator:
    """Folded standing-wave cavity with four mirrors (X- or Z-folded, e.g. an OPO):
    flat input coupler IC -> curved M1 -> [crystal centred between M1 and M2] ->
    curved M2 -> flat end mirror E, and back.  ``fold_aoi`` (rad) is the angle of
    incidence on M1 and M2 (tangential R cos θ, sagittal R / cos θ).

    Reference plane: HR surface of IC, beam travelling towards M1 (where an
    input beam must match).  The crystal is a slab of index ``crystal_n`` at
    normal incidence (reduced distance L/n); the fold mirrors are passed twice
    per round trip, so their reflectivity enters the finesse twice.  The
    element labelled ``"E"`` is the end mirror (see :func:`folded_output_q`).
    """
    if crystal_length < 0 or crystal_length >= d_curved:
        raise ValueError("crystal length must lie between 0 and the curved-mirror separation")
    a = 0.5 * (d_curved - crystal_length)
    inner = [Element("space", d=a, label="M1->crystal")]
    if crystal_length > 0:
        inner.append(Element("space", d=crystal_length, n=crystal_n, label="crystal"))
    inner.append(Element("space", d=a, label="crystal->M2"))
    els: list[Element] = [Element("space", d=d_in, label="IC->M1"),
                          Element("mirror", R=R_curved, theta=fold_aoi, reflectivity=refl_curved, label="M1")]
    els += inner
    els += [Element("mirror", R=R_curved, theta=fold_aoi, reflectivity=refl_curved, label="M2"),
            Element("space", d=d_end, label="M2->E"),
            Element("mirror", R=math.inf, reflectivity=refl_end, label="E"),
            Element("space", d=d_end, label="E->M2"),
            Element("mirror", R=R_curved, theta=fold_aoi, reflectivity=refl_curved, label="M2")]
    els += [Element(e.kind, d=e.d, n=e.n, label=e.label) for e in reversed(inner)]
    els += [Element("mirror", R=R_curved, theta=fold_aoi, reflectivity=refl_curved, label="M1"),
            Element("space", d=d_in, label="M1->IC"),
            Element("mirror", R=math.inf, reflectivity=refl_in, label="IC")]
    return Resonator(els, wavelength, name, extra_loss)


def folded_output_q(reso: Resonator, plane: str = "t", label: str = "E") -> complex:
    """Eigenmode q arriving at the mirror labelled ``label`` (the end mirror of
    :func:`folded_cavity`).  A thin flat output coupler passes it unchanged, so
    this is also the q of the transmitted output beam at the mirror plane."""
    q = reso.eigen_qh(plane)
    for e in reso.elements:
        if e.kind == "mirror" and e.label == label:
            return q
        q = abcd.q_transform(q, e.matrix(plane))
    raise ValueError(f"no mirror labelled {label!r}")


def bowtie_cavity(L_short: float, L_long: float, R_curved: float, fold_aoi: float, wavelength: float,
                  reflectivities: Sequence[float | None] | None = None, extra_loss: float = 0.0,
                  name: str = "bow-tie cavity") -> Resonator:
    """Symmetric bow-tie: two curved mirrors separated by ``L_short`` (waist
    between them), the return path through two flat mirrors has total length
    ``L_long`` split into three equal-ish parts (flat->flat = L_long/3).
    Reference plane: just after the input (flat) coupler M0.
    Mirror order: M0 (flat, input) -> M1 (curved) -> M2 (curved) -> M3 (flat) -> M0.
    """
    a = L_long / 3.0
    lengths = [a, L_short, a, a]
    radii = [R_curved, R_curved, math.inf, math.inf]
    aoi = [fold_aoi] * 4
    return ring_cavity(lengths, radii, aoi, wavelength, reflectivities, extra_loss, name)


def package_style_resonator(wavelength: float, distances: Sequence[float], radii: Sequence[float],
                            theta_deg: Sequence[float] | None = None, name: str = "resonator") -> Resonator:
    """Re-express the reference package's ``Resonator`` input convention
    (``radii[0]`` belongs to the reference mirror and is applied last).
    Note: the package ignores its ``nc`` index list in the round trip, so does
    this adapter (see PHYSICS.md 'Reference package notes')."""
    d = list(distances)
    R = list(radii[1:]) + [radii[0]]
    th = [0.0] * len(d) if theta_deg is None else list(theta_deg[1:]) + [theta_deg[0]]
    els: list[Element] = []
    for j in range(len(d)):
        els.append(Element("space", d=d[j]))
        els.append(Element("mirror", R=R[j], theta=math.radians(th[j])))
    return Resonator(els, wavelength, name)


def analytic_two_mirror(L: float, R1: float, R2: float, wavelength: float) -> dict:
    """Standard closed-form results for an empty two-mirror cavity (Siegman/Kogelnik)."""
    g1 = 1.0 - (0.0 if math.isinf(R1) else L / R1)
    g2 = 1.0 - (0.0 if math.isinf(R2) else L / R2)
    gg = g1 * g2
    out = {"g1": g1, "g2": g2, "stable": 0.0 < gg < 1.0}
    if not out["stable"]:
        return out
    lam = wavelength
    den = g1 + g2 - 2.0 * gg
    out["w0"] = math.sqrt(lam * L / math.pi * math.sqrt(gg * (1.0 - gg) / den ** 2))
    out["w1"] = math.sqrt(lam * L / math.pi * math.sqrt(g2 / (g1 * (1.0 - gg))))
    out["w2"] = math.sqrt(lam * L / math.pi * math.sqrt(g1 / (g2 * (1.0 - gg))))
    out["z1"] = L * g2 * (1.0 - g1) / den  # waist distance from mirror 1 towards mirror 2
    sgn = 1.0 if g1 > 0 else -1.0
    out["gouy_oneway"] = math.acos(sgn * math.sqrt(gg))
    out["FSR"] = C_LIGHT / (2.0 * L)
    out["tms"] = out["FSR"] * out["gouy_oneway"] / math.pi
    return out
