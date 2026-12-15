"""The component library: all built-in component types and their physical builders.

Local frame of every component: origin = optical reference point, local +x =
optical axis (beam travels +x through transmissive optics; mirrors reflect
from their +x side; sources emit along +x from the output plane).
"""
from __future__ import annotations

import math

from ..physics import elements as E
from ..physics.gaussian import GaussianSourceSpec, qh_from_w_R, waist_of, w_of, R_of
from ..physics.geometry import Vec, add, angle_of, mul, rotate, sub, unit
from ..physics.materials import MATERIAL_NAMES, refractive_index
from .component import BuildOutput, Component, ComponentType, ParamDef, register

IN = 25.4e-3

# ---------------------------------------------------------------------------
# parameter shortcuts
# ---------------------------------------------------------------------------


def P_len(key, label, default, tip="", mn=0.0, mx=None, group="Optical", unit="mm"):
    return ParamDef(key, label, "length", default, mn, mx, tooltip=tip, group=group, unit_hint=unit)


def P_rad(key, label, default, tip=""):
    return ParamDef(key, label, "radius", default, tooltip=tip + " Enter 'inf' for a flat surface.", unit_hint="mm")


def P_f(key, label, default, tip=""):
    return ParamDef(key, label, "float", default, tooltip=tip)


def P_frac(key, label, default, tip=""):
    return ParamDef(key, label, "fraction", default, 0.0, 1.0, tooltip=tip)


def P_wl(key="wavelength", label="Wavelength", default=1064e-9, tip="Vacuum wavelength."):
    return ParamDef(key, label, "wavelength", default, 100e-9, 20e-6, tooltip=tip)


def P_ang(key, label, default, tip=""):
    return ParamDef(key, label, "angle", default, -360.0, 360.0, tooltip=tip)


def P_choice(key, label, default, choices, tip=""):
    return ParamDef(key, label, "choice", default, choices=choices, tooltip=tip)


def P_bool(key, label, default, tip=""):
    return ParamDef(key, label, "bool", default, tooltip=tip)


def P_int(key, label, default, mn=0, mx=1000, tip=""):
    return ParamDef(key, label, "int", default, mn, mx, tooltip=tip)


DIAM = lambda d=IN: P_len("diameter", "Diameter", d, "Mechanical diameter of the optic; also the default clear aperture.", 1e-4, 1.0, "Geometry")
CLEAR = lambda: ParamDef("clear_aperture", "Clear aperture", "length", 0.0, 0.0, 1.0, tooltip="0 = 90 % of the diameter.", group="Geometry", unit_hint="mm")
MAT = lambda d="N-BK7": P_choice("material", "Material", d, MATERIAL_NAMES, "Sellmeier dispersion model; 'Custom' uses the index below.")
NCUST = lambda d=1.5: P_f("n_custom", "Refractive index (custom)", d, "Used when material = Custom.")


def clear_ap(c: Component) -> float:
    ca = float(c.p("clear_aperture", 0.0) or 0.0)
    return ca if ca > 0 else 0.9 * float(c.p("diameter", IN))


def rect(w, h, cx=0.0, cy=0.0):
    return lambda p: (cx - 0.5 * w, cy - 0.5 * h, cx + 0.5 * w, cy + 0.5 * h)


def thin_fp(p, depth=6e-3):
    d = float(p.get("diameter", IN))
    return (-0.5 * depth, -0.5 * d, 0.5 * depth, 0.5 * d)


def W(c: Component, x: float, y: float) -> Vec:
    return c.to_world((x, y))


def waxis(c: Component, ang_local: float = 0.0) -> Vec:
    return rotate((1.0, 0.0), c.rad + ang_local)


# ---------------------------------------------------------------------------
# light sources
# ---------------------------------------------------------------------------

def _pol_jones(c: Component):
    a = math.radians(float(c.p("polarization", 0.0)))
    return (complex(math.cos(a)), complex(math.sin(a)))


def _aux_rays_gaussian(c: Component, spec: GaussianSourceSpec, n_rays: int):
    if n_rays <= 1:
        return []
    qh = spec.state().qt
    w = float(w_of(qh, spec.wavelength, spec.M2_t))
    R = R_of(qh)
    out = []
    o = c.to_world((0.0, 0.0))
    ax = waxis(c)
    tn = (-ax[1], ax[0])
    for k in range(n_rays):
        h = -w + 2.0 * w * k / (n_rays - 1)
        if abs(h) < 1e-15:
            continue
        slope = 0.0 if math.isinf(R) else h / R
        d = unit(add(ax, mul(tn, slope)))
        out.append((add(o, mul(tn, h)), d))
    return out


def build_gaussian_source(c: Component) -> BuildOutput:
    wl = float(c.p("wavelength"))
    astig = bool(c.p("astigmatic", False))
    w0 = float(c.p("w0"))
    zw = float(c.p("waist_pos"))
    M2 = float(c.p("M2", 1.0))
    spec = GaussianSourceSpec(wl, w0, float(c.p("w0_s")) if astig else w0, zw,
                              float(c.p("waist_pos_s")) if astig else zw, M2,
                              float(c.p("M2_s")) if astig else M2)
    out = BuildOutput()
    src = E.Source(c.id, c.to_world((0.0, 0.0)), waxis(c), wl, float(c.p("power", 1.0)), spec, _pol_jones(c),
                   _aux_rays_gaussian(c, spec, int(c.p("n_rays", 7))), c.name)
    out.sources.append(src)
    return out


def build_wR_source(c: Component) -> BuildOutput:
    wl = float(c.p("wavelength"))
    w = float(c.p("w"))
    R = float(c.p("R"))
    qh = qh_from_w_R(w, R, wl)
    w0, zw = waist_of(qh, wl)
    spec = GaussianSourceSpec(wl, w0, w0, zw, zw, 1.0, 1.0)
    out = BuildOutput()
    out.sources.append(E.Source(c.id, c.to_world((0.0, 0.0)), waxis(c), wl, float(c.p("power", 1.0)), spec,
                                _pol_jones(c), _aux_rays_gaussian(c, spec, int(c.p("n_rays", 7))), c.name))
    return out


def build_collimated(c: Component) -> BuildOutput:
    wl = float(c.p("wavelength"))
    w0 = 0.5 * float(c.p("beam_diameter"))
    spec = GaussianSourceSpec(wl, w0, w0, 0.0, 0.0)
    out = BuildOutput()
    out.sources.append(E.Source(c.id, c.to_world((0.0, 0.0)), waxis(c), wl, float(c.p("power", 1.0)), spec,
                                _pol_jones(c), _aux_rays_gaussian(c, spec, int(c.p("n_rays", 7))), c.name))
    return out


def build_diverging(c: Component) -> BuildOutput:
    wl = float(c.p("wavelength"))
    th = float(c.p("half_angle"))
    M2 = float(c.p("M2", 1.0))
    w0 = M2 * wl / (math.pi * th)
    spec = GaussianSourceSpec(wl, w0, w0, 0.0, 0.0, M2, M2)
    out = BuildOutput()
    rays = []
    n = int(c.p("n_rays", 7))
    o = c.to_world((0.0, 0.0))
    for k in range(n):
        if n > 1:
            a = -th + 2 * th * k / (n - 1)
            if abs(a) > 1e-12:
                rays.append((o, waxis(c, a)))
    out.sources.append(E.Source(c.id, o, waxis(c), wl, float(c.p("power", 1.0)), spec, _pol_jones(c), rays, c.name))
    return out


def build_point(c: Component) -> BuildOutput:
    wl = float(c.p("wavelength"))
    th = math.radians(float(c.p("fan_angle", 20.0)))
    n = int(c.p("n_rays", 9))
    o = c.to_world((0.0, 0.0))
    rays = []
    for k in range(n):
        if n > 1:
            a = -th + 2 * th * k / (n - 1)
            if abs(a) > 1e-12:
                rays.append((o, waxis(c, a)))
    out = BuildOutput()
    out.sources.append(E.Source(c.id, o, waxis(c), wl, float(c.p("power", 1.0)), None, _pol_jones(c), rays, c.name,
                                kind="point"))
    return out


def build_fiber_out(c: Component) -> BuildOutput:
    wl = float(c.p("wavelength"))
    w0 = 0.5 * float(c.p("mfd"))
    waist_position = 0.0
    if c.type_id == "fiber_collimator":
        f = float(c.p("focal_length"))
        # Fibre tip sits one focal length behind the ideal thin lens.
        q_in = complex(f, math.pi * w0**2 / wl)
        q_out = 1 / (1 / q_in - 1 / f)
        w0, waist_position = waist_of(q_out, wl)
    spec = GaussianSourceSpec(wl, w0, w0, waist_position, waist_position)
    out = BuildOutput()
    out.sources.append(E.Source(c.id, c.to_world((0.0, 0.0)), waxis(c), wl, float(c.p("power", 1.0)), spec,
                                _pol_jones(c), _aux_rays_gaussian(c, spec, int(c.p("n_rays", 7))), c.name))
    return out


SRC_COMMON = [P_wl(), P_len("power", "Power", 1.0, "Optical power (relative units are fine).", group="Source"),
              P_ang("polarization", "Polarisation angle", 0.0, "Linear polarisation angle from the table plane (0° = H/p, 90° = V/s)."),
              P_int("n_rays", "Displayed rays (multi-ray mode)", 7, 0, 101, "Number of geometric rays across the beam (1/e² envelope).")]
SRC_COMMON[1].kind = "float"
SRC_COMMON[1].unit_hint = ""

GAUSS_PARAMS = SRC_COMMON + [
    P_len("w0", "Waist radius w₀ (1/e²)", 0.5e-3, "1/e² intensity radius at the waist (tangential/in-plane if astigmatic).", 1e-7, 1.0, "Gaussian", "um"),
    ParamDef("waist_pos", "Waist position", "length", 0.0, -100.0, 100.0, tooltip="Signed distance output plane → waist along the beam (negative: waist behind the output plane).", group="Gaussian"),
    P_f("M2", "M² (beam quality)", 1.0, "Embedded-Gaussian model. Mode overlap assumes TEM00 - see PHYSICS.md."),
    P_bool("astigmatic", "Separate sagittal parameters", False),
    P_len("w0_s", "Sagittal waist radius", 0.5e-3, "Out-of-plane (vertical) waist radius.", 1e-7, 1.0, "Gaussian", "um"),
    ParamDef("waist_pos_s", "Sagittal waist position", "length", 0.0, -100.0, 100.0, group="Gaussian"),
    P_f("M2_s", "Sagittal M²", 1.0),
    P_len("body_length", "Body length", 0.25, group="Geometry"),
    P_len("body_width", "Body width", 0.06, group="Geometry"),
]
for _p in GAUSS_PARAMS:
    if _p.key == "M2_s" or _p.key == "M2":
        _p.group = "Gaussian"
        _p.minimum = 1.0


