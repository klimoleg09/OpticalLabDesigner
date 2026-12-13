# UI/UX redesign report (2026-12-13)

Branch `ui-redesign`, based on `main` @ 151fdbe. The physics engine
(`optlab.physics`, `optlab.sim`) was not changed. The project model gained
only display settings on `TableSettings`: default colour, hole contrast, and
whether the table edge, origin and ruler are shown. These are saved in the
project file, and the simulation does not read them. The catalogue search
tokenizer changed; the catalogue data did not. The audit and
plan are in `UI_UX_AUDIT.md`, and the conventions in `DESIGN_SYSTEM.md`.

## Commits

| Commit | Phase |
|---|---|
| d1444d0 | 1–3: audit, design system (tokens, QSS, 63 original icons), new main layout (tool strip, sidebar pages, inspector/Layers, analysis drawer, canvas-only mode, saved layout) |
| 6bb184b | 4–5: canvas table looks independent of the theme, hole sprites with level of detail, screen-space labels, fit/zoom controls, minimap, empty state, component gallery, redrawn artwork in three representations, smooth Gaussian envelope bands |
| a018aa9 | 6: contextual inspector (header card, collapsible sections) and catalogue browser (filters, thumbnails, profile preview, favourites, copy part number, unit-aware search with synonyms) |
| b19bf8f | 7: mode-matching cards (η, overlaps, ±w(z) envelope of the incoming beam vs. the cavity eigenmode) |
| 5de882f | 8: exact-placement bar (distance along the beam, lateral offset, angle) and an export dialog with a live preview |
| 1d0f118 | 9a: graphics-only regression tests and GUI tests |
| 9cd4537 | 9b: after-screenshots plus three fixes found while inspecting them |
| (this commit) | 9c: design-system doc, this report, doc updates, rebuilt executable |

## Verification that was actually run

```
pytest (offscreen)                          152 passed in 43.9 s, 0 failed, 0 skipped
  tests/test_graphics_regression.py          26   (new)
  tests/test_gui_redesign.py                 15   (new)
  tests/test_ui_redesign.py                  10   (new)
  101 pre-existing physics/model/GUI/catalogue tests, unchanged and passing
dist\OpticalLabDesigner\OpticalLabDesigner.exe --selftest   -> SELFTEST PASSED
  (9 examples traced with 0 warnings, optimiser 0.0488 -> 0.0972,
   PNG/SVG/PDF export, matplotlib backend, 538-part catalogue + AC254-100-B insert)
```

The desktop shortcut still points to `dist\OpticalLabDesigner\OpticalLabDesigner.exe`.

**Graphics-only regression method.** `result_fingerprint` hashes every ray
segment, every Gaussian q parameter, the cavity eigenmodes, the mode-matching
result, detectors, fibres and warnings. `model_fingerprint` covers the
components and the solver settings. Three scenes (the mode-matching example,
the full table, and a telescope with AC254-100-B) are fingerprinted before and
after each of these graphical operations:
* theme switch;
* each of 5 table looks;
* each of 3 representations;
* zoom;
* envelope exaggeration;
* hiding every layer;
* collapsing or detaching panels;
* PNG/SVG export.

The fingerprints must be identical. A separate test checks that the AC254-100-B
readouts still match the datasheet after all of these.

## Screenshots

All are in `docs/screenshots/ui_redesign/`. They were captured by
`tools/ui_screenshots.py` on the real Windows platform: 1920 × 1080 window,
125 % scaling, real fonts. Each `after_*` file was opened and inspected. All
numbers shown come from the actual simulation of the scene shown.

| # | Required view | File | Before |
|---|---|---|---|
| 1 | empty project, light | after_01_empty_light | before_01_empty_light |
| 2 | empty project, dark | after_02_empty_dark | before_02_dark |
| 3 | several lenses and mirrors | after_03_table_lenses_mirrors (full_table example) | before_03_full_table |
| 4 | component gallery | after_04_component_gallery | – |
| 5 | catalogue search | after_05_catalogue_search ("100 mm achromat", filters open, 11 parts) | before_05_catalogue |
| 6 | selected achromatic doublet | after_06_catalogue_achromat (AC254-100-B in the telescope, datasheet table in the inspector) | – |
| 7 | exact placement / distance | after_07_placement_distance | – |
| 8 | folded beam path | after_08_folded_path | – |
| 9 | Gaussian beam | after_09_gaussian_beam (envelope ×10, labelled display-only) | before_09_gaussian_plots |
| 10 | Beam Plots expanded | after_10_beam_plots_expanded | before_09_gaussian_plots |
| 11 | collapsed drawer | after_11_drawer_collapsed | – |
| 12 | cavity mode matching | after_12_mode_matching | – |
| 13 | region PNG export | after_13_region_export_dialog, after_13_region_export_result | – |
| 14 | laptop resolution | after_14_laptop_1366x768 | before_14_laptop_1366 |
| 15 | canvas-only | after_15_canvas_only | – |

