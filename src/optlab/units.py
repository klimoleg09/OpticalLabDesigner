"""Unit handling.

All numbers stored in the model and used by the physics engines are SI
(metres, radians, watts, hertz).  Conversion happens only at the user
interface / file-import boundary through the helpers in this module.
"""
from __future__ import annotations

import math

LENGTH_UNITS: dict[str, float] = {
    "um": 1e-6,
    "mm": 1e-3,
    "cm": 1e-2,
    "m": 1.0,
    "in": 25.4e-3,
}

LENGTH_LABELS: dict[str, str] = {
    "um": "µm",
    "mm": "mm",
    "cm": "cm",
    "m": "m",
    "in": "in",
}

INCH = 25.4e-3
C_LIGHT = 299_792_458.0  # m/s, exact


def to_si(value: float, unit: str) -> float:
    """Convert ``value`` given in ``unit`` to metres."""
    try:
        return float(value) * LENGTH_UNITS[unit]
    except KeyError as exc:  # pragma: no cover - programming error
        raise ValueError(f"unknown length unit {unit!r}") from exc


def from_si(value_m: float, unit: str) -> float:
    """Convert metres to ``unit``."""
    try:
        return float(value_m) / LENGTH_UNITS[unit]
    except KeyError as exc:  # pragma: no cover
        raise ValueError(f"unknown length unit {unit!r}") from exc


def fmt_length(value_m: float, unit: str = "mm", decimals: int = 3) -> str:
    if value_m is None or (isinstance(value_m, float) and not math.isfinite(value_m)):
        return "∞" if value_m is not None and value_m > 0 else ("-∞" if value_m is not None else "—")
    return f"{from_si(value_m, unit):.{decimals}f} {LENGTH_LABELS[unit]}"


def auto_length(value_m: float, decimals: int = 3) -> str:
    """Format a length choosing a readable unit automatically."""
    if value_m is None or not math.isfinite(value_m):
        return "∞" if (value_m is not None and value_m > 0) else ("-∞" if value_m is not None else "—")
    a = abs(value_m)
    if a == 0:
        return "0 mm"
    if a < 1e-3:
        return fmt_length(value_m, "um", decimals)
    if a < 1.0:
        return fmt_length(value_m, "mm", decimals)
    return fmt_length(value_m, "m", decimals)


def wavelength_to_rgb(wavelength_m: float, ir_color=(200, 40, 40), uv_color=(140, 60, 200)) -> tuple[int, int, int]:
    """Approximate visible colour for a vacuum wavelength.

    Outside 380-750 nm the configurable false colours ``ir_color``/``uv_color``
    are returned.  Based on the common piecewise-linear approximation
    (Dan Bruton); this is a display aid only.
    """
    wl = wavelength_m * 1e9
    if wl < 380:
        return uv_color
    if wl > 750:
        return ir_color
    if wl < 440:
        r, g, b = -(wl - 440) / (440 - 380), 0.0, 1.0
    elif wl < 490:
        r, g, b = 0.0, (wl - 440) / (490 - 440), 1.0
    elif wl < 510:
        r, g, b = 0.0, 1.0, -(wl - 510) / (510 - 490)
    elif wl < 580:
        r, g, b = (wl - 510) / (580 - 510), 1.0, 0.0
    elif wl < 645:
        r, g, b = 1.0, -(wl - 645) / (645 - 580), 0.0
    else:
        r, g, b = 1.0, 0.0, 0.0
    if wl < 420:
        f = 0.3 + 0.7 * (wl - 380) / (420 - 380)
    elif wl > 700:
        f = 0.3 + 0.7 * (750 - wl) / (750 - 700)
    else:
        f = 1.0
    return tuple(int(round(255 * (c * f) ** 0.8)) for c in (r, g, b))  # type: ignore[return-value]