def laser_fp(p):
    L = float(p.get("body_length", 0.25))
    w = float(p.get("body_width", 0.06))
    return (-L, -0.5 * w, 0.0, 0.5 * w)


def laser_mount(p):
    return (-0.5 * float(p.get("body_length", 0.25)), 0.0)


register(ComponentType("laser", "Laser (Gaussian)", "Light sources", "full", GAUSS_PARAMS, laser_fp, "laser",
                       build_gaussian_source, "TEM00/embedded-Gaussian source; geometric rays sample the 1/e² envelope.",
                       "laser source gaussian he-ne nd:yag", laser_mount, "optical"))
_small_body = [p for p in GAUSS_PARAMS]
register(ComponentType("gaussian_source", "Gaussian beam source", "Light sources", "full",
                       [ParamDef(**{**p.__dict__}) for p in GAUSS_PARAMS], rect(0.04, 0.03, -0.02), "beam_source",
                       build_gaussian_source, "Abstract Gaussian beam start plane.", "gaussian beam source start"))
register(ComponentType("collimated_source", "Collimated beam", "Light sources", "full",
                       SRC_COMMON + [P_len("beam_diameter", "Beam diameter (2w₀)", 2e-3, "", 1e-6, 1.0, "Gaussian")],
                       rect(0.04, 0.03, -0.02), "beam_source", build_collimated,
                       "Gaussian beam with its waist at the output plane.", "collimated plane wave parallel"))
register(ComponentType("diverging_source", "Diverging beam", "Light sources", "full",
                       SRC_COMMON + [ParamDef("half_angle", "Divergence half-angle", "float", 0.01, 1e-6, 1.0,
                                              tooltip="Far-field 1/e² half-angle [rad].", group="Gaussian"),
                                     P_f("M2", "M²", 1.0)],
                       rect(0.04, 0.03, -0.02), "beam_source", build_diverging,
                       "Gaussian with waist at the output plane, w₀ = M²λ/(πθ).", "diverging divergent"))
register(ComponentType("point_source", "Point source", "Light sources", "geometric",
                       [P_wl(default=633e-9), ParamDef("power", "Power", "float", 1.0),
                        ParamDef("fan_angle", "Fan half-angle [deg]", "float", 20.0, 0.0, 89.0),
                        P_int("n_rays", "Rays in fan", 9, 1, 101), P_ang("polarization", "Polarisation angle", 0.0)],
                       rect(0.012, 0.012), "point_source", build_point, "Geometric fan of rays; no Gaussian model.",
                       "point source lamp led fan"))
register(ComponentType("fiber_output", "Fibre output", "Light sources", "full",
                       SRC_COMMON + [P_len("mfd", "Mode-field diameter", 6.2e-6, "", 1e-7, 1e-3, "Gaussian", "um"),
                                     ParamDef("na", "NA (info)", "float", 0.12, 0, 1, tooltip="Informational; the beam follows from the MFD.")],
                       rect(0.03, 0.012, -0.015), "fiber_out", build_fiber_out,
                       "Gaussian with waist w₀ = MFD/2 at the fibre tip.", "fiber fibre output collimator"))
register(ComponentType("fiber_collimator", "Fibre collimator (emitter)", "Light sources", "full",
                       SRC_COMMON + [
                           P_len("mfd", "Fibre mode-field diameter", 6.2e-6, mn=1e-7, mx=1e-3, unit="um"),
                           P_len("focal_length", "Collimating lens focal length", 0.011, mn=1e-4, mx=1.0),
                       ],
                       rect(0.03, 0.012, -0.015), "fiber_out", build_fiber_out,
                       "Single-mode fibre at the focal plane of an ideal lens; emits at the lens plane.",
                       "fiber fibre coupler collimator output laser source"))
register(ComponentType("custom_source", "Custom beam (w, R)", "Light sources", "full",
                       SRC_COMMON + [P_len("w", "Beam radius w at output", 1e-3, "", 1e-7, 1.0, "Gaussian", "um"),
                                     P_rad("R", "Wavefront curvature R at output", math.inf)],
                       rect(0.04, 0.03, -0.02), "beam_source", build_wR_source,
                       "Gaussian defined by radius and curvature at the output plane.", "custom beam q parameter"))

# ---------------------------------------------------------------------------
# mirrors
# ---------------------------------------------------------------------------


def _const_RT(R, T):
    return (lambda wl: (R, R)), (lambda wl: (T, T))


def build_mirror_generic(c: Component, R_curv: float, refl: float, trans: float, role: str = "") -> BuildOutput:
    r, t = _const_RT(refl, trans)
    m = E.Mirror(c.id, c.pos, c.axis, clear_ap(c), R_curv, r, t, c.name)
    m.role = role
    return BuildOutput([m])


MIRROR_GEO = [DIAM(), CLEAR(), P_len("thickness", "Substrate thickness", 6e-3, group="Geometry")]


def mirror_fp(p):
    d = float(p.get("diameter", IN))
    t = float(p.get("thickness", 6e-3))
    return (-t, -0.5 * d, 0.0015, 0.5 * d)


def mirror_mount_off(p):
    return (-float(p.get("thickness", 6e-3)) - 0.012, 0.0)


def _reg_mirror(tid, name, params, builder, note, kw, symbol="mirror"):
    register(ComponentType(tid, name, "Mirrors", "full", params + MIRROR_GEO, mirror_fp, symbol, builder, note, kw,
                           mirror_mount_off))


_reg_mirror("plane_mirror", "Plane mirror", [], lambda c: build_mirror_generic(c, math.inf, 1.0, 0.0),
            "Ideal reflector (R = 1).", "plane flat mirror fold")
_reg_mirror("dielectric_mirror", "Dielectric mirror",
            [P_frac("reflectivity", "Reflectivity R", 0.999), P_frac("transmission", "Transmission T", 0.001)],
            lambda c: build_mirror_generic(c, math.inf, float(c.p("reflectivity")), float(c.p("transmission"))),
            "Power R/T as entered (no angle/polarisation dependence).", "dielectric hr mirror coating", "mirror_dielectric")
_reg_mirror("metallic_mirror", "Metallic mirror", [P_frac("reflectivity", "Reflectivity R", 0.97)],
            lambda c: build_mirror_generic(c, math.inf, float(c.p("reflectivity")), 0.0),
            "Power R as entered, rest absorbed.", "metal silver gold aluminium mirror", "mirror_metal")
_reg_mirror("curved_mirror", "Curved mirror", [P_rad("roc", "Radius of curvature R", 0.1, "R > 0 concave, R < 0 convex."),
                                               P_frac("reflectivity", "Reflectivity R", 1.0)],
            lambda c: build_mirror_generic(c, float(c.p("roc")), float(c.p("reflectivity")), 0.0),
            "Spherical surface traced exactly; Gaussian: R_t = R cosθ, R_s = R/cosθ.", "curved spherical mirror", "mirror_curved")
_reg_mirror("concave_mirror", "Concave mirror", [P_len("roc", "Radius of curvature R", 0.1, "Positive value.", 1e-4, 1e4),
                                                  P_frac("reflectivity", "Reflectivity R", 1.0)],
            lambda c: build_mirror_generic(c, abs(float(c.p("roc"))), float(c.p("reflectivity")), 0.0),
            "Spherical, focusing.", "concave focusing mirror", "mirror_curved")
_reg_mirror("convex_mirror", "Convex mirror", [P_len("roc", "Radius of curvature |R|", 0.1, "Positive value.", 1e-4, 1e4),
                                                P_frac("reflectivity", "Reflectivity R", 1.0)],
            lambda c: build_mirror_generic(c, -abs(float(c.p("roc"))), float(c.p("reflectivity")), 0.0),
            "Spherical, defocusing.", "convex diverging mirror", "mirror_convex")


def build_dichroic(c: Component) -> BuildOutput:
    lc = float(c.p("cutoff"))
    longpass = c.p("type") == "Long-pass (transmits long λ)"
    Rb, Tb = float(c.p("R_band")), float(c.p("T_band"))

    def refl(wl):
        r = Rb if ((wl < lc) == longpass) else 1.0 - Tb
        return (r, r)

    def trans(wl):
        t = (1.0 - Rb) if ((wl < lc) == longpass) else Tb
        return (t, t)

    return BuildOutput([E.Mirror(c.id, c.pos, c.axis, clear_ap(c), math.inf, refl, trans, c.name)])


_reg_mirror("dichroic_mirror", "Dichroic mirror",
            [P_wl("cutoff", "Cut-off wavelength", 800e-9),
             P_choice("type", "Type", "Long-pass (transmits long λ)", ["Long-pass (transmits long λ)", "Short-pass (transmits short λ)"]),
             P_frac("R_band", "R in reflection band", 0.99), P_frac("T_band", "T in transmission band", 0.95)],
            build_dichroic, "Ideal step edge at the cut-off wavelength.", "dichroic harmonic separator", "mirror_dichroic")
_reg_mirror("partial_mirror", "Partially reflecting mirror",
            [P_frac("reflectivity", "Reflectivity R", 0.5), P_frac("transmission", "Transmission T", 0.5),
             P_rad("roc", "Radius of curvature R", math.inf)],
            lambda c: build_mirror_generic(c, float(c.p("roc")), float(c.p("reflectivity")), float(c.p("transmission"))),
            "Thin partial reflector; substrate refraction neglected.", "partial reflector output", "mirror_partial")
_reg_mirror("input_coupler", "Cavity input coupler",
            [P_rad("roc", "Radius of curvature R", 0.1), P_frac("reflectivity", "Reflectivity R", 0.99),
             P_frac("transmission", "Transmission T", 0.01)],
            lambda c: build_mirror_generic(c, float(c.p("roc")), float(c.p("reflectivity")), float(c.p("transmission")), "coupler"),
            "Partial mirror; HR side faces +x.", "input coupler cavity mirror", "mirror_partial")
