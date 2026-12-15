"""Physical optical elements used by the 2-D ray tracer.

Every element owns one or more *surfaces* (line segments or circular arcs in
world coordinates, metres) and an ``interact`` method that maps an incident
ray to outgoing rays.  Each outgoing ray carries the tangential/sagittal ABCD
matrices that transform the Gaussian ``qh`` across this interaction, so the
Gaussian engine never needs to know element internals.

All elements are built by ``optlab.model.components`` from the scene model;
the GUI never touches this module.
"""
from __future__ import annotations

import cmath
import math
from dataclasses import dataclass, field
from typing import Callable

import numpy as np
from scipy.integrate import quad

from . import abcd
from .geometry import Vec, add, dot, mul, reflect, rot90, sub, unit

I2 = np.eye(2)


# ---------------------------------------------------------------------------
# rays, hits, outputs
# ---------------------------------------------------------------------------

@dataclass
class RayState:
    p: Vec
    d: Vec
    n: float
    power: float
    wavelength: float
    jones: tuple[complex, complex] = (1.0 + 0j, 0j)  # (E_H in-plane, E_V vertical), normalised


@dataclass
class Surface:
    kind: str                 # 'seg' | 'arc'
    element: "Element"
    a: Vec = (0.0, 0.0)       # seg start
    b: Vec = (0.0, 0.0)       # seg end
    c: Vec = (0.0, 0.0)       # arc centre
    r: float = 0.0            # arc radius
    phi0: float = 0.0         # arc start angle (ccw sweep to phi1)
    phi1: float = 0.0
    outward: Vec | None = None  # seg: outward normal for solids
    arc_sign: float = 1.0       # arc: +1 outward normal = radial outward, -1 = radial inward
    tag: str = ""
    uid: int = -1
    # solids made of several glasses (cemented doublets): index on the inner side
    # (against the outward normal) and on the outer side; None = solid default / ambient
    n_in: Callable[[float], float] | None = None
    n_out: Callable[[float], float] | None = None

    def normal_at(self, p: Vec) -> Vec:
        if self.kind == "seg":
            if self.outward is not None:
                return self.outward
            return unit(rot90(sub(self.b, self.a)))
        rad = unit(sub(p, self.c))
        return mul(rad, self.arc_sign)


@dataclass
class Hit:
    t: float
    point: Vec
    surface: Surface


@dataclass
class Out:
    d: Vec
    power: float
    kind: str                       # 'transmit' 'reflect' 'refract' 'diffract' 'tir'
    Mt: np.ndarray = field(default_factory=lambda: I2)
    Ms: np.ndarray = field(default_factory=lambda: I2)
    n: float | None = None          # new medium index (None = unchanged)
    jones: tuple[complex, complex] | None = None
    note: str = ""


@dataclass
class Interaction:
    outs: list[Out]
    event: str                      # 'transmit','reflect','split','absorb','block','refract',...
    theta: float = 0.0              # angle of incidence w.r.t. local normal/axis [rad]
    h: float = 0.0                  # hit coordinate along the element tangent [m]
    info: dict = field(default_factory=dict)


def _norm_jones(j: tuple[complex, complex]) -> tuple[tuple[complex, complex], float]:
    p = abs(j[0]) ** 2 + abs(j[1]) ** 2
    if p <= 0:
        return (1 + 0j, 0j), 0.0
    s = math.sqrt(p)
    return (j[0] / s, j[1] / s), p


def _rot(phi: float) -> np.ndarray:
    c, s = math.cos(phi), math.sin(phi)
    return np.array([[c, s], [-s, c]], dtype=complex)


def jones_retarder(gamma: float, fast_axis: float) -> np.ndarray:
    """Retarder with retardance ``gamma`` and fast axis at ``fast_axis`` from H."""
    return _rot(-fast_axis) @ np.diag([1.0, cmath.exp(1j * gamma)]) @ _rot(fast_axis)


def jones_polarizer(axis: float) -> np.ndarray:
    return _rot(-axis) @ np.diag([1.0, 0.0]).astype(complex) @ _rot(axis)


def jones_rotator(beta: float) -> np.ndarray:
    c, s = math.cos(beta), math.sin(beta)
    return np.array([[c, -s], [s, c]], dtype=complex)


def apply_jones(J: np.ndarray, j: tuple[complex, complex]) -> tuple[tuple[complex, complex], float]:
    v = J @ np.array(j, dtype=complex)
    return _norm_jones((complex(v[0]), complex(v[1])))


# ---------------------------------------------------------------------------
# base element
# ---------------------------------------------------------------------------

