"""2-D sequential-free (non-sequential) geometrical ray tracer and Gaussian
beam propagation along the traced chief-ray tree.

* The first surface hit along a ray is found by intersecting with *all*
  surfaces (vectorised NumPy broad phase), never by insertion order.
* Branching (beam splitters, Fresnel reflections, gratings) creates a tree.
* Protection: maximum interactions per branch, maximum total segments,
  minimum relative power, closed-path detection (surface + position +
  direction revisited => the branch is terminated with event 'loop').
* Gaussian beams are propagated along the *chief* ray tree only: each
  segment stores the ABCD matrices of the interaction that created it.
"""
from __future__ import annotations

import math
import time
from collections import deque
from dataclasses import dataclass, field

import numpy as np

from .elements import Element, Hit, RayState, Source, Stop, Surface
from .gaussian import BeamState, R_of, w_of, waist_of
from .geometry import Vec, add, dot, mul

TWO_PI = 2.0 * math.pi


@dataclass
class TraceSettings:
    max_interactions: int = 250
    max_segments: int = 20000
    min_relative_power: float = 1e-6
    eps: float = 1e-9
    escape_length: float = 1.0
    loop_position_tol: float = 1e-7
    trace_aux: bool = True


@dataclass
class Segment:
    id: int
    source_id: str
    parent: int | None
    p0: Vec
    p1: Vec
    d: Vec
    n: float
    power: float
    wavelength: float
    jones: tuple[complex, complex]
    length: float
    cum_geom: float
    cum_opt: float
    depth: int
    chief: bool
    Mt_in: np.ndarray
    Ms_in: np.ndarray
    start_kind: str = "source"
    start_comp: str | None = None
    end_event: str = "escape"
    end_comp: str | None = None
    end_theta: float = 0.0
    end_h: float = 0.0
    end_info: dict = field(default_factory=dict)
    end_element: Element | None = None
    end_surface_tag: str = ""
    children: list[int] = field(default_factory=list)
    note: str = ""


@dataclass
class TraceResult:
    segments: list[Segment] = field(default_factory=list)
    roots: dict[str, list[int]] = field(default_factory=dict)  # source id -> [chief root, aux roots...]
    warnings: list[str] = field(default_factory=list)
    elapsed: float = 0.0
    truncated: bool = False
    hidden_back_reflections: int = 0   # segments removed by simulation.useful_beams_only()

    def chief_segments(self, source_id: str | None = None) -> list[Segment]:
        return [s for s in self.segments if s.chief and (source_id is None or s.source_id == source_id)]

    def path_to(self, seg_id: int) -> list[Segment]:
        out = []
        cur: int | None = seg_id
        while cur is not None:
            s = self.segments[cur]
            out.append(s)
            cur = s.parent
        return out[::-1]

    def leaf_paths(self, source_id: str) -> list[list[Segment]]:
        roots = self.roots.get(source_id)
        if not roots:
            return []
        paths: list[list[Segment]] = []
        stack = [(roots[0], [])]
        while stack:
            sid, acc = stack.pop()
            s = self.segments[sid]
            acc2 = acc + [s]
            kids = [k for k in s.children if self.segments[k].chief]
            if not kids:
                paths.append(acc2)
            else:
                for k in reversed(kids):
                    stack.append((k, acc2))
        return paths


