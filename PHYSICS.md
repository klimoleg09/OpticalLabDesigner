# Physics, conventions and approximations

This document states exactly what is calculated and what is not. Code
references are relative to `src/optlab/`.

## 1. Units, coordinates, reference points

* All model and physics quantities are SI: metres, radians (internally),
  watts or relative power, hertz. Component rotation angles and angle-type
  parameters are stored in degrees. Units are converted only at the user
  interface (`units.py`, `gui/widgets.py`): µm, mm, cm, m and inch can be typed
  into any length field (for example `3 in` or `12.5 cm`).
* World coordinates: metres, x to the right, y up (table plane). The Qt
  scene uses millimetres with y down. The only conversion is
  `gui/canvas.py: to_scene / to_world`.
* Every component has
  * an **optical reference point** (local origin, red circle when selected):
    the principal plane of thin lenses, the reflecting (HR) surface of mirrors,
    the centre of cubes, the output plane of sources, the HR surface of the
    input mirror of linear cavities;
  * an **optical axis** (local +x, direction given by the component angle);
  * a separate **mechanical mount point** (blue cross). Table-hole snapping
    uses the mount point by default (Tools → Snap targets).

### 1.3 Distance definitions (never silently equivalent)

| mode | meaning |
|---|---|
| `ref` | Euclidean distance between optical reference points |
| `mount` | Euclidean distance between mechanical mount points |
| `center` | between footprint centres |
| `surface` | `ref` minus the footprint half-thicknesses along the connecting line (approximate surface-to-surface spacing; thin elements contribute 0) |
| `beam` | geometric path length along the traced chief ray from the first interaction with A to the following interaction with B |
| `opl` | optical path length Σ nᵢLᵢ along the same chief ray |

Distance constraints keep the selected definition. `beam` and `opl`
constraints are directional: B is moved along the beam arriving at B. If a
component would need two different positions, or is locked, the solver
reports a conflict rather than ignoring a constraint (`model/constraints.py`).

## 2. Paraxial (ABCD) convention — `physics/abcd.py`

* Ray vector `(x, n·u)`: transverse offset and **reduced slope**. All matrices
  have determinant 1.
* Complex beam parameter: **reduced** `q̂ = q/n` with
  `1/q̂ = n/R − i λ₀/(π w²)`, so `q̂' = (A q̂ + B)/(C q̂ + D)` holds across
  interfaces.
* Free space of geometric length d in index n: `B = d/n`.
* Thin lens: `C = −1/f`. Tilted ideal thin lens at incidence θ: the
  thin-lens limit of the Coddington equations for a nominal glass index
  n_g = 1.5 is used:
  `1/f_s = (n_g cos θ' − cos θ)/((n_g − 1) f)` with `sin θ = n_g sin θ'`, and
  `f_t = f_s cos²θ`. An ideal lens has no defined glass index, so this is a
  documented approximation. Ray mapping and Gaussian matrix use the same
  effective focal lengths.
* Spherical mirror, radius R (R > 0 concave), incidence θ, in a medium of
  index n: `C = −2n/R_eff`, `R_eff,t = R cos θ`, `R_eff,s = R / cos θ`.
  For n = 1 this is identical to `Mirror(R, θ, horizontal)` of the reference
  package (horizontal = tangential).
* Refraction at a surface of radius R (R > 0 when the centre lies after the
  surface along the propagation direction), incidence θ₁:
  tangential `[[c₂/c₁, 0], [−(n₂c₂ − n₁c₁)/(R c₁c₂), c₁/c₂]]`,
  sagittal `[[1, 0], [−(n₂c₂ − n₁c₁)/R, 1]]`.
* Reflection off a curved refracting surface (Fresnel reflection, TIR) uses
  the mirror matrix with the mirror sign convention (concave as seen by the
  incident ray) and the index of the incident medium.
* Grating: anamorphic magnification `[[c_out/c_in, 0], [0, c_in/c_out]]`
  in the tangential plane, identity in the sagittal plane.