class Element:
    """Base class.  ``center``: optical reference point, ``axis``: unit local +x."""

    role: str = ""

    def __init__(self, comp_id: str, center: Vec, axis: Vec, aperture: float, label: str = ""):
        self.comp_id = comp_id
        self.center = center
        self.axis = unit(axis)
        self.tangent = rot90(self.axis)
        self.aperture = aperture
        self.label = label
        self.surfaces: list[Surface] = []
        self.cavity_id: str | None = None

    # thin elements: one segment across the aperture
    def _thin_surface(self, extent: float | None = None, tag: str = "main") -> None:
        half = 0.5 * (extent if extent is not None else self.aperture)
        a = add(self.center, mul(self.tangent, -half))
        b = add(self.center, mul(self.tangent, half))
        self.surfaces.append(Surface("seg", self, a=a, b=b, tag=tag))

    def h_of(self, p: Vec) -> float:
        return dot(sub(p, self.center), self.tangent)

    def interact(self, ray: RayState, hit: Hit) -> Interaction:  # pragma: no cover - abstract
        raise NotImplementedError

    # optional Gaussian-specific info (clipping etc.)
    def gaussian_note(self, w_t: float, ray: RayState, hit: Hit) -> dict:
        return {}


# ---------------------------------------------------------------------------
# concrete elements
# ---------------------------------------------------------------------------

class ThinLens(Element):
    """Ideal (paraxial-perfect) thin lens.  ``f_t``: in-plane power,
    ``f_s``: out-of-plane power (equal for spherical lenses, inf for a
    cylindrical lens oriented the other way)."""

    def __init__(self, comp_id, center, axis, aperture, f_t, f_s, transmission=1.0, label=""):
        super().__init__(comp_id, center, axis, aperture, label)
        self.f_t = f_t
        self.f_s = f_s
        self.T = transmission
        self._thin_surface()

    def interact(self, ray, hit):
        da = dot(ray.d, self.axis)
        h = self.h_of(hit.point)
        if abs(da) < 1e-9:
            return Interaction([Out(ray.d, ray.power, "transmit")], "transmit", math.pi / 2, h)
        ax = self.axis if da > 0 else mul(self.axis, -1.0)
        theta = math.acos(min(1.0, abs(da)))
        t = self.tangent
        u = dot(ray.d, t) / abs(da)
        hh = dot(sub(hit.point, self.center), t)
        # Effective focal lengths at this incidence angle (Coddington thin-lens
        # limit, nominal glass index; see abcd.tilted_lens_focals).
        ft_eff, _ = abcd.tilted_lens_focals(self.f_t, theta)
        _, fs_eff = abcd.tilted_lens_focals(self.f_s, theta)
        if not math.isinf(self.f_t):
            # tan-space mapping u' = u - g*hh/f.  For a bundle around a ray at
            # angle theta this gives an in-plane focal length f/(g cos theta);
            # g is chosen so it equals ft_eff, keeping rays and the Gaussian
            # matrix consistent.  At normal incidence g = 1 (perfect imaging).
            g = self.f_t / (ft_eff * math.cos(theta))
            u = u - g * hh / self.f_t
        d_new = unit(add(ax, mul(t, u)))
        Mt = abcd.thin_lens(ft_eff)
        Ms = abcd.thin_lens(fs_eff)
        return Interaction([Out(d_new, ray.power * self.T, "transmit", Mt, Ms)], "transmit", theta, h)


