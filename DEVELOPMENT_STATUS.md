# Development status (2026-12-12, v0.1.0)

**Validated (tests executed, see VALIDATION_REPORT.md):** ABCD/Gaussian propagation, ray tracing (reflection,
refraction, TIR, splitting, polarisation power, grating directions, apertures), two-mirror/ring/bow-tie resonators,
mode overlap incl. offset/tilt, reference-package regression and knife-edge adapter, constraints/placement,
file format and migration, optimiser vs brute force, Monte Carlo seeding, caustic fit, core GUI operations and export,
frozen executable self-test.

**Implemented, not separately validated:** optimiser/tolerance/knife-edge dialogs, plots panel, autosave/crash
recovery, snapping details, ring-cavity mode spacing for odd mirror counts (π flip not included; stated in the UI).

**Approximations / experimental:** tilted ideal thin lens (Coddington with nominal n = 1.5); M² > 1 overlap via
embedded TEM00; fibre coupling without angular mismatch; AOM/EOM/nonlinear crystal are geometric only.

**Not implemented / planned:** interference and wave-optical effects, diffraction patterns, general astigmatism,
out-of-plane beams, use of the Inkscape ComponentLibrary assets (licence CC BY-NC 3.0), installer build
(script `packaging/installer.iss` exists; Inno Setup not installed), CLAUDE.md / IMPLEMENTATION_PLAN.md handoff
documents, analysis of the sibling knife-edge packages.
