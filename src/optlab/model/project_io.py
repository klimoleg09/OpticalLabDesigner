"""Versioned JSON project format (.optlab.json) with validation and migration.

Top level::

    {
      "format": "optlab-project",
      "format_version": 2,
      "app_version": "0.1.0",
      "saved": "2026-12-12T10:00:00",
      "scene": { ... Scene.to_dict() ... }
    }

All lengths SI metres, angles degrees.  ``inf`` is written as the string
"inf".  See docs/FILE_FORMAT.md.
"""
from __future__ import annotations

import datetime as _dt
import json
import os
import tempfile
from pathlib import Path

from .. import __version__
from .component import REGISTRY
from .scene import Scene

FORMAT = "optlab-project"
FORMAT_VERSION = 2


class ProjectError(ValueError):
    pass


def _migrate_1_to_2(d: dict) -> dict:
    """v1 stored rotation as 'rotation' (deg) and positions in millimetres."""
    sc = d.get("scene", {})
    for c in sc.get("components", []):
        if "rotation" in c and "angle" not in c:
            c["angle"] = c.pop("rotation")
        if c.get("_units") == "mm":
            c["x"] = float(c["x"]) * 1e-3
            c["y"] = float(c["y"]) * 1e-3
            c.pop("_units", None)
    d["format_version"] = 2
    return d


MIGRATIONS = {1: _migrate_1_to_2}


def validate(d: dict) -> list[str]:
    """Return a list of problems (empty = valid).  Raises nothing."""
    errs: list[str] = []
    if not isinstance(d, dict):
        return ["top level is not a JSON object"]
    if d.get("format") != FORMAT:
        errs.append(f"not an {FORMAT} file (format = {d.get('format')!r})")
    ver = d.get("format_version")
    if not isinstance(ver, int):
        errs.append("missing integer 'format_version'")
    elif ver > FORMAT_VERSION:
        errs.append(f"file format version {ver} is newer than supported ({FORMAT_VERSION})")
    sc = d.get("scene")
    if not isinstance(sc, dict):
        errs.append("missing 'scene' object")
        return errs
    ids = set()
    for i, c in enumerate(sc.get("components", [])):
        for key in ("id", "type", "x", "y"):
            if key not in c:
                errs.append(f"component #{i}: missing '{key}'")
        if c.get("type") not in REGISTRY:
            errs.append(f"component #{i}: unknown type {c.get('type')!r}")
        if c.get("id") in ids:
            errs.append(f"component #{i}: duplicate id {c.get('id')!r}")
        ids.add(c.get("id"))
        for key in ("x", "y", "angle"):
            if key in c and not isinstance(c[key], (int, float)):
                errs.append(f"component #{i}: '{key}' is not a number")
    for k in sc.get("constraints", []):
        if k.get("a") not in ids or k.get("b") not in ids:
            errs.append(f"constraint {k.get('id')}: references a missing component")
    return errs


def scene_to_document(scene: Scene) -> dict:
    return {"format": FORMAT, "format_version": FORMAT_VERSION, "app_version": __version__,
            "saved": _dt.datetime.now().isoformat(timespec="seconds"), "scene": scene.to_dict()}


def document_to_scene(d: dict) -> Scene:
    ver = d.get("format_version")
    while isinstance(ver, int) and ver < FORMAT_VERSION:
        if ver not in MIGRATIONS:
            raise ProjectError(f"no migration from format version {ver}")
        d = MIGRATIONS[ver](d)
        ver = d.get("format_version")
    errs = validate(d)
    if errs:
        raise ProjectError("invalid project file:\n  " + "\n  ".join(errs))
    return Scene.from_dict(d["scene"])


def save(scene: Scene, path: str | os.PathLike) -> None:
    """Atomic save (write temp file in the same folder, then replace)."""
    path = Path(path)
    doc = scene_to_document(scene)
    data = json.dumps(doc, indent=1, ensure_ascii=False, allow_nan=False)
    fd, tmp = tempfile.mkstemp(prefix=path.name, suffix=".tmp", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(data)
        os.replace(tmp, path)
    except Exception:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def load(path: str | os.PathLike) -> Scene:
    with open(path, encoding="utf-8") as f:
        try:
            d = json.load(f)
        except json.JSONDecodeError as exc:
            raise ProjectError(f"not valid JSON: {exc}") from exc
    return document_to_scene(d)


def loads(text: str) -> Scene:
    return document_to_scene(json.loads(text))


def dumps(scene: Scene) -> str:
    return json.dumps(scene_to_document(scene), indent=1, ensure_ascii=False, allow_nan=False)
