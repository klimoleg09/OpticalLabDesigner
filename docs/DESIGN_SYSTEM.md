# Design system

Interface conventions of Optical Laboratory Designer since the 2026-12 redesign
(branch `ui-redesign`). Code: `src/optlab/gui/theme.py` (tokens, palette, style
sheet), `icons.py` (icon set), `canvas.py` (`canvas_look`), `artwork.py` /
`symbols.py` (component drawings).

## 1. Principles

1. **The canvas is the product.** Panels are compact, collapsible and remember
   their size. The analysis drawer is closed by default, and canvas-only mode
   is one key away (Tab).
2. **The physics is never decorated.** A graphical setting (theme, table look,
   representation, zoom, envelope exaggeration, hidden layers, collapsed
   panels, export) never changes a computed value.
   `tests/test_graphics_regression.py` enforces this bit for bit. Exaggerated
   drawings say so on the canvas ("Gaussian envelope ×N (display only)").
3. **Honest capability.** Every component shows what is modelled: green
   *Ray + Gaussian*, amber *Rays only*, grey *Drawing only*
   (`theme.CAPABILITY`). These are shown in the gallery, the inspector header
   and tooltips.
4. **One source for each fact.** Colours come from tokens. Plot colours match
   the canvas: tangential red, sagittal blue, cavity mode green. The export
   preview uses the same renderer as the export.

## 2. Tokens (`theme.Tokens`)

| Token | Light | Dark | Use |
|---|---|---|---|
| `bg` | #F3F5F7 | #171B22 | window background behind panels |
| `panel` | #FFFFFF | #20262F | sidebars, docks, cards |
| `surface` | #E9EDF1 | #29323E | headers, hovered rows, disabled inputs |
| `surface2` | #DCE3EA | #323D4B | pressed / selected rows |
| `input` | #FFFFFF | #151C25 | text fields |
| `border` / `border_strong` | #D0D7DE / #B5C0CB | #394451 / #4A5768 | 1 px outlines |
| `text` / `text2` / `text3` | #24303C / #627180 / #9AA5B1 | #E7EDF5 / #A4B1C0 / #6E7B8B | primary / secondary / tertiary text |
| `accent` | #2879BD | #4A9BE0 | primary buttons, focus, selection |
| `accent_soft` | rgba(40,121,189,.16) | rgba(74,155,224,.22) | checked toggles, selected catalogue row |
| `success` / `warning` / `error` | #2F8F57 / #B7791F / #C2414B | #5DBB7E / #E0AC58 / #E16B72 | status text, η colour, constraint state |

`theme.qcolor()` parses the `rgba()` form for code that paints directly;
`QColor("rgba(…)")` is invalid and paints black.

Capability colours (theme-independent): full #2F9E62, geometric #D08A1E,
visual #8A96A3.

Physics colours (theme-independent): tangential / incoming beam #d1453b;
sagittal #2879bd (dashed 5-3); radius of curvature #7d4bb3; optical path
#1f8a70; cavity eigenmode #1f9d55 (dashed 5-3).

## 3. Type, spacing, shape

* Font: Segoe UI, 9 pt base. Titles are base +2 pt semibold (`role=title`).
  Metrics are base +11 pt semibold (`role=metric`, used only for the
  mode-matching η). Secondary text is `role=secondary`; tertiary text is
  base −0.5 pt (`role=tertiary`).
* Spacing scale: 2 / 4 / 8 / 12 / 16 px (`SPACING`).
* Radius: 3 / 4 / 6 px (`RADIUS`). Inputs and buttons use 4; cards, overlays
  and search fields use 6.
* Control height: 24 logical px.
* Canvas labels are screen-space (8 pt DemiBold with a halo). They are hidden
  by level of detail when zoomed far out: shown if scale > 0.35, or if there
  are ≤ 12 components and scale > 0.12.

## 4. Widget roles (`setProperty("role", …)`)

| Role | Widget | Look |
|---|---|---|
| `primary` | QPushButton | accent fill, white text |
| `flat` | QPushButton | text-only link button |
| `chip` | QToolButton | outlined pill (angle presets) |
| `tab` | QToolButton | drawer tabs |
| `section` | QToolButton | inspector section header with chevron |
| `card` | QFrame / QLabel | panel background, 1 px border, radius 6 |
| `overlay` | QFrame | floating canvas controls (zoom bar, placement bar) |
| `divider` | QFrame | 1 px rule |
| `search` | QLineEdit | rounded search field with leading icon |
| `title` / `metric` / `secondary` / `tertiary` / `badge` | QLabel | see §3 |

