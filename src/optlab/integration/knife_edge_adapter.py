"""Adapter to the existing ``knife_edge_multi_radius_F5_package`` (read-only).

What the package provides (verified by source inspection, see
docs/PACKAGE_ANALYSIS.md):

* ``knife_edge_multi_radius_combined_F5.py`` - chopper-wheel knife-edge
  evaluation: Tektronix ``.npz`` oscilloscope traces -> 50 % threshold edge
  detection -> rotation frequency ``f_rot = f_chop / N_slots`` -> edge speed
  ``v = 2 pi f_rot r`` -> joint erf fit of three edges giving the 1/e^2 radius
  ``w`` with statistical + radius-systematic uncertainty; weighted mean over the
  radius families at equal ``z`` (``combine_by_z``).  No w(z) divergence fit.
* ``knife_edge_vs_simulation_full_system_F5.py`` - ABCD/q functions
  (``P``, ``ThinLens``, ``Mirror``, ``q_transform``, ``w_from_q``,
  ``R_from_q``, ``waist_from_q``), a ``Resonator`` class (round trip,
  stability, eigenmode), the OPO/FPI factories, external lens tracing.
  No mode-overlap and no optimisation.

The modules keep their configuration in module-level globals and their file
names contain spaces/brackets, therefore they are loaded by path with
``importlib`` into private module objects; module globals are overridden on
the *loaded copy only*.  Nothing in the package directory is written: the
adapter never calls ``main()`` (which would write result files).
"""
from __future__ import annotations

import importlib.util
import math
import os
import sys
from dataclasses import dataclass, field
from pathlib import Path
from types import ModuleType
from typing import Any

PACKAGE_DIRNAME = "knife_edge_multi_radius_F5_package"
FIT_MODULE_FILE = "knife_edge_multi_radius_combined_F5.py"
SIM_MODULE_FILE = "knife_edge_vs_simulation_full_system_F5.py"

DEFAULT_CANDIDATES = [
    Path.home() / "Desktop" / "Physik" / "Bachelor" / "Gauss_beam" / PACKAGE_DIRNAME / PACKAGE_DIRNAME,
]


class PackageNotFoundError(FileNotFoundError):
    pass


def locate_package(hint: str | os.PathLike | None = None) -> Path:
    """Return the directory containing the package scripts.

    Search order: explicit ``hint``, environment variable
    ``OPTLAB_KNIFE_EDGE_PACKAGE``, known default locations.  Accepts either the
    outer or the inner (duplicated-name) folder.
    """
    cands: list[Path] = []
    if hint:
        cands.append(Path(hint))
    env = os.environ.get("OPTLAB_KNIFE_EDGE_PACKAGE")
    if env:
        cands.append(Path(env))
    cands += DEFAULT_CANDIDATES
    for c in cands:
        for d in (c, c / PACKAGE_DIRNAME):
            if (d / FIT_MODULE_FILE).is_file():
                return d.resolve()
    raise PackageNotFoundError(
        f"{PACKAGE_DIRNAME} not found (looked in: {', '.join(str(c) for c in cands)})")


_cache: dict[tuple[str, str], ModuleType] = {}


def _load(path: Path, alias: str) -> ModuleType:
    key = (str(path), alias)
    if key in _cache:
        return _cache[key]
    # matplotlib must not try to open windows from inside the package import
    os.environ.setdefault("MPLBACKEND", "Agg")
    spec = importlib.util.spec_from_file_location(alias, path)
    if spec is None or spec.loader is None:
        raise ImportError(f"cannot load {path}")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[alias] = mod
    # The package sets matplotlib rcParams at import; keep the app's settings intact.
    try:
        import matplotlib
        saved = dict(matplotlib.rcParams)
    except Exception:  # pragma: no cover
        saved = None
    try:
        spec.loader.exec_module(mod)
    finally:
        if saved is not None:
            import matplotlib
            import warnings
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                matplotlib.rcParams.update(saved)
    _cache[key] = mod
    return mod


def load_fit_module(pkg_dir: Path | None = None) -> ModuleType:
    d = pkg_dir or locate_package()
    return _load(d / FIT_MODULE_FILE, "_optlab_ref_knife_edge_fit")


def load_sim_module(pkg_dir: Path | None = None) -> ModuleType:
    d = pkg_dir or locate_package()
    return _load(d / SIM_MODULE_FILE, "_optlab_ref_knife_edge_sim")


# ---------------------------------------------------------------------------
# knife-edge evaluation
# ---------------------------------------------------------------------------

@dataclass
class KnifeEdgeConfig:
    data_dir: Path
    radius_families: dict[str, dict[str, float]]
    measurements: list[dict[str, Any]]
    radius_mode: str = "stage_calibrated"
    n_beam_slots: float = 2.0
    channel: int = 1
    edge_half_window_ms: float = 1.5
    min_relative_r_systematic: float = 0.003


@dataclass
class KnifeEdgeResult:
    per_file: list[dict[str, Any]] = field(default_factory=list)
    combined: list[dict[str, Any]] = field(default_factory=list)
    failed: list[dict[str, str]] = field(default_factory=list)
    radius_used: dict[str, dict[str, float]] = field(default_factory=dict)


