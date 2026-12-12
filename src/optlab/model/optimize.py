"""Mode-matching optimisation, parameter sweeps, sensitivity and Monte-Carlo
tolerance analysis.  Works on *copies* of the scene; never modifies the
user's configuration (the GUI applies an accepted proposal as an undoable
command).

Objective: spatial mode-overlap efficiency eta of the incoming beam with the
target cavity eigenmode (see simulation.analyse_cavities), optionally
penalised.
"""
from __future__ import annotations

import copy
import itertools
import math
import time
from dataclasses import dataclass, field
from typing import Callable

import numpy as np
from scipy.optimize import differential_evolution, minimize

from .scene import Scene
from .simulation import simulate


class Cancelled(Exception):
    pass


@dataclass
class OptVariable:
    comp_id: str
    kind: str = "axial"            # axial | x | y | angle | param
    key: str | None = None         # parameter key for kind == 'param'
    lower: float = -0.05
    upper: float = 0.05
    discrete: list[float] | None = None
    locked: bool = False
    direction: tuple[float, float] | None = None  # axial direction (filled automatically)
    label: str = ""

    def describe(self, scene: Scene) -> str:
        c = scene.get(self.comp_id)
        name = c.name if c else self.comp_id
        if self.kind == "param":
            return f"{name}: {self.key}"
        return f"{name}: {'position along beam' if self.kind == 'axial' else self.kind}"


@dataclass
class OptSettings:
    cavity_id: str
    min_clearance: float = 0.02          # minimal distance between optimised and other components [m]
    table_bounds: bool = True
    max_beam_radius: float | None = None
    robust: bool = False                 # maximise mean eta under tolerances
    robust_sigma_pos: float = 0.5e-3
    robust_samples: int = 12
    maxiter: int = 60
    popsize: int = 12
    seed: int = 7
    penalty_weight: float = 5.0


@dataclass
class OptResult:
    variables: list[OptVariable]
    x0: list[float]
    x_best: list[float]
    eta0: float
    eta_best: float
    eta_robust: float | None
    proposal: dict           # comp_id -> {'x','y','angle','params'}
    changes: list[dict]
    success: bool
    message: str
    n_eval: int
    elapsed: float
    sensitivity: list[dict] = field(default_factory=list)
    ranking: list[dict] = field(default_factory=list)


# ---------------------------------------------------------------------------
# applying a variable vector to a scene copy
# ---------------------------------------------------------------------------

def initial_value(scene: Scene, v: OptVariable) -> float:
    c = scene.get(v.comp_id)
    if c is None:
        raise KeyError(v.comp_id)
    if v.kind == "axial":
        return 0.0
    if v.kind == "x":
        return c.x
    if v.kind == "y":
        return c.y
    if v.kind == "angle":
        return c.angle
    return float(c.p(v.key))


def apply(scene: Scene, variables: list[OptVariable], x: list[float]) -> Scene:
    s = copy.deepcopy(scene)
    for v, val in zip(variables, x):
        c = s.get(v.comp_id)
        if c is None:
            continue
        if v.kind == "axial":
            d = v.direction or c.axis
            c.x += val * d[0]
            c.y += val * d[1]
        elif v.kind == "x":
            c.x = val
        elif v.kind == "y":
            c.y = val
        elif v.kind == "angle":
            c.angle = val
        else:
            c.params[v.key] = val
    return s


def fill_directions(scene: Scene, variables: list[OptVariable]) -> None:
    """Axial variables move a component along the chief ray that reaches it."""
    res = simulate(scene, gaussian=False, aux=False)
    for v in variables:
        if v.kind != "axial" or v.direction is not None:
            continue
        d = None
        for seg in res.trace.segments:
            if seg.chief and seg.end_comp == v.comp_id:
                d = seg.d
                break
        c = scene.get(v.comp_id)
        v.direction = d if d is not None else (c.axis if c else (1.0, 0.0))


# ---------------------------------------------------------------------------
# objective
# ---------------------------------------------------------------------------

def eta_of(scene: Scene, cavity_id: str) -> float:
    res = simulate(scene, gaussian=True, aux=False)
    mm = res.mode_matching.get(cavity_id)
    return float(mm["eta"]) if mm else 0.0


