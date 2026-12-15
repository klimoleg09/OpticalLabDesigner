"""Scene: components, layers, constraints, annotations, settings.

The scene is the single source of truth.  The GUI mirrors it; the simulation
reads it.  All lengths in metres, angles in degrees (component rotation and
angle-type parameters), see PHYSICS.md section 1.
"""
from __future__ import annotations

import copy
import math
from dataclasses import asdict, dataclass, field
from typing import Any

from .component import Component, new_id

DEFAULT_LAYERS = [
    ("table", "Optical table"),
    ("mechanical", "Mechanical components"),
    ("optical", "Optical components"),
    ("rays", "Optical rays"),
    ("gaussian", "Gaussian beam envelopes"),
    ("measure", "Measurement annotations"),
    ("text", "Text and labels"),
    ("custom", "Custom graphical elements"),
]
SYSTEM_LAYERS = {"table", "rays", "gaussian", "measure", "text"}


@dataclass
class Layer:
    id: str
    name: str
    visible: bool = True
    locked: bool = False
    export: bool = True
    opacity: float = 1.0


@dataclass
class DistanceConstraint:
    """Persistent distance between two components.

    mode: 'ref'   - optical reference point to reference point (Euclidean)
          'mount' - mechanical mount point to mount point
          'beam'  - geometric distance along the traced beam (b is moved along the beam)
    locked: maintained automatically when a component moves.
    """

    id: str
    a: str
    b: str
    target: float
    mode: str = "ref"
    locked: bool = True
    show: bool = True


@dataclass
class Dimension:
    """Measurement annotation between two anchors (component ids or fixed points)."""

    id: str
    a: str | None = None          # component id
    b: str | None = None
    pa: tuple[float, float] | None = None  # fixed point (if a is None)
    pb: tuple[float, float] | None = None
    mode: str = "ref"             # ref | mount | center | surface | beam | opl
    offset: float = 0.02          # perpendicular drawing offset [m]
    show: bool = True


@dataclass
class TextAnnotation:
    id: str
    x: float
    y: float
    text: str
    size: float = 0.008  # text height [m]
    color: str = "#202020"
    layer: str = "text"


@dataclass
class TableSettings:
    enabled: bool = True
    style: str = "optical_table"   # white | dark | grid | breadboard | optical_table
    hole_spacing: float = 0.025
    hole_diameter: float = 0.006   # visual M6
    width: float = 1.2
    height: float = 0.9
    origin_x: float = 0.0          # table lower-left corner in world coordinates
    origin_y: float = 0.0
    first_hole_offset: float = 0.0125
    show_holes: bool = True
    hole_opacity: float = 0.85
    show_grid: bool = False
    major_grid: float = 0.1
    minor_grid: float = 0.025
    show_axes: bool = True
    background: str = "#f4f4f2"
    table_color: str = "#c9ced3"       # light stainless steel (display only)
    hole_contrast: float = 1.0         # display only: depth of the hole shading
    show_boundary: bool = True         # display only: table edge
    show_origin: bool = True           # display only: origin marker
    show_ruler: bool = True            # display only: scale bar on the canvas


@dataclass
class SnapSettings:
    enabled: bool = True
    holes: bool = True
    grid: bool = False
    beam: bool = True
    components: bool = False
    axes: bool = False
    points: bool = True
    snap_point: str = "mount"      # which point snaps to holes: mount | ref
    tolerance_px: float = 12.0
    angle_step: float = 15.0


@dataclass
class SimSettings:
    auto: bool = True
    rays: bool = True
    multi_ray: bool = False
    gaussian: bool = False
    gaussian_scale: float = 1.0       # visual exaggeration of w (1 = true scale)
    gaussian_sagittal: bool = False   # draw sagittal instead of tangential envelope
    show_waists: bool = True
    show_arrows: bool = True
    intensity: bool = False
    beam_opacity: float = 0.85
    beam_width_px: float = 1.6
    ir_color: str = "#d03030"
    uv_color: str = "#8a3cc8"
    max_interactions: int = 250
    max_segments: int = 20000
    min_relative_power: float = 1e-6
    show_cavity_modes: bool = True
    show_radius_labels: bool = False
    useful_beams_only: bool = False    # idealisation: drop back-reflected beams that reach no detector
    hide_return_beams: bool = False    # display filter; keep the full trace for analysis
    fiber_angle_loss: bool = False
    aperture_power_loss: bool = True


@dataclass
class ViewSettings:
    smooth_navigation: bool = True
    cx: float = 0.6
    cy: float = 0.45
    scale: float = 0.8          # pixels per mm
    units: str = "mm"
    decimals: int = 3
    representation: str = "schematic"   # schematic | scaled
    theme: str = "light"


