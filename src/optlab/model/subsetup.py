"""Optional input binding for editable optical subprojects."""
from __future__ import annotations

import math

from .components import folded_geometry
from .scene import Scene
from .simulation import simulate


def feed_fibre_source(parent: Scene, child: Scene, coupler_id: str, emitter_id: str) -> float:
    """Apply the coupled power at the child emitter's selected wavelength.

    The fibre is treated as single-mode: it relaunches its guided mode, so
    the external free-space q is not propagated through the fibre. Multiple
    hits at a wavelength are summed as powers.
    """
    emitter = child.get(emitter_id)
    coupler = parent.get(coupler_id)
    if emitter is None or emitter.type_id not in ("fiber_output", "fiber_collimator"):
        raise ValueError("Select an emitting fibre in the internal setup.")
    if coupler is None or coupler.type_id != "fiber_coupler":
        raise ValueError("Select a fibre coupler on the parent table.")
    # A display idealisation must not erase light that physically reaches the fibre.
    physical = parent.clone()
    physical.sim.useful_beams_only = False
    result = simulate(physical, gaussian=True, aux=False)
    wavelength = emitter.p("wavelength")
    hits = result.fiber_coupling.get(coupler_id, {}).values()
    power = sum(hit["coupled_power"] for hit in hits if abs(hit["wavelength"] - wavelength) <= 0.05e-9)
    emitter.params["mfd"] = coupler.p("mfd")
    emitter.params["power"] = power
    return power


def align_folded_layout(parent_cavity, child: Scene):
    """Refresh the individual optics of the generated OPO alignment layout."""
    g = folded_geometry(parent_cavity.params)
    u0, u1, u2 = g["u_in"], g["u1"], g["u2"]
    back = (-u2[0], -u2[1])
    axes = {"IC": u0, "M1": (u1[0] - u0[0], u1[1] - u0[1]),
            "M2": (u2[0] - u1[0], u2[1] - u1[1]), "E": back, "E_short": back, "crystal": u1}
    prefixes = {"IC": "IC ", "M1": "M1 ", "M2": "M2 ", "E": "IR end",
                "E_short": "VIS end", "crystal": "PPKTP"}
    by_role = child.metadata.get("opo_roles") or {
        role: c.id for role, prefix in prefixes.items()
        for c in child.components.values() if c.name.startswith(prefix)
    }
    if len(by_role) < 5:
        raise ValueError("This internal layout lacks the standard OPO optical elements.")
    child.metadata["opo_roles"] = by_role
    for role, cid in by_role.items():
        optic = child.get(cid)
        if optic is None or role not in axes:
            continue
        if role not in g:
            optic.visible = optic.simulate = False
            continue
        optic.x, optic.y = g[role]
        optic.angle = math.degrees(math.atan2(axes[role][1], axes[role][0]))
        if role == "crystal":
            optic.params.update(thickness=parent_cavity.p("crystal_length"), diameter=parent_cavity.p("crystal_aperture"),
                                n_custom=parent_cavity.p("crystal_n"))
            optic.simulate = bool(parent_cavity.p("crystal_index_in_mode"))
        else:
            optic.params["diameter"] = parent_cavity.p("diameter")
            if role in ("M1", "M2"):
                optic.params.update(roc=parent_cavity.p("R_curved"), reflectivity=parent_cavity.p("refl_curved"))
            elif role == "E_short":
                optic.params.update(cutoff=parent_cavity.p("split_wavelength"), R_band=parent_cavity.p("refl_end"))
                optic.visible = optic.simulate = True
            else:
                reflectivity = parent_cavity.p("refl_in" if role == "IC" else "refl_end")
                optic.params.update(reflectivity=reflectivity, transmission=1 - reflectivity)
