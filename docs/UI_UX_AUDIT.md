# UI/UX audit and redesign plan (2026-12-13)

## Baseline

* Branch `ui-redesign` from `main` @ 151fdbe.
* `pytest`: 101 passed. The executable self-test passed when it was built
  for 151fdbe.
* Test machine: 1920 × 1080 panel at 125 % Windows scaling, so Qt sees
  1536 × 864 logical pixels. This is the reference "typical laptop".
* Baseline screenshots: `docs/screenshots/ui_redesign/before_*.png`. They
  were taken with the real window grabbed at 1920 × 1080 logical pixels, and
  once at 1366 × 768.

## Findings (measured on the screenshots)

| # | Area | Finding |
|---|---|---|
| 1 | Workspace | The canvas is 470 of 1055 px high (45 %) and about 60 % of the width. Bottom docks take 430 px even when they show nothing. |
| 2 | Bottom docks | "Analysis results" and "Beam plots" are two docks of about 45 % height. With Gaussian off, the plot area shows an empty matplotlib axis. The matplotlib toolbar is large and unstyled. |
| 3 | Toolbar | Two text toolbars with 24 entries, including spin boxes and combo boxes. They overflow (`»`) at 1920 px. Tools (Select, Pan, …), file actions and simulation toggles all have the same weight. Icons are a mix of Qt standard pixmaps and text-only buttons. |
| 4 | Table | The default "optical table" is dark slate (#4a5058) with large black holes (Ø 6.6 mm drawn at full opacity). It dominates the image, and the area around it follows the app theme. Thousands of individually gradient-filled holes are drawn per frame. |
| 5 | Minimap | 220 × 150 px, opaque, always visible, and covers about 9 % of the canvas, even when the whole setup is already in view. |
| 6 | Library | A `QTreeWidget` with 36 px icons and long rows, where only about 12 items fit. The capability legend is grey on grey (#95a5a6 on #f0f1f3, contrast 2.3:1). Favourites, recent items and assemblies share one tree. |
| 7 | Catalogue | A second left dock whose tab is cut off ("Parts catalogue (Thorl…"). There are no filters, no thumbnails, and the details panel is plain HTML. |
| 8 | Properties | A long run of default `QGroupBox`/`QFormLayout` sections with nothing collapsible. The header is one bold line. Catalogue data, placement and parameters all have the same weight. |
| 9 | Theme | Fusion with a palette only. Default Qt widgets, no spacing system, no focus styling. The app theme also changes canvas colours, so the table is not independent of the theme. |
| 10 | Canvas text | Component labels are 4.2 pt in scene millimetres, so they are unreadable when zoomed out and huge when zoomed in. Dimension labels behave the same way. |
| 11 | Empty state | The table is shown with no guidance on the canvas; tips sit in the Properties panel. |
| 12 | Discoverability | Measure mode, units and envelope scale are bare combo boxes on the toolbar. Canvas-only mode, previous view, fit table and fit selection (only Shift+F) are missing. |
| 13 | Artwork | Lenses have reasonable shapes but flat glass. Mirrors have hatching. Lasers, detectors and modulators are labelled boxes (LASER, PD, AOM). The mechanics are basic. |
| 14 | Beams | The Gaussian envelope is a union of one polygon per segment with a 1 px outline. Waist markers are dark slate dashes that are invisible on dark tables. |

## Redesign plan (implemented in phases, each committed)

1. **Design system** (`gui/theme.py`, `gui/icons.py`): tokens for dark and
   light themes, a QSS built from the tokens, Segoe UI type scale, and an
   original stroke SVG icon set tinted per theme. See `DESIGN_SYSTEM.md`.
2. **Layout**:
   * A compact top toolbar: file, undo, view, table, a simulation group with
     drop-down options, analysis and export.
   * A vertical tool strip left of the canvas.
   * One left sidebar with pages (Components / Thorlabs / My parts).
   * A right inspector and Layers.
   * A collapsible analysis drawer (a splitter below the canvas, collapsed by
     default, size remembered).
   * Canvas-only mode (Tab) and a saved window state.
3. **Canvas**:
   * Table styles that do not depend on the app theme: light steel
     (default), dark anodised, aluminium breadboard, engineering grid, plain
     white.
   * Holes drawn as cached screen-space sprites that fade out when zoomed
     out (level of detail).
   * Screen-space labels with level of detail.
   * Fit setup / fit table / fit selection / previous view with a short
     animation.
   * A compact auto-hiding minimap and canvas zoom controls.
   * An empty-state card.
4. **Library**:
   * A custom-painted gallery (tiles or list, adjustable size, collapsible
     categories, capability badges, favourites, recent, frequent).
   * Search over names, aliases and abbreviations, with matching Thorlabs
     parts included.
5. **Artwork**:
   * A redrawn component set: laser heads, detectors, cube and plate
     splitters, mirrors with substrate and coating, and glass.
   * Three representations: schematic, laboratory (true scale with mounts)
     and physical geometry. All three draw from the same component
     parameters.
6. **Inspector and catalogue**:
   * Inspector: a header card, collapsible sections, and beam readouts with
     a path selector.
   * Catalogue: a browser with filters (family, f, Ø, glass, coating,
     wavelength, sign, ROC), thumbnails, a large real-profile preview, and
     buttons for favourite and copy part number.
7. **Beams and analysis**:
   * Smooth envelope bands with central axis, waist markers and an
     exaggeration badge.
   * Plots: themed matplotlib, an empty state, a compact toolbar, a hover
     readout, and a marker on the canvas for the hovered point.
   * A mode-matching card with the overlap shown prominently.
8. **Placement and export**:
   * A drag preview with snapping feedback.
   * A placement bar for distance along the beam, lateral offset and angle.
   * Dimension labels you can double-click to edit, with the component that
     will move named first.
   * An export dialog with a live preview.
9. **Validation**: graphics-only regression tests, GUI tests, screenshots,
   docs, executable build and self-test.

The physics engine is not changed. The model gains only display-only table
settings. See `UI_REDESIGN_REPORT.md`
for what was implemented and verified.
