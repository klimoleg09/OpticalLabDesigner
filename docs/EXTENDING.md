# Adding a component type

Component types live in `src/optlab/model/components.py`. A type is
registered once at import time:

```python
register(ComponentType(
    type_id="my_lens",                       # stable id, stored in project files
    name="My special lens",                  # library name
    category="Lenses",                       # library section
    capability="full",                       # full | geometric | visual  (be honest!)
    params=[ParamDef("focal_length", "Focal length f", "length", 0.1, -10, 10, unit_hint="mm"),
            DIAM()],
    footprint=lens_fp,                       # params -> (x0, y0, x1, y1) local metres
    symbol="lens_pos",                       # drawing in gui/symbols.py
    builder=lambda c: build_thin(c),         # Component -> BuildOutput(elements, sources, warnings)
    capability_note="Ideal thin lens.",      # shown in the library tooltip and properties
    keywords="lens convex",                  # extra search terms
))
```

## Local frame

* Origin = optical reference point, +x = optical axis (direction of the
  component angle). Mirrors reflect on the +x side.
* `c.to_world((x, y))` converts local to world coordinates, `waxis(c, a)`
  gives the world direction of local angle `a`.

## Builders

Return physics objects from `physics/elements.py` in **world** coordinates:
`ThinLens`, `Mirror`, `Stop`, `Transparent` (Jones), `Grating`,
`RefractiveSolid` (segments + arcs, counter-clockwise), `Source`. Each element
must implement `interact(ray, hit)`, returning output rays with their
tangential and sagittal ABCD matrices (`Out.Mt`, `Out.Ms`). Set `n` on the
output when the medium changes. Physics problems with the parameters should
be returned as `BuildOutput.warnings`; they are not raised.

## Capability levels

* `full`: geometric rays **and** Gaussian matrices are correct for this element.
* `geometric`: ray directions/powers are modelled, the Gaussian treatment is
  missing or only approximate (say which in `capability_note`).
* `visual`: drawing only, `builder=None`.

## Symbols

Add a branch to `gui/symbols.py: paint_component` (scene units are
millimetres, y down, origin = reference point). Draw original artwork only:
assets from the Inkscape ComponentLibrary (CC BY-NC 3.0) must not be copied.

## Adding vendor parts to the catalogue

Catalogue data are plain text files in `src/optlab/catalog/data/<vendor>/`,
one per product family. They are read by `catalog/parts.py`:

```
# source: https://www.thorlabs.com/<family page>      (shown in the app)
# retrieved: 2026-12-12
# family: achromat          # plano_convex | plano_concave | biconvex | biconcave | meniscus |
                            # achromat | concave_mirror | flat_mirror
# prefix_title: Achromatic Doublet, AR Coated 650 - 1050 nm
# design_wavelength_nm: 855
# coating: B (650 - 1050 nm AR)            # or coated_suffixes: A,B,C for uncoated base parts
H:Diameter|f|fb|R1|R2|R3|tc1|tc2|te|Materials
AC050-008-B|5.0|7.5|4.8|4.6|-3.9|-36.0|2.8|1.8|3.8|N-BAF10/N-SF6HT
```

* Lengths are in mm. Sizes such as `1"` and `Ø1/2"` are converted, and
  `Plano` means a flat surface. Radii follow the lens-maker convention
  (R1 faces the collimated input).
* Column headers are matched by the regular expressions in `_col_key`.
  Header names as published by the vendor usually work.
* Every glass must exist in `physics/materials.py` (Sellmeier or
  polynomial form). Also add its catalogue n_d to `CATALOG_ND`.
  `test_glass_dispersion_reproduces_catalogue_nd` then checks the
  transcription.
* `test_published_focal_lengths_follow_from_the_surfaces` recomputes f and
  BFL for every lens. A typo in a radius or a wrong glass fails this test.
* Run `pytest tests/test_catalog.py` after adding a file, and record the
  retrieval date.

## Tests

Add the type to an existing physics test or write a new one comparing with
a closed-form result. `test_every_component_type_builds` and
`test_properties_panel_builds_for_every_type` cover all registered types
automatically.