## 5. Icons

There are 63 original stroke icons, designed on a 24 px grid with a 1.6 px
stroke, round joins and no fills except state glyphs. They are written as
SVG paths in `icons.py`, recoloured from the current tokens and cached per
theme, size and device pixel ratio (`icons.icon(name, size)`). Use one icon
per concept; the same glyph appears on the toolbar, in menus and in
tooltips. The icons are not copied from any icon font or vendor set.

## 6. Layout

```
┌ menu ─────────────────────────────────────────────────────────────┐
├ toolbar: file · undo · view · table · simulation ▾ · analysis · export · panels · theme
├──────────┬─┬───────────────────────────────────────┬──────────────┤
│ Library  │T│ canvas  (badges top-left, placement   │ Inspector |  │
│ sidebar: │o│ bar top-centre, minimap + zoom bar    │ Layers       │
│ Components│o│ bottom-right, scale bar bottom-left)  │              │
│ Thorlabs │l│                                       │              │
│ My parts │s├───────────────────────────────────────┤              │
│          │ │ analysis drawer: Beam plots · Mode matching · Diagnostics · Detectors · Constraints
├──────────┴─┴───────────────────────────────────────┴──────────────┤
└ status: cursor x/y · units · selection · warnings · segments · time ┘
```

* Default dock widths are clamped: left to [250, 360] px and right to
  [260, 380] px, both at 20 % of the window width. Docks shrink with the
  window. Combo boxes in docks use
  `AdjustToMinimumContentsLengthWithIcon` so that long glass or coating
  names elide instead of widening the dock.
* The drawer is collapsed to a 30 px tab strip by default. Clicking a tab
  opens it at the remembered height, and clicking the active tab closes it.
  The drawer can also be enlarged or detached.
* Window state (layout version 2), drawer state and inspector sections are
  remembered in the settings.

## 7. Canvas

* Table styles (`canvas_look`):
  * light stainless optical table (default, brushed texture);
  * matte anodised breadboard;
  * dark table;
  * engineering grid;
  * plain white.

  The table look is independent of the app theme. Exports always use the
  light, print-friendly look.
* Holes are pre-rendered screen-space sprites. Level of detail:
  * hidden below 5 px spacing;
  * faded in between 5 and 14 px;
  * at most 60 000 per frame.
* Representations draw from the same parameters:
  * schematic: symbols;
  * laboratory: true-scale optics on post holders and mounts;
  * scaled: physical geometry without mounts.
* Selection shows a rounded outline, corner ticks, the optical-axis arrow,
  the reference point (ring) and the mount point (cross). Hovering draws a
  light outline and shows a tooltip with the key parameters and the
  capability.
* Dimension styles (`DIM_STYLES`): measure, constraint, locked (padlock
  glyph), violated, OPL and beam. Double-click a value to edit it; the
  dialog names the component that moves.

## 8. Analysis presentation

* Beam plots: themed matplotlib, with left and bottom spines only and the
  physics colours above. Hovering shows a readout and a marker on the canvas
  at the same point. With Gaussian propagation off, the plot shows an empty
  state with an *Enable* button instead of an empty axis.
* Mode-matching card: η is shown large (green ≥ 95 %, amber ≥ 80 %, red
  otherwise). Below it: aligned η, misalignment factor, 1-D overlaps,
  w_in/w_cav, Δx and Δθ. A ±w(z) plot shows the incoming beam (solid) and the
  cavity eigenmode (dashed) around the input-mirror HR plane. The full tables
  sit underneath.

## 9. Adding UI

* Use tokens, never literal colours, for interface chrome. Use the physics
  colours above for beams and plots.
* Give new panels a `restyle()` that re-fetches icons, and call it from
  `MainWindow.apply_theme`.
* Overlays on the canvas are children of `view.viewport()` and are
  positioned in `MainWindow.place_overlays()`.
* Anything purely visual must leave `result_fingerprint` unchanged. Add the
  operation to `OPS` in `tests/test_graphics_regression.py`.