class Tracer:
    def __init__(self, elements: list[Element], settings: TraceSettings | None = None):
        self.elements = elements
        self.settings = settings or TraceSettings()
        self.seg_surfs: list[Surface] = []
        self.arc_surfs: list[Surface] = []
        uid = 0
        for e in elements:
            for s in e.surfaces:
                s.uid = uid
                uid += 1
                (self.seg_surfs if s.kind == "seg" else self.arc_surfs).append(s)
        if self.seg_surfs:
            self.A = np.array([s.a for s in self.seg_surfs], dtype=float)
            self.E = np.array([(s.b[0] - s.a[0], s.b[1] - s.a[1]) for s in self.seg_surfs], dtype=float)
        else:
            self.A = np.zeros((0, 2))
            self.E = np.zeros((0, 2))
        self.uids = np.array([s.uid for s in self.seg_surfs], dtype=int)

    # ------------------------------------------------------------------
    def first_hit(self, p: Vec, d: Vec, exclude: frozenset = frozenset()) -> Hit | None:
        """Nearest surface along the ray.  Surfaces at (numerically) zero distance
        are accepted unless they were already hit at this point (``exclude``), so
        coincident thin elements (e.g. a waveplate touching a lens) are all applied."""
        eps = self.settings.eps
        best_t = math.inf
        best: Surface | None = None
        if len(self.seg_surfs):
            px, py = p
            dx, dy = d
            Ex, Ey = self.E[:, 0], self.E[:, 1]
            denom = dx * Ey - dy * Ex
            Apx = self.A[:, 0] - px
            Apy = self.A[:, 1] - py
            with np.errstate(divide="ignore", invalid="ignore"):
                t = (Apx * Ey - Apy * Ex) / denom
                s = (Apx * dy - Apy * dx) / denom
            valid_t = t > eps
            if exclude:
                near = (np.abs(t) <= eps) & ~np.isin(self.uids, list(exclude))
                valid_t = valid_t | near
            ok = (np.abs(denom) > 1e-18) & valid_t & (s >= -1e-12) & (s <= 1.0 + 1e-12)
            if ok.any():
                idx = np.where(ok)[0]
                j = idx[np.argmin(t[idx])]
                best_t = float(t[j])
                best = self.seg_surfs[j]
        for sf in self.arc_surfs:
            ox, oy = p[0] - sf.c[0], p[1] - sf.c[1]
            b = d[0] * ox + d[1] * oy
            c = ox * ox + oy * oy - sf.r * sf.r
            disc = b * b - c
            if disc < 0:
                continue
            sq = math.sqrt(disc)
            for tt in (-b - sq, -b + sq):
                if tt >= best_t:
                    continue
                if tt <= eps and not (exclude and abs(tt) <= eps and sf.uid not in exclude):
                    continue
                hx, hy = p[0] + tt * d[0], p[1] + tt * d[1]
                ang = math.atan2(hy - sf.c[1], hx - sf.c[0])
                rel = (ang - sf.phi0) % TWO_PI
                if rel <= (sf.phi1 - sf.phi0) + 1e-12:
                    best_t = tt
                    best = sf
                    break
        if best is None:
            return None
        return Hit(best_t, (p[0] + best_t * d[0], p[1] + best_t * d[1]), best)

    # ------------------------------------------------------------------
    def trace(self, sources: list[Source]) -> TraceResult:
        t0 = time.perf_counter()
        st = self.settings
        res = TraceResult()
        segs = res.segments
        I = np.eye(2)
        for src in sources:
            starts = [(src.origin, src.direction, True)]
            if st.trace_aux:
                starts += [(o, d, False) for (o, d) in src.aux_rays]
            res.roots[src.comp_id] = []
            for (o, d, chief) in starts:
                queue: deque = deque()
                queue.append((RayState(o, d, 1.0, src.power, src.wavelength, src.jones), None, I, I, "source",
                              src.comp_id, 0.0, 0.0, 0, set(), frozenset()))
                first = True
                while queue:
                    if len(segs) >= st.max_segments:
                        res.truncated = True
                        res.warnings.append(f"Maximum number of ray segments ({st.max_segments}) reached - trace truncated.")
                        queue.clear()
                        break
                    ray, parent, Mt, Ms, kind, comp, cg, co, depth, seen, excl = queue.popleft()
                    hit = self.first_hit(ray.p, ray.d, excl)
                    seg_id = len(segs)
                    if hit is None:
                        L = st.escape_length
                        p1 = add(ray.p, mul(ray.d, L))
                        seg = Segment(seg_id, src.comp_id, parent, ray.p, p1, ray.d, ray.n, ray.power, ray.wavelength,
                                      ray.jones, L, cg, co, depth, chief, Mt, Ms, kind, comp, "escape")
                        segs.append(seg)
                    else:
                        el = hit.surface.element
                        seg = Segment(seg_id, src.comp_id, parent, ray.p, hit.point, ray.d, ray.n, ray.power,
                                      ray.wavelength, ray.jones, hit.t, cg, co, depth, chief, Mt, Ms, kind, comp,
                                      "", el.comp_id, end_element=el, end_surface_tag=hit.surface.tag)
                        segs.append(seg)
                        key = (hit.surface.uid, round(hit.point[0] / st.loop_position_tol),
                               round(hit.point[1] / st.loop_position_tol), round(ray.d[0] * 1e7), round(ray.d[1] * 1e7))
                        if key in seen:
                            seg.end_event = "loop"
                            seg.note = "closed optical path detected - branch terminated"
                        elif depth + 1 > st.max_interactions:
                            seg.end_event = "limit"
                            seg.note = "maximum interaction count reached"
                            res.warnings.append(f"Interaction limit reached on a branch of source {src.label or src.comp_id}.")
                        else:
                            inter = el.interact(ray, hit)
                            seg.end_event = inter.event
                            seg.end_theta = inter.theta
                            seg.end_h = inter.h
                            seg.end_info = dict(inter.info)
                            seen2 = seen | {key}
                            excl2 = (excl | {hit.surface.uid}) if hit.t <= st.eps else frozenset({hit.surface.uid})
                            for k, out in enumerate(inter.outs):
                                if out.power < st.min_relative_power * src.power:
                                    continue
                                n_new = out.n if out.n is not None else ray.n
                                jn = out.jones if out.jones is not None else ray.jones
                                nr = RayState(hit.point, out.d, n_new, out.power, ray.wavelength, jn)
                                queue.append((nr, seg_id, out.Mt, out.Ms, out.kind, el.comp_id,
                                              cg + hit.t, co + hit.t * ray.n, depth + 1,
                                              seen2 if len(inter.outs) == 1 else set(seen2), excl2))
                    if parent is not None:
                        segs[parent].children.append(seg_id)
                    elif first:
                        res.roots[src.comp_id].append(seg_id)
                        first = False
        res.elapsed = time.perf_counter() - t0
        return res


