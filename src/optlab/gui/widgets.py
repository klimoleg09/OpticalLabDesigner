"""Unit-aware input widgets and helpers."""
from __future__ import annotations

import math
import re

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QLineEdit

from ..units import LENGTH_LABELS, LENGTH_UNITS

_UNIT_ALIASES = {"µm": "um", "μm": "um", "um": "um", "micron": "um", "mm": "mm", "cm": "cm", "m": "m",
                 "in": "in", "inch": "in", '"': "in", "nm": "nm"}
_NUM = r"[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?"


class ParseError(ValueError):
    pass


def parse_number(text: str) -> float:
    t = text.strip().replace(",", ".")
    if t.lower() in ("inf", "+inf", "∞", "infinity"):
        return math.inf
    if t.lower() in ("-inf", "-∞"):
        return -math.inf
    try:
        return float(t)
    except ValueError as exc:
        raise ParseError(f"not a number: {text!r}") from exc


def parse_length(text: str, default_unit: str = "mm") -> float:
    t = text.strip().replace(",", ".")
    if t.lower() in ("inf", "+inf", "∞", "-inf", "-∞", "infinity"):
        return parse_number(t)
    m = re.fullmatch(rf"\s*({_NUM})\s*([a-zA-Zµμ\"]*)\s*", t)
    if not m:
        raise ParseError(f"cannot read length {text!r} (examples: 150, 150 mm, 0.15 m, 6 in)")
    val = float(m.group(1))
    u = m.group(2) or default_unit
    u = _UNIT_ALIASES.get(u, u)
    if u == "nm":
        return val * 1e-9
    if u not in LENGTH_UNITS:
        raise ParseError(f"unknown unit {m.group(2)!r}")
    return val * LENGTH_UNITS[u]


def parse_wavelength(text: str) -> float:
    t = text.strip().replace(",", ".")
    m = re.fullmatch(rf"\s*({_NUM})\s*([a-zA-Zµμ]*)\s*", t)
    if not m:
        raise ParseError(f"cannot read wavelength {text!r} (e.g. 1064 nm)")
    v = float(m.group(1))
    u = _UNIT_ALIASES.get(m.group(2) or "nm", m.group(2) or "nm")
    if u == "nm":
        return v * 1e-9
    if u in LENGTH_UNITS:
        return v * LENGTH_UNITS[u]
    raise ParseError(f"unknown unit {m.group(2)!r}")


def fmt_value(kind: str, v, unit: str = "mm", decimals: int = 3) -> str:
    if v is None:
        return ""
    if kind in ("length", "radius"):
        if isinstance(v, (int, float)) and math.isinf(v):
            return "inf" if v > 0 else "-inf"
        return f"{float(v) / LENGTH_UNITS[unit]:.{decimals}f} {LENGTH_LABELS[unit]}"
    if kind == "wavelength":
        return f"{float(v) * 1e9:.{max(decimals - 1, 1)}f} nm"
    if kind == "fraction":
        return f"{float(v) * 100:.{max(decimals, 2)}f} %"
    if kind == "angle":
        return f"{float(v):.{decimals}f} °"
    if kind == "freq":
        return f"{float(v) / 1e6:.{decimals}f} MHz"
    if kind == "int":
        return str(int(v))
    if kind == "float":
        if isinstance(v, float) and math.isinf(v):
            return "inf"
        return f"{float(v):.6g}"
    return str(v)


def parse_value(kind: str, text: str, unit: str = "mm"):
    t = text.strip()
    if kind in ("length", "radius"):
        return parse_length(t, unit)
    if kind == "wavelength":
        return parse_wavelength(t)
    if kind == "fraction":
        t2 = t.replace("%", "").strip()
        v = parse_number(t2)
        return v / 100.0 if ("%" in t or v > 1.0) else v
    if kind == "angle":
        return parse_number(t.replace("°", "").replace("deg", ""))
    if kind == "freq":
        m = re.fullmatch(rf"\s*({_NUM})\s*([a-zA-Z]*)\s*", t)
        if not m:
            raise ParseError("frequency like '80 MHz'")
        mult = {"": 1e6, "mhz": 1e6, "khz": 1e3, "hz": 1.0, "ghz": 1e9}.get(m.group(2).lower())
        if mult is None:
            raise ParseError("unknown frequency unit")
        return float(m.group(1)) * mult
    if kind == "int":
        return int(round(parse_number(t)))
    if kind == "float":
        return parse_number(t)
    return t


class ValueEdit(QLineEdit):
    """Line edit committing a parsed value on Enter / focus-out."""

    committed = Signal(object)

    def __init__(self, kind: str, value, unit: str = "mm", decimals: int = 3, minimum=None, maximum=None,
                 tooltip: str = ""):
        super().__init__()
        self.kind = kind
        self.unit = unit
        self.decimals = decimals
        self.minimum = minimum
        self.maximum = maximum
        self._value = value
        self.setText(fmt_value(kind, value, unit, decimals))
        if tooltip:
            self.setToolTip(tooltip)
        self.editingFinished.connect(self._commit)

    def set_value(self, v):
        self._value = v
        if not self.hasFocus():
            self.setText(fmt_value(self.kind, v, self.unit, self.decimals))

    def _commit(self):
        try:
            v = parse_value(self.kind, self.text(), self.unit)
            if isinstance(v, (int, float)) and not (isinstance(v, float) and math.isinf(v)):
                if self.minimum is not None and v < self.minimum and self.kind not in ("radius",):
                    raise ParseError(f"value below minimum ({self.minimum:g})")
                if self.maximum is not None and v > self.maximum and self.kind not in ("radius",):
                    raise ParseError(f"value above maximum ({self.maximum:g})")
            if isinstance(v, float) and math.isinf(v) and self.kind not in ("radius", "float"):
                raise ParseError("infinite value not allowed here")
        except ParseError as exc:
            self.setStyleSheet("QLineEdit { border: 1px solid #e74c3c; }")
            self.setToolTip(str(exc))
            return
        self.setStyleSheet("")
        if v != self._value:
            self._value = v
            self.committed.emit(v)
        self.setText(fmt_value(self.kind, v, self.unit, self.decimals))