class Mirror(Element):
    """Plane or spherical mirror / beam splitter / dichroic (thin).

    The reflecting (front) side faces ``+axis``.  ``R > 0`` concave seen from
    the front.  ``refl(wavelength, jones) -> (R_h, R_v)`` returns power
    reflectivities, ``trans`` likewise; residual = absorption.
    """

    def __init__(self, comp_id, center, axis, aperture, R=math.inf,
                 refl: Callable[[float], tuple[float, float]] | None = None,
                 trans: Callable[[float], tuple[float, float]] | None = None,
                 label="", polarizing=False):
        super().__init__(comp_id, center, axis, aperture, label)
        self.R = R
        self.refl = refl or (lambda wl: (1.0, 1.0))
        self.trans = trans or (lambda wl: (0.0, 0.0))
        self.polarizing = polarizing
        if math.isinf(R) or abs(R) < 0.5 * aperture:
            self._thin_surface()
            self.R_geom = math.inf
        else:
            self.R_geom = R
            r = abs(R)
            half = math.asin(min(1.0, 0.5 * aperture / r))
            if R > 0:   # concave: centre in front
                c = add(center, mul(self.axis, r))
                base = math.atan2(-self.axis[1], -self.axis[0])
            else:       # convex: centre behind
                c = add(center, mul(self.axis, -r))
                base = math.atan2(self.axis[1], self.axis[0])
            self.surfaces.append(Surface("arc", self, c=c, r=r, phi0=base - half, phi1=base + half, tag="main"))

    def interact(self, ray, hit):
        s = hit.surface
        n_loc = s.normal_at(hit.point) if s.kind == "arc" else self.axis
        cos_i = abs(dot(ray.d, n_loc))
        theta = math.acos(min(1.0, cos_i))
        h = self.h_of(hit.point)
        from_front = dot(ray.d, self.axis) < 0
        R_seen = self.R if from_front else -self.R
        Rh, Rv = self.refl(ray.wavelength)
        Th, Tv = self.trans(ray.wavelength)
        eh, ev = ray.jones
        ph, pv = abs(eh) ** 2, abs(ev) ** 2
        outs: list[Out] = []
        pr = ph * Rh + pv * Rv
        pt = ph * Th + pv * Tv
        if pr > 0:
            jr, _ = _norm_jones((eh * math.sqrt(Rh), ev * math.sqrt(Rv)))
            d_r = unit(reflect(ray.d, n_loc))
            outs.append(Out(d_r, ray.power * pr, "reflect",
                            abcd.mirror(R_seen, theta, "t", ray.n), abcd.mirror(R_seen, theta, "s", ray.n),
                            jones=jr))
        if pt > 0:
            jt, _ = _norm_jones((eh * math.sqrt(Th), ev * math.sqrt(Tv)))
            outs.append(Out(ray.d, ray.power * pt, "transmit", jones=jt,
                            note="thin substrate: refraction/lens effect of substrate neglected"))
        ev_kind = "split" if len(outs) == 2 else (outs[0].kind if outs else "absorb")
        return Interaction(outs, ev_kind, theta, h, {"from_front": from_front})


class Stop(Element):
    """Aperture / iris / pinhole / slit / knife edge / detector / beam dump.

    mode: 'aperture' (pass |h| <= clear/2), 'block' (absorb everything),
    'knife' (block h > edge), 'detector' (absorb & record).
    """

    def __init__(self, comp_id, center, axis, outer, mode, clear=0.0, edge=0.0, circular=True, label="",
                 transmission=1.0):
        super().__init__(comp_id, center, axis, outer, label)
        self.mode = mode
        self.clear = clear
        self.edge = edge
        self.circular = circular
        self.T = transmission
        self._thin_surface()

    def interact(self, ray, hit):
        h = self.h_of(hit.point)
        theta = math.acos(min(1.0, abs(dot(ray.d, self.axis))))
        if self.mode == "aperture":
            if self.clear > 0 and abs(h) <= 0.5 * self.clear:
                return Interaction([Out(ray.d, ray.power * self.T, "transmit")], "transmit", theta, h)
            return Interaction([], "block", theta, h)
        if self.mode == "knife":
            if h <= self.edge:
                return Interaction([Out(ray.d, ray.power, "transmit")], "transmit", theta, h)
            return Interaction([], "block", theta, h)
        if self.mode == "detector":
            return Interaction([], "detect", theta, h, {"power": ray.power})
        return Interaction([], "absorb", theta, h)

    def gaussian_note(self, w_t, ray, hit, w_s=None):
        h = self.h_of(hit.point)
        if self.mode == "aperture" and w_t > 0:
            a = 0.5 * max(0.0, min(self.clear, self.aperture))
            cosine = abs(dot(ray.d, self.axis))
            if a == 0 or cosine < 1e-12:
                return {"clip_transmission": 0.0, "clip_model": "closed or grazing aperture"}
            sigma = 0.5 * w_t / cosine
            low, high = (-a - h) / sigma, (a - h) / sigma
            if self.circular:
                sagittal = w_t if w_s is None else w_s
                if h == 0 and math.isclose(2 * sigma, sagittal, rel_tol=1e-12):
                    fraction = -math.expm1(-0.5 * (a / sigma)**2)
                else:
                    # Integrate the Gaussian over the circle in the aperture plane.
                    def density(u):
                        lateral = h + sigma * u
                        half_height = math.sqrt(max(0.0, (a - lateral) * (a + lateral)))
                        vertical = math.erf(math.sqrt(2.0) * half_height / sagittal)
                        return math.exp(-0.5 * u * u) / math.sqrt(2.0 * math.pi) * vertical

                    lo, hi = max(-10.0, low), min(10.0, high)
                    fraction = quad(density, lo, hi, epsabs=1e-9)[0] if hi > lo else 0.0
                model = "circular aperture"
            else:
                # Use the same tail on either side to avoid cancellation through narrow slits.
                if high < 0:
                    low, high = -high, -low
                fraction = 0.5 * (math.erfc(low / math.sqrt(2.0)) - math.erfc(high / math.sqrt(2.0)))
                model = "slit (open in sagittal plane)"
            return {"clip_transmission": min(1.0, max(0.0, fraction)), "clip_model": model}
        if self.mode == "knife" and w_t > 0:
            T = 0.5 * math.erfc(math.sqrt(2) * (h - self.edge) / w_t)
            return {"clip_transmission": T, "clip_model": "knife edge (in-plane)"}
        return {}