Before-shots exist only for the views that existed in the old UI. Shot 12
shows η = 4.88 %. That is the real result of the `mode_matching` example,
which is deliberately mismatched: the optimiser raises it to 9.72 % in the
self-test. Shot 14 is the window resized to 1366 × 768 on this monitor, not
a physical 1366 × 768 screen.

## Status

### Implemented and tested (automated tests executed)
- Physics results unchanged by every graphical operation listed above (26 regression tests).
- Theme switching (the app is restyled; the canvas table look is kept), drawer collapse/reopen, canvas-only mode, panel layout persisted between sessions, inspector sections that collapse and are remembered.
- Gallery search (components, abbreviations, Thorlabs parts), insertion and favourites from the gallery, drag and drop of a catalogue part onto the canvas (a synthesised `QDropEvent`).
- Catalogue: filters (family, Ø, glass, coating, sign, |f| range, wavelength); unit-aware queries ("100 mm achromat", "25.4 mm plano convex", "780 nm mirror", "N-BK7", "UV fused silica", part numbers); search does not alter catalogue values; select/favourite/copy/preview; empty state.
- Exact-placement bar: reads and sets the distance along the beam, closes on selection change, refuses parts not on a beam, respects locks.
- Export dialog: the preview is the exported image; opening the dialog keeps the selection.
- Mode-matching envelope reproduces the reported w_in, w_cav and waist positions.
- All pre-existing tests (physics, model, GUI, catalogue) and the executable self-test.

### Canvas navigation (added after the redesign, 2026-12-13)
- Holding W A S D pans the view, as do the arrow keys when nothing is
  selected; Shift makes it 3× faster. The speed is set in screen pixels, so
  it does not depend on the zoom.
- Dragging with the right mouse button pans; a right click without dragging
  opens the context menu.
- Snapping moved from S to G, and the angle tool from A to Shift+M.
- Six tests cover this using synthesised events. Not covered: a real mouse
  and keyboard on Windows, in particular Windows' own context-menu message
  after a right-drag. That message is ignored by design; only the
  right-button release opens the menu.

### Implemented, incompletely tested
- Mouse-driven interaction: hover highlights, drag preview with beam snapping, rubber-band selection, double-click editing of dimensions, animated fit/previous view, minimap navigation. Exercised by hand and in screenshots, not with real mouse events in tests.
- Plot hover readout and the matching marker on the canvas.
- Detached / floating drawer and docks, and multi-monitor or mixed-DPI use.
- The dark theme in every view: tests switch themes, but only shot 02 is a committed dark screenshot. Dark shots 06 and 12 were inspected during development and are not in the deliverable set.
- SVG/PDF visual appearance (file creation is tested; appearance is not).

### Needs visual review
- Labels of closely spaced parts can overlap; there is no label collision avoidance.
- A dimension label can sit over the rotation handle of the selected part.
- Artwork for the vacuum chamber, nonlinear crystal, telescope and some modulators is simple compared with lenses, mirrors and lasers.
- At the default 1× envelope scale, millimetre-sized Gaussian beams are a thin band when the whole table is in view (by design: exaggeration is opt-in and labelled).
- Icon legibility at 100 % scaling: shots were taken only at 125 %.

### Existing scientific limitations (unchanged by this work)
As in `DEVELOPMENT_STATUS.md`:
- tilted thin lens: Coddington with nominal n = 1.5;
- M² > 1 overlap via an embedded TEM00 mode;
- AOM, EOM and nonlinear crystals are geometric only;
- catalogue coatings are ideal AR, and mirror reflectance is a band average;
- no interference, polarisation-dependent wave effects or diffraction patterns;
- no general astigmatism or out-of-plane beams.

The capability badges (Ray + Gaussian / Rays only / Drawing only) state this
in the UI.

### Not implemented
- Automated pixel-diff visual regression. Screenshots are checked by eye; the automated guarantee is on physics results, not pixels.
- Label collision avoidance and leader lines.
- A screen-reader / accessibility audit, and a high-contrast theme.
- An installer (the `packaging/installer.iss` script exists; Inno Setup is not installed and was not installed).
- Merging `ui-redesign` into `main`: left for the owner's review.
