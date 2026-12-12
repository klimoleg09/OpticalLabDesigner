"""Example projects and built-in assemblies (programmatic, always consistent
with the current component definitions).

Orientation reminders (see ARCHITECTURE.md):
* sources emit along their axis (angle 0 = +x);
* lenses, waveplates, stops: axis along the beam;
* mirrors: the reflecting side faces +axis, so a mirror at 135° folds a beam
  travelling +x into +y, a mirror at -45° folds +y into +x;
* cube splitters at 0°: +x transmitted, reflected into +y (and +y -> +x).
"""
from __future__ import annotations

from . import components as _components  # noqa: F401  (registers the component types)
from .component import make_component
from .scene import DistanceConstraint, Scene, new_id

Y0 = 0.4625  # a hole row on the default 25 mm metric table


def _scene(title: str, desc: str, gaussian=False) -> Scene:
    s = Scene()
    s.metadata["title"] = title
    s.metadata["description"] = desc
    s.sim.gaussian = gaussian
    return s


def _add(s: Scene, tid, x, y, angle=0.0, name=None, **p):
    return s.add(make_component(tid, x, y, angle, name, **p))


def single_lens() -> Scene:
    s = _scene("Single lens focusing", "A collimated HeNe beam focused by an ideal f = 100 mm lens onto a screen.", True)
    _add(s, "laser", 0.10, Y0, 0, "HeNe 633 nm", wavelength=632.8e-9, w0=0.5e-3)
    _add(s, "thin_lens_pos", 0.40, Y0, 0, "L1", focal_length=0.1)
    _add(s, "screen", 0.50, Y0, 0, "Screen at focus")
    return s


def telescope() -> Scene:
    s = _scene("Kepler telescope (3× expander)", "f1 = 50 mm, f2 = 150 mm separated by f1 + f2 = 200 mm.", True)
    _add(s, "laser", 0.10, Y0, 0, "Nd:YAG 1064 nm", wavelength=1064e-9, w0=0.4e-3)
    a = _add(s, "thin_lens_pos", 0.35, Y0, 0, "L1 f=50", focal_length=0.05)
    b = _add(s, "thin_lens_pos", 0.55, Y0, 0, "L2 f=150", focal_length=0.15)
    _add(s, "beam_profiler", 1.00, Y0, 0, "Profiler")
    s.constraints.append(DistanceConstraint(new_id("k"), a.id, b.id, 0.2, "ref", True))
    return s


def four_f() -> Scene:
    s = _scene("4f imaging system", "Object plane (iris) imaged 1:1 by two f = 100 mm lenses.", False)
    s.sim.multi_ray = True
    _add(s, "point_source", 0.20, Y0, 0, "Object point", wavelength=532e-9, fan_angle=4.0, n_rays=9)
    _add(s, "thin_lens_pos", 0.30, Y0, 0, "L1 f=100", focal_length=0.1)
    _add(s, "thin_lens_pos", 0.50, Y0, 0, "L2 f=100", focal_length=0.1)
    _add(s, "screen", 0.60, Y0, 0, "Image plane")
    return s


def mach_zehnder() -> Scene:
    s = _scene("Mach–Zehnder interferometer (geometry)",
               "Beam paths only - interference is NOT simulated (no field/phase summation).", False)
    y1, y2 = 0.3125, 0.6125
    _add(s, "laser", 0.08, y1, 0, "Laser 532 nm", wavelength=532e-9, w0=0.4e-3)
    _add(s, "cube_bs", 0.3125, y1, 0, "BS1")
    _add(s, "plane_mirror", 0.6125, y1, 135, "M1")
    _add(s, "plane_mirror", 0.3125, y2, -45, "M2")
    _add(s, "cube_bs", 0.6125, y2, 0, "BS2")
    _add(s, "screen", 0.90, y2, 0, "Output A")
    _add(s, "screen", 0.6125, 0.85, 90, "Output B")
    return s


