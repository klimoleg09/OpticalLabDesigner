# Project file format (`.olab`)

UTF-8 JSON, written atomically (temporary file in the same folder, then
replace). Implemented in `src/optlab/model/project_io.py`.

```json
{
  "format": "optlab-project",
  "format_version": 2,
  "app_version": "0.1.0",
  "saved": "2026-12-12T10:00:00",
  "scene": {
    "components": [
      {"id": "c_1a2b3c4d5e", "type": "thin_lens_pos", "name": "L1",
       "x": 0.4, "y": 0.4625, "angle": 0.0,
       "params": {"focal_length": 0.1, "diameter": 0.0254},
       "layer": "optical", "locked": false, "visible": true, "simulate": true,
       "show_label": true, "label_offset": [0.0, -0.03], "mount_offset": null,
       "group": null, "z": 2, "height": 0.075, "notes": ""}
    ],
    "layers":      [{"id": "optical", "name": "Optical components", "visible": true, "locked": false, "export": true, "opacity": 1.0}],
    "constraints": [{"id": "k_...", "a": "c_...", "b": "c_...", "target": 0.2, "mode": "ref", "locked": true, "show": true}],
    "dimensions":  [{"id": "d_...", "a": "c_...", "b": null, "pa": null, "pb": [0.5, 0.4], "mode": "ref", "offset": 0.02, "show": true}],
    "texts":       [{"id": "t_...", "x": 0.1, "y": 0.8, "text": "note", "size": 0.008, "color": "#202020", "layer": "text"}],
    "ref_points": [],
    "table": {"enabled": true, "style": "optical_table", "hole_spacing": 0.025, "...": "..."},
    "snap":  {"enabled": true, "holes": true, "beam": true, "snap_point": "mount", "...": "..."},
    "sim":   {"auto": true, "rays": true, "multi_ray": false, "gaussian": false, "gaussian_scale": 1.0, "...": "..."},
    "view":  {"units": "mm", "decimals": 3, "representation": "schematic", "...": "..."},
    "optimization": {},
    "inventory": [0.03, 0.04, 0.05, 0.075, 0.1],
    "measurements": {"knife_edge": {"source": "c_...", "s": [], "w": [], "w_err": [], "plane": "both", "fit": {}}},
    "templates": [{"name": "...", "components": [], "constraints": []}],
    "metadata": {"title": "...", "description": "..."}
  }
}
```

## Rules

* All lengths in **metres**, angles in **degrees** (component `angle` and
  angle-type parameters), wavelengths in metres, powers relative or in W.
* `x`, `y` are the **optical reference point** of the component. The
  mechanical mount point is `mount_offset` (local coordinates) or the type's
  default when `null`.
* Infinite values (flat mirrors, `R = ∞`) are written as the strings
  `"inf"` / `"-inf"`. NaN is written as `null`.
* Unknown keys are ignored on load. Missing keys take their defaults, so
  files from older versions of the same format version load.
* Validation on load (`validate`): format tag, integer version not newer
  than supported, required component keys, known component types, unique
  ids, numeric coordinates, and constraints that reference existing
  components. An invalid file is rejected with a list of problems; it is
  never partially loaded.

## Versioning and migration

`format_version` is increased whenever stored meanings change.
`MIGRATIONS[v]` converts a version-v document into v+1; loading applies the
chain up to the current version. Version 1 → 2: `rotation` → `angle`;
millimetre positions (`"_units": "mm"`) → metres. The migration is tested in
`tests/test_model.py::test_validation_and_migration`.
