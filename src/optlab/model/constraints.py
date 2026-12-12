"""Distance definitions, measurements and the distance-constraint solver.

Distance modes (never silently equivalent, see PHYSICS.md section 1.3):

  ref     optical reference point  <-> optical reference point (Euclidean)
  mount   mechanical mount point   <-> mechanical mount point (Euclidean)
  center  footprint centre         <-> footprint centre
  surface ref-ref distance minus the half thicknesses along the connecting line
          (thin elements: 0) - approximate surface-to-surface spacing
  beam    geometric length along the traced chief ray (first a -> next b)
  opl     optical path length along the chief ray (sum n_i L_i)

Solver: when components are moved, locked constraints are restored by moving
the *other* component (breadth-first from the moved set).  'ref'/'mount'
constraints keep the current direction between the two points; 'beam'
constraints move b along the chief-ray direction arriving at b.  A component
that would have to satisfy two different constraint positions is reported
as a conflict (over-constrained) and the remaining violation is listed.
"""
from __future__ import annotations

import math
from collections import deque
from dataclasses import dataclass, field

from ..physics.geometry import dist
from .component import Component
from .scene import DistanceConstraint, Scene

MODE_LABELS = {
    "ref": "Optical reference planes (centre-to-centre)",
    "mount": "Mechanical mount points",
    "center": "Footprint centres",
    "surface": "Surface-to-surface (approx.)",
    "beam": "Geometric distance along the beam",
    "opl": "Optical path length along the beam",
}


def half_thickness_along(c: Component, direction: tuple[float, float]) -> float:
    x0, y0, x1, y1 = c.footprint()
    # footprint extent along a world direction, measured from the reference point
    ca, sa = math.cos(-c.rad), math.sin(-c.rad)
    lx = direction[0] * ca - direction[1] * sa
    ly = direction[0] * sa + direction[1] * ca
    best = math.inf
    for (lim_lo, lim_hi, comp) in ((x0, x1, lx), (y0, y1, ly)):
        if abs(comp) < 1e-12:
            continue
        t = (lim_hi if comp > 0 else -lim_lo) / abs(comp)
        best = min(best, t)
    return 0.0 if math.isinf(best) else max(best, 0.0)


def measure(scene: Scene, a: str, b: str, mode: str, sim_result=None) -> float | None:
    ca, cb = scene.get(a), scene.get(b)
    if ca is None or cb is None:
        return None
    if mode == "ref":
        return dist(ca.pos, cb.pos)
    if mode == "mount":
        return dist(ca.mount_point(), cb.mount_point())
    if mode == "center":
        return dist(ca.footprint_center_world(), cb.footprint_center_world())
    if mode == "surface":
        d = dist(ca.pos, cb.pos)
        if d == 0:
            return 0.0
        u = ((cb.x - ca.x) / d, (cb.y - ca.y) / d)
        return d - half_thickness_along(ca, u) - half_thickness_along(cb, (-u[0], -u[1]))
    if mode in ("beam", "opl"):
        if sim_result is None:
            from .simulation import simulate
            sim_result = simulate(scene, gaussian=False, aux=False)
        from .simulation import beam_distance
        r = beam_distance(sim_result, a, b)
        if r is None:
            return None
        return r[0] if mode == "beam" else r[1]
    raise ValueError(mode)


@dataclass
class SolveReport:
    moved: dict[str, tuple[float, float]] = field(default_factory=dict)
    conflicts: list[str] = field(default_factory=list)
    violations: list[tuple[str, float]] = field(default_factory=list)  # constraint id, error [m]

    @property
    def ok(self) -> bool:
        return not self.conflicts and not self.violations


def _point(c: Component, mode: str):
    return c.mount_point() if mode == "mount" else c.pos