def beam_measurement() -> Scene:
    s = _scene("Beam propagation measurement",
               "Focused beam with knife edge and beam profiler for a caustic measurement.", True)
    _add(s, "laser", 0.10, Y0, 0, "Laser 1064 nm", wavelength=1064e-9, w0=0.6e-3)
    _add(s, "thin_lens_pos", 0.30, Y0, 0, "L f=200", focal_length=0.2)
    _add(s, "knife_edge", 0.50, Y0, 0, "Knife edge", edge=0.0005)
    _add(s, "beam_profiler", 0.70, Y0, 0, "Beam profiler")
    s.sim.gaussian_scale = 10.0
    return s


def mode_matching() -> Scene:
    s = _scene("Two-lens mode matching into a linear cavity",
               "Use Analysis → Optimise mode matching to find lens positions (or inventory focal lengths).", True)
    _add(s, "laser", 0.05, Y0, 0, "Laser 1064 nm", wavelength=1064e-9, w0=0.4e-3)
    _add(s, "thin_lens_pos", 0.30, Y0, 0, "MM lens 1", focal_length=0.1)
    _add(s, "thin_lens_pos", 0.50, Y0, 0, "MM lens 2", focal_length=0.2)
    _add(s, "linear_cavity", 0.80, Y0, 0, "Cavity", length=0.1, R1=0.15, R2=0.15, refl1=0.99, refl2=0.99,
         design_wavelength=1064e-9)
    s.sim.gaussian_scale = 5.0
    return s


def linear_fp() -> Scene:
    s = _scene("Linear Fabry–Pérot cavity", "Short FP cavity (L = 49 mm, R = 50 mm) with one matching lens.", True)
    _add(s, "laser", 0.05, Y0, 0, "Laser 1064 nm", wavelength=1064e-9, w0=0.5e-3)
    _add(s, "thin_lens_pos", 0.40, Y0, 0, "Matching lens", focal_length=0.25)
    _add(s, "fabry_perot", 0.62, Y0, 0, "FPI", length=0.049, R1=0.05, R2=0.05, refl1=0.98, refl2=0.98,
         design_wavelength=1064e-9)
    _add(s, "photodiode", 0.80, Y0, 0, "Transmission PD")
    s.sim.gaussian_scale = 5.0
    return s


def folded_path() -> Scene:
    s = _scene("Folded beam path", "Two 45° fold mirrors (Z fold) followed by a lens.", True)
    _add(s, "laser", 0.08, 0.2125, 0, "Laser 780 nm", wavelength=780e-9, w0=0.5e-3)
    _add(s, "plane_mirror", 0.5125, 0.2125, 135, "Fold 1")
    _add(s, "plane_mirror", 0.5125, 0.6125, -45, "Fold 2")
    _add(s, "thin_lens_pos", 0.75, 0.6125, 0, "L f=200", focal_length=0.2)
    _add(s, "screen", 0.95, 0.6125, 0, "Screen")
    return s