_reg_mirror("output_coupler", "Cavity output coupler",
            [P_rad("roc", "Radius of curvature R", 0.1), P_frac("reflectivity", "Reflectivity R", 0.99),
             P_frac("transmission", "Transmission T", 0.01)],
            lambda c: build_mirror_generic(c, float(c.p("roc")), float(c.p("reflectivity")), float(c.p("transmission")), "coupler"),
            "Partial mirror; HR side faces +x.", "output coupler cavity mirror", "mirror_partial")

# ---------------------------------------------------------------------------
# lenses
# ---------------------------------------------------------------------------

LENS_GEO = [DIAM(), CLEAR(), P_len("thickness", "Centre thickness", 4e-3, group="Geometry")]


def lens_fp(p):
    d = float(p.get("diameter", IN))
    t = max(float(p.get("thickness", 4e-3)), 2e-3)
    return (-0.5 * t - 1e-3, -0.5 * d, 0.5 * t + 1e-3, 0.5 * d)


def build_thin(c: Component, f: float | None = None, power_axis: str = "both") -> BuildOutput:
    f = float(c.p("focal_length")) if f is None else f
    ft = f if power_axis in ("both", "t") else math.inf
    fs = f if power_axis in ("both", "s") else math.inf
    return BuildOutput([E.ThinLens(c.id, c.pos, c.axis, clear_ap(c), ft, fs, float(c.p("transmission", 1.0)), c.name)])


THIN_P = [ParamDef("focal_length", "Focal length f", "length", 0.1, -1e4, 1e4, tooltip="Ideal thin lens; reference point = principal plane.", unit_hint="mm"),
          P_frac("transmission", "Transmission", 1.0)]


def _thin_type(tid, name, f_default, note, kw, symbol, cap="full"):
    params = [ParamDef(**{**p.__dict__}) for p in THIN_P]
    params[0].default = f_default
    register(ComponentType(tid, name, "Lenses", cap, params + LENS_GEO, lens_fp, symbol, build_thin, note, kw))


_thin_type("thin_lens_pos", "Positive thin lens", 0.1, "Ideal thin lens (paraxial-perfect).", "thin lens positive converging", "lens_pos")
_thin_type("thin_lens_neg", "Negative thin lens", -0.1, "Ideal thin lens (paraxial-perfect).", "thin lens negative diverging", "lens_neg")
_thin_type("achromat", "Achromatic doublet", 0.1, "Modelled as an ideal thin lens (no dispersion, no aberrations).", "achromat doublet achromatic", "lens_achromat")
_thin_type("aspheric_lens", "Aspheric lens", 0.01, "Modelled as an aberration-free ideal thin lens.", "asphere aspheric lens", "lens_asphere")


def lens_sag(R: float, y: float) -> float:
    if math.isinf(R):
        return 0.0
    return R - math.copysign(math.sqrt(max(R * R - y * y, 0.0)), R)


def build_thick(c: Component, R1: float, R2: float, tc: float, n_of, D: float) -> BuildOutput:
    """Thick lens from vertex radii (lens-maker convention: R>0 centre to the right)."""
    out = BuildOutput()
    half = 0.5 * D
    for R in (R1, R2):
        if not math.isinf(R) and abs(R) < half:
            half = 0.98 * abs(R)
            out.warnings.append(f"{c.name}: aperture reduced to the surface radius.")
    xf = -0.5 * tc + lens_sag(R1, half)
    xb = 0.5 * tc + lens_sag(R2, half)
    if xb - xf <= 1e-5:
        out.warnings.append(f"{c.name}: negative edge thickness - increase the centre thickness.")
    sol = E.RefractiveSolid(c.id, c.pos, c.axis, 2 * half, n_of, bool(c.p("fresnel", False)), c.name)
    ang = c.rad

    def add_surface(R, x_vertex, front: bool):
        if math.isinf(R):
            a = W(c, x_vertex, half if front else -half)
            b = W(c, x_vertex, -half if front else half)
            outward = waxis(c, math.pi if front else 0.0)
            sol.surfaces.append(E.Surface("seg", sol, a=a, b=b, outward=outward, tag="front" if front else "back"))
        else:
            cx = x_vertex + R
            alpha = math.asin(min(1.0, half / abs(R)))
            base = math.pi if R > 0 else 0.0
            convex = (R > 0) if front else (R < 0)
            sol.surfaces.append(E.Surface("arc", sol, c=W(c, cx, 0.0), r=abs(R), phi0=base - alpha + ang,
                                          phi1=base + alpha + ang, arc_sign=1.0 if convex else -1.0,
                                          tag="front" if front else "back"))

    add_surface(R1, -0.5 * tc, True)
    add_surface(R2, 0.5 * tc, False)
    # edges (outward +-y)
    sol.surfaces.append(E.Surface("seg", sol, a=W(c, xf, half), b=W(c, xb, half), outward=waxis(c, math.pi / 2), tag="edge"))
    sol.surfaces.append(E.Surface("seg", sol, a=W(c, xf, -half), b=W(c, xb, -half), outward=waxis(c, -math.pi / 2), tag="edge"))
    out.elements.append(sol)
    out.overlay["lens_profile"] = {"R1": R1, "R2": R2, "tc": tc, "half": half}
    return out


def _n_func(c: Component):
    mat = c.p("material", "N-BK7")
    ncust = float(c.p("n_custom", 1.5))
    return lambda wl: refractive_index(mat, wl, ncust)


def _design_n(c: Component) -> float:
    return refractive_index(c.p("material", "N-BK7"), float(c.p("design_wavelength", 587.6e-9)), float(c.p("n_custom", 1.5)))


def thick_radii(kind: str, f: float, n: float, tc: float, orient_front: bool) -> tuple[float, float]:
    """Vertex radii for a lens of effective focal length f at index n."""
    if kind in ("plano_convex", "plano_concave"):
        R = f * (n - 1.0)
        return (R, math.inf) if orient_front else (math.inf, -R)
    # symmetric bi-convex / bi-concave: solve lens-maker with R1 = R, R2 = -R
    arg = 1.0 - tc / (n * f)
    R = (n - 1.0) * f * (1.0 + math.sqrt(max(arg, 0.0)))
    return R, -R


def build_catalog_lens(c: Component) -> BuildOutput:
    kind = c.type_id
    n = _design_n(c)
    f = float(c.p("focal_length"))
    tc = float(c.p("thickness"))
    front = c.p("orientation", "Curved side → -x (towards input)") == "Curved side → -x (towards input)"
    R1, R2 = thick_radii(kind, f, n, tc, front)
    return build_thick(c, R1, R2, tc, _n_func(c), float(c.p("diameter")))


def build_general_thick(c: Component) -> BuildOutput:
    return build_thick(c, float(c.p("R1")), float(c.p("R2")), float(c.p("thickness")), _n_func(c), float(c.p("diameter")))


CAT_P = [ParamDef("focal_length", "Focal length f (EFL)", "length", 0.1, -1e4, 1e4,
                  tooltip="Effective focal length at the design wavelength; the actual focus follows from the surfaces and the material dispersion.", unit_hint="mm"),
         P_wl("design_wavelength", "Design wavelength", 587.6e-9, "Wavelength at which f is specified (catalogue: 587.6 nm)."),
         MAT(), NCUST(), P_bool("fresnel", "Fresnel reflections (uncoated)", False)]


def _cat(tid, name, f0, symbol, kw, orient=True):
    params = [ParamDef(**{**p.__dict__}) for p in CAT_P]
    params[0].default = f0
    if orient:
        params.append(P_choice("orientation", "Orientation", "Curved side → -x (towards input)",
                               ["Curved side → -x (towards input)", "Curved side → +x"]))
    register(ComponentType(tid, name, "Lenses", "full", params + LENS_GEO, lens_fp, symbol, build_catalog_lens,
                           "Real spherical surfaces (Snell refraction, aberrations visible in multi-ray mode).", kw))


_cat("plano_convex", "Plano-convex lens", 0.1, "lens_pcx", "plano convex lens singlet")
_cat("plano_concave", "Plano-concave lens", -0.1, "lens_pcv", "plano concave lens negative")
_cat("biconvex", "Bi-convex lens", 0.1, "lens_pos", "biconvex bi-convex lens", orient=False)
_cat("biconcave", "Bi-concave lens", -0.1, "lens_neg", "biconcave bi-concave lens", orient=False)
register(ComponentType("thick_lens", "Thick lens (R₁, R₂)", "Lenses", "full",
                       [P_rad("R1", "Front radius R₁", 0.1, "Lens-maker convention: R>0 centre of curvature on +x side."),
                        P_rad("R2", "Back radius R₂", -0.1), MAT(), NCUST(), P_bool("fresnel", "Fresnel reflections", False)] + LENS_GEO,
                       lens_fp, "lens_pos", build_general_thick, "Real spherical surfaces.", "thick lens general meniscus"))
def lens_surfaces(c: Component) -> tuple[list[float], list[float], list[str]]:
    """Vertex radii, element thicknesses and glasses of a catalogue lens in the
    order the light meets them (lens-maker convention: R > 0 = centre of
    curvature on the +x side).  ``reversed`` mirrors the lens about its centre."""
    radii = [float(c.p("R1")), float(c.p("R2"))]
    thick = [float(c.p("tc1"))]
    mats = [str(c.p("mat1"))]
    if float(c.p("tc2", 0.0) or 0.0) > 0.0:
        radii.append(float(c.p("R3")))
        thick.append(float(c.p("tc2")))
        mats.append(str(c.p("mat2")))
    if bool(c.p("reversed", False)):
        radii = [-r for r in reversed(radii)]
        thick = list(reversed(thick))
        mats = list(reversed(mats))
    return radii, thick, mats


