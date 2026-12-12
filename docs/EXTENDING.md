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

## Tests

Add the type to an existing physics test or write a new one comparing with
a closed-form result. `test_every_component_type_builds` and
`test_properties_panel_builds_for_every_type` cover all registered types
automatically.