def _penalty(scene: Scene, base: Scene, variables: list[OptVariable], st: OptSettings) -> float:
    pen = 0.0
    moved = {v.comp_id for v in variables if not v.locked}
    comps = list(scene.components.values())
    for cid in moved:
        c = scene.get(cid)
        if c is None:
            continue
        for o in comps:
            if o.id == cid or o.ctype.capability == "visual":
                continue
            d = math.hypot(c.x - o.x, c.y - o.y)
            if d < st.min_clearance:
                pen += (st.min_clearance - d) / st.min_clearance
        if st.table_bounds and scene.table.enabled:
            t = scene.table
            x0, y0 = t.origin_x, t.origin_y
            if not (x0 <= c.x <= x0 + t.width and y0 <= c.y <= y0 + t.height):
                pen += 1.0
    return pen


def evaluate(base: Scene, variables: list[OptVariable], x, st: OptSettings, rng_offsets: np.ndarray | None = None) -> tuple[float, float]:
    s = apply(base, variables, list(x))
    eta = eta_of(s, st.cavity_id)
    pen = _penalty(s, base, variables, st)
    if st.max_beam_radius:
        res = simulate(s, gaussian=True, aux=False)
        if res.gaussian:
            wmax = max((res.gaussian.end_state(g).wt for g in res.trace.segments
                        if g.chief and g.id in res.gaussian.start), default=0.0)
            if wmax > st.max_beam_radius:
                pen += (wmax - st.max_beam_radius) / st.max_beam_radius
    if st.robust and rng_offsets is not None:
        etas = [eta]
        for off in rng_offsets:
            xs = [xi + (oi if v.kind in ("axial", "x", "y") else 0.0) for xi, oi, v in zip(x, off, variables)]
            etas.append(eta_of(apply(base, variables, xs), st.cavity_id))
        eta_eff = float(np.mean(etas))
    else:
        eta_eff = eta
    return eta_eff - st.penalty_weight * pen, eta