def build_multi_thick(c: Component, radii: list[float], thick: list[float], mats: list[str], D: float,
                      fresnel: bool = False) -> BuildOutput:
    """Singlet or cemented multiplet with real spherical surfaces.  Every glass
    has its own dispersion; cemented interfaces refract between the two glasses."""
    out = BuildOutput()
    half = 0.5 * D
    for R in radii:
        if not math.isinf(R) and abs(R) < half:
            half = 0.98 * abs(R)
            out.warnings.append(f"{c.name}: aperture reduced to the surface radius.")
    ncust = float(c.p("n_custom", 1.5))
    nfun = [(lambda wl, m=m: refractive_index(m, wl, ncust)) for m in mats]
    T = sum(thick)
    xv = [-0.5 * T]
    for t in thick:
        xv.append(xv[-1] + t)
    xe = [x + lens_sag(R, half) for x, R in zip(xv, radii)]
    for i in range(len(thick)):
        if xe[i + 1] - xe[i] <= 1e-6:
            out.warnings.append(f"{c.name}: element {i + 1} has a non-positive edge thickness.")
    sol = E.RefractiveSolid(c.id, c.pos, c.axis, 2 * half, nfun[0], fresnel, c.name)
    ang = c.rad
    N = len(thick)
    for i, (R, x0) in enumerate(zip(radii, xv)):
        front = i == 0
        n_in = nfun[0] if front else nfun[i - 1]
        n_out = None if (front or i == N) else nfun[i]
        tag = "front" if front else ("back" if i == N else f"cement{i}")
        if math.isinf(R):
            a = W(c, x0, half if front else -half)
            b = W(c, x0, -half if front else half)
            s = E.Surface("seg", sol, a=a, b=b, outward=waxis(c, math.pi if front else 0.0), tag=tag)
        else:
            alpha = math.asin(min(1.0, half / abs(R)))
            base = math.pi if R > 0 else 0.0
            convex = (R > 0) if front else (R < 0)
            s = E.Surface("arc", sol, c=W(c, x0 + R, 0.0), r=abs(R), phi0=base - alpha + ang, phi1=base + alpha + ang,
                          arc_sign=1.0 if convex else -1.0, tag=tag)
        s.n_in, s.n_out = n_in, n_out
        sol.surfaces.append(s)
    for i in range(N):
        for sgn in (1.0, -1.0):
            s = E.Surface("seg", sol, a=W(c, xe[i], sgn * half), b=W(c, xe[i + 1], sgn * half),
                          outward=waxis(c, sgn * math.pi / 2), tag="edge")
            s.n_in = nfun[i]
            sol.surfaces.append(s)
    out.elements.append(sol)
    out.overlay["lens_profile"] = {"radii": radii, "thick": thick, "half": half}
    return out


def catalog_lens_fp(p):
    d = float(p.get("diameter", IN))
    t = float(p.get("tc1", 4e-3)) + float(p.get("tc2", 0.0) or 0.0)
    sag = 0.0
    for k in ("R1", "R2", "R3"):
        R = float(p.get(k, math.inf))
        if not math.isinf(R) and abs(R) > 1e-9:
            sag = max(sag, abs(lens_sag(R, min(0.5 * d, 0.98 * abs(R)))))
    h = 0.5 * t + sag + 1e-3
    return (-h, -0.5 * d, h, 0.5 * d)


def build_catalog_multi(c: Component) -> BuildOutput:
    radii, thick, mats = lens_surfaces(c)
    return build_multi_thick(c, radii, thick, mats, float(c.p("diameter")), bool(c.p("fresnel", False)))


register(ComponentType("catalog_lens", "Lens from datasheet (R, t, glass)", "Lenses", "full",
                       [P_rad("R1", "Radius R₁", 0.0515, "Lens-maker convention: R > 0 centre of curvature on +x side (light travels +x)."),
                        P_rad("R2", "Radius R₂", math.inf),
                        P_rad("R3", "Radius R₃ (doublets)", math.inf),
                        P_len("tc1", "Centre thickness t₁", 3.6e-3, group="Geometry"),
                        P_len("tc2", "Centre thickness t₂ (0 = singlet)", 0.0, group="Geometry"),
                        P_choice("mat1", "Glass 1", "N-BK7", MATERIAL_NAMES),
                        P_choice("mat2", "Glass 2", "N-SF2", MATERIAL_NAMES),
                        NCUST(),
                        P_bool("reversed", "Reversed (light enters through the last surface)", False),
                        P_bool("fresnel", "Fresnel reflections (uncoated surfaces)", False),
                        DIAM(), CLEAR()],
                       catalog_lens_fp, "lens_real", build_catalog_multi,
                       "Real spherical surfaces and glass dispersion from the datasheet (singlets and cemented doublets).",
                       "catalog datasheet thorlabs doublet achromat singlet real lens"))
register(ComponentType("cylindrical_lens", "Cylindrical lens", "Lenses", "full",
                       [ParamDef(**{**THIN_P[0].__dict__}), THIN_P[1],
                        P_choice("power_axis", "Focusing plane", "In table plane (tangential)",
                                 ["In table plane (tangential)", "Vertical (sagittal)"])] + LENS_GEO,
                       lens_fp, "lens_cyl", lambda c: build_thin(c, power_axis="t" if c.p("power_axis").startswith("In") else "s"),
                       "Ideal thin cylindrical lens: power in one plane only.", "cylindrical cylinder lens astigmatic"))


def build_telescope(c: Component) -> BuildOutput:
    f1, f2, d = float(c.p("f1")), float(c.p("f2")), float(c.p("separation"))
    if d <= 0:
        d = f1 + f2
    ap = clear_ap(c)
    l1 = E.ThinLens(c.id, c.pos, c.axis, ap, f1, f1, 1.0, c.name + " L1")
    l2 = E.ThinLens(c.id, W(c, d, 0.0), c.axis, ap, f2, f2, 1.0, c.name + " L2")
    return BuildOutput([l1, l2])


def tele_fp(p):
    f1, f2, d = float(p.get("f1", 0.05)), float(p.get("f2", 0.1)), float(p.get("separation", 0.0))
    if d <= 0:
        d = f1 + f2
    D = float(p.get("diameter", IN))
    return (-0.006, -0.5 * D - 0.004, d + 0.006, 0.5 * D + 0.004)


TELE_P = [ParamDef("f1", "Focal length f₁", "length", 0.05, -10, 10, unit_hint="mm"),
          ParamDef("f2", "Focal length f₂", "length", 0.1, -10, 10, unit_hint="mm"),
          ParamDef("separation", "Lens separation (0 = f₁+f₂)", "length", 0.0, 0, 10, unit_hint="mm"), DIAM(), CLEAR()]
register(ComponentType("telescope", "Telescope (2 thin lenses)", "Lenses", "full", TELE_P, tele_fp, "telescope",
                       build_telescope, "Two ideal thin lenses; reference point = first lens.", "telescope keplerian galilean relay",
                       lambda p: (0.5 * (p.get("separation", 0) or (p.get("f1", 0.05) + p.get("f2", 0.1))), 0.0)))
register(ComponentType("beam_expander", "Beam expander", "Lenses", "full",
                       [ParamDef(**{**p.__dict__}) for p in TELE_P[:1]] + [ParamDef("f2", "Focal length f₂", "length", 0.15, -10, 10, unit_hint="mm")] + TELE_P[2:],
                       tele_fp, "expander", build_telescope, "Magnification |f₂/f₁|; two ideal thin lenses.", "beam expander reducer"))


def build_objective(c: Component) -> BuildOutput:
    f = float(c.p("tube_length")) / float(c.p("magnification"))
    na = float(c.p("na"))
    ap = 2.0 * f * na / math.sqrt(max(1e-12, 1 - na * na))
    return BuildOutput([E.ThinLens(c.id, c.pos, c.axis, min(ap, float(c.p("diameter"))), f, f, float(c.p("transmission", 1.0)), c.name)])


register(ComponentType("objective", "Microscope objective", "Lenses", "full",
                       [P_f("magnification", "Magnification", 20.0), P_len("tube_length", "Tube-lens focal length", 0.2),
                        P_f("na", "Numerical aperture", 0.4), P_frac("transmission", "Transmission", 0.9),
                        P_len("diameter", "Housing diameter", 0.025, group="Geometry")],
                       rect(0.045, 0.025, -0.0225), "objective", build_objective,
                       "Ideal thin lens f = f_tube/M, clear aperture from NA.", "objective microscope"))

# ---------------------------------------------------------------------------
# beam splitters & polarisation
# ---------------------------------------------------------------------------


def build_plate_bs(c: Component) -> BuildOutput:
    R, T = float(c.p("reflectivity")), float(c.p("transmission"))
    r, t = _const_RT(R, T)
    return BuildOutput([E.Mirror(c.id, c.pos, c.axis, clear_ap(c), math.inf, r, t, c.name)])


def cube_fp(p):
    s = float(p.get("size", 12.7e-3))
    return (-0.5 * s, -0.5 * s, 0.5 * s, 0.5 * s)


def build_cube(c: Component, polarizing: bool) -> BuildOutput:
    """Cube: glass body (optional) + diagonal splitting surface.
    The splitter normal is local (1,1)/sqrt2 rotated so that a beam along +x
    is reflected towards +y... specifically the hypotenuse runs from (-s/2,-s/2)
    to (s/2,s/2)."""
    s = float(c.p("size"))
    out = BuildOutput()
    nrm = rotate((-1.0 / math.sqrt(2), 1.0 / math.sqrt(2)), c.rad)  # beam +x -> reflected to -y? computed below
    if polarizing:
        ext = float(c.p("extinction", 1000.0))
        leak = 1.0 / ext

        def refl(wl):
            return (leak, 1.0)  # H (p) mostly transmitted, V (s) reflected

        def trans(wl):
            return (1.0 - leak, 0.0)
    else:
        R, T = float(c.p("reflectivity")), float(c.p("transmission"))
        refl, trans = _const_RT(R, T)
    m = E.Mirror(c.id, c.pos, nrm, s * math.sqrt(2) * 0.999, math.inf, refl, trans, c.name, polarizing)
    out.elements.append(m)
    if bool(c.p("glass", True)):
        nf = _n_func(c)
        sol = E.RefractiveSolid(c.id, c.pos, c.axis, s, nf, False, c.name + " glass")
        h = 0.5 * s
        pts = [W(c, -h, -h), W(c, h, -h), W(c, h, h), W(c, -h, h)]
        for i in range(4):
            sol.add_segment(pts[i], pts[(i + 1) % 4])
        out.elements.append(sol)
    return out