# ---------------------------------------------------------------------------
# Gaussian propagation along the chief-ray tree
# ---------------------------------------------------------------------------

@dataclass
class GaussianResult:
    start: dict[int, BeamState] = field(default_factory=dict)   # state at segment start (after interaction)
    warnings: list[str] = field(default_factory=list)
    notes: dict[int, dict] = field(default_factory=dict)        # per segment: info at its end element
    aperture_throughput: dict[int, float] = field(default_factory=dict)

    def power_at(self, seg: Segment) -> float:
        return seg.power * self.aperture_throughput.get(seg.id, 1.0)

    def end_state(self, seg: Segment) -> BeamState | None:
        st = self.start.get(seg.id)
        return None if st is None else st.propagated(seg.length)

    def sample(self, seg: Segment, npts: int = 80) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        """Sample (s, w_t, w_s) along a segment, including the waist if inside."""
        st = self.start[seg.id]
        s = np.linspace(0.0, seg.length, npts)
        extra = []
        for q in (st.qt, st.qs):
            zw = -st.n * q.real  # distance to waist
            if 0.0 < zw < seg.length:
                extra.append(zw)
        if extra:
            s = np.unique(np.concatenate([s, extra]))
        wt = w_of(st.qt + s / st.n, st.wavelength, st.M2t)
        ws = w_of(st.qs + s / st.n, st.wavelength, st.M2s)
        return s, wt, ws


