"""Component type infrastructure: parameter schemas, registry, instances.

A *component type* couples
  * a parameter schema (what the properties panel shows),
  * a footprint (local rectangle, metres) used for selection & scaled drawing,
  * a symbol key (how the GUI paints it),
  * a builder that turns an instance into physical elements / sources,
  * an honest ``capability`` statement:
        'full'      - geometric rays + Gaussian ABCD model implemented
        'geometric' - geometric ray model only (Gaussian passes unchanged / not modelled)
        'visual'    - drawing only, does not interact with light.

Adding a component = add one ``ComponentType`` with a builder (see
docs/EXTENDING.md); the simulation engines need no changes.
"""
from __future__ import annotations

import copy
import math
import uuid
from dataclasses import dataclass, field
from typing import Any, Callable

from ..physics.geometry import Vec, from_angle, local_to_world


@dataclass
class ParamDef:
    key: str
    label: str
    kind: str            # length radius float angle wavelength fraction choice bool int text freq orders
    default: Any
    minimum: float | None = None
    maximum: float | None = None
    choices: list[str] | None = None
    tooltip: str = ""
    group: str = "Optical"
    unit_hint: str = ""  # preferred display unit for lengths ('mm','um','m','cm')


@dataclass
class ComponentType:
    type_id: str
    name: str
    category: str
    capability: str
    params: list[ParamDef]
    footprint: Callable[[dict], tuple[float, float, float, float]]
    symbol: str
    builder: Callable[["Component"], "BuildOutput"] | None = None
    capability_note: str = ""
    keywords: str = ""
    mount_offset: Callable[[dict], Vec] = lambda p: (0.0, 0.0)
    default_layer: str = "optical"
    is_cavity: bool = False
    description: str = ""

    def defaults(self) -> dict:
        return {p.key: copy.deepcopy(p.default) for p in self.params}

    def param(self, key: str) -> ParamDef | None:
        for p in self.params:
            if p.key == key:
                return p
        return None


@dataclass
class BuildOutput:
    elements: list = field(default_factory=list)
    sources: list = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    # extra world-space geometry for drawing (e.g. cavity axis), never used by physics
    overlay: dict = field(default_factory=dict)


REGISTRY: dict[str, ComponentType] = {}
CATEGORIES: list[str] = []


def register(ct: ComponentType) -> ComponentType:
    REGISTRY[ct.type_id] = ct
    if ct.category not in CATEGORIES:
        CATEGORIES.append(ct.category)
    return ct


def new_id(prefix: str = "c") -> str:
    return f"{prefix}_{uuid.uuid4().hex[:10]}"