def solve(scene: Scene, moved_ids: set[str], tol: float = 1e-9) -> SolveReport:
    """Restore locked constraints after ``moved_ids`` were moved (in place)."""
    rep = SolveReport()
    cons = [k for k in scene.constraints if k.locked]
    if not cons:
        return rep
    fixed = set(moved_ids)
    queue = deque(moved_ids)
    sim_cache = None
    while queue:
        cid = queue.popleft()
        for k in cons:
            if cid not in (k.a, k.b):
                continue
            other = k.b if k.a == cid else k.a
            co = scene.get(other)
            cc = scene.get(cid)
            if co is None or cc is None:
                continue
            if co.locked:
                if other not in fixed:
                    fixed.add(other)
            if k.mode in ("ref", "mount", "center", "surface"):
                pa, pb = _point(cc, k.mode), _point(co, k.mode)
                d = dist(pa, pb)
                if d < 1e-15:
                    continue
                cur = measure(scene, cid, other, k.mode)
                err = k.target - cur
                if abs(err) <= tol:
                    if other not in fixed:
                        fixed.add(other)
                        queue.append(other)
                    continue
                if other in fixed or co.locked:
                    rep.conflicts.append(f"Constraint {_name(scene, k)} cannot be satisfied: "
                                         f"{co.name} is already fixed (over-constrained or locked).")
                    continue
                u = ((pb[0] - pa[0]) / d, (pb[1] - pa[1]) / d)
                co.x += u[0] * err
                co.y += u[1] * err
                rep.moved[other] = (co.x, co.y)
                fixed.add(other)
                queue.append(other)
            elif k.mode in ("beam", "opl"):
                if k.a != cid:
                    # beam constraints are directional: a defines, b follows
                    continue
                if sim_cache is None:
                    from .simulation import simulate
                    sim_cache = simulate(scene, gaussian=False, aux=False)
                cur = measure(scene, k.a, k.b, k.mode, sim_cache)
                if cur is None:
                    rep.conflicts.append(f"Constraint {_name(scene, k)}: {co.name} is not on the beam from {cc.name}.")
                    continue
                err = k.target - cur
                if abs(err) <= tol:
                    fixed.add(other)
                    continue
                if other in fixed or co.locked:
                    rep.conflicts.append(f"Constraint {_name(scene, k)} cannot be satisfied: {co.name} is fixed.")
                    continue
                from .simulation import incoming_direction
                dvec = incoming_direction(sim_cache, k.b) or co.axis
                n_med = 1.0
                if k.mode == "opl":
                    n_med = 1.0  # free space before b assumed air for the correction step
                co.x += dvec[0] * err / n_med
                co.y += dvec[1] * err / n_med
                rep.moved[other] = (co.x, co.y)
                fixed.add(other)
                queue.append(other)
                sim_cache = None
    # final check
    sim_cache = None
    for k in scene.constraints:
        if not k.locked:
            continue
        if k.mode in ("beam", "opl") and sim_cache is None:
            from .simulation import simulate
            sim_cache = simulate(scene, gaussian=False, aux=False)
        cur = measure(scene, k.a, k.b, k.mode, sim_cache)
        if cur is None or abs(cur - k.target) > max(tol, 1e-7):
            rep.violations.append((k.id, math.nan if cur is None else cur - k.target))
    return rep


def _name(scene: Scene, k: DistanceConstraint) -> str:
    a, b = scene.get(k.a), scene.get(k.b)
    return f"'{a.name if a else k.a} – {b.name if b else k.b}' ({k.target * 1e3:.3f} mm, {k.mode})"


def place_relative(scene: Scene, ref_id: str, distance: float, direction_deg: float | None = None,
                   along_beam: bool = True, lateral: float = 0.0) -> tuple[float, float, float] | None:
    """Position (x, y, beam angle in deg) at ``distance`` after ``ref_id``.

    along_beam: follow the outgoing chief ray of ref (after its interaction);
    otherwise use the absolute direction ``direction_deg``.
    """
    ref = scene.get(ref_id)
    if ref is None:
        return None
    if along_beam:
        from .simulation import simulate
        res = simulate(scene, gaussian=False, aux=False)
        seg = None
        for s in res.trace.segments:
            if not s.chief:
                continue
            if s.start_comp == ref_id and (s.start_kind != "source" or ref.ctype.category == "Light sources"):
                seg = s
                break
        if seg is not None:
            d = seg.d
            x = seg.p0[0] + d[0] * distance - d[1] * lateral
            y = seg.p0[1] + d[1] * distance + d[0] * lateral
            return x, y, math.degrees(math.atan2(d[1], d[0]))
    ang = math.radians(direction_deg if direction_deg is not None else ref.angle)
    d = (math.cos(ang), math.sin(ang))
    return (ref.x + d[0] * distance - d[1] * lateral, ref.y + d[1] * distance + d[0] * lateral, math.degrees(ang))