def propagate_gaussian(trace: TraceResult, sources: list[Source], *, apply_aperture_loss: bool = True) -> GaussianResult:
    out = GaussianResult()
    by_id = {s.comp_id: s for s in sources}
    for sid, roots in trace.roots.items():
        src = by_id.get(sid)
        if src is None or src.gaussian is None or not roots:
            continue
        spec = src.gaussian
        out.start[roots[0]] = spec.state(1.0)
        # paraxial validity of the source
        for w0, M2 in ((spec.w0_t, spec.M2_t), (spec.w0_s, spec.M2_s)):
            div = M2 * spec.wavelength / (math.pi * w0)
            if div > 0.1:
                out.warnings.append(f"{src.label}: far-field divergence {div * 1e3:.0f} mrad - paraxial Gaussian optics questionable (>100 mrad).")
        queue = deque([roots[0]])
        while queue:
            sid_ = queue.popleft()
            seg = trace.segments[sid_]
            st = out.start[sid_]
            end = st.propagated(seg.length)
            note: dict = {"w_t": end.wt, "w_s": end.ws, "R_t": end.Rt, "R_s": end.Rs}
            el = seg.end_element
            throughput = out.aperture_throughput.get(sid_, 1.0)
            if el is not None:
                ray = RayState(seg.p1, seg.d, seg.n, seg.power, seg.wavelength)
                hit = Hit(seg.length, seg.p1, None)  # type: ignore[arg-type]
                extra = (el.gaussian_note(end.wt, ray, hit, w_s=end.ws) if isinstance(el, Stop)
                         else el.gaussian_note(end.wt, ray, hit))
                note.update(extra)
                if apply_aperture_loss and isinstance(el, Stop) and el.mode == "aperture":
                    throughput *= extra.get("clip_transmission", 1.0)
                if extra.get("clip_transmission") is not None and extra["clip_transmission"] < 0.99:
                    out.warnings.append(f"{el.label or el.comp_id}: Gaussian clipping, transmitted fraction "
                                        f"{extra['clip_transmission'] * 100:.2f} % ({extra.get('clip_model', '')}).")
                ap = getattr(el, "aperture", None)
                is_stop = el.__class__.__name__ == "Stop"
                # solids (cubes, prisms, thick lenses): h is measured from the body centre, not
                # from the hit face, so the thin-element aperture check does not apply
                is_solid = el.__class__.__name__ == "RefractiveSolid"
                if (not is_stop) and (not is_solid) and ap and abs(seg.end_h) + 1.5 * end.wt > 0.5 * ap and seg.end_event not in ("loop",):
                    a = 0.5 * ap
                    T = 1.0 - math.exp(-2.0 * a * a / (end.wt * end.wt))
                    note["aperture_warning"] = True
                    out.warnings.append(
                        f"Beam ({end.wt * 1e3:.3f} mm radius, offset {seg.end_h * 1e3:.2f} mm) approaches the aperture "
                        f"({ap * 1e3:.1f} mm) of {el.label or el.comp_id}; centred-aperture transmission в‰€ {T * 100:.3f} %.")
            out.notes[sid_] = note
            for k in seg.children:
                child = trace.segments[k]
                if not child.chief:
                    continue
                try:
                    out.start[k] = end.transformed(child.Mt_in, child.Ms_in, child.n)
                except (ZeroDivisionError, ValueError, FloatingPointError) as exc:
                    out.warnings.append(f"Gaussian propagation stopped at {el.label if el else '?'}: {exc}")
                    continue
                st_k = out.start[k]
                if not (st_k.wt > 0 and math.isfinite(st_k.wt)):
                    out.warnings.append("Invalid Gaussian state (non-physical q) - propagation stopped on a branch.")
                    del out.start[k]
                    continue
                out.aperture_throughput[k] = throughput
                queue.append(k)
    return out


def segment_waists(gres: GaussianResult, seg: Segment) -> list[tuple[str, Vec, float]]:
    """Waist markers inside a segment: list of (plane, world point, w0)."""
    st = gres.start.get(seg.id)
    if st is None:
        return []
    out = []
    for plane, q, M2 in (("t", st.qt, st.M2t), ("s", st.qs, st.M2s)):
        w0, zw = waist_of(q, st.wavelength, st.n, M2)
        if 0.0 <= zw <= seg.length:
            out.append((plane, add(seg.p0, mul(seg.d, zw)), w0))
    return out


__all__ = ["Tracer", "TraceSettings", "TraceResult", "Segment", "GaussianResult", "propagate_gaussian",
           "segment_waists", "R_of", "dot"]