register(ComponentType("plate_bs", "Plate beam splitter", "Beam splitters & polarisation", "full",
                       [P_frac("reflectivity", "Reflectivity R", 0.5), P_frac("transmission", "Transmission T", 0.5)] + MIRROR_GEO,
                       mirror_fp, "plate_bs", build_plate_bs, "Thin partial reflector (plate thickness/lateral shift neglected).",
                       "plate beamsplitter splitter 50:50", mirror_mount_off))
CUBE_COMMON = [P_len("size", "Cube size", 12.7e-3, group="Geometry"), P_bool("glass", "Model glass body", True),
               MAT(), NCUST()]
register(ComponentType("cube_bs", "Cube beam splitter", "Beam splitters & polarisation", "full",
                       [P_frac("reflectivity", "Reflectivity R", 0.5), P_frac("transmission", "Transmission T", 0.5)] + CUBE_COMMON,
                       cube_fp, "cube_bs", lambda c: build_cube(c, False),
                       "Glass cube (AR faces) + thin diagonal splitter. Beam along +x: transmitted +x, reflected +y.",
                       "cube beamsplitter nonpolarizing npbs"))
register(ComponentType("pbs", "Polarising beam splitter", "Beam splitters & polarisation", "full",
                       [P_f("extinction", "Extinction ratio Tp/Ts", 1000.0)] + CUBE_COMMON,
                       cube_fp, "pbs", lambda c: build_cube(c, True),
                       "Transmits p (in-plane, H), reflects s (V); Jones-vector power split.", "polarizing pbs cube"))


def build_jones_element(c: Component, kind: str) -> BuildOutput:
    ang = math.radians(float(c.p("axis_angle", 0.0)))
    T = float(c.p("transmission", 1.0))
    if kind == "hwp":
        J = E.jones_retarder(math.pi, ang)
        fn = lambda ray, sgn: J
    elif kind == "qwp":
        J = E.jones_retarder(math.pi / 2, ang)
        fn = lambda ray, sgn: J
    elif kind == "polarizer":
        J = E.jones_polarizer(ang)
        fn = lambda ray, sgn: J
    elif kind == "faraday":
        beta = math.radians(float(c.p("rotation", 45.0)))
        fn = lambda ray, sgn: E.jones_rotator(beta * sgn)
    else:
        fn = None
    return BuildOutput([E.Transparent(c.id, c.pos, c.axis, clear_ap(c), T, fn, c.name)])


def plate_fp(p):
    d = float(p.get("diameter", IN))
    return (-0.003, -0.5 * d, 0.003, 0.5 * d)


POL_GEO = [DIAM(), CLEAR()]
register(ComponentType("hwp", "Half-wave plate", "Beam splitters & polarisation", "full",
                       [P_ang("axis_angle", "Fast-axis angle", 0.0, "From the table plane (H)."), P_frac("transmission", "Transmission", 1.0)] + POL_GEO,
                       plate_fp, "waveplate", lambda c: build_jones_element(c, "hwp"), "Jones retarder Γ = π.", "half wave plate hwp lambda/2"))
register(ComponentType("qwp", "Quarter-wave plate", "Beam splitters & polarisation", "full",
                       [P_ang("axis_angle", "Fast-axis angle", 45.0), P_frac("transmission", "Transmission", 1.0)] + POL_GEO,
                       plate_fp, "waveplate_q", lambda c: build_jones_element(c, "qwp"), "Jones retarder Γ = π/2.", "quarter wave plate qwp lambda/4"))
register(ComponentType("polarizer", "Linear polariser", "Beam splitters & polarisation", "full",
                       [P_ang("axis_angle", "Transmission axis", 0.0), P_frac("transmission", "Transmission (pass axis)", 1.0)] + POL_GEO,
                       plate_fp, "polarizer", lambda c: build_jones_element(c, "polarizer"), "Ideal Jones polariser.", "polarizer polariser glan"))
register(ComponentType("faraday", "Faraday rotator", "Beam splitters & polarisation", "full",
                       [P_ang("rotation", "Rotation angle", 45.0, "Non-reciprocal: sign follows the propagation direction relative to +x."),
                        P_frac("transmission", "Transmission", 0.98)] + POL_GEO,
                       rect(0.04, 0.03), "faraday", lambda c: build_jones_element(c, "faraday"),
                       "Non-reciprocal polarisation rotation (ray-frame convention, see PHYSICS.md).", "faraday rotator"))


def build_isolator(c: Component) -> BuildOutput:
    iso_db = float(c.p("isolation_db"))
    el = E.Transparent(c.id, c.pos, c.axis, clear_ap(c), float(c.p("transmission")), None, c.name,
                       one_way=True, reverse_transmission=10 ** (-iso_db / 10.0))
    return BuildOutput([el])


register(ComponentType("isolator", "Optical isolator", "Beam splitters & polarisation", "full",
                       [P_frac("transmission", "Forward transmission", 0.9), P_f("isolation_db", "Isolation [dB]", 40.0)] + POL_GEO,
                       rect(0.06, 0.035), "isolator", build_isolator,
                       "Power model: forward along +x transmitted, backward attenuated. Polarisation not tracked inside.",
                       "isolator faraday diode"))

# ---------------------------------------------------------------------------
# beam manipulation and measurement
# ---------------------------------------------------------------------------

STOP_GEO = [P_len("outer", "Outer size", 0.05, group="Geometry")]


def stop_fp(p):
    o = float(p.get("outer", 0.05))
    return (-0.002, -0.5 * o, 0.002, 0.5 * o)


def _stop(c, mode, **kw):
    return BuildOutput([E.Stop(c.id, c.pos, c.axis, float(c.p("outer", 0.05)), mode, label=c.name, **kw)])


register(ComponentType("iris", "Iris", "Beam manipulation & measurement", "full",
                       [P_len("clear", "Opening diameter", 5e-3)] + STOP_GEO, stop_fp, "iris",
                       lambda c: _stop(c, "aperture", clear=float(c.p("clear"))),
                       "Circular opening; blocks geometric rays and computes Gaussian transmission.", "iris diaphragm aperture"))
register(ComponentType("aperture", "Aperture / slit", "Beam manipulation & measurement", "full",
                       [P_len("clear", "Opening width", 2e-3), P_choice("shape", "Shape", "Circular", ["Circular", "Slit (in-plane)"])] + STOP_GEO,
                       stop_fp, "aperture", lambda c: _stop(c, "aperture", clear=float(c.p("clear")), circular=c.p("shape") == "Circular"),
                       "Hard aperture.", "aperture slit stop"))
register(ComponentType("slit", "Slit (adjustable width)", "Beam manipulation & measurement", "full",
                       [P_len("clear", "Slit width", 100e-6,
                              "Full width between the blades, measured in the table plane.", unit="um")] + STOP_GEO,
                       stop_fp, "aperture",
                       lambda c: _stop(c, "aperture", clear=float(c.p("clear")), circular=False),
                       "Two blades limit the in-plane width; the opening is unbounded vertically.",
                       "slit adjustable width iris aperture spectrometer entrance slit"))
register(ComponentType("pinhole", "Pinhole", "Beam manipulation & measurement", "full",
                       [P_len("clear", "Pinhole diameter", 50e-6, unit="um")] + [P_len("outer", "Outer size", 0.0254, group="Geometry")],
                       stop_fp, "pinhole", lambda c: _stop(c, "aperture", clear=float(c.p("clear"))),
                       "Hard aperture (no diffraction model).", "pinhole"))
register(ComponentType("knife_edge", "Knife edge", "Beam manipulation & measurement", "full",
                       [ParamDef("edge", "Blade position (from axis)", "length", 0.0, -0.1, 0.1, tooltip="Blade covers the +y side beyond this position.", unit_hint="mm")] + STOP_GEO,
                       stop_fp, "knife", lambda c: _stop(c, "knife", edge=float(c.p("edge"))),
                       "Blocks rays beyond the edge; Gaussian transmitted fraction ½erfc(√2(x−x₀)/w).", "knife edge razor blade"))


def build_detector(c):
    return _stop(c, "detector")


for tid, name, sym, kw in (("photodiode", "Photodiode", "photodiode", "photodiode detector power meter"),
                           ("camera", "Camera", "camera", "camera ccd cmos"),
                           ("beam_profiler", "Beam profiler", "profiler", "beam profiler"),
                           ("screen", "Screen", "screen", "screen card viewer")):
    register(ComponentType(tid, name, "Beam manipulation & measurement", "full",
                           [P_len("outer", "Active width", 0.01 if tid != "screen" else 0.05, group="Geometry")],
                           (lambda p, _t=tid: (-0.0 if _t == "screen" else 0.0, -0.5 * float(p.get("outer", 0.01)),
                                               0.003 if _t == "screen" else 0.02, 0.5 * float(p.get("outer", 0.01)))),
                           sym, build_detector, "Terminates rays; reports incident power and Gaussian radius.", kw))
register(ComponentType("beam_dump", "Beam dump", "Beam manipulation & measurement", "full", STOP_GEO,
                       lambda p: (0.0, -0.5 * float(p.get("outer", 0.05)), 0.03, 0.5 * float(p.get("outer", 0.05))),
                       "dump", lambda c: _stop(c, "block"), "Absorbs all rays.", "beam dump block absorber"))
register(ComponentType("nd_filter", "Neutral density filter", "Beam manipulation & measurement", "full",
                       [P_f("od", "Optical density", 1.0)] + POL_GEO, plate_fp, "filter_nd",
                       lambda c: BuildOutput([E.Transparent(c.id, c.pos, c.axis, clear_ap(c), 10 ** (-float(c.p("od"))), None, c.name)]),
                       "T = 10^-OD (thin; no refraction).", "nd neutral density filter attenuator"))


def build_bandpass(c):
    lc, bw, T = float(c.p("center")), float(c.p("bandwidth")), float(c.p("t_band"))
    return BuildOutput([E.Transparent(c.id, c.pos, c.axis, clear_ap(c),
                                      lambda wl: T if abs(wl - lc) <= 0.5 * bw else float(c.p("t_block")), None, c.name)])


register(ComponentType("optical_filter", "Optical filter (band-pass)", "Beam manipulation & measurement", "full",
                       [P_wl("center", "Centre wavelength", 1064e-9), P_wl("bandwidth", "Bandwidth (FWHM)", 10e-9),
                        P_frac("t_band", "T in band", 0.9), P_frac("t_block", "T out of band", 1e-4)] + POL_GEO,
                       plate_fp, "filter", build_bandpass, "Ideal rectangular pass band.", "filter bandpass interference"))


