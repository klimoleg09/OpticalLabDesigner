"""Small 2-D vector helpers (tuples of floats; fast for scalar Python code)."""
from __future__ import annotations

import math

Vec = tuple[float, float]


def add(a: Vec, b: Vec) -> Vec:
    return (a[0] + b[0], a[1] + b[1])


def sub(a: Vec, b: Vec) -> Vec:
    return (a[0] - b[0], a[1] - b[1])


def mul(a: Vec, s: float) -> Vec:
    return (a[0] * s, a[1] * s)


def dot(a: Vec, b: Vec) -> float:
    return a[0] * b[0] + a[1] * b[1]


def cross(a: Vec, b: Vec) -> float:
    return a[0] * b[1] - a[1] * b[0]


def norm(a: Vec) -> float:
    return math.hypot(a[0], a[1])


def unit(a: Vec) -> Vec:
    n = math.hypot(a[0], a[1])
    if n == 0:
        raise ZeroDivisionError("zero vector")
    return (a[0] / n, a[1] / n)


def rot90(a: Vec) -> Vec:
    """Rotate counter-clockwise by 90 degrees (left normal)."""
    return (-a[1], a[0])


def rotate(a: Vec, ang: float) -> Vec:
    c, s = math.cos(ang), math.sin(ang)
    return (c * a[0] - s * a[1], s * a[0] + c * a[1])


def from_angle(ang: float) -> Vec:
    return (math.cos(ang), math.sin(ang))


def angle_of(a: Vec) -> float:
    return math.atan2(a[1], a[0])


def reflect(d: Vec, n: Vec) -> Vec:
    k = 2.0 * dot(d, n)
    return (d[0] - k * n[0], d[1] - k * n[1])


def local_to_world(origin: Vec, ang: float, p: Vec) -> Vec:
    return add(origin, rotate(p, ang))


def world_to_local(origin: Vec, ang: float, p: Vec) -> Vec:
    return rotate(sub(p, origin), -ang)


def dist(a: Vec, b: Vec) -> float:
    return math.hypot(a[0] - b[0], a[1] - b[1])


def point_segment_distance(p: Vec, a: Vec, b: Vec) -> tuple[float, float, Vec]:
    """Distance from p to segment ab; returns (distance, t in [0,1], closest point)."""
    ab = sub(b, a)
    L2 = dot(ab, ab)
    if L2 == 0:
        return dist(p, a), 0.0, a
    t = max(0.0, min(1.0, dot(sub(p, a), ab) / L2))
    c = add(a, mul(ab, t))
    return dist(p, c), t, c
