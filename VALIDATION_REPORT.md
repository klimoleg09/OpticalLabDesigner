# Validation report

Executed on 2026-12-13 (Windows 10, Python 3.12.10, PySide6 6.12.1, NumPy 2.5.5, SciPy 1.18.1):

```
.venv\Scripts\python.exe -m pytest -q      ->  158 passed in 41.8 s (0 skipped, 0 failed; QT_QPA_PLATFORM=offscreen)
dist\OpticalLabDesigner\OpticalLabDesigner.exe --selftest   ->  SELFTEST PASSED
                                               (includes: parts catalogue 538 parts, insert AC254-100-B)
```

Branch `folded-opo-cavity` (folded cavity / OPO type, scale-bar fix), run on a machine without the
reference package: `pytest` -> 165 passed, 8 skipped (the 8 `test_package_regression.py` tests need
`knife_edge_multi_radius_F5_package`; the new OPO tests reproduce that model without it).

These figures are from the UI redesign (branch `ui-redesign`, see
`docs/UI_REDESIGN_REPORT.md`) and the canvas navigation added after it.
Before the redesign, the suite was 101 passed. The 57 new tests are listed
in the last three rows of the table.

Only the tests listed here were executed. Tolerances are defined in
`tests/conftest.py`: exact 1e-12, numeric 1e-9, geometric 1e-9 m, integrals 1e-6.