def build_fiber_coupler(c):
    f = float(c.p("focal_length"))
    lens = E.ThinLens(c.id, c.pos, c.axis, clear_ap(c), f, f, 1.0, c.name + " lens")
    face = E.Stop(c.id, W(c, f + float(c.p("defocus", 0.0)), 0.0), c.axis, 0.004, "detector", label=c.name + " fibre")
    face.role = "fiber"
    face.mfd = float(c.p("mfd"))
    return BuildOutput([lens, face])


register(ComponentType("fiber_coupler", "Fibre coupler", "Beam manipulation & measurement", "full",
                       [ParamDef("focal_length", "Coupling lens f", "length", 11e-3, 1e-4, 1, unit_hint="mm"),
                        P_len("mfd", "Fibre mode-field diameter", 6.2e-6, unit="um"),
                        ParamDef("defocus", "Fibre defocus", "length", 0.0, -0.01, 0.01, unit_hint="um"),
                        P_len("diameter", "Lens diameter", 5.5e-3, group="Geometry"), CLEAR()],
                       lambda p: (-0.005, -0.008, float(p.get("focal_length", 0.011)) + 0.02, 0.008), "fiber_coupler",
                       build_fiber_coupler, "Thin lens + fibre face at f: coupling = Gaussian overlap with the fibre mode (flat phase).",
                       "fiber fibre coupler launch collimator"))
register(ComponentType("optical_fiber", "Optical fibre (drawing)", "Beam manipulation & measurement", "visual",
                       [P_len("length", "Drawn length", 0.15, group="Geometry")],
                       lambda p: (0.0, -0.02, float(p.get("length", 0.15)), 0.02), "fiber", None,
                       "Drawing only.", "fiber fibre patch cable"))

# ---------------------------------------------------------------------------
# cavities and advanced components
# ---------------------------------------------------------------------------

CAV_P = [
    ParamDef("length", "Cavity length L", "length", 0.049, 1e-5, 10.0, tooltip="Mirror vertex separation.", unit_hint="mm"),
    P_rad("R1", "Input mirror radius R₁", 0.05, "R>0 concave towards the cavity."),
    P_rad("R2", "End mirror radius R₂", 0.05, "R>0 concave towards the cavity."),
    P_frac("refl1", "Input mirror reflectivity", 0.99),
    P_frac("refl2", "End mirror reflectivity", 0.99),
    P_f("extra_loss", "Extra round-trip loss", 0.0),
    P_f("n_intra", "Intracavity refractive index", 1.0),
    P_wl("design_wavelength", "Analysis wavelength (if no beam)", 1064e-9),
    P_bool("substrate_lens", "Include input-substrate lens", True,
           "Input coupler substrate (flat back, curved HR side) acts as a lens f = -R₁/(n_sub-1)."),
    P_f("n_sub", "Substrate index", 1.45),
    P_len("t_sub", "Substrate thickness", 6.35e-3),
    DIAM(12.7e-3),
]
for _p in CAV_P:
    if _p.key in ("refl1", "refl2", "extra_loss", "n_intra", "design_wavelength"):
        _p.group = "Resonator"
    if _p.key in ("substrate_lens", "n_sub", "t_sub"):
        _p.group = "Mode matching"


def build_linear_cavity(c: Component) -> BuildOutput:
    L = float(c.p("length"))
    ap = clear_ap(c)
    r1, r2 = float(c.p("refl1")), float(c.p("refl2"))
    m1 = E.Mirror(c.id, c.pos, c.axis, ap, float(c.p("R1")), *_const_RT(r1, 1.0 - r1), c.name + " M1")
    m2 = E.Mirror(c.id, W(c, L, 0.0), waxis(c, math.pi), ap, float(c.p("R2")), *_const_RT(r2, 1.0 - r2), c.name + " M2")
    m1.role, m2.role = "cavity_in", "cavity_out"
    m1.cavity_id = m2.cavity_id = c.id
    out = BuildOutput([m1, m2])
    out.overlay["cavity_axis"] = [c.pos, W(c, L, 0.0)]
    return out


def cav_fp(p):
    L = float(p.get("length", 0.05))
    d = float(p.get("diameter", 12.7e-3))
    return (-0.008, -0.5 * d - 0.006, L + 0.008, 0.5 * d + 0.006)


register(ComponentType("fabry_perot", "Fabry–Pérot resonator", "Advanced", "full", CAV_P, cav_fp, "cavity_fp",
                       build_linear_cavity,
                       "Two-mirror resonator: eigenmode, stability, FSR, finesse, mode matching. Ray mode shows one round trip (no interference).",
                       "fabry perot fpi cavity resonator etalon scanning", lambda p: (0.5 * float(p.get("length", 0.05)), 0.0),
                       is_cavity=True))
_lin_p = [ParamDef(**{**p.__dict__}) for p in CAV_P]
_lin_p[0].default = 0.2
_lin_p[1].default = 0.25
_lin_p[2].default = 0.25
register(ComponentType("linear_cavity", "Linear optical cavity", "Advanced", "full", _lin_p, cav_fp, "cavity_lin",
                       build_linear_cavity, "Same model as the Fabry–Pérot resonator.", "linear cavity resonator",
                       lambda p: (0.5 * float(p.get("length", 0.2)), 0.0), is_cavity=True))


def ring_geometry(c: Component) -> list[Vec]:
    """Mirror positions (local) for ring/bow-tie cavities, in round-trip order starting at the input coupler."""
    if c.type_id == "ring_cavity":
        L, H = float(c.p("base")), float(c.p("height"))
        return [(0.0, 0.0), (L, 0.0), (0.5 * L, H)]
    Wd, H = float(c.p("width")), float(c.p("height"))
    return [(0.0, 0.0), (Wd, 0.0), (0.0, H), (Wd, H)]


def ring_curvatures(c: Component) -> list[float]:
    if c.type_id == "ring_cavity":
        return [math.inf, math.inf, float(c.p("R_curved"))]
    R = float(c.p("R_curved"))
    return [math.inf, math.inf, R, R]


def ring_reflectivities(c: Component) -> list[float]:
    n = 3 if c.type_id == "ring_cavity" else 4
    return [float(c.p("refl_in"))] + [float(c.p("refl_hr"))] * (n - 1)


def build_ring(c: Component) -> BuildOutput:
    pts = ring_geometry(c)
    Rs = ring_curvatures(c)
    refl = ring_reflectivities(c)
    n = len(pts)
    ap = clear_ap(c)
    els = []
    for i in range(n):
        p_prev, p, p_next = pts[i - 1], pts[i], pts[(i + 1) % n]
        d_in = unit(sub(p, p_prev))
        d_out = unit(sub(p_next, p))
        nrm_local = unit(sub(d_out, d_in))
        nrm = rotate(nrm_local, c.rad)
        m = E.Mirror(c.id, W(c, *p), nrm, ap, Rs[i], *_const_RT(refl[i], 1.0 - refl[i]), f"{c.name} M{i}")
        m.cavity_id = c.id
        m.role = "cavity_in" if i == 0 else "cavity_mirror"
        els.append(m)
    out = BuildOutput(els)
    out.overlay["ring"] = [W(c, *p) for p in pts]
    return out


def ring_fp(p, typ):
    if typ == "ring":
        L, H = float(p.get("base", 0.1)), float(p.get("height", 0.05))
        return (-0.012, -0.012, L + 0.012, H + 0.012)
    Wd, H = float(p.get("width", 0.1)), float(p.get("height", 0.03))
    return (-0.012, -0.012, Wd + 0.012, H + 0.012)


RING_COMMON = [P_rad("R_curved", "Curved mirror radius", 0.1), P_frac("refl_in", "Input coupler reflectivity", 0.99),
               P_frac("refl_hr", "Other mirrors reflectivity", 0.9999), P_f("extra_loss", "Extra round-trip loss", 0.0),
               P_wl("design_wavelength", "Analysis wavelength (if no beam)", 1064e-9), DIAM(12.7e-3)]
register(ComponentType("ring_cavity", "Ring cavity (3 mirrors)", "Advanced", "full",
                       [P_len("base", "Input→second mirror distance", 0.1), P_len("height", "Apex height", 0.05)] + RING_COMMON,
                       lambda p: ring_fp(p, "ring"), "cavity_ring", build_ring,
                       "Planar triangular ring; flat input coupler, curved apex mirror. Astigmatic t/s eigenmodes.",
                       "ring cavity triangle resonator", lambda p: (0.5 * float(p.get("base", 0.1)), 0.3 * float(p.get("height", 0.05))),
                       is_cavity=True))
register(ComponentType("bowtie_cavity", "Bow-tie cavity", "Advanced", "full",
                       [P_len("width", "Mirror spacing (horizontal)", 0.1), P_len("height", "Arm spacing (vertical)", 0.03)] + RING_COMMON,
                       lambda p: ring_fp(p, "bow"), "cavity_bowtie", build_ring,
                       "Four mirrors: flat input M0, flat M1, curved M2/M3 (waist between them).",
                       "bowtie bow-tie cavity ring resonator", lambda p: (0.5 * float(p.get("width", 0.1)), 0.5 * float(p.get("height", 0.03))),
                       is_cavity=True))


# ---------------------------------------------------------------------------
# folded standing-wave cavity (X / Z fold, e.g. a degenerate OPO)
# ---------------------------------------------------------------------------

FOLD_X, FOLD_Z = "X (arms cross)", "Z (arms parallel)"
SIDE_POS, SIDE_NEG = "+y (left of the input beam)", "−y (right of the input beam)"


def _fold_end_short(c_or_p, wl: float) -> bool:
    """True if the short-wavelength end mirror closes the cavity at this wavelength."""
    p = c_or_p.params if isinstance(c_or_p, Component) else c_or_p
    return float(p.get("d_end_short", 0.0)) > 0 and wl < float(p.get("split_wavelength", 800e-9))