def optimise(base: Scene, variables: list[OptVariable], st: OptSettings,
             progress: Callable[[float, float], None] | None = None,
             cancel: Callable[[], bool] | None = None) -> OptResult:
    t0 = time.perf_counter()
    variables = [v for v in variables if not v.locked]
    if not variables:
        raise ValueError("no unlocked variables selected")
    fill_directions(base, variables)
    x0 = [initial_value(base, v) for v in variables]
    eta0 = eta_of(base, st.cavity_id)
    rng = np.random.default_rng(st.seed)
    offsets = rng.normal(0.0, st.robust_sigma_pos, size=(st.robust_samples, len(variables))) if st.robust else None
    n_eval = [0]
    best_seen = [-math.inf]

    cont_idx = [i for i, v in enumerate(variables) if not v.discrete]
    disc_idx = [i for i, v in enumerate(variables) if v.discrete]

    def bounds_for(i):
        v = variables[i]
        if v.kind == "axial":
            return (v.lower, v.upper)
        return (min(v.lower, v.upper), max(v.lower, v.upper))

    def run_continuous(fixed: dict[int, float], quick: bool) -> tuple[list[float], float, str, bool]:
        if not cont_idx:
            x = [fixed[i] for i in range(len(variables))]
            val, _ = evaluate(base, variables, x, st, offsets)
            n_eval[0] += 1
            return x, val, "no continuous variables", True

        def f(y):
            if cancel and cancel():
                raise Cancelled()
            x = [0.0] * len(variables)
            for k, i in enumerate(cont_idx):
                x[i] = y[k]
            for i, val in fixed.items():
                x[i] = val
            val, eta = evaluate(base, variables, x, st, offsets)
            n_eval[0] += 1
            if val > best_seen[0]:
                best_seen[0] = val
            if progress and n_eval[0] % 10 == 0:
                progress(n_eval[0], best_seen[0])
            return -val

        bnds = [bounds_for(i) for i in cont_idx]
        y0 = [min(max(x0[i], b[0]), b[1]) for i, b in zip(cont_idx, bnds)]
        if quick:
            best = None
            starts = [y0] + [list(rng.uniform([b[0] for b in bnds], [b[1] for b in bnds])) for _ in range(2)]
            for ys in starts:
                r = minimize(f, ys, method="Powell", bounds=bnds, options={"maxfev": 400, "xtol": 1e-6, "ftol": 1e-8})
                if best is None or r.fun < best.fun:
                    best = r
            y, fun, msg, ok = list(best.x), best.fun, str(best.message), bool(best.success)
        else:
            r = differential_evolution(f, bnds, maxiter=st.maxiter, popsize=st.popsize, seed=st.seed, tol=1e-7,
                                       polish=True, init="sobol", x0=y0)
            y, fun, msg, ok = list(r.x), r.fun, str(r.message), bool(r.success)
        x = [0.0] * len(variables)
        for k, i in enumerate(cont_idx):
            x[i] = y[k]
        for i, val in fixed.items():
            x[i] = val
        return x, -fun, msg, ok

    ranking: list[dict] = []
    if disc_idx:
        combos = list(itertools.product(*[variables[i].discrete for i in disc_idx]))
        best = None
        for ci, combo in enumerate(combos):
            if cancel and cancel():
                raise Cancelled()
            fixed = {i: val for i, val in zip(disc_idx, combo)}
            x, val, msg, ok = run_continuous(fixed, quick=True)
            eta_plain = eta_of(apply(base, variables, x), st.cavity_id)
            ranking.append({"combo": combo, "x": x, "objective": val, "eta": eta_plain})
            if best is None or val > best[1]:
                best = (x, val, msg, ok)
            if progress:
                progress(ci + 1, best[1])
        ranking.sort(key=lambda r: -r["objective"])
        x_best, val_best, msg, ok = best  # type: ignore[misc]
        msg = f"discrete search over {len(combos)} combinations; best: {msg}"
    else:
        x_best, val_best, msg, ok = run_continuous({}, quick=False)

    best_scene = apply(base, variables, x_best)
    eta_best = eta_of(best_scene, st.cavity_id)
    proposal, changes = {}, []
    for v, xa, xb in zip(variables, x0, x_best):
        c0 = base.get(v.comp_id)
        c1 = best_scene.get(v.comp_id)
        proposal[v.comp_id] = {"x": c1.x, "y": c1.y, "angle": c1.angle, "params": dict(c1.params)}
        changes.append({"variable": v.describe(base), "from": xa, "to": xb, "delta": xb - xa, "kind": v.kind,
                        "key": v.key, "x0": c0.x, "y0": c0.y, "x1": c1.x, "y1": c1.y})
    sens = sensitivity(base, variables, x_best, st.cavity_id)
    eta_rob = None
    if st.robust and offsets is not None:
        eta_rob, _ = evaluate(base, variables, x_best, OptSettings(**{**st.__dict__, "penalty_weight": 0.0}), offsets)
    return OptResult(variables, x0, x_best, eta0, eta_best, eta_rob, proposal, changes, ok, msg, n_eval[0],
                     time.perf_counter() - t0, sens, ranking[:20])


# ---------------------------------------------------------------------------
# sensitivity, sweeps, Monte Carlo
# ---------------------------------------------------------------------------

def _step(v: OptVariable) -> float:
    if v.kind in ("axial", "x", "y"):
        return 1e-4
    if v.kind == "angle":
        return 0.01
    return 1e-4 * max(1e-3, abs(v.upper - v.lower))


def sensitivity(base: Scene, variables: list[OptVariable], x: list[float], cavity_id: str) -> list[dict]:
    """Local curvature of eta around x: tolerance for a 1 %-point drop (quadratic model)."""
    out = []
    e0 = eta_of(apply(base, variables, x), cavity_id)
    for i, v in enumerate(variables):
        h = _step(v)
        xp = list(x); xp[i] += h
        xm = list(x); xm[i] -= h
        ep = eta_of(apply(base, variables, xp), cavity_id)
        em = eta_of(apply(base, variables, xm), cavity_id)
        d1 = (ep - em) / (2 * h)
        d2 = (ep - 2 * e0 + em) / (h * h)
        tol = math.sqrt(0.02 / abs(d2)) if d2 < 0 else math.nan
        out.append({"variable": v.describe(base), "kind": v.kind, "deta_dx": d1, "d2eta_dx2": d2,
                    "tol_1pct": tol, "step": h})
    return out