def full_table() -> Scene:
    s = _scene("Full optical table", "Laser, isolator, power control (HWP + PBS), telescope, fold mirrors, "
               "mode matching into a Fabry–Pérot cavity, monitor photodiode and beam dump.", True)
    y = 0.1625
    _add(s, "laser", 0.10, y, 0, "Laser 1064 nm", wavelength=1064e-9, w0=0.35e-3, polarization=0.0)
    _add(s, "isolator", 0.30, y, 0, "Isolator")
    _add(s, "hwp", 0.38, y, 0, "λ/2", axis_angle=10.0)
    _add(s, "pbs", 0.4625, y, 0, "PBS")
    _add(s, "beam_dump", 0.4625, 0.30, 90, "Dump")
    _add(s, "thin_lens_pos", 0.55, y, 0, "Tele L1 f=50", focal_length=0.05)
    _add(s, "thin_lens_pos", 0.70, y, 0, "Tele L2 f=100", focal_length=0.1)
    _add(s, "plane_mirror", 0.9625, y, 135, "M1")
    _add(s, "plane_mirror", 0.9625, 0.5125, 45, "M2")
    _add(s, "thin_lens_pos", 0.80, 0.5125, 180, "MM lens f=300", focal_length=0.3)
    _add(s, "fabry_perot", 0.45, 0.5125, 180, "FP cavity", length=0.1, R1=0.25, R2=0.25, refl1=0.99, refl2=0.99,
         design_wavelength=1064e-9)
    _add(s, "photodiode", 0.25, 0.5125, 180, "Trans. PD")
    for x, yy in ((0.30, y), (0.4625, y), (0.9625, y), (0.9625, 0.5125)):
        p = make_component("post_holder", x, yy - 0.0, 0, "Post")
        p.layer = "mechanical"
        p.show_label = False
        p.simulate = False
        s.add(p)
    s.sim.gaussian_scale = 4.0
    return s


EXAMPLES = {
    "single_lens": ("Single lens", single_lens),
    "telescope": ("Kepler telescope", telescope),
    "four_f": ("4f imaging system", four_f),
    "mach_zehnder": ("Mach–Zehnder interferometer (geometry only)", mach_zehnder),
    "beam_measurement": ("Beam propagation measurement", beam_measurement),
    "mode_matching": ("Two-lens mode matching into a cavity", mode_matching),
    "linear_fp": ("Linear Fabry–Pérot cavity", linear_fp),
    "folded_path": ("Folded beam path", folded_path),
    "full_table": ("Full optical table", full_table),
}


def _rel(comps, constraints=()):
    return {"components": [c.to_dict() for c in comps], "constraints": list(constraints)}


def builtin_assemblies() -> list[dict]:
    out = []
    a = make_component("thin_lens_pos", 0.0, 0.0, 0, "Tele L1", focal_length=0.05)
    b = make_component("thin_lens_pos", 0.15, 0.0, 0, "Tele L2", focal_length=0.1)
    out.append({"name": "Kepler telescope 2× (f 50 / 100 mm)",
                "description": "Two lenses separated by f1 + f2 with a locked distance constraint.",
                **_rel([a, b], [{"a": a.id, "b": b.id, "target": 0.15, "mode": "ref", "locked": True}])})
    a = make_component("thin_lens_pos", 0.0, 0.0, 0, "4f L1", focal_length=0.1)
    b = make_component("thin_lens_pos", 0.2, 0.0, 0, "4f L2", focal_length=0.1)
    out.append({"name": "4f relay (f = 100 mm)", "description": "1:1 relay, lenses 2f apart.",
                **_rel([a, b], [{"a": a.id, "b": b.id, "target": 0.2, "mode": "ref", "locked": True}])})
    a = make_component("plane_mirror", 0.0, 0.0, 135, "Fold A")
    b = make_component("plane_mirror", 0.0, 0.1, -45, "Fold B")
    out.append({"name": "Beam walk / Z-fold mirror pair", "description": "Two 45° mirrors for beam steering.",
                **_rel([a, b])})
    a = make_component("hwp", 0.0, 0.0, 0, "λ/2")
    b = make_component("pbs", 0.05, 0.0, 0, "PBS")
    d = make_component("beam_dump", 0.05, 0.06, 90, "Dump")
    out.append({"name": "Power control (λ/2 + PBS + dump)", "description": "Variable attenuator.", **_rel([a, b, d])})
    a = make_component("thin_lens_pos", 0.0, 0.0, 0, "MM lens 1", focal_length=0.1)
    b = make_component("thin_lens_pos", 0.2, 0.0, 0, "MM lens 2", focal_length=0.2)
    out.append({"name": "Mode-matching lens pair", "description": "Starting point for optimisation.", **_rel([a, b])})
    return out