def folded_geometry(p: dict) -> dict:
    """Local geometry (metres, input beam along +x, IC HR surface at the origin)."""
    d1, dc = float(p.get("d_in", 0.113)), float(p.get("d_curved", 0.117))
    de, des = float(p.get("d_end", 0.129)), float(p.get("d_end_short", 0.0))
    th = math.radians(float(p.get("aoi", 10.0)))
    sgn = -1.0 if p.get("fold_side") == SIDE_NEG else 1.0
    dir1 = sgn * (math.pi - 2.0 * th)
    turn2 = (math.pi - 2.0 * th) * (sgn if p.get("fold") != FOLD_Z else -sgn)
    dir2 = dir1 + turn2
    u1, u2 = (math.cos(dir1), math.sin(dir1)), (math.cos(dir2), math.sin(dir2))
    m1 = (d1, 0.0)
    m2 = add(m1, mul(u1, dc))
    g = {"IC": (0.0, 0.0), "M1": m1, "M2": m2, "E": add(m2, mul(u2, de)), "u_in": (1.0, 0.0), "u1": u1, "u2": u2,
         "crystal": mul(add(m1, m2), 0.5)}
    if des > 0:
        g["E_short"] = add(m2, mul(u2, des))
    return g


def folded_resonator(c: Component, wavelength: float):
    from ..physics.resonator import folded_cavity
    short = _fold_end_short(c, wavelength)
    n_x = float(c.p("crystal_n", 1.0)) if bool(c.p("crystal_index_in_mode", True)) else 1.0
    return folded_cavity(float(c.p("d_in")), float(c.p("d_curved")),
                         float(c.p("d_end_short") if short else c.p("d_end")), float(c.p("R_curved")),
                         math.radians(float(c.p("aoi"))), wavelength, float(c.p("crystal_length", 0.0)), n_x,
                         float(c.p("refl_in")), float(c.p("refl_curved")), float(c.p("refl_end")),
                         float(c.p("extra_loss", 0.0)), c.name)


def emitted_wavelengths(c: Component) -> list[float]:
    out = []
    for part in str(c.p("emit_wavelengths", "")).replace(";", ",").split(","):
        part = part.strip()
        if part:
            try:
                v = float(part) * 1e-9
            except ValueError:
                continue
            if v > 0:
                out.append(v)
    return out


def emitted_source_id(comp_id: str, wavelength: float) -> str:
    return f"{comp_id}@{wavelength * 1e9:.6g}nm"


