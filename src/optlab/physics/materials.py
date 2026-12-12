"""Refractive-index models (Sellmeier).  Coefficients: see REFERENCES.md.

``n(lambda)`` with lambda the vacuum wavelength in metres.  Sellmeier form::

    n^2 - 1 = sum_i B_i L^2 / (L^2 - C_i),   L in micrometres, C_i in um^2
"""
from __future__ import annotations

import math

SELLMEIER: dict[str, tuple[tuple[float, float, float], tuple[float, float, float], tuple[float, float]]] = {
    # name: ((B1,B2,B3), (C1,C2,C3) [um^2], valid range [um])
    "N-BK7": ((1.03961212, 0.231792344, 1.01046945), (0.00600069867, 0.0200179144, 103.560653), (0.3, 2.5)),
    "Fused silica": ((0.6961663, 0.4079426, 0.8974794), (0.0684043 ** 2, 0.1162414 ** 2, 9.896161 ** 2), (0.21, 3.71)),
    "CaF2": ((0.5675888, 0.4710914, 3.8484723), (0.050263605 ** 2, 0.1003909 ** 2, 34.649040 ** 2), (0.23, 9.7)),
    "Sapphire (o)": ((1.4313493, 0.65054713, 5.3414021), (0.0726631 ** 2, 0.1193242 ** 2, 18.028251 ** 2), (0.2, 5.0)),
    "N-SF11": ((1.73759695, 0.313747346, 1.89878101), (0.013188707, 0.0623068142, 155.23629), (0.37, 2.5)),
}

MATERIAL_NAMES = ["Custom"] + list(SELLMEIER)


def refractive_index(material: str, wavelength: float, custom_n: float = 1.5) -> float:
    if material == "Custom" or material not in SELLMEIER:
        return float(custom_n)
    B, C, _rng = SELLMEIER[material]
    L2 = (wavelength * 1e6) ** 2
    n2 = 1.0 + sum(b * L2 / (L2 - c) for b, c in zip(B, C))
    return math.sqrt(n2)


def in_valid_range(material: str, wavelength: float) -> bool:
    if material not in SELLMEIER:
        return True
    lo, hi = SELLMEIER[material][2]
    return lo <= wavelength * 1e6 <= hi
