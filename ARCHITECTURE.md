# Architecture

Python 3.12, PySide6 (Qt 6, QGraphicsView), NumPy/SciPy, matplotlib.
Everything runs from a project-local virtual environment (`.venv`).

```
src/optlab/
  units.py                 SI <-> display units, wavelength colours
  physics/                 Qt-free numerical core
    abcd.py                ABCD matrices (single documented convention)
    gaussian.py            q parameter, BeamState, sources (M², astigmatism)
    geometry.py            2-D vector helpers
    materials.py           Sellmeier dispersion
    elements.py            optical surfaces/elements: interaction rules (ray + Gaussian matrices + Jones)
    raytrace.py            non-sequential tracer, chief-ray tree, Gaussian propagation along it
    resonator.py           round trip, eigenmode, stability, FSR, finesse, Gouy, mode spacing
    overlap.py             mode overlap (analytic, numeric), mismatch report
    beamfit.py             caustic fit with covariance
  integration/
    knife_edge_adapter.py  read-only adapter to the reference package
  model/                   document model (Qt-free)
    component.py           ComponentType registry, Component (position, angle, params, layer ...)
    components.py          ~70 component types: parameters, footprints, physics builders
    scene.py               Scene: components, layers, constraints, dimensions, texts, settings
    simulation.py          build -> trace -> Gaussian -> cavities/mode matching/fibres/detectors
    constraints.py         distance definitions, constraint solver, relative placement
    optimize.py            optimisation, sensitivity, sweeps, Monte Carlo
    project_io.py          versioned JSON files, validation, migration, atomic save
    examples.py            example projects and assemblies
  gui/                     PySide6 user interface
    app.py                 entry point, --selftest
    main_window.py         controller: sync model <-> items, undo, snapping, simulation, menus
    canvas.py              LabScene (table background), items, LabView (zoom/pan/tools), Minimap
    symbols.py             original QPainter artwork for every component symbol
    artwork.py             laboratory / physical representations (mounts, true-scale optics)
    render_sim.py          simulation result -> cached QPainterPath batches (display only)
    theme.py               design tokens, palette, style sheet (docs/DESIGN_SYSTEM.md)
    icons.py               original stroke SVG icon set, tinted per theme
    library.py             component gallery (tiles/list, categories, favourites, search)
    catalog_panel.py       Thorlabs catalogue browser (filters, thumbnails, profile preview)
    panels.py              inspector (properties), layers, analysis results
    drawer.py              collapsible analysis drawer below the canvas
    analysis_cards.py      mode-matching cards with the w(z) envelope comparison
    overlays.py            canvas overlays: zoom bar, badges, empty state
    placement.py           exact-placement bar (distance along the beam, lateral, angle)
    plots.py               matplotlib beam plots (hover readout + canvas marker)
    dialogs.py             export (with live preview), placement, constraints, settings, optimiser, tolerance, knife-edge
    widgets.py             unit-aware value editors
tests/                     pytest suite (physics, model, package regression, GUI offscreen)
tools/                     reference generation, icon, example files, build script
packaging/                 PyInstaller entry point, installer script
```

## Principles

* **Single source of truth**: `model.Scene`. The canvas items mirror it and
  are re-synchronised from it, so the GUI never stores physics state.
* **Qt-free core**: `physics/` and `model/` do not import Qt. The
  optimiser and tolerance analysis evaluate modified copies of the scene in
  worker threads.
* **Components** are data plus a type. A `ComponentType` declares parameters
  (kind, unit, limits, tooltip), a footprint, a symbol name, a capability
  (`full` / `geometric` / `visual`) and a builder that returns physics
  elements and sources in world coordinates. See `docs/EXTENDING.md`.
* **Simulation pipeline** (`model/simulation.py: simulate`):
  build elements → `Tracer.trace` (ray tree) → optional `propagate_gaussian`
  along chief rays → cavity analysis (eigenmodes) → mode matching of the
  arriving beam at each cavity input → fibre coupling and detectors.
* **Undo/redo**: whole-scene snapshots (`SnapshotCommand`). Every model
  change goes through `MainWindow.mutate`, so each user operation is exactly
  one undo step.
* **Display vs physics**: the Gaussian exaggeration factor, colours,
  line widths and representation (schematic / true-scale outlines) affect
  drawing only (`render_sim.py`, `symbols.py`).
* **Coordinates**: world metres (y up) ↔ scene millimetres (y down) only via
  `canvas.to_scene / to_world`.

## Threads

Interactive simulation runs on the GUI thread (typical scenes trace in a few
milliseconds). If a simulation takes more than 250 ms, live updates during
dragging are suspended and the canvas shows "results outdated" until the
drag ends. Optimisation, Monte Carlo, sweeps and the knife-edge package fit
run in `QThread` workers with progress reporting and cancellation.

## Persistence

`.olab` files are UTF-8 JSON (`docs/FILE_FORMAT.md`), written atomically
(temporary file + replace). The autosave and crash-recovery lock live in
the per-user application data folder
(`%LOCALAPPDATA%\OpticalLabDesigner\OpticalLabDesigner\`; the variable
`OPTLAB_DATA_DIR` overrides it, which the tests use), together with an INI
file for preferences (theme, favourites, recent files). The registry is not
used.