def build_folded(c: Component) -> BuildOutput:
    from ..physics.resonator import UnstableResonatorError, folded_output_q
    g = folded_geometry(c.params)
    ap = clear_ap(c)
    r_in, r_cv, r_end = float(c.p("refl_in")), float(c.p("refl_curved")), float(c.p("refl_end"))
    rot = c.rad
    has_short = "E_short" in g
    split = float(c.p("split_wavelength", 800e-9))

    def mirror(key, nrm_local, R, refl, trans, label, role):
        m = E.Mirror(c.id, W(c, *g[key]), rotate(unit(nrm_local), rot), ap, R, refl, trans, f"{c.name} {label}")
        m.cavity_id = c.id
        m.role = role
        return m

    ic = mirror("IC", (1.0, 0.0), math.inf, *_const_RT(r_in, 1.0 - r_in), "IC", "cavity_in")
    m1 = mirror("M1", sub(g["u1"], g["u_in"]), float(c.p("R_curved")), *_const_RT(r_cv, 1.0 - r_cv), "M1",
                "cavity_mirror")
    m2 = mirror("M2", sub(g["u2"], g["u1"]), float(c.p("R_curved")), *_const_RT(r_cv, 1.0 - r_cv), "M2",
                "cavity_mirror")

    def end_rt(active_for_short: bool):
        # active_for_short: this mirror reflects wavelengths below the split (short end mirror)
        def refl(wl):
            r = r_end if (not has_short or (wl < split) == active_for_short) else 0.0
            return (r, r)

        def trans(wl):
            t = 1.0 - r_end if (not has_short or (wl < split) == active_for_short) else 1.0
            return (t, t)
        return refl, trans

    back = mul(g["u2"], -1.0)
    els = [ic, m1, m2, mirror("E", back, math.inf, *end_rt(False), "E", "cavity_out")]
    if has_short:
        els.append(mirror("E_short", back, math.inf, *end_rt(True), "E (short λ)", "cavity_out"))
    Lc = float(c.p("crystal_length", 0.0))
    if Lc > 0 and bool(c.p("crystal_index_in_mode", True)):
        n_x = float(c.p("crystal_n", 1.0))
        u, h = g["u1"], 0.5 * float(c.p("crystal_aperture", 2e-3))
        nv = (-u[1], u[0])
        ctr = g["crystal"]
        loc = [add(add(ctr, mul(u, sx * 0.5 * Lc)), mul(nv, sy * h)) for sx, sy in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
        sol = E.RefractiveSolid(c.id, W(c, *ctr), rotate(u, rot), 2 * h, lambda wl: n_x, False, c.name + " crystal")
        pts = [W(c, *p) for p in loc]
        for i in range(4):
            sol.add_segment(pts[i], pts[(i + 1) % 4])
        els.append(sol)
    out = BuildOutput(els)
    out.overlay["ring"] = [W(c, *g[k]) for k in ("IC", "M1", "M2", "E", "M2", "M1")]
    if has_short:
        out.overlay["ring_short"] = [W(c, *g[k]) for k in ("IC", "M1", "M2", "E_short", "M2", "M1")]
        out.overlay["split_wl"] = split
    if bool(c.p("emit", False)):
        for wl in emitted_wavelengths(c):
            try:
                reso = folded_resonator(c, wl)
                qt, qs = folded_output_q(reso, "t"), folded_output_q(reso, "s")
            except (ValueError, UnstableResonatorError) as exc:
                out.warnings.append(f"{c.name}: no eigenmode output at {wl * 1e9:.1f} nm ({exc})")
                continue
            key = "E_short" if _fold_end_short(c, wl) else "E"
            d = rotate(g["u2"], rot)
            eps = 1e-7  # start just outside the end-mirror surface
            w0t, zt = waist_of(qt + eps, wl)
            w0s, zs = waist_of(qs + eps, wl)
            spec = GaussianSourceSpec(wl, w0t, w0s, zt, zs, 1.0, 1.0)
            # one ray tree per source: each emitted beam gets its own source id "<cavity id>@<λ>nm"
            # (Scene.get resolves it to the cavity component)
            out.sources.append(E.Source(emitted_source_id(c.id, wl), add(W(c, *g[key]), mul(d, eps)), d, wl,
                                        float(c.p("emit_power", 1.0)),
                                        spec, (1 + 0j, 0j), [], f"{c.name} output {wl * 1e9:.0f} nm"))
    return out


def folded_fp(p):
    g = folded_geometry(p)
    pts = [g[k] for k in ("IC", "M1", "M2", "E")] + ([g["E_short"]] if "E_short" in g else [])
    m = 0.012
    return (min(x for x, _ in pts) - m, min(y for _, y in pts) - m, max(x for x, _ in pts) + m,
            max(y for _, y in pts) + m)


FOLDED_P = [
    P_len("d_in", "Input coupler → curved mirror M1", 0.113, "Flat input coupler (IC) to the first curved mirror."),
    P_len("d_curved", "Curved-mirror separation M1 → M2", 0.117),
    P_len("d_end", "M2 → end mirror", 0.129, "Flat end mirror (output coupler)."),
    P_len("d_end_short", "M2 → short-λ end mirror (0 = none)", 0.0,
          "Optional dichroic end mirror for wavelengths below the split wavelength (e.g. the pump of an OPO). "
          "The long end mirror is transparent below the split, the short one above it."),
    P_wl("split_wavelength", "Split wavelength (short/long end mirror)", 800e-9),
    P_rad("R_curved", "Curved mirror radius", 0.1, "R > 0 concave."),
    P_ang("aoi", "Angle of incidence on M1/M2", 10.0, "Tangential R cos θ, sagittal R / cos θ."),
    P_choice("fold", "Fold geometry", FOLD_X, [FOLD_X, FOLD_Z], "Drawing only: X and Z folds have the same ABCD model."),
    P_choice("fold_side", "Fold side", SIDE_POS, [SIDE_POS, SIDE_NEG]),
    P_len("crystal_length", "Crystal length (centred between M1 and M2)", 0.01, "0 = no crystal."),
    P_f("crystal_n", "Crystal refractive index", 1.8),
    P_bool("crystal_index_in_mode", "Crystal index in eigenmode and rays", True,
           "Off: the crystal is treated as air (drawing only), e.g. to reproduce a model that ignores it."),
    P_len("crystal_aperture", "Crystal aperture", 2e-3, group="Geometry"),
    P_frac("refl_in", "Input coupler reflectivity", 0.98),
    P_frac("refl_curved", "Curved mirror reflectivity", 0.9995),
    P_frac("refl_end", "End mirror reflectivity", 0.98),
    P_f("extra_loss", "Extra round-trip loss", 0.0),
    P_wl("design_wavelength", "Analysis wavelength (if no beam)", 1064e-9),
    P_bool("emit", "Emit eigenmode output beams", False,
           "Place Gaussian beams equal to the cavity eigenmode at the end mirror (e.g. OPO signal/idler). "
           "Frequency conversion and output power are NOT simulated."),
    ParamDef("emit_wavelengths", "Output wavelengths [nm]", "text", "1064",
             tooltip="Comma separated, e.g. '1178, 588'. Below the split wavelength the beam leaves at the "
                     "short-λ end mirror."),
    P_f("emit_power", "Output beam power (each)", 1.0),
    DIAM(12.7e-3),
]
for _p in FOLDED_P:
    if _p.key in ("refl_in", "refl_curved", "refl_end", "extra_loss", "design_wavelength"):
        _p.group = "Resonator"
    if _p.key.startswith("crystal"):
        _p.group = "Crystal" if _p.key != "crystal_aperture" else "Geometry"
    if _p.key.startswith("emit"):
        _p.group = "Output"
    if _p.key in ("fold", "fold_side"):
        _p.group = "Geometry"
register(ComponentType("folded_cavity", "Folded cavity / OPO (4 mirrors)", "Advanced", "full", FOLDED_P, folded_fp,
                       "cavity_folded", build_folded,
                       "Standing-wave X/Z fold: flat IC, two curved fold mirrors with an optional crystal, flat end "
                       "mirror(s). Eigenmode, stability, FSR, finesse, mode matching; optional eigenmode output beams. "
                       "Nonlinear conversion is not simulated.",
                       "opo folded cavity x z standing wave resonator ppktp shg oscillator",
                       lambda p: folded_geometry(p)["crystal"], is_cavity=True))


def build_aom(c):
    G = float(c.p("rf_freq")) / float(c.p("v_acoustic"))
    eta = float(c.p("efficiency"))
    g = E.Grating(c.id, c.pos, c.axis, clear_ap(c), G, [(0, 1.0 - eta), (int(c.p("order", 1)), eta)], False, c.name, "aom")
    return BuildOutput([g])


register(ComponentType("aom", "Acousto-optic modulator", "Advanced", "full",
                       [ParamDef("rf_freq", "RF frequency", "freq", 80e6, 1e6, 2e9), ParamDef("v_acoustic", "Acoustic velocity [m/s]", "float", 4200.0, 100, 20000),
                        P_frac("efficiency", "1st-order efficiency", 0.8), P_choice("order", "Order", "1", ["1", "-1"]),
                        P_len("diameter", "Aperture", 3e-3, group="Geometry"), CLEAR()],
                       rect(0.03, 0.02), "aom", build_aom,
                       "Bragg deflection angle λf/v (thin grating model); frequency shift not modelled.", "aom acousto optic modulator bragg"))
register(ComponentType("eom", "Electro-optic modulator", "Advanced", "geometric",
                       [P_frac("transmission", "Transmission", 0.95), P_len("diameter", "Aperture", 3e-3, group="Geometry"), CLEAR()],
                       rect(0.04, 0.02), "eom",
                       lambda c: BuildOutput([E.Transparent(c.id, c.pos, c.axis, clear_ap(c), float(c.p("transmission")), None, c.name)]),
                       "Transmits only; phase modulation and crystal refraction not modelled.", "eom electro optic modulator pockels"))


def build_grating(c):
    orders = []
    for part in str(c.p("orders")).split(","):
        if ":" in part:
            m, e = part.split(":")
            orders.append((int(m), float(e)))
    G = float(c.p("grooves")) * 1e3
    return BuildOutput([E.Grating(c.id, c.pos, c.axis, clear_ap(c), G, orders, c.p("mode") == "Reflective", c.name)])


register(ComponentType("grating", "Diffraction grating", "Advanced", "full",
                       [P_f("grooves", "Grooves per mm", 1200.0),
                        ParamDef("orders", "Orders m:efficiency", "text", "-1:0.8, 0:0.1",
                                 tooltip="Positive orders add momentum along local +y. Rotating the grating by 180° reverses this direction."),
                        P_choice("mode", "Type", "Reflective", ["Reflective", "Transmissive"],
                                 "Transmissive orders leave on the far side of the grating. Reflective orders leave on the input side.")] + MIRROR_GEO,
                       mirror_fp, "grating", build_grating, "Grating equation directions + entered efficiencies; anamorphic ABCD.",
                       "grating diffraction ruled holographic", mirror_mount_off))


def build_prism(c):
    a = math.radians(float(c.p("apex")))
    s = float(c.p("side"))
    hx = s * math.sin(a / 2)
    hy = s * math.cos(a / 2)
    cy = hy / 3.0
    pts = [(-hx, -cy), (hx, -cy), (0.0, hy - cy)]
    sol = E.RefractiveSolid(c.id, c.pos, c.axis, s, _n_func(c), bool(c.p("fresnel", False)), c.name)
    wp = [W(c, *p) for p in pts]
    for i in range(3):
        sol.add_segment(wp[i], wp[(i + 1) % 3])
    return BuildOutput([sol])


def prism_fp(p):
    a = math.radians(float(p.get("apex", 60.0)))
    s = float(p.get("side", 0.025))
    hx, hy = s * math.sin(a / 2), s * math.cos(a / 2)
    return (-hx, -hy / 3, hx, 2 * hy / 3)


register(ComponentType("prism", "Prism", "Advanced", "full",
                       [P_f("apex", "Apex angle [deg]", 60.0), P_len("side", "Side length", 0.025), MAT("N-SF11"), NCUST(),
                        P_bool("fresnel", "Fresnel reflections", False)],
                       prism_fp, "prism", build_prism, "Real refracting surfaces with Sellmeier dispersion.", "prism dispersive equilateral"))


def build_slab(c):
    t, D = float(c.p("thickness")), float(c.p("diameter"))
    sol = E.RefractiveSolid(c.id, c.pos, c.axis, D, _n_func(c), bool(c.p("fresnel", False)), c.name)
    h, w = 0.5 * D, 0.5 * t
    pts = [W(c, -w, -h), W(c, w, -h), W(c, w, h), W(c, -w, h)]
    for i in range(4):
        sol.add_segment(pts[i], pts[(i + 1) % 4])
    return BuildOutput([sol])


def slab_fp(p):
    t, D = float(p.get("thickness", 0.003)), float(p.get("diameter", IN))
    return (-0.5 * t, -0.5 * D, 0.5 * t, 0.5 * D)


register(ComponentType("window", "Optical window", "Advanced", "full",
                       [P_len("thickness", "Thickness", 3e-3), P_len("diameter", "Height", IN), MAT("Fused silica"), NCUST(),
                        P_bool("fresnel", "Fresnel reflections (uncoated)", False)],
                       slab_fp, "window", build_slab, "Plane-parallel plate with real refraction (lateral shift, focus shift).",
                       "window plate substrate brewster"))
register(ComponentType("nonlinear_crystal", "Nonlinear crystal", "Advanced", "full",
                       [P_len("thickness", "Length", 0.01), P_len("diameter", "Aperture", 0.004), MAT("Custom"), NCUST(2.2),
                        P_bool("fresnel", "Fresnel reflections", False)],
                       slab_fp, "crystal", build_slab,
                       "Linear refraction only - frequency conversion is NOT simulated.", "nonlinear crystal ppln ktp bbo lbo shg opo"))
register(ComponentType("vacuum_chamber", "Vacuum chamber", "Advanced", "visual",
                       [P_len("width", "Width", 0.3, group="Geometry"), P_len("depth", "Depth", 0.2, group="Geometry")],
                       lambda p: (-0.5 * float(p.get("width", 0.3)), -0.5 * float(p.get("depth", 0.2)),
                                  0.5 * float(p.get("width", 0.3)), 0.5 * float(p.get("depth", 0.2))),
                       "chamber", None, "Drawing only; add 'Optical window' components for its viewports.", "vacuum chamber",
                       default_layer="mechanical"))


def build_custom_abcd(c):
    el = E.ThinLens(c.id, c.pos, c.axis, clear_ap(c), math.inf, math.inf, float(c.p("transmission", 1.0)), c.name)
    import numpy as np
    Mt = np.array([[float(c.p("At")), float(c.p("Bt"))], [float(c.p("Ct")), float(c.p("Dt"))]])
    Ms = np.array([[float(c.p("As")), float(c.p("Bs"))], [float(c.p("Cs")), float(c.p("Ds"))]])
    ft = -1.0 / Mt[1, 0] if abs(Mt[1, 0]) > 1e-15 else math.inf
    el.f_t = ft
    orig = el.interact

    def interact(ray, hit, _orig=orig):
        res = _orig(ray, hit)
        for o in res.outs:
            o.Mt, o.Ms = Mt, Ms
        return res

    el.interact = interact  # type: ignore[assignment]
    out = BuildOutput([el])
    if abs(np.linalg.det(Mt) - 1) > 1e-6 or abs(np.linalg.det(Ms) - 1) > 1e-6:
        out.warnings.append(f"{c.name}: ABCD determinant ≠ 1 (reduced-slope convention expects det = 1 in equal media).")
    return out


register(ComponentType("custom_abcd", "Custom optic (ABCD)", "Advanced", "full",
                       [P_f("At", "A (tangential)", 1.0), P_f("Bt", "B (tangential) [m]", 0.0), P_f("Ct", "C (tangential) [1/m]", 0.0), P_f("Dt", "D (tangential)", 1.0),
                        P_f("As", "A (sagittal)", 1.0), P_f("Bs", "B (sagittal) [m]", 0.0), P_f("Cs", "C (sagittal) [1/m]", 0.0), P_f("Ds", "D (sagittal)", 1.0),
                        P_frac("transmission", "Transmission", 1.0), DIAM(), CLEAR()],
                       plate_fp, "custom", build_custom_abcd,
                       "Thin element: Gaussian uses the entered matrices; rays are deflected by C only.", "custom abcd matrix user"))

# ---------------------------------------------------------------------------
# mechanical (visual only)
# ---------------------------------------------------------------------------


def _mech(tid, name, w, h, sym, kw):
    register(ComponentType(tid, name, "Mechanical", "visual",
                           [P_len("width", "Width", w, group="Geometry"), P_len("depth", "Depth", h, group="Geometry")],
                           lambda p: (-0.5 * float(p.get("width", w)), -0.5 * float(p.get("depth", h)),
                                      0.5 * float(p.get("width", w)), 0.5 * float(p.get("depth", h))),
                           sym, None, "Drawing only - does not interact with light.", kw, default_layer="mechanical"))


_mech("post", "Optical post", 0.0127, 0.0127, "post", "post pedestal")
_mech("post_holder", "Post holder", 0.03, 0.03, "post_holder", "post holder base")
_mech("mirror_mount", "Mirror mount", 0.04, 0.012, "mirror_mount", "kinematic mirror mount")
_mech("lens_mount", "Lens mount", 0.035, 0.01, "lens_mount", "lens mount tube")
_mech("translation_stage", "Translation stage", 0.065, 0.065, "stage", "translation stage linear")
_mech("rotation_stage", "Rotation stage", 0.06, 0.06, "rot_stage", "rotation stage rotary")
_mech("rail", "Optical rail", 0.5, 0.03, "rail", "rail dovetail cage")
_mech("breadboard", "Breadboard", 0.3, 0.3, "breadboard", "breadboard plate")
_mech("table_boundary", "Table boundary", 1.2, 0.9, "boundary", "table edge boundary")
_mech("enclosure", "Experimental enclosure", 0.6, 0.4, "enclosure", "enclosure box cover")
_mech("custom_mech", "Custom mechanical object", 0.05, 0.05, "custom_mech", "custom block mechanical")


def capability_text(cap: str) -> str:
    return {"full": "Ray tracing + Gaussian (ABCD) model",
            "geometric": "Geometric ray model only",
            "visual": "Drawing only (no optical interaction)"}.get(cap, cap)