| file | what is verified against what |
|---|---|
| `test_geometric.py` (15) | free propagation; law of reflection (4 angles); mirror rotation doubles the deflection; Snell lateral shift of a window (closed form); thin-lens focus of parallel rays; nearest hit independent of insertion order; beam-splitter power; aperture clipping; ring-loop detection; PBS + λ/2 power split (Malus); TIR in a right-angle prism; grating equation |
| `test_gaussian.py` (13) | Rayleigh range / w(z); q vs. free-space ABCD; reduced q in a medium; thin-lens waist formula; exact 4f imaging; telescope in a scene; folded path = unfolded path; tilted-mirror astigmatism (matrix and scene); thick plano-convex EFL vs. analytic matrix; unit conversion; M² embedded Gaussian; w/R round trip |
| `test_resonator_overlap.py` (15) | two-mirror cavities vs. closed-form Kogelnik/Siegman (5 parameter sets incl. flat and convex mirrors); symmetric waist position; unstable detection; finesse/linewidth vs. Airy formula; bow-tie astigmatism and self-consistency; overlap = 1 for identical beams; size, curvature, offset, tilt closed forms; numeric integration agreement; invariance under common propagation |
| `test_package_regression.py` (8) | reference package: FPI eigenmode identical at 588/1178 nm; OPO round trip and eigenmodes; external propagation pipeline (max rel. dev. < 1e-9); knife-edge fits reproduce the package's own CSV results (rel. 1e-6 / 1e-4); crystal-index discrepancy documented |
| `test_review_fixes.py` (6) | regressions for the independent physics review: mirror power in a medium (C = −2n/R); sign of Fresnel/TIR reflection at curved surfaces; Coddington tilted-lens values; tilted-lens rays agree with the Gaussian matrix; substrate lens applied to the misalignment ray |
| `test_model.py` (15) | all component types build; save/load and inf serialisation; validation and v1→v2 migration; constraints (ref, conflict, along-beam); distance modes differ; relative placement; mode matching bounded in [0,1]; optimiser ≥ brute-force grid optimum − 1e-3; coincident thin elements; discrete inventory search; seeded Monte Carlo; caustic fit recovers parameters |
| `test_gui.py` (14, offscreen) | add/undo/redo; move/rotate/copy/paste/delete; 5 examples open and export PNG/SVG/PDF; PNG size and transparency; save/load through the window; constraint follows on move; properties panel for every type and all units; project switch with selection; Gaussian toggle and scale; parts catalogue search → insert → properties → undo/redo → export |
| `test_catalog.py` (15) | Thorlabs catalogue: 538 unique parts, link format, every part maps to a simulated type; all 30 glass formulas reproduce the catalogue n_d to 1e-5; every lens glass has dispersion data; **published EFL and BFL of all 422 lenses/achromats follow from the transcribed radii, thicknesses and glasses** (each within 2 % + radius rounding; median deviation 0.075 %); lookup incl. coated variants and invalid suffixes; search; Gaussian q through LA1509, AC254-100-B (cemented), LE1234, LC1120 equals the product of the datasheet surface matrices (1e-9); real ray through AC254-100-B crosses the axis at the paraxial BFL (2e-4) and at the published 97.1 mm (±1.5 mm); reversed lens swaps BFL/FFL; catalogue record survives save/load; out-of-band coating and glass-range warnings; mirror part reflects with the published R |
| `test_graphics_regression.py` (26) | **graphical settings never change physics**: hashes of all ray segments, Gaussian q, cavity eigenmodes, mode matching, detectors, fibres and warnings, plus the model and solver settings, are bit-identical before and after theme switch, 5 table looks, 3 representations, zoom, envelope exaggeration, hiding all layers, panel collapse/detach and PNG/SVG export (3 scenes); AC254-100-B readouts still equal the datasheet afterwards |
| `test_gui_redesign.py` (22, offscreen) | canvas navigation: panning repaints the whole viewport, so the screen-space scale bar leaves no copies (fails without the fix); W A S D pan while held and stop on release or focus loss, Shift is 3× faster, the step is the same number of screen pixels at zoom 0.3 / 20 / 1500 px per mm, S and A pan instead of toggling snapping or the angle tool, arrow keys pan without a selection and nudge with one, right-drag pans by the dragged distance, a right click without dragging opens the context menu (synthesised key and mouse events); placement bar (distance along beam, selection change, off-beam refusal, lock); export preview equals the exported image; theme restyle keeps the table look; drawer; canvas-only mode; layout persistence; inspector sections; gallery search, insert, favourite; drag and drop of a part (synthesised drop event); catalogue filters, favourite, copy, preview |
| `test_folded_cavity.py` (14) | folded standing-wave cavity / OPO: round trip, eigenmode and end-mirror output q identical to the thesis OPO model expressed through `package_style_resonator` (t and s, 588 and 1178 nm, 1e-12 / 1e-10); thesis beam radii (224.26 / 195.74 µm IR, 136.92 / 148.65 µm VIS); crystal index equals an explicit element list with `B = L/n`, changes the mode and enters the FSR; finesse counts the fold mirrors twice; X/Z, ±y geometry distances and 10° angles of incidence; short-λ end mirror chosen for the pump (588 nm) and used in mode matching; emitted output beams start at the right mirror and equal the eigenmode (1e-9); unstable fold flagged |
| `test_ui_redesign.py` (10) | catalogue search: spec example queries return the right families, unit tokens (mm, inch, nm, part numbers), search leaves catalogue values unchanged; mode-matching envelope reproduces the reported w_in/w_cav/waist positions |

## Independent review

A separate read-only review agent checked the physics core. It confirmed:
ABCD/Gaussian conventions, overlap against numerical integration (1e-15),
resonator eigenmode/Gouy/finesse, Snell/Fresnel/grating and the component
geometry. It found three bugs: the factor n in mirror power, the sign of
reflection at curved refracting surfaces, and the substrate lens not being
applied to the misalignment. It also found an inconsistent tilted-thin-lens
model. All four were fixed and covered by `test_review_fixes.py`.

## Not validated

These features are implemented but not covered by tests: interactive
drag/snap behaviour with a real mouse, the visual appearance of the
redesigned UI (screenshots are inspected by eye; there is no pixel-diff
test), the PDF/SVG visual appearance, the
optimiser and tolerance dialogs (their backends are tested), knife-edge
import via the dialog (the adapter is tested), and crash recovery after a
real crash. For the parts catalogue, the transcription of the Thorlabs
tables was checked only through the internal consistency test above (focal
lengths recomputed from the surfaces). Values that do not enter f/BFL, such
as edge thickness, coating reflectance curves and availability, are not
cross-checked. The glass of the four N-SF11 bi-concave lenses (LD2746,
LD2568, LD2060, LD2297) was inferred from f and R; the focal-length test
confirms that it is consistent.