* **Tangential = plane of the optical table**; sagittal = vertical. All
  beam paths lie in the table plane, so the principal axes of astigmatic
  beams are assumed to be aligned with these planes (simple astigmatism).

## 3. Gaussian beams — `physics/gaussian.py`

* `w(z)`, `R(z)`, waist position `−n Re(q̂)`, Rayleigh range `n Im(q̂)`,
  divergence `M²λ₀/(π n w₀)`, Gouy phase.
* Beams with M² > 1 use the **embedded-Gaussian** model:
  `W² = −M² λ₀ / (π Im(1/q̂))`; q̂ propagates with the same ABCD law.
* Propagation runs along every **chief ray** of the ray-trace tree
  (`physics/raytrace.py: propagate_gaussian`). The q parameters of a segment
  are transformed by the element matrices of the interaction that starts it.
* Warnings are produced for
  * incidence angles above 100 mrad on curved surfaces (paraxial validity);
  * clipping at apertures, irises, slits and knife edges. For apertures and
    irises the model integrates intensity over a circle. A slit integrates
    intensity across its full in-plane width and is open in the sagittal
    plane. In Gaussian mode this transmission attenuates the downstream
    chief-ray detector power for branches that pass through the opening.
    The Gaussian envelope still follows the ABCD model. Diffraction and
    partial transmission with the chief ray blocked are outside this model.
  * beams that approach the clear aperture of thin elements.

## 4. Geometric ray tracing — `physics/raytrace.py`, `physics/elements.py`

* Non-sequential: for every ray the nearest intersection with all surfaces
  (line segments and arcs) is computed, independent of the order in which
  components were added. Coincident thin elements at the same plane are all
  applied.
* Reflection `d' = d − 2(d·n)n`; refraction by the vector form of Snell's law;
  total internal reflection when `1 − η²(1 − cos²θ) < 0`.
* Beam splitters, partial mirrors, dichroics, polarising cubes and gratings
  create child rays; power is tracked (absorption = 1 − R − T).
* Polarisation: Jones vectors (H = in-plane = p, V = s) for waveplates,
  polarisers, Faraday rotators, PBS and Fresnel coefficients. **Only power
  splitting and the polarisation state are modelled; no interference.**
* Optional Fresnel reflections at refracting surfaces (otherwise surfaces are
  ideal AR coated).
* Limits: maximum interactions per ray, maximum total segments, minimum
  relative power. Closed loops are detected with a key (surface id, rounded
  position, rounded direction) and reported.
* Multiple sources and wavelengths are traced independently. Sellmeier
  dispersion is used for N-BK7, fused silica, CaF₂, sapphire (ordinary ray)
  and N-SF11.
* *Hide stray returns* (Rays menu or Ctrl+4) hides back-reflected branches that
  do not reach a detector. This only filters the drawing. Diagnostics and data
  exports still use the underlying trace. To prune those branches from the
  physical calculations, turn on the separate idealisation in Simulation
  settings. A back-reflection is a turn of more than 165°.

## 5. Resonators — `physics/resonator.py`

* Round-trip matrix M (reference plane: the HR surface of the input mirror,
  beam heading into the cavity). Stability parameter `m = (A + D)/2`; stable
  when |m| < 1 (strictly) in **both** planes. Unstable or marginal
  resonators are reported as such: no eigenmode is shown.
* Eigenmode `1/q̂ = (D − A)/(2B) − i √(1 − m²)/|B|`.
* Round-trip Gouy phase `atan2(sign(B)√(1 − m²), m)`; transverse mode spacing
  `Δν_T = FSR · ψ_rt/(2π)` per mode order. For rings with an odd number of
  mirrors the tangential image flip (extra π for odd orders) is **not**
  included; this is stated in the results panel.
* FSR = c / (optical round-trip length).
* Finesse `F = π√ρ/(1 − ρ)`, `ρ = √(Π Rᵢ · (1 − loss))`, computed only from
  the entered mirror reflectivities and the extra round-trip loss. If a
  reflectivity is missing the finesse is not reported (no silent default).
  Linewidth (FWHM) = FSR/F.