def sweep_1d(base: Scene, v: OptVariable, values, cavity_id: str, cancel=None) -> np.ndarray:
    if v.kind == "axial":
        fill_directions(base, [v])
    out = []
    for val in values:
        if cancel and cancel():
            raise Cancelled()
        out.append(eta_of(apply(base, [v], [val]), cavity_id))
    return np.array(out)


def sweep_2d(base: Scene, v1: OptVariable, v2: OptVariable, vals1, vals2, cavity_id: str, cancel=None,
             progress=None) -> np.ndarray:
    fill_directions(base, [v1, v2])
    Z = np.zeros((len(vals2), len(vals1)))
    for j, b in enumerate(vals2):
        for i, a in enumerate(vals1):
            if cancel and cancel():
                raise Cancelled()
            Z[j, i] = eta_of(apply(base, [v1, v2], [a, b]), cavity_id)
        if progress:
            progress(j + 1, len(vals2))
    return Z


@dataclass
class ToleranceSpec:
    comp_id: str
    kind: str          # axial | lateral | angle | param
    key: str | None = None
    sigma: float = 1e-4
    distribution: str = "normal"   # normal | uniform (sigma = half width)
    relative: bool = False         # param tolerance relative to value


def monte_carlo(base: Scene, specs: list[ToleranceSpec], cavity_id: str, n: int = 300, seed: int = 3,
                cancel=None, progress=None, source_fit: dict | None = None) -> dict:
    """Random perturbations of the configuration -> distribution of eta.

    ``source_fit``: optional {'comp_id', 'mean': [w0, waist_pos], 'cov': 2x2} to
    propagate the knife-edge fit uncertainty (correlated) into the source.
    """
    rng = np.random.default_rng(seed)
    axial_vars = [OptVariable(s.comp_id, "axial") for s in specs if s.kind == "axial"]
    fill_directions(base, axial_vars)
    dirs = {v.comp_id: v.direction for v in axial_vars}
    etas = np.zeros(n)
    draws = np.zeros((n, len(specs)))
    for k in range(n):
        if cancel and cancel():
            raise Cancelled()
        s = copy.deepcopy(base)
        for j, sp in enumerate(specs):
            c = s.get(sp.comp_id)
            if c is None:
                continue
            r = rng.normal() if sp.distribution == "normal" else rng.uniform(-1, 1)
            if sp.kind == "param" and sp.relative:
                delta = r * sp.sigma * float(c.p(sp.key))
            else:
                delta = r * sp.sigma
            draws[k, j] = delta
            if sp.kind == "axial":
                d = dirs.get(sp.comp_id) or c.axis
                c.x += delta * d[0]
                c.y += delta * d[1]
            elif sp.kind == "lateral":
                d = dirs.get(sp.comp_id) or c.axis
                c.x += -delta * d[1]
                c.y += delta * d[0]
            elif sp.kind == "angle":
                c.angle += delta
            elif sp.kind == "param":
                c.params[sp.key] = float(c.p(sp.key)) + delta
        if source_fit:
            c = s.get(source_fit["comp_id"])
            if c is not None:
                w0, zw = rng.multivariate_normal(source_fit["mean"], source_fit["cov"])
                c.params["w0"] = abs(w0)
                c.params["waist_pos"] = zw
        etas[k] = eta_of(s, cavity_id)
        if progress and (k + 1) % 10 == 0:
            progress(k + 1, n)
    eta_nom = eta_of(base, cavity_id)
    return {"eta": etas, "draws": draws, "nominal": eta_nom, "mean": float(np.mean(etas)), "std": float(np.std(etas)),
            "p05": float(np.percentile(etas, 5)), "p50": float(np.percentile(etas, 50)), "p95": float(np.percentile(etas, 95)),
            "n": n, "seed": seed, "specs": [sp.__dict__ for sp in specs]}