class Transparent(Element):
    """Thin transparent element with optional Jones matrix and transmission:
    window approximation, ND/optical filter, EOM, waveplates, polarisers,
    Faraday rotator, isolator."""

    def __init__(self, comp_id, center, axis, aperture, transmission: Callable[[float], float] | float = 1.0,
                 jones: Callable[[RayState, float], np.ndarray] | None = None, label="",
                 one_way: bool = False, reverse_transmission: float = 0.0):
        super().__init__(comp_id, center, axis, aperture, label)
        self.T = transmission
        self.jones = jones
        self.one_way = one_way
        self.reverse_T = reverse_transmission
        self._thin_surface()

    def interact(self, ray, hit):
        da = dot(ray.d, self.axis)
        h = self.h_of(hit.point)
        theta = math.acos(min(1.0, abs(da)))
        T = self.T(ray.wavelength) if callable(self.T) else float(self.T)
        if self.one_way and da < 0:
            T = self.reverse_T
        jout = ray.jones
        if self.jones is not None:
            J = self.jones(ray, 1.0 if da >= 0 else -1.0)
            jout, frac = apply_jones(J, ray.jones)
            T *= frac
        if T <= 0:
            return Interaction([], "block", theta, h)
        return Interaction([Out(ray.d, ray.power * T, "transmit", jones=jout)], "transmit", theta, h)


class Grating(Element):
    """Plane diffraction grating (reflective or transmissive), grating equation
    ``d_t' = d_t + m lambda G`` for the direction component along the grooves'
    normal in the plane.  Only diffraction *directions* and user-entered order
    efficiencies are modelled (no rigorous efficiency calculation)."""

    def __init__(self, comp_id, center, axis, aperture, grooves_per_m, orders: list[tuple[int, float]],
                 reflective=True, label="", role="grating"):
        super().__init__(comp_id, center, axis, aperture, label)
        self.G = grooves_per_m
        self.orders = orders
        self.reflective = reflective
        self.role = role
        self._thin_surface()

    def interact(self, ray, hit):
        da = dot(ray.d, self.axis)
        dt = dot(ray.d, self.tangent)
        h = self.h_of(hit.point)
        theta_i = math.acos(min(1.0, abs(da)))
        outs = []
        for m, eff in self.orders:
            if eff <= 0:
                continue
            dt2 = dt + m * ray.wavelength * self.G
            if abs(dt2) >= 1.0:
                continue  # evanescent order
            dn = math.sqrt(1.0 - dt2 * dt2)
            sgn = 1.0 if da > 0 else -1.0
            nsign = -sgn if self.reflective else sgn
            d_new = add(mul(self.axis, nsign * dn), mul(self.tangent, dt2))
            c_in, c_out = abs(da), dn
            Mt = abcd.tilted_anamorphic(c_in, c_out, "t")
            outs.append(Out(d_new, ray.power * eff, "diffract", Mt, I2.copy(), note=f"order {m:+d}"))
        return Interaction(outs, "diffract" if outs else "absorb", theta_i, h)