* Linear cavities with an intracavity medium n: mirrors reflect inside that
  medium (`C = −2n/R`), spaces have `B = L/n`.
* Ring and bow-tie geometries: angle of incidence from the polygon,
  `R cos θ` / `R / cos θ` astigmatism per curved mirror.
* Folded standing-wave cavity / OPO (`folded_cavity`): flat input coupler →
  curved M1 → optional crystal (index n, normal incidence, `B = L/n`, centred
  between M1 and M2) → curved M2 → flat end mirror, and back. The fold
  mirrors are passed twice per round trip (twice in the finesse); the fold
  angle of incidence gives `R cos θ` / `R / cos θ`. X and Z folds have the
  same matrices (drawing only). An optional second, short-wavelength end mirror
  closes the cavity below a split wavelength (dichroic, e.g. the pump of an
  OPO); the long end mirror is transparent below the split and the short one
  above it. *Emit eigenmode output beams* places Gaussian sources equal to the
  eigenmode arriving at the end mirror (a thin flat output coupler passes q
  unchanged) at the listed wavelengths. Nonlinear conversion, phase matching
  and output power are **not** simulated. Each emitted beam has the source id
  `<cavity id>@<λ>nm`. With *crystal index in eigenmode* off, the crystal is
  treated as air in both the eigenmode and the rays, which reproduces the
  thesis model in `knife_edge_vs_simulation_full_system_F5.py`.

### Input-coupler substrate

For linear cavities the curved HR surface of the input mirror acts as a
negative lens on the transmitted beam. With *Include input substrate*
(default on) the incoming q and the chief-ray offset/angle are transformed by
`M = interface(n_sub → n_cav, R1) · P(t/n_sub) · P(−t)` (step back through
the substrate thickness, propagate in glass, refract at the curved HR
surface). The traced chief ray itself treats the mirror as thin.

## 6. Mode matching — `physics/overlap.py`, `model/simulation.py`

* **η is the spatial overlap** `|∫ E₁* E₂ dA|² / (∫|E₁|² ∫|E₂|²)` of two
  ideal coherent TEM₀₀ fields at the input-mirror HR plane on the cavity
  side. It is **not** the power transmission of the cavity (impedance
  matching, losses, resonance and polarisation are not included).
* 1-D closed form with offset and tilt: with `a_j = i k₀/(2 q̂_j)` the Gaussian
  integral is evaluated analytically; 2-D = product of the tangential and
  sagittal 1-D overlaps (separable, aligned principal axes).
* Misalignment is included in the table plane only (offset and tilt of the
  traced chief ray relative to the cavity axis, both transformed through the
  input-substrate matrix).
* For an input beam with M² > 1 the overlap is computed for an ideal TEM₀₀
  field with the real radius W and curvature R of the embedded Gaussian. This
  is an approximation, **not** a rigorous bound on the real fundamental-mode
  coupling.
* Validated against brute-force numerical integration (`test_overlap_numeric_agrees`).

## 7. Fibre coupling

Overlap of the arriving Gaussian with a flat-phase Gaussian fibre mode of
radius MFD/2 at the fibre face, including the lateral offset. Angular
mismatch is not included (stated in the results).

## 8. Optimisation and tolerance analysis — `model/optimize.py`

* Objective: η of the selected cavity, minus penalties for violated
  clearances (minimum distance to non-optimised components), table bounds and
  an optional maximum beam radius. Robust mode maximises the mean η over a
  fixed seeded set of position jitters.
* Continuous variables: differential evolution followed by polishing.
  Discrete variables (lens focal lengths from an inventory): exhaustive
  search over all combinations, each with a multi-start Powell optimisation
  of the continuous variables; the combinations are ranked.
* The result is a **proposal**: it is shown, can be previewed on the canvas,
  and is only applied when the user accepts it (one undo step).
* Sensitivity: central finite differences; reported tolerance =
  displacement giving a 1 %-point drop in η (quadratic model).
* Monte Carlo: seeded random perturbations (normal or uniform) of axial,
  lateral, angle and relative focal-length errors; optional correlated
  propagation of the knife-edge fit covariance (w₀, waist position) into the
  source.