def default_config(pkg_dir: Path | None = None) -> KnifeEdgeConfig:
    """Configuration exactly as defined inside the package script."""
    d = pkg_dir or locate_package()
    mod = load_fit_module(d)
    return KnifeEdgeConfig(
        data_dir=d,
        radius_families={k: dict(v) for k, v in mod.RADIUS_FAMILIES.items()},
        measurements=[dict(m) for m in mod.MEASUREMENTS],
        radius_mode=str(mod.RADIUS_MODE),
        n_beam_slots=float(mod.N_BEAM_SLOTS),
        channel=int(mod.CHANNEL),
        edge_half_window_ms=float(mod.EDGE_HALF_WINDOW_MS_DEFAULT),
        min_relative_r_systematic=float(mod.MIN_RELATIVE_R_SYSTEMATIC),
    )


def run_knife_edge(cfg: KnifeEdgeConfig, pkg_dir: Path | None = None, progress=None, cancel=None) -> KnifeEdgeResult:
    """Run the package's own per-file fit and z-combination with ``cfg``.

    ``progress(i, n, filename)`` and ``cancel() -> bool`` are optional callbacks.
    """
    mod = load_fit_module(pkg_dir)
    # configure the private module copy
    mod.DATA_DIR = Path(cfg.data_dir)
    mod.RADIUS_FAMILIES = cfg.radius_families
    mod.RADIUS_MODE = cfg.radius_mode
    mod.N_BEAM_SLOTS = cfg.n_beam_slots
    mod.CHANNEL = cfg.channel
    mod.EDGE_HALF_WINDOW_MS_DEFAULT = cfg.edge_half_window_ms
    mod.MIN_RELATIVE_R_SYSTEMATIC = cfg.min_relative_r_systematic
    radius_used, _table = mod.radius_calibration()
    mod.RADIUS_USED = radius_used

    res = KnifeEdgeResult(radius_used=radius_used)
    drop = {"fit_params", "fit_errors", "time_s", "voltage_V", "edge_times_s", "edge_signs", "windows_s"}
    n = len(cfg.measurements)
    for i, meas in enumerate(cfg.measurements):
        if cancel and cancel():
            break
        if progress:
            progress(i, n, str(meas.get("file")))
        try:
            r = mod.fit_one_file(meas)
            res.per_file.append({k: v for k, v in r.items() if k not in drop})
        except Exception as exc:  # the package raises plain exceptions per file
            res.failed.append({"file": str(meas.get("file")), "reason": str(exc)})
    if res.per_file:
        import pandas as pd
        df = pd.DataFrame(res.per_file).sort_values(["family", "z_mm", "file"])
        comb = mod.combine_by_z(df)
        res.combined = comb.to_dict("records")
    return res


def read_trace(path: Path, channel: int = 1, pkg_dir: Path | None = None):
    """Raw oscilloscope trace via the package reader -> (t_s, V)."""
    mod = load_fit_module(pkg_dir)
    return mod.read_channel_from_npz(Path(path), channel)


# ---------------------------------------------------------------------------
# reference ABCD model (for regression tests / cross-checks)
# ---------------------------------------------------------------------------

def reference_fpi_eigen(wavelength_m: float, length_cm: float = 4.9, R1_cm: float = 5.0, R2_cm: float = 5.0,
                        pkg_dir: Path | None = None) -> complex:
    sim = load_sim_module(pkg_dir)
    fpi = sim.make_fpi_resonator(wavelength_m, length_cm, R1_cm, R2_cm)
    return complex(fpi.q0)


def reference_opo_output(kind: str = "IR", pkg_dir: Path | None = None) -> dict:
    sim = load_sim_module(pkg_dir)
    idx = sim.OUTPUT_MIRROR_INDEX[kind.upper()]
    opo, z_cav, q_cav, mirror_z, q_mirror, z_out, q_out = sim.get_output_plane(kind, idx, dz_m=sim.DZ_CAVITY_M)
    return {"wavelength": opo.wavelength_m, "q0": complex(opo.q0), "z_out": float(z_out), "q_out": complex(q_out),
            "M": opo.M.copy(), "stability": float(opo.stability())}


def reference_external_trace(kind: str = "VIS", pkg_dir: Path | None = None) -> dict:
    """Run the package's own OPO -> L1 -> L2 -> FPI tracing for its built-in configuration."""
    sim = load_sim_module(pkg_dir)
    _, _, _, _, _, ref_out_m, _ = sim.get_output_plane(sim.REFERENCE_KIND, sim.REFERENCE_OUTPUT_INDEX, dz_m=sim.DZ_CAVITY_M)
    ref_cm = ref_out_m * 1e2
    lenses = sim.physical_lens_positions_abs_cm(ref_cm, sim.PHYSICAL_LENSES)
    fpi_start = ref_cm + sim.FPI_START_AFTER_REF_CM
    ext_end = fpi_start + sim.FPI_LENGTH_CM + sim.EXTRA_AFTER_FPI_CM
    res = sim.calculate_beam(kind, lenses, fpi_start, ext_end)
    return {"res": res, "lenses_abs_cm": lenses, "fpi_start_abs_cm": fpi_start, "reference_output_abs_cm": ref_cm,
            "w_from_q": sim.w_from_q}


def package_available(hint: str | None = None) -> bool:
    try:
        locate_package(hint)
        return True
    except PackageNotFoundError:
        return False


def finite(x: float) -> bool:
    return isinstance(x, (int, float)) and math.isfinite(x)
