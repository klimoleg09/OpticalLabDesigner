"""Fit two lens gaps on a traced route while translating its downstream optics."""
from __future__ import annotations

import math
from dataclasses import dataclass

from ..physics.geometry import add, dot, mul, sub
from . import constraints
from .simulation import simulate


@dataclass(frozen=True)
class LensRoute:
    source: str
    wavelength: float
    previous: str
    lens: str
    following: str
    incoming: tuple[float, float]
    outgoing: tuple[float, float]
    downstream: tuple[str, ...]
    upstream: frozenset[str]

    def gaps(self, scene):
        a, b, c = (scene.components[cid].pos for cid in (self.previous, self.lens, self.following))
        return dot(sub(b, a), self.incoming), dot(sub(c, b), self.outgoing)


def _tail(trace, first, upstream):
    downstream = {}
    stack = [first]
    while stack:
        seg = stack.pop()
        cid = seg.end_comp
        if cid is None or cid in upstream:
            continue
        downstream[cid] = None
        # A return can strike a splitter already in the moving group and enter
        # another port. The trace is finite even when an optic is revisited.
        stack.extend(trace.segments[idx] for idx in seg.children if trace.segments[idx].chief)
    return tuple(downstream)


def lens_routes(scene, trace, lens_id):
    """Adjacent optics along each chief-ray passage, including multi-surface lenses."""
    routes = {}
    for outgoing in trace.chief_segments():
        if outgoing.start_comp != lens_id or outgoing.end_comp in (None, lens_id) or outgoing.start_kind == "reflect":
            continue
        path = trace.path_to(outgoing.id)[:-1]
        first = next((i for i, seg in enumerate(path) if seg.end_comp == lens_id), None)
        if first is None:
            continue
        entry = path[first]
        if any(seg.end_comp != lens_id for seg in path[first:]):
            continue
        previous = scene.get(entry.start_comp or entry.source_id)
        following = scene.get(outgoing.end_comp)
        if previous is None or following is None or previous.id in (lens_id, following.id):
            continue
        prefix = path[:first]
        upstream = frozenset({previous.id, lens_id} | {seg.end_comp for seg in prefix if seg.end_comp})
        if following.id in upstream:
            continue
        tail = tuple(cid for cid in _tail(trace, outgoing, upstream) if cid in scene.components)
        key = (entry.source_id, previous.id, following.id)
        route = LensRoute(entry.source_id, entry.wavelength, previous.id, lens_id, following.id,
                          entry.d, outgoing.d, tail, upstream)
        existing = routes.get(key)
        if existing is None or len(route.downstream) > len(existing.downstream):
            routes[key] = route
    return list(routes.values())


def _physical_trace(scene):
    scene.sim.useful_beams_only = False
    return simulate(scene, gaussian=False, aux=False)


def traced_lens_routes(scene, lens_id):
    return lens_routes(scene, _physical_trace(scene.clone()).trace, lens_id)


def lens_move_plan(scene, route, before, after, carry):
    """Validate a simultaneous move and return positions without changing the original scene."""
    if not all(math.isfinite(gap) and gap > 0 for gap in (before, after)):
        raise ValueError("Both distances must be finite and greater than zero.")
    current_before, current_after = route.gaps(scene)
    lens_shift = mul(route.incoming, before - current_before)
    tail_shift = add(lens_shift, mul(route.outgoing, after - current_after))
    moves = {route.lens: lens_shift}
    for cid in route.downstream if carry else (route.following,):
        moves[cid] = tail_shift
    shifts = {cid: delta for cid, delta in moves.items() if math.hypot(*delta) > 1e-10}
    for cid, delta in list(shifts.items()):
        group = scene.components[cid].group
        if not group:
            continue
        for c in scene.components.values():
            if c.group != group:
                continue
            assigned = moves.get(c.id)
            if (c.id in route.upstream and c.id != route.lens
                    or assigned is not None and math.dist(assigned, delta) > 1e-10):
                raise ValueError(f"{c.name} belongs to a group that spans both gaps. Ungroup it first.")
            if c.id in shifts and math.dist(shifts[c.id], delta) > 1e-10:
                raise ValueError(f"{c.name} belongs to a group with conflicting displacements.")
            shifts[c.id] = delta
    if not shifts:
        return {}
    planned = scene.clone()
    for cid, delta in shifts.items():
        c = planned.components[cid]
        layer = planned.layer(c.layer)
        if c.locked or (layer is not None and layer.locked):
            raise ValueError(f"{c.name} is locked. Unlock it before moving the chain.")
        c.x, c.y = add(c.pos, delta)
    result = _physical_trace(planned)
    updated = next((candidate for candidate in lens_routes(planned, result.trace, route.lens)
                    if (candidate.source, candidate.previous, candidate.following)
                    == (route.source, route.previous, route.following)), None)
    tolerance = 2e-6
    if updated is None or any(abs(actual - requested) > tolerance
                              for actual, requested in zip(updated.gaps(planned), (before, after))):
        raise ValueError("The new position changes the traced route or misses a neighbour. Try smaller adjustments.")
    if carry and not set(route.downstream).issubset(updated.downstream):
        raise ValueError("The new position breaks a downstream branch. Try smaller adjustments or move the next optic only.")
    for k in planned.constraints:
        if not k.locked or shifts.get(k.a, (0, 0)) == shifts.get(k.b, (0, 0)):
            continue
        actual = constraints.measure(planned, k.a, k.b, k.mode, result)
        if actual is None or abs(actual - k.target) > tolerance:
            raise ValueError("The move conflicts with a locked distance constraint. Unlock that constraint first.")
    return {cid: planned.components[cid].pos for cid in shifts}
