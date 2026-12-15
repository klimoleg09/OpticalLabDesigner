"""Numerical alignment and power diagnostics on a copy or a completed trace."""
from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np

from ..physics.geometry import dot
from ..physics.overlap import overlap_1d
from .optimize import Cancelled
from .simulation import simulate


@dataclass
class PowerRow:
    component: str
    visits: int = 0
    incident: float = 0.0
    captured: float = 0.0
    blocked: float = 0.0
    aperture_loss: float = 0.0
    unaccounted: float = 0.0
    ports: dict[str, float] = field(default_factory=dict)


def power_balance(scene, result, source_id, wavelength, *, gaussian=True):
    """Accumulate chief-ray power per element and output type, counting every visit."""
    data = {}
    trace = result.trace

    def power(segment):
        return result.gaussian.power_at(segment) if gaussian and result.gaussian else segment.power

    for seg in trace.chief_segments(source_id):
        if not math.isclose(seg.wavelength, wavelength, abs_tol=0.01e-9, rel_tol=0):
            continue
        component = scene.get(seg.end_comp)
        name = component.name if component else seg.end_comp or "Escaped beam"
        row = data.setdefault(seg.end_comp, PowerRow(name))
        children = [trace.segments[idx] for idx in seg.children if trace.segments[idx].chief]
        incident = power(seg)
        outgoing = 0.0
        aperture_loss = 0.0
        row.visits += 1
        row.incident += incident
        for child in children:
            p = power(child)
            row.ports[child.start_kind] = row.ports.get(child.start_kind, 0.0) + p
            outgoing += p
            if gaussian and result.gaussian and abs(seg.power) > 0:
                aperture_loss += max(0.0, child.power / seg.power * incident - p)
        row.aperture_loss += aperture_loss
        if seg.end_event == "detect":
            row.captured += incident
        elif seg.end_event in ("block", "absorb") and not children:
            row.blocked += incident
        elif seg.end_event == "escape":
            row.ports["escape"] = row.ports.get("escape", 0.0) + incident
        else:
            row.unaccounted += max(0.0, incident - outgoing - aperture_loss)
    return list(data.values())


def fibre_alignment_map(qt, qs, wavelength, mfd, offset, tilt, dx_um, angle_mrad):
    """Power overlap at the fibre face on a grid of extra shift and in-plane tilt."""
    target_q = complex(0, math.pi * (mfd / 2)**2 / wavelength)
    sagittal = overlap_1d(qs, target_q, wavelength)
    return np.array([[sagittal * overlap_1d(qt, target_q, wavelength, dx=offset + dx * 1e-6,
                                           dtheta=tilt + angle * 1e-3)
                      for dx in dx_um] for angle in angle_mrad])


def spectrometer_scan(scene, grating_id, camera_id, wavelength, kind, steps, progress=None, cancelled=None):
    """Sweep fixed component adjustments and measure only the beam from grating order +1."""
    if kind not in ("angle", "focus"):
        raise ValueError("Select a grating-angle or camera-focus scan.")
    work = scene.clone()
    work.sim.useful_beams_only = False
    grating, camera = work.get(grating_id), work.get(camera_id)
    if grating is None or grating.type_id != "grating" or camera is None or camera.type_id != "camera":
        raise ValueError("Choose a diffraction grating and a camera.")
    theta, position, axis = grating.angle, camera.pos, camera.axis
    rows = []
    for i, step in enumerate(steps):
        if cancelled is not None and cancelled():
            raise Cancelled()
        if kind == "angle":
            grating.angle = theta + float(step)
        else:
            camera.x = position[0] + float(step) * 1e-3 * axis[0]
            camera.y = position[1] + float(step) * 1e-3 * axis[1]
        result = simulate(work, gaussian=True, aux=False)
        hits = []
        for hit in result.trace.chief_segments():
            if hit.end_comp != camera.id or hit.end_event != "detect" or abs(hit.wavelength - wavelength) > 0.05e-9:
                continue
            path = result.trace.path_to(hit.id)
            for incoming, outgoing in zip(path, path[1:]):
                if incoming.end_comp != grating.id or outgoing.start_kind != "diffract":
                    continue
                tangent = (-grating.axis[1], grating.axis[0])
                m = (dot(outgoing.d, tangent) - dot(incoming.d, tangent)) / (hit.wavelength * grating.p("grooves") * 1e3)
                if math.isclose(m, 1, abs_tol=1e-8):
                    state = result.gaussian.end_state(hit)
                    if state is not None:
                        hits.append((result.gaussian.power_at(hit), hit.end_h, state.wt, state.ws))
                break
        rows.append((float(step), *max(hits)) if hits else (float(step), 0.0, math.nan, math.nan, math.nan))
        if progress is not None:
            progress((i + 1) / len(steps), 0.0)
    return np.asarray(rows)