## 9. Knife-edge measurements and caustic fit

* The reference package `knife_edge_multi_radius_F5_package` is executed
  read-only through `integration/knife_edge_adapter.py`. Its per-file erf fits
  of chopper knife-edge traces and its z-combination are used unchanged.
  See `docs/PACKAGE_ANALYSIS.md`.
* The caustic fit `w(z) = w₀√(1 + ((z − z₀)/z_R)²)`, `z_R = π w₀²/(M² λ)`
  (`physics/beamfit.py`) is **new functionality**: the package does not fit a
  caustic. Weighted least squares, multi-start; covariance scaled by χ²_red if
  χ²_red > 1. Warnings are issued when the measured z-range does not constrain
  the parameters (for example all points within the Rayleigh range).

## 9a. Vendor catalogue parts — `catalog/`, `model/components.py` (`catalog_lens`)

* **Data.** Thorlabs product tables, transcribed on 2026-12-12 into
  `catalog/data/thorlabs/*.txt`; each file names its source page. Per lens
  they hold: diameter, f, BFL, radii R1…R3, centre thicknesses, edge
  thickness, glass(es), design wavelength. Per mirror they hold: ROC or
  flatness, thickness, average reflectance and the coating band.
* **Lens model.** A lens is a stack of real spherical surfaces (lens-maker
  sign convention; R > 0 = centre of curvature on the +x side). Its glasses
  use Sellmeier or Schott-polynomial dispersion, evaluated at each ray's
  wavelength. A cemented doublet has three surfaces; the inner one refracts
  from glass 1 into glass 2 (`Surface.n_in` / `n_out`). The Gaussian beam
  sees the product of the surface and slab matrices, so thick-lens
  principal planes and BFL ≠ EFL are included. "Reversed" mirrors the lens
  (curved side toward the image).
* **Coatings.** An uncoated part has Fresnel reflections at each surface. A
  coated variant (-A/-AB/-B/-C/-D) is modelled as an *ideal* AR coating:
  there is no surface reflection, and the reflectance curve is not modelled.
  When light reaches the part outside its specified band, a warning is
  issued; the ideal coating is still used. A glass used outside the valid
  range of its dispersion formula also gives a warning (the index is
  extrapolated).
* **Mirrors.** Mirrors use the average reflectance stated for the coating
  (for example R = 0.99 for E02/E03, 0.97 for P01). The reflectance has no
  wavelength or angle dependence, and the coating phase is not modelled. A
  concave mirror is a sphere with the published radius of curvature.
* **Consistency check.** For all 422 lenses the EFL and BFL computed
  paraxially from the transcribed surfaces reproduce the published values
  (median deviation 0.075 %, maximum 1.9 %); see `tests/test_catalog.py`.
  The Thorlabs focal-length tolerance is ±1 %. Remaining deviations come
  from radii rounded to 0.01–0.1 mm in the tables.
* **Not modelled.** Aspheric surfaces (no aspheres in the catalogue), edge
  bevels, the mount, coating group delay and polarisation dependence.

## 10. What is not simulated

* Interference, coherence and phase summation (Mach–Zehnder and Michelson
  layouts show beam paths only).
* Full coherent and diffractive propagation through a layout. The optional
  diagnostics offer a stand-alone scalar Fraunhofer slit profile and a
  two-mirror Fabry–Pérot response with a three-sideband PDH approximation
  (carrier and first upper/lower sidebands). These do not replace the field
  used by the geometrical trace or the detector models.
* Nonlinear conversion (the nonlinear crystal is a refractive slab),
  acousto-optic diffraction efficiency (the AOM uses entered order
  efficiencies), electro-optic modulation (the EOM is a transparent element).
* Thermal lensing, substrate wedges, coating phase shifts, general
  (non-orthogonal) astigmatism, out-of-plane beam paths.
* Components marked *drawing only* (mechanics, vacuum chamber, optical
  fibre drawing) have no optical model. The capability of each component is
  shown in the library (green / amber / grey dot) and in its properties.
