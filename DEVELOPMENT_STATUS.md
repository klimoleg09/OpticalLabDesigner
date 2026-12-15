# Development status (2026-12-13, v0.1.0 + parts catalogue + UI redesign)

**UI redesign (branch `ui-redesign`, not yet merged):**
* new layout, design system, gallery, catalogue browser, inspector,
  analysis drawer, mode-matching cards, placement bar and export preview;
* 152 tests pass, including 26 tests checking that graphical settings never
  change physics results;
* details and the honest status split are in `docs/UI_REDESIGN_REPORT.md`;
  conventions are in `docs/DESIGN_SYSTEM.md`.

**Validated (tests executed, see VALIDATION_REPORT.md):** ABCD/Gaussian propagation, ray tracing (reflection,
refraction, TIR, splitting, polarisation power, grating directions, apertures), two-mirror/ring/bow-tie resonators,
mode overlap incl. offset/tilt, reference-package regression and knife-edge adapter, constraints/placement,
file format and migration, optimiser vs brute force, Monte Carlo seeding, caustic fit, core GUI operations and export,
frozen executable self-test. Thorlabs parts catalogue: 538 parts, datasheet EFL/BFL reproduced from the transcribed
surfaces for all 422 lenses; Gaussian beam and real rays through cemented doublets; glass dispersion (30 glasses).

**Folded cavity / OPO (branch `folded-opo-cavity`, not yet merged):** component type
`folded_cavity` (flat IC, two curved fold mirrors, crystal, one or two end mirrors, optional
eigenmode output beams); 14 tests against the thesis OPO model. Nonlinear conversion is not simulated.
Also fixed: the scale bar left copies on the canvas while panning (full repaint on scroll).

**Implemented, not separately validated:** optimiser/tolerance/knife-edge dialogs, plots panel, autosave/crash
recovery, snapping details, ring-cavity mode spacing for odd mirror counts (π flip not included; stated in the UI),
true-profile lens drawing of catalogue lenses, product-page links (open in the default browser).

**Approximations / experimental:** tilted ideal thin lens (Coddington with nominal n = 1.5); M² > 1 overlap via
embedded TEM00; fibre coupling without angular mismatch; AOM/EOM/nonlinear crystal are geometric only. Catalogue
coatings: ideal AR (no reflection) inside and outside the band (warning outside); mirror reflectance is the published
average, without wavelength or angle dependence.

**Not implemented / planned:** catalogue: aspheres, cylindrical lenses, beam splitters, waveplates, polarisers,
windows and other vendors (data files can be added, see docs/EXTENDING.md); a live online lookup (thorlabs.com pages
are rendered by JavaScript, so the data is transcribed and shipped with the program). Also: interference and
wave-optical effects, diffraction patterns, general astigmatism, out-of-plane beams, use of the Inkscape
ComponentLibrary assets (licence CC BY-NC 3.0), installer build (script `packaging/installer.iss` exists; Inno Setup
not installed), CLAUDE.md / IMPLEMENTATION_PLAN.md handoff documents, analysis of the sibling knife-edge packages.