class RefractiveSolid(Element):
    """Homogeneous refracting body bounded by segments and arcs (prisms,
    windows, thick lenses, crystals).  ``n_of(wavelength)`` gives the index.
    ``fresnel``: if True, Fresnel reflections are split off (s/p via Jones);
    otherwise surfaces are treated as ideally AR coated (TIR still occurs)."""

    def __init__(self, comp_id, center, axis, aperture, n_of: Callable[[float], float], fresnel=False, label="",
                 ambient: float = 1.0):
        super().__init__(comp_id, center, axis, aperture, label)
        self.n_of = n_of
        self.fresnel = fresnel
        self.ambient = ambient

    def add_segment(self, a: Vec, b: Vec, tag=""):
        """Polygon edges must be given counter-clockwise (outward normal = right normal)."""
        e = sub(b, a)
        out = unit((e[1], -e[0]))
        self.surfaces.append(Surface("seg", self, a=a, b=b, outward=out, tag=tag))

    def add_arc(self, c: Vec, r: float, phi0: float, phi1: float, convex: bool, tag=""):
        self.surfaces.append(Surface("arc", self, c=c, r=r, phi0=phi0, phi1=phi1,
                                     arc_sign=1.0 if convex else -1.0, tag=tag))

    def interact(self, ray, hit):
        s = hit.surface
        N = s.normal_at(hit.point)  # outward
        dn = dot(ray.d, N)
        entering = dn < 0
        n1 = ray.n
        if entering:
            n2 = (s.n_in or self.n_of)(ray.wavelength)
        else:
            n2 = s.n_out(ray.wavelength) if s.n_out is not None else self.ambient
        Np = N if entering else mul(N, -1.0)  # against the ray
        cos_i = -dot(ray.d, Np)
        cos_i = max(-1.0, min(1.0, cos_i))
        theta1 = math.acos(cos_i)
        eta = n1 / n2
        k = 1.0 - eta * eta * (1.0 - cos_i * cos_i)
        h = self.h_of(hit.point)
        # radius sign for Gaussian matrices: R>0 if centre of curvature lies ahead
        if s.kind == "arc":
            R = s.r if dot(sub(s.c, hit.point), ray.d) > 0 else -s.r
        else:
            R = math.inf
        d_refl = unit(add(ray.d, mul(Np, 2.0 * cos_i)))
        if k < 0:
            # reflection: mirror convention (R>0 concave = centre on the incident
            # side = behind the ray) is the opposite of the refraction sign above
            return Interaction([Out(d_refl, ray.power, "tir", abcd.mirror(-R, theta1, "t", n1),
                                    abcd.mirror(-R, theta1, "s", n1))], "tir", theta1, h,
                               {"n1": n1, "n2": n2})
        cos_t = math.sqrt(k)
        d_t = unit(add(mul(ray.d, eta), mul(Np, eta * cos_i - cos_t)))
        Mt = abcd.interface(n1, n2, R, theta1, "t")
        Ms = abcd.interface(n1, n2, R, theta1, "s")
        outs: list[Out] = []
        if self.fresnel:
            rs = (n1 * cos_i - n2 * cos_t) / (n1 * cos_i + n2 * cos_t)
            rp = (n2 * cos_i - n1 * cos_t) / (n2 * cos_i + n1 * cos_t)
            eh, ev = ray.jones  # H (in-plane) = p, V = s
            Rp, Rs = rp * rp, rs * rs
            pr = abs(eh) ** 2 * Rp + abs(ev) ** 2 * Rs
            pt = 1.0 - pr
            jt, _ = _norm_jones((eh * math.sqrt(1 - Rp), ev * math.sqrt(1 - Rs)))
            jr, _ = _norm_jones((eh * rp, ev * rs))
            outs.append(Out(d_t, ray.power * pt, "refract", Mt, Ms, n=n2, jones=jt))
            if pr > 0:
                # surface reflection: concave as seen by the incident ray means the
                # centre lies behind the hit point (R < 0 in the refraction sign) -> -R
                outs.append(Out(d_refl, ray.power * pr, "reflect", abcd.mirror(-R, theta1, "t", n1),
                                abcd.mirror(-R, theta1, "s", n1), jones=jr, note="Fresnel reflection"))
        else:
            outs.append(Out(d_t, ray.power, "refract", Mt, Ms, n=n2))
        return Interaction(outs, "refract", theta1, h, {"n1": n1, "n2": n2, "entering": entering})

    def contains(self, p: Vec) -> bool:  # pragma: no cover - used for diagnostics only
        return False


class Source:
    """A light source (not a surface).  Produces chief + optional auxiliary rays."""

    def __init__(self, comp_id: str, origin: Vec, direction: Vec, wavelength: float, power: float,
                 gaussian=None, jones=(1 + 0j, 0j), aux_rays: list[tuple[Vec, Vec]] | None = None,
                 label: str = "", kind: str = "laser"):
        self.comp_id = comp_id
        self.origin = origin
        self.direction = unit(direction)
        self.wavelength = wavelength
        self.power = power
        self.gaussian = gaussian  # GaussianSourceSpec or None
        self.jones = jones
        self.aux_rays = aux_rays or []
        self.label = label
        self.kind = kind
