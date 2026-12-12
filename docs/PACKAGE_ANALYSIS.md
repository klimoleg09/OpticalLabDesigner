# Analysis of `knife_edge_multi_radius_F5_package`

Location found on this machine:
`C:\Users\olegs_laptop\Desktop\Physik\Bachelor\Gauss_beam\knife_edge_multi_radius_F5_package\knife_edge_multi_radius_F5_package\`

The package is used **read-only**. No file in it was modified, moved or
deleted. It stays an independent reference implementation. The adapter loads its
scripts by path into private module objects (`importlib`), sets
`MPLBACKEND=Agg` and restores matplotlib rcParams. It never calls the
scripts' `main()` functions, so the package's own result folders are never
written. The package folder can be overridden with the environment variable
`OPTLAB_KNIFE_EDGE_PACKAGE` or in the import dialog.

## Contents

| file | purpose |
|---|---|
| `knife_edge_multi_radius_combined_F5.py` | erf multi-edge fit of chopper knife-edge oscilloscope traces, radius calibration, combination of radius families per z |
| `knife_edge_multi_radius_with_separate_edges_F5 (1).py` | variant with separately fitted edges |
| `knife_edge_vs_simulation_F5.py`, `knife_edge_vs_simulation_full_system_F5.py` | ABCD model of an OPO cavity, an FPI and the external lens system, comparison with measurements |
| `*.npz` (15) | Tektronix traces, families w_, r2_, r3_ at z = 0, 5, 9, 13, 15 mm |
| result folders / CSV | the package's stored results (used as regression reference) |

## Knife-edge method (as implemented in the package)

* Chopper wheel as knife edge: `f_rot = f_chop / N_slots` (N = 2),
  edge velocity `v = 2π f_rot r` with the radius of the beam position on
  the wheel.
* Radius families r1/r2/r3; in mode *stage_calibrated* the radius is
  `C − s` from the stage reading.
* Each trace: multi-edge erf fit; `w = v · τ` scaling. The error is the
  statistical fit error ⊕ `w · σ_R/R` (relative radius error, with a minimum
  systematic part).
* `combine_by_z`: weighted mean over files and families at each z; the
  quoted error is max(weighted error, scatter).
* **The package does not fit a caustic** (no w₀, z₀, M², divergence).
  This application adds that fit (`physics/beamfit.py`).

## ABCD model in the package

* Functions `P(d)`, `ThinLens(f)`, `Mirror(R, θ, horizontal)`, `q_transform`,
  `w_from_q`, a generic `Resonator` (round trip with rotated element list)
  whose eigenmode formula is identical to ours.
* OPO: IR 1178 nm / VIS 588 nm, 10 elements. The crystal index
  `nb = 2.2259` is defined in the `nc` list but **not used** in the round
  trip, so the crystal is treated as air. Our regression test reproduces the
  package as written and documents this discrepancy
  (`test_package_ignores_crystal_index_documented`). It is not "fixed"
  silently.
* FPI: L = 4.9 cm, R = 5 cm. External lenses: L1 f = 25 cm at 26 cm,
  L2 f = 12.5 cm at 70.5 cm, FPI at 81 cm.
* No mode-overlap calculation and no optimisation in the package.
* The package's stored comparison shows measured w ≈ 297–316 µm against
  theory 230–244 µm. The knife-edge z offset of 47 cm is marked
  "ungeprueft" (unchecked) in the script. This application only reproduces
  these numbers and makes no claim about which is correct.

## Regression tests (all executed, see VALIDATION_REPORT.md)

* FPI eigenmode identical to the package (relative difference < 1e-12) at
  588 nm and 1178 nm.
* OPO round trip, eigenmode q₀ and output q identical (IR and VIS).
* External propagation through the full pipeline: maximum relative deviation
  < 1e-9.
* Knife-edge fits through the adapter reproduce the package's own
  `knife_edge_results.csv` (w per file, relative 1e-6) and
  `mean_all_radii_by_z.csv` (mean w: relative 1e-6, error: 1e-4). The CSV
  checksums are stored in `tests/reference/knife_edge_reference.json`
  (created by `tools/make_reference.py` from the package's own outputs).

## Not analysed

Sibling folders `knife_edge_new_chopper_F5_package` and
`knife_edge_two_families_per_rz_F5_package` exist next to the package but were
not analysed or integrated.