@dataclass
class Component:
    id: str
    type_id: str
    name: str
    x: float = 0.0          # optical reference point, metres
    y: float = 0.0
    angle: float = 0.0      # degrees, counter-clockwise, local +x = optical axis
    params: dict = field(default_factory=dict)
    layer: str = "optical"
    locked: bool = False
    visible: bool = True
    simulate: bool = True
    show_label: bool = True
    label_offset: Vec = (0.0, -0.03)
    mount_offset: Vec | None = None
    group: str | None = None
    z: int = 0
    height: float = 0.075   # beam height above the table (informational)
    notes: str = ""
    # catalogue part this component was created from (vendor, part number, product
    # link, published specifications); None for generic components
    catalog: dict | None = None
    internal_setup: dict | None = None

    # ---------- geometry helpers ----------
    @property
    def ctype(self) -> ComponentType:
        return REGISTRY[self.type_id]

    @property
    def pos(self) -> Vec:
        return (self.x, self.y)

    @property
    def rad(self) -> float:
        return math.radians(self.angle)

    @property
    def axis(self) -> Vec:
        return from_angle(self.rad)

    def to_world(self, p: Vec) -> Vec:
        return local_to_world((self.x, self.y), self.rad, p)

    def p(self, key: str, default: Any = None) -> Any:
        if key in self.params:
            return self.params[key]
        pd = self.ctype.param(key)
        return pd.default if pd is not None else default

    def effective_mount_offset(self) -> Vec:
        if self.mount_offset is not None:
            return self.mount_offset
        return self.ctype.mount_offset(self.params)

    def mount_point(self) -> Vec:
        return self.to_world(self.effective_mount_offset())

    def footprint(self) -> tuple[float, float, float, float]:
        return self.ctype.footprint(self.params)

    def footprint_center_world(self) -> Vec:
        x0, y0, x1, y1 = self.footprint()
        return self.to_world((0.5 * (x0 + x1), 0.5 * (y0 + y1)))

    def world_corners(self) -> list[Vec]:
        x0, y0, x1, y1 = self.footprint()
        return [self.to_world(c) for c in ((x0, y0), (x1, y0), (x1, y1), (x0, y1))]

    def copy(self, new_id_: bool = True) -> "Component":
        c = copy.deepcopy(self)
        if new_id_:
            c.id = new_id()
        return c

    def to_dict(self) -> dict:
        return {
            "id": self.id, "type": self.type_id, "name": self.name, "x": self.x, "y": self.y,
            "angle": self.angle, "params": _encode_params(self.params), "layer": self.layer,
            "locked": self.locked, "visible": self.visible, "simulate": self.simulate,
            "show_label": self.show_label, "label_offset": list(self.label_offset),
            "mount_offset": None if self.mount_offset is None else list(self.mount_offset),
            "group": self.group, "z": self.z, "height": self.height, "notes": self.notes,
            "catalog": _encode_params(self.catalog) if self.catalog else None,
            **({"internal_setup": copy.deepcopy(self.internal_setup)} if self.internal_setup is not None else {}),
        }

    @classmethod
    def from_dict(cls, d: dict) -> "Component":
        c = cls(id=d["id"], type_id=d["type"], name=d.get("name", d["type"]), x=float(d["x"]), y=float(d["y"]),
                angle=float(d.get("angle", 0.0)), params=_decode_params(d.get("params", {})),
                layer=d.get("layer", "optical"), locked=bool(d.get("locked", False)),
                visible=bool(d.get("visible", True)), simulate=bool(d.get("simulate", True)),
                show_label=bool(d.get("show_label", True)),
                label_offset=tuple(d.get("label_offset", (0.0, -0.03))),  # type: ignore[arg-type]
                mount_offset=None if d.get("mount_offset") is None else tuple(d["mount_offset"]),  # type: ignore[arg-type]
                group=d.get("group"), z=int(d.get("z", 0)), height=float(d.get("height", 0.075)),
                notes=d.get("notes", ""),
                catalog=_decode_params(d["catalog"]) if isinstance(d.get("catalog"), dict) else None,
                internal_setup=copy.deepcopy(d["internal_setup"]) if isinstance(d.get("internal_setup"), dict) else None)
        return c


def make_component(type_id: str, x: float = 0.0, y: float = 0.0, angle: float = 0.0, name: str | None = None,
                   **params: Any) -> Component:
    ct = REGISTRY[type_id]
    p = ct.defaults()
    p.update(params)
    return Component(new_id(), type_id, name or ct.name, x, y, angle, p, layer=ct.default_layer)


# JSON cannot hold inf: encode as strings
def _enc(v: Any) -> Any:
    if isinstance(v, float) and math.isinf(v):
        return "inf" if v > 0 else "-inf"
    if isinstance(v, dict):
        return {k: _enc(x) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        return [_enc(x) for x in v]
    return v


def _dec(v: Any) -> Any:
    if v == "inf":
        return math.inf
    if v == "-inf":
        return -math.inf
    if isinstance(v, dict):
        return {k: _dec(x) for k, x in v.items()}
    if isinstance(v, list):
        return [_dec(x) for x in v]
    return v


def _encode_params(p: dict) -> dict:
    return {k: _enc(v) for k, v in p.items()}


def _decode_params(p: dict) -> dict:
    return {k: _dec(v) for k, v in p.items()}
