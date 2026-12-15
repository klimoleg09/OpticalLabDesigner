"""Scene-level simulation: build physics elements from the scene, trace rays,
propagate Gaussian beams, analyse resonators and mode matching.

Everything here is Qt-free and works on a ``Scene`` (or a modified copy of it,
which is how the optimiser and tolerance analysis evaluate candidates).
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np

from ..physics import abcd
from ..physics.gaussian import BeamState, R_of, w_of
from ..physics.geometry import dot, dist, sub
from ..physics.overlap import mismatch_report, overlap_1d
from ..physics.raytrace import GaussianResult, Segment, TraceResult, TraceSettings, Tracer, propagate_gaussian
from ..physics.resonator import Element as RElement
from ..physics.resonator import Resonator, UnstableResonatorError, linear_cavity, ring_cavity
from . import components as C  # noqa: F401  (registers component types)
from .component import Component
from .scene import Scene


@dataclass
class SimResult:
    trace: TraceResult
    gaussian: GaussianResult | None
    sources: list
    elements: list
    build_warnings: list[str] = field(default_factory=list)
    cavities: dict[str, dict] = field(default_factory=dict)       # cavity id -> summary
    mode_matching: dict[str, dict] = field(default_factory=dict)  # cavity id -> report (first matching source)
    fiber_coupling: dict[str, dict] = field(default_factory=dict)
    detectors: dict[str, list[dict]] = field(default_factory=dict)
    overlays: dict[str, dict] = field(default_factory=dict)

    @property
    def warnings(self) -> list[str]:
        w = list(self.build_warnings) + list(self.trace.warnings)
        if self.gaussian:
            w += self.gaussian.warnings
        for cid, cav in self.cavities.items():
            if cav.get("error"):
                w.append(f"{cav.get('name', cid)}: {cav['error']}")
        seen = set()
        out = []
        for x in w:
            if x not in seen:
                seen.add(x)
                out.append(x)
        return out


def build(scene: Scene) -> tuple[list, list, list[str], dict]:
    elements, sources, warnings, overlays = [], [], [], {}
    for c in scene.simulated_components():
        ct = c.ctype
        if ct.builder is None:
            continue
        try:
            out = ct.builder(c)
        except Exception as exc:  # invalid parameters must not crash the editor
            warnings.append(f"{c.name}: cannot build optical model ({exc}).")
            continue
        elements += out.elements
        sources += out.sources
        warnings += out.warnings
        if out.overlay:
            overlays[c.id] = out.overlay
    return elements, sources, warnings, overlays


def spectral_warnings(scene: Scene, trace) -> list[str]:
    """Light reaching a component at a wavelength its data do not cover:
    outside a catalogue part's specified coating band, or outside the valid
    range of a glass dispersion formula."""
    from ..physics.materials import valid_range
    hits: dict[str, set[float]] = {}
    for s in trace.segments:
        if s.end_comp:
            hits.setdefault(s.end_comp, set()).add(round(s.wavelength, 12))
    out = []
    for cid, wls in hits.items():
        c = scene.components.get(cid)
        if c is None:
            continue
        band = (c.catalog or {}).get("band")
        mats = [c.params.get(k) for k in ("material", "mat1", "mat2") if k in c.params]
        if c.type_id == "catalog_lens" and float(c.params.get("tc2", 0.0) or 0.0) <= 0.0:
            mats = [c.params.get("mat1")]
        for wl in sorted(wls):
            if band and not (band[0] <= wl <= band[1]):
                what = "coating" if c.type_id == "catalog_lens" else "reflectance"
                out.append(f"{c.name}: used at {wl * 1e9:.0f} nm, outside the specified {what} band "
                           f"{band[0] * 1e9:.0f}–{band[1] * 1e9:.0f} nm of {c.catalog.get('part', '')}; "
                           f"the simulation still uses the in-band value.")
            for m in mats:
                rng = valid_range(str(m)) if m else None
                if rng and not (rng[0] <= wl * 1e6 <= rng[1]):
                    out.append(f"{c.name}: {wl * 1e9:.0f} nm is outside the valid range of the {m} dispersion "
                               f"data ({rng[0] * 1e3:.0f}–{rng[1] * 1e3:.0f} nm); refractive index extrapolated.")
    return out


def escape_length(scene: Scene) -> float:
    b = scene.bounds()
    if b is None:
        return 1.0
    return max(0.3, 1.5 * math.hypot(b[2] - b[0], b[3] - b[1]) + 0.2)


def simulate(scene: Scene, gaussian: bool | None = None, aux: bool | None = None) -> SimResult:
    elements, sources, warnings, overlays = build(scene)
    st = TraceSettings(max_interactions=scene.sim.max_interactions, max_segments=scene.sim.max_segments,
                       min_relative_power=scene.sim.min_relative_power, escape_length=escape_length(scene),
                       trace_aux=scene.sim.multi_ray if aux is None else aux)
    trace = Tracer(elements, st).trace(sources)
    if scene.sim.useful_beams_only:
        useful_beams_only(trace)
    do_g = scene.sim.gaussian if gaussian is None else gaussian
    gres = propagate_gaussian(trace, sources, apply_aperture_loss=scene.sim.aperture_power_loss) if do_g else None
    res = SimResult(trace, gres, sources, elements, warnings, overlays=overlays)
    res.build_warnings += spectral_warnings(scene, trace)
    analyse_cavities(scene, res)
    analyse_fibers(res, angle_loss=scene.sim.fiber_angle_loss)
    analyse_detectors(res)
    return res


RETRO_TOLERANCE_DEG = 15.0   # a reflection turning the beam by > 165 deg counts as a back-reflection


def useful_segment_mask(trace: TraceResult, tolerance_deg: float = RETRO_TOLERANCE_DEG) -> list[bool]:
    """Keep forward paths and any back-reflection that ultimately reaches a detector."""
    segs = trace.segments
    cos_tol = math.cos(math.radians(tolerance_deg))
    n = len(segs)
    back = [False] * n
    for s in segs:                       # parents always precede their children
        if s.parent is not None:
            p = segs[s.parent]
            b = back[p.id]
            if not b and s.start_kind in ("reflect", "split") and dot(s.d, p.d) < -cos_tol:
                b = True
            back[s.id] = b
    useful = [s.end_event == "detect" for s in segs]
    for s in reversed(segs):             # children carry larger ids
        if useful[s.id] and s.parent is not None:
            useful[s.parent] = True
    return [not back[i] or useful[i] for i in range(n)]


def useful_beams_only(trace: TraceResult, tolerance_deg: float = RETRO_TOLERANCE_DEG) -> TraceResult:
    """Prune the physical trace for the opt-in idealisation, renumbering surviving segments."""
    segs = trace.segments
    keep = useful_segment_mask(trace, tolerance_deg)
    new_id: dict[int, int] = {}
    kept: list[Segment] = []
    for s in segs:
        if keep[s.id]:
            new_id[s.id] = len(kept)
            kept.append(s)
    for s in kept:
        s.id = new_id[s.id]
        s.parent = None if s.parent is None else new_id[s.parent]
        s.children = [new_id[k] for k in s.children if k in new_id]
    trace.roots = {sid: [new_id[r] for r in rs if r in new_id] for sid, rs in trace.roots.items()}
    trace.hidden_back_reflections += len(segs) - len(kept)
    trace.segments = kept
    return trace


# ---------------------------------------------------------------------------
# resonators
# ---------------------------------------------------------------------------

def cavity_resonator(c: Component, wavelength: float | None = None) -> Resonator:
    wl = float(wavelength if wavelength is not None else c.p("design_wavelength", 1064e-9))
    if c.type_id in ("fabry_perot", "linear_cavity"):
        return linear_cavity(float(c.p("length")), float(c.p("R1")), float(c.p("R2")), wl, float(c.p("n_intra", 1.0)),
                             float(c.p("refl1")), float(c.p("refl2")), float(c.p("extra_loss", 0.0)), c.name)
    if c.type_id in ("ring_cavity", "bowtie_cavity"):
        pts = C.ring_geometry(c)
        Rs = C.ring_curvatures(c)
        refl = C.ring_reflectivities(c)
        n = len(pts)
        lengths, radii, aoi, rr = [], [], [], []
        for i in range(n):
            p0, p1, p2 = pts[i], pts[(i + 1) % n], pts[(i + 2) % n]
            lengths.append(dist(p0, p1))
            d_in = _u(sub(p1, p0))
            d_out = _u(sub(p2, p1))
            aoi.append(0.5 * math.acos(max(-1.0, min(1.0, -dot(d_in, d_out)))))
            radii.append(Rs[(i + 1) % n])
            rr.append(refl[(i + 1) % n])
        return ring_cavity(lengths, radii, aoi, wl, rr, float(c.p("extra_loss", 0.0)), c.name)
    if c.type_id == "folded_cavity":
        return C.folded_resonator(c, wl)
    raise ValueError(f"{c.type_id} is not a cavity")


def _u(v):
    n = math.hypot(*v)
    return (v[0] / n, v[1] / n)


def input_substrate_matrices(c: Component) -> tuple[np.ndarray, np.ndarray, str]:
    """Matrices from the HR plane (as reached in free space by the traced beam)
    through the real substrate into the cavity, for the linear cavity input mirror.

    The traced chief ray treats mirrors as thin, so the incoming q is evaluated
    at the HR surface as if the substrate were air.  Correction: step back the
    substrate thickness in air, propagate it in glass, then refract at the
    curved HR surface (glass -> cavity medium)::

        M = interface(n_sub -> n_cav, R1) . P(t/n_sub) . P(-t)
    """
    if c.type_id not in ("fabry_perot", "linear_cavity") or not bool(c.p("substrate_lens", True)):
        return np.eye(2), np.eye(2), "input substrate neglected"
    nsub = float(c.p("n_sub", 1.45))
    t = float(c.p("t_sub", 6.35e-3))
    ncav = float(c.p("n_intra", 1.0))
    R1 = float(c.p("R1"))
    M = abcd.chain(abcd.free_space(-t, 1.0), abcd.free_space(t, nsub), abcd.interface(nsub, ncav, R1, 0.0, "t"))
    f_eff = -R1 * ncav / (nsub - ncav) if not (math.isinf(R1) or nsub == ncav) else math.inf
    return M, M.copy(), (f"input substrate included: n = {nsub:.4f}, t = {t * 1e3:.2f} mm, "
                         f"curved HR surface acts as lens f ≈ {f_eff * 1e3:.1f} mm")


def analyse_cavities(scene: Scene, res: SimResult) -> None:
    cav_comps = [c for c in scene.simulated_components() if c.ctype.is_cavity]
    if not cav_comps:
        return
    # find incoming chief segments hitting each cavity input coupler from outside
    incoming: dict[str, list[Segment]] = {}
    for seg in res.trace.segments:
        if not seg.chief or seg.end_element is None:
            continue
        el = seg.end_element
        if getattr(el, "role", "") == "cavity_in" and el.cavity_id and seg.end_event in ("split", "transmit", "reflect"):
            from_front = seg.end_info.get("from_front", True)
            if not from_front:
                incoming.setdefault(el.cavity_id, []).append(seg)
    for c in cav_comps:
        segs = incoming.get(c.id, [])
        wl = segs[0].wavelength if segs else float(c.p("design_wavelength", 1064e-9))
        entry: dict = {"name": c.name, "wavelength": wl, "beam_hits": len(segs)}
        try:
            reso = cavity_resonator(c, wl)
            entry["summary"] = reso.summary()
            entry["stable"] = reso.is_stable()
            if not entry["stable"]:
                entry["error"] = "resonator is unstable (no Gaussian eigenmode)"
            entry["resonator"] = reso
        except (ValueError, UnstableResonatorError) as exc:
            entry["error"] = str(exc)
            entry["stable"] = False
        res.cavities[c.id] = entry
        if not segs or not entry.get("stable") or res.gaussian is None:
            continue
        seg = segs[0]
        gs = res.gaussian.end_state(seg)
        if gs is None:
            continue
        Mt, Ms, sub_note = input_substrate_matrices(c)
        n_cav = float(c.p("n_intra", 1.0)) if c.type_id in ("fabry_perot", "linear_cavity") else 1.0
        g_in = gs.transformed(Mt, Ms, n_cav)
        qt_cav = reso.eigen_qh("t")
        qs_cav = reso.eigen_qh("s")
        # misalignment: lateral offset of the chief ray at the input mirror and angle to the cavity axis
        ax = c.axis
        dtheta = math.asin(max(-1.0, min(1.0, ax[0] * seg.d[1] - ax[1] * seg.d[0])))  # signed angle axis -> ray
        rel = sub(seg.p1, c.pos)
        dx = ax[0] * rel[1] - ax[1] * rel[0]   # perpendicular offset of the hit point from the cavity axis
        # The chief ray (offset, angle) must pass through the same substrate
        # matrix as q: the curved HR surface also deflects an off-axis ray.
        # Reduced ray vector (x, n*u): air side n = 1, cavity side n = n_cav.
        v = Mt @ np.array([dx, dtheta])
        dx_c, dtheta_c = float(v[0]), float(v[1]) / n_cav
        rep = mismatch_report(g_in.qt, g_in.qs, qt_cav, qs_cav, wl, n_cav, gs.M2t, gs.M2s, dx=dx_c,
                              dtheta=dtheta_c)
        rep["dx_at_hr"], rep["dtheta_in_air"] = dx, dtheta
        rep["source"] = seg.source_id
        rep["segment"] = seg.id
        rep["assumptions"] = [
            "Spatial overlap of ideal coherent TEM00 fields at the input-mirror HR plane (cavity side).",
            sub_note,
            "Tangential = table plane, sagittal = vertical; principal axes assumed aligned (simple astigmatism).",
            "Misalignment included only in the table plane (offset + tilt of the traced chief ray).",
            "Not included: mirror transmission/impedance matching, resonant build-up, polarisation, higher-order source modes.",
        ]
        if rep.get("M2_warning"):
            rep["assumptions"].append("Source M² ≠ 1: overlap computed for a TEM00 field with the real radius and "
                                      "curvature (approximation, not a rigorous bound on the real "
                                      "fundamental-mode coupling).")
        rep["q_in_t"], rep["q_in_s"] = g_in.qt, g_in.qs
        rep["q_cav_t"], rep["q_cav_s"] = qt_cav, qs_cav
        rep["n"] = n_cav
        res.mode_matching[c.id] = rep


def analyse_fibers(res: SimResult, angle_loss: bool = False) -> None:
    if res.gaussian is None:
        return
    for seg in res.trace.segments:
        el = seg.end_element
        if not seg.chief or el is None or getattr(el, "role", "") != "fiber":
            continue
        gs = res.gaussian.end_state(seg)
        if gs is None:
            continue
        wf = 0.5 * el.mfd
        qf = complex(0.0, math.pi * wf * wf / gs.wavelength)
        tilt = math.atan2(el.axis[0] * seg.d[1] - el.axis[1] * seg.d[0], dot(el.axis, seg.d))
        eta = overlap_1d(gs.qt, qf, gs.wavelength, dx=seg.end_h,
                         dtheta=tilt if angle_loss else 0.0) * overlap_1d(gs.qs, qf, gs.wavelength)
        if angle_loss and dot(el.axis, seg.d) <= 0:
            eta = 0.0
        by_source = res.fiber_coupling.setdefault(el.comp_id, {})
        coupled_power = eta * res.gaussian.power_at(seg)
        if seg.source_id in by_source:
            coupled_power += by_source[seg.source_id]["coupled_power"]
        by_source[seg.source_id] = {
            "eta": eta, "w_t": gs.wt, "w_s": gs.ws, "w_fiber": wf, "offset": seg.end_h,
            "coupled_power": coupled_power, "wavelength": gs.wavelength, "angle": tilt,
            "note": ("Gaussian overlap includes in-plane angular mismatch." if angle_loss
                     else "Gaussian overlap with a flat-phase fibre mode; angle mismatch disabled.")}


def analyse_detectors(res: SimResult) -> None:
    for seg in res.trace.segments:
        if seg.end_event != "detect":
            continue
        d = {"source": seg.source_id, "power": seg.power, "offset": seg.end_h, "chief": seg.chief,
             "wavelength": seg.wavelength}
        if res.gaussian and seg.chief:
            d["power"] = res.gaussian.power_at(seg)
            gs = res.gaussian.end_state(seg)
            if gs is not None:
                d.update({"w_t": gs.wt, "w_s": gs.ws, "R_t": gs.Rt})
        res.detectors.setdefault(seg.end_comp or "", []).append(d)


# ---------------------------------------------------------------------------
# beam-path utilities used by plots, constraints and the optimiser
# ---------------------------------------------------------------------------

@dataclass
class PathSample:
    s: np.ndarray          # cumulative geometric path coordinate [m]
    wt: np.ndarray
    ws: np.ndarray
    Rt: np.ndarray
    opl: np.ndarray        # cumulative optical path length
    marks: list[tuple[float, str, str]]  # (s, label, component id)


def sample_path(res: SimResult, path: list[Segment], npts: int = 120) -> PathSample | None:
    if res.gaussian is None:
        return None
    S, WT, WS, RT, OPL = [], [], [], [], []
    marks: list[tuple[float, str, str]] = []
    comp_names = {getattr(e, "comp_id", None): getattr(e, "label", "") for e in res.elements}
    src_label = {s.comp_id: s.label for s in res.sources}
    for k, seg in enumerate(path):
        st = res.gaussian.start.get(seg.id)
        if st is None:
            break
        s, wt, ws = res.gaussian.sample(seg, npts)
        S.append(seg.cum_geom + s)
        WT.append(wt)
        WS.append(ws)
        q = st.qt + s / st.n
        inv = 1.0 / q
        with np.errstate(divide="ignore"):
            RT.append(np.where(np.abs(inv.real) > 1e-15, st.n / np.where(inv.real == 0, 1, inv.real), np.inf))
        OPL.append(seg.cum_opt + s * seg.n)
        if k == 0:
            marks.append((seg.cum_geom, src_label.get(seg.source_id, "source"), seg.source_id))
        if seg.end_comp is not None:
            el = seg.end_element
            marks.append((seg.cum_geom + seg.length, (el.label if el is not None else comp_names.get(seg.end_comp, "")), seg.end_comp))
    if not S:
        return None
    return PathSample(np.concatenate(S), np.concatenate(WT), np.concatenate(WS), np.concatenate(RT),
                      np.concatenate(OPL), marks)


def path_description(res: SimResult, path: list[Segment]) -> str:
    names = []
    src_label = {s.comp_id: s.label for s in res.sources}
    if path:
        names.append(src_label.get(path[0].source_id, "source"))
    for seg in path:
        if seg.end_element is not None:
            tag = {"reflect": " (R)", "split": "", "transmit": "", "refract": ""}.get(seg.end_event, f" ({seg.end_event})")
            nxt = path[path.index(seg) + 1].start_kind if path.index(seg) + 1 < len(path) else ""
            tag = " (R)" if nxt == "reflect" else (" (T)" if seg.end_event == "split" else tag)
            names.append(seg.end_element.label + tag)
        else:
            names.append("∞")
    out = " → ".join(names)
    return out if len(out) < 160 else out[:157] + "…"


def beam_distance(res: SimResult, a: str, b: str) -> tuple[float, float] | None:
    """(geometric, optical) path length along the chief ray between the first
    interaction with component a and the following interaction with b."""
    for sid in res.trace.roots:
        for path in res.trace.leaf_paths(sid):
            ia = ib = None
            for k, seg in enumerate(path):
                if ia is None:
                    if k == 0 and seg.source_id == a:
                        ia = -1          # distance measured from the source output plane
                    elif seg.end_comp == a:
                        ia = k
                        continue
                    else:
                        continue
                if seg.end_comp == b:
                    ib = k
                    break
            if ia is not None and ib is not None:
                s0 = path[ia].cum_geom + path[ia].length if ia >= 0 else 0.0
                o0 = path[ia].cum_opt + path[ia].length * path[ia].n if ia >= 0 else 0.0
                s1 = path[ib].cum_geom + path[ib].length
                o1 = path[ib].cum_opt + path[ib].length * path[ib].n
                return s1 - s0, o1 - o0
    return None


def incoming_direction(res: SimResult, cid: str) -> tuple[float, float] | None:
    for seg in res.trace.segments:
        if seg.chief and seg.end_comp == cid:
            return seg.d
    return None


def beam_state_at(res: SimResult, cid: str) -> BeamState | None:
    if res.gaussian is None:
        return None
    for seg in res.trace.segments:
        if seg.chief and seg.end_comp == cid:
            return res.gaussian.end_state(seg)
    return None