@dataclass
class Scene:
    components: dict[str, Component] = field(default_factory=dict)
    layers: list[Layer] = field(default_factory=lambda: [Layer(i, n) for i, n in DEFAULT_LAYERS])
    constraints: list[DistanceConstraint] = field(default_factory=list)
    dimensions: list[Dimension] = field(default_factory=list)
    texts: list[TextAnnotation] = field(default_factory=list)
    ref_points: list[tuple[float, float]] = field(default_factory=list)
    table: TableSettings = field(default_factory=TableSettings)
    snap: SnapSettings = field(default_factory=SnapSettings)
    sim: SimSettings = field(default_factory=SimSettings)
    view: ViewSettings = field(default_factory=ViewSettings)
    optimization: dict = field(default_factory=dict)
    inventory: list[float] = field(default_factory=lambda: [0.03, 0.04, 0.05, 0.075, 0.1, 0.125, 0.15, 0.2, 0.25, 0.3, 0.4, 0.5, 0.75, 1.0])
    measurements: dict = field(default_factory=dict)   # imported knife-edge data / references
    templates: list[dict] = field(default_factory=list)  # user component templates / assemblies
    metadata: dict = field(default_factory=dict)

    # ---------------- components ----------------
    def add(self, c: Component) -> Component:
        if not c.z:
            c.z = 1 + max((x.z for x in self.components.values()), default=0)
        self.components[c.id] = c
        return c

    def remove(self, cid: str) -> Component | None:
        c = self.components.pop(cid, None)
        self.constraints = [k for k in self.constraints if k.a != cid and k.b != cid]
        self.dimensions = [d for d in self.dimensions if d.a != cid and d.b != cid]
        return c

    def get(self, cid: str) -> Component | None:
        c = self.components.get(cid)
        if c is None and cid and "@" in cid:
            # sub-source of a component, e.g. an output beam of a folded cavity: "<component id>@<λ>nm"
            c = self.components.get(cid.split("@", 1)[0])
        return c

    def layer(self, lid: str) -> Layer | None:
        for l in self.layers:
            if l.id == lid:
                return l
        return None

    def bounds(self) -> tuple[float, float, float, float] | None:
        pts = []
        for c in self.components.values():
            pts += c.world_corners()
        if not pts:
            return None
        xs = [p[0] for p in pts]
        ys = [p[1] for p in pts]
        return (min(xs), min(ys), max(xs), max(ys))

    def simulated_components(self) -> list[Component]:
        return [c for c in sorted(self.components.values(), key=lambda c: c.z) if c.simulate]

    def clone(self) -> "Scene":
        return copy.deepcopy(self)

    # ---------------- serialisation ----------------
    def to_dict(self) -> dict:
        return {
            "components": [c.to_dict() for c in sorted(self.components.values(), key=lambda c: c.z)],
            "layers": [asdict(l) for l in self.layers],
            "constraints": [asdict(k) for k in self.constraints],
            "dimensions": [asdict(d) for d in self.dimensions],
            "texts": [asdict(t) for t in self.texts],
            "ref_points": [list(p) for p in self.ref_points],
            "table": asdict(self.table),
            "snap": asdict(self.snap),
            "sim": asdict(self.sim),
            "view": asdict(self.view),
            "optimization": self.optimization,
            "inventory": list(self.inventory),
            "measurements": _json_safe(self.measurements),
            "templates": self.templates,
            "metadata": self.metadata,
        }

    @classmethod
    def from_dict(cls, d: dict) -> "Scene":
        s = cls()
        s.components = {}
        for cd in d.get("components", []):
            c = Component.from_dict(cd)
            s.components[c.id] = c
        if d.get("layers"):
            s.layers = [Layer(**_filt(Layer, l)) for l in d["layers"]]
            have = {l.id for l in s.layers}
            for lid, name in DEFAULT_LAYERS:
                if lid not in have:
                    s.layers.append(Layer(lid, name))
        s.constraints = [DistanceConstraint(**_filt(DistanceConstraint, k)) for k in d.get("constraints", [])]
        s.dimensions = []
        for dd in d.get("dimensions", []):
            dd = _filt(Dimension, dd)
            for key in ("pa", "pb"):
                if dd.get(key) is not None:
                    dd[key] = tuple(dd[key])
            s.dimensions.append(Dimension(**dd))
        s.texts = [TextAnnotation(**_filt(TextAnnotation, t)) for t in d.get("texts", [])]
        s.ref_points = [tuple(p) for p in d.get("ref_points", [])]  # type: ignore[misc]
        s.table = TableSettings(**_filt(TableSettings, d.get("table", {})))
        s.snap = SnapSettings(**_filt(SnapSettings, d.get("snap", {})))
        s.sim = SimSettings(**_filt(SimSettings, d.get("sim", {})))
        s.view = ViewSettings(**_filt(ViewSettings, d.get("view", {})))
        s.optimization = d.get("optimization", {})
        s.inventory = [float(x) for x in d.get("inventory", s.inventory)]
        s.measurements = d.get("measurements", {})
        s.templates = d.get("templates", [])
        s.metadata = d.get("metadata", {})
        return s


def _filt(cls, d: dict) -> dict:
    names = set(cls.__dataclass_fields__)
    return {k: v for k, v in d.items() if k in names}


def _json_safe(o: Any) -> Any:
    if isinstance(o, float):
        if math.isnan(o):
            return None
        if math.isinf(o):
            return "inf" if o > 0 else "-inf"
        return o
    if isinstance(o, dict):
        return {str(k): _json_safe(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [_json_safe(v) for v in o]
    if hasattr(o, "item"):
        try:
            return _json_safe(o.item())
        except Exception:
            return str(o)
    return o


__all__ = ["Scene", "Layer", "DistanceConstraint", "Dimension", "TextAnnotation", "TableSettings", "SnapSettings",
           "SimSettings", "ViewSettings", "new_id", "SYSTEM_LAYERS", "DEFAULT_LAYERS"]
