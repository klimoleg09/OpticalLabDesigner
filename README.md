# Optical Laboratory Designer & Simulator

A Windows desktop application for designing, documenting and simulating
optical-table setups. It combines a Notability/Inkscape-like infinite
workspace with geometric ray tracing, Gaussian beam (ABCD) propagation,
resonator analysis, mode-matching optimisation and tolerance analysis.

> What is physically simulated, and with which approximations, is listed in
> [PHYSICS.md](PHYSICS.md). Only tests that were actually executed are
> reported in [VALIDATION_REPORT.md](VALIDATION_REPORT.md). The state of every
> feature is in [DEVELOPMENT_STATUS.md](DEVELOPMENT_STATUS.md).

## Run

Executable (no Python needed): `dist\OpticalLabDesigner\OpticalLabDesigner.exe`
(build it with `tools\build_exe.ps1`, see below).

From source (project-local virtual environment, nothing installed system-wide):

```powershell
.\.venv\Scripts\python.exe -m optlab.gui.app
```

```powershell
.\.venv\Scripts\python.exe -m optlab.gui.app --example full_table
```

Open `.olab` files by double-click (current user, this checkout's `.venv`):

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File packaging\register_file_association.ps1
```

Set up the environment from scratch:

```powershell
py -3.12 -m venv .venv
```

```powershell
.\.venv\Scripts\python.exe -m pip install -e .[dev]
```

## Features (summary)

* **Interface**:
  * a light or dark theme, both built from one set of design tokens
    (`docs/DESIGN_SYSTEM.md`);
  * a compact toolbar and a tool strip;
  * a Library sidebar with Components, Thorlabs and My parts pages;
  * a contextual Inspector with collapsible sections;
  * a collapsible analysis drawer: Beam plots, Mode matching, Diagnostics,
    Detectors & fibres, Constraints;
  * canvas-only mode (Tab);
  * the layout is remembered between sessions.

  Screenshots are in `docs/screenshots/ui_redesign/`.
* **Workspace**: infinite canvas, zoom at the cursor (wheel / pinch), mini-map
  and scale bar. Ways to pan:
  * hold **W A S D**, or the arrow keys when nothing is selected (Shift is
    faster); the speed on screen is the same at every zoom;
  * drag with the **right mouse button** (a right click without dragging
    still opens the context menu);
  * drag with the middle mouse button, or Space + drag;
  * Shift + wheel, or the trackpad.

  Snapping is toggled with G and the angle tool is Shift+M, because S and A
  pan.
  Optical table background (realistic table, breadboard, grid, white, dark)
  with 25 mm metric or 1 inch imperial hole patterns, and layers.
* **Component library**: about 70 components with original vector artwork.
  They are searchable, with favourites, recently used items and assemblies.
  Each shows its simulation capability: green = ray + Gaussian model,
  amber = geometric ray model only, grey = drawing only.
* **Editing**: drag and drop, snapping (table holes via the mount point,
  beam paths, grid, component axes; Alt suspends it). Also: rotation handle,
  arrow-key nudging, copy/paste/duplicate, groups, lock, z-order,
  align/distribute and rotate presets, undo/redo, context menus.
* **Precise positioning**: unit-aware fields (µm, mm, cm, m, in; units can
  be typed). Placement relative to another component, in a fixed direction
  or along its outgoing beam. Distance constraints with six distinct
  distance definitions (reference point, mount point, centre, surface, along
  the beam, optical path length) and conflict reporting.
* **Vendor parts catalogue** (Thorlabs page of the Library sidebar, Tools →
  Find vendor part, Ctrl+Shift+F; filters for type, Ø, glass, coating, sign,
  |f| range and wavelength, with a lens-profile preview): 538 Thorlabs parts plus their coated variants
  (-A/-AB/-B/-C/-D). Covers N-BK7 and UV fused silica plano-convex,
  plano-concave, bi-convex, bi-concave and meniscus lenses, achromatic
  doublets (-A/-B/-C), concave mirrors (E02/E03/P01) and flat
  broadband-dielectric / protected-silver mirrors. Search by part number or
  text with units and abbreviations (e.g. `LA1509`, `AC254-100-B`,
  `100 mm achromat`, `780 nm mirror`, `uvfs pcx 50`). Each part shows
  its datasheet values and a link to its product page, and inserts by double
  click, the Insert button or drag and drop. Lenses are simulated from their
  real radii, centre thicknesses and glasses (cemented doublets included),
  with glass dispersion. The catalogue record is saved in the project, and
  the Properties panel shows it.
* **Ray tracing**: non-sequential 2-D tracing with reflection, refraction
  (Sellmeier materials), TIR, splitting, partial reflection, polarisation
  (Jones), gratings, apertures and detectors. Supports multiple sources and
  wavelengths, loop detection and limits.
* **Gaussian beams** (optional toolbar toggle): tangential and sagittal q
  propagation, M², astigmatism, waist markers, envelope and intensity display.
  Any visual exaggeration factor is clearly labelled on the canvas.
* **Resonators**: linear, Fabry–Pérot, ring, bow-tie and folded (X/Z)
  standing-wave cavities with a crystal, e.g. an OPO, optionally emitting their
  eigenmode as output beams. Shows stability,
  eigenmode, waist, FSR, finesse, linewidth, Gouy phase and transverse mode
  spacing; unstable cavities are flagged.
* **Mode matching**: spatial overlap η, including misalignment, with all
  assumptions listed. Optimisation over positions, angles and lens
  inventories, shown as a proposal you accept or reject.
* **Tolerance analysis**: sensitivity table, 1-D sweeps, seeded Monte Carlo,
  optional propagation of knife-edge fit uncertainties.
* **Measurements**: knife-edge data from the existing reference package
  (through a read-only adapter) or from CSV, caustic fit, overlay in the beam
  plots.
* **Plots**: w, 2w, R and OPL along any beam path, with matplotlib zoom/pan,
  pinned comparison curves and CSV export.
* **Files**: versioned JSON project files (`.olab`) with validation and
  migration, autosave every minute with crash recovery, and recent files.
  Export to PNG (Full HD, 4K, 8K, 150/300/600 dpi), SVG and PDF at true
  scale, with region selection and transparent background. Simulation data
  can be exported as CSV or JSON.

## Example projects

File → Open example, or the `.olab` files in `examples/`: single lens,
Kepler telescope, 4f system, Mach–Zehnder (geometry only, no interference),
beam propagation measurement, two-lens mode matching into a cavity, linear
Fabry–Pérot, folded beam path, full optical table.

## Tests

```powershell
.\.venv\Scripts\python.exe -m pytest -q
```

The GUI tests run offscreen: set `$env:QT_QPA_PLATFORM='offscreen'` first.
The package regression tests need the reference package folder; they are
skipped, not failed, when it is missing.

`tests/test_graphics_regression.py` checks that no graphical setting
changes a simulation result. Screenshots are regenerated with
`.venv\Scripts\python.exe tools\ui_screenshots.py [--theme dark]`. Run it
without the offscreen platform, so that real fonts are used.

## Build the Windows executable

```powershell
powershell -ExecutionPolicy Bypass -File tools\build_exe.ps1
```

This produces a one-folder distribution in `dist\OpticalLabDesigner\`. To
check the frozen build, run
`dist\OpticalLabDesigner\OpticalLabDesigner.exe --selftest report.txt`. It
opens every example, simulates, optimises, exports PNG/SVG/PDF and writes
`SELFTEST PASSED`. An Inno Setup script for an installer is in
`packaging/installer.iss`; Inno Setup is not installed by this project.

## Documentation

[ARCHITECTURE.md](ARCHITECTURE.md) · [PHYSICS.md](PHYSICS.md) ·
[VALIDATION_REPORT.md](VALIDATION_REPORT.md) ·
[DEVELOPMENT_STATUS.md](DEVELOPMENT_STATUS.md) ·
[REFERENCES.md](REFERENCES.md) ·
[docs/PACKAGE_ANALYSIS.md](docs/PACKAGE_ANALYSIS.md) ·
[docs/FILE_FORMAT.md](docs/FILE_FORMAT.md) · [docs/EXTENDING.md](docs/EXTENDING.md) ·
[docs/DESIGN_SYSTEM.md](docs/DESIGN_SYSTEM.md) ·
[docs/UI_UX_AUDIT.md](docs/UI_UX_AUDIT.md) ·
[docs/UI_REDESIGN_REPORT.md](docs/UI_REDESIGN_REPORT.md)
