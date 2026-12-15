"""Convert simulation results into cached QPainterPath batches (display only).

The visual exaggeration factor of the Gaussian envelope is applied *here
only*; numerical results are never modified.
"""
from __future__ import annotations

import math

import numpy as np
from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QBrush, QColor, QLinearGradient, QPainterPath, QPen, QPolygonF

from ..model.simulation import SimResult, useful_segment_mask
from ..units import wavelength_to_rgb
from .symbols import MM


def _visible_segments(res, sim):
    segments = res.trace.segments
    if not sim.hide_return_beams:
        return segments
    return [seg for seg, keep in zip(segments, useful_segment_mask(res.trace)) if keep]


def _pt(p) -> QPointF:
    return QPointF(p[0] * MM, -p[1] * MM)


def beam_color(wl: float, sim) -> QColor:
    ir = QColor(sim.ir_color)
    uv = QColor(sim.uv_color)
    r, g, b = wavelength_to_rgb(wl, (ir.red(), ir.green(), ir.blue()), (uv.red(), uv.green(), uv.blue()))
    return QColor(r, g, b)


def ray_batches(res: SimResult, sim, show_aux: bool) -> list:
    groups: dict[tuple, QPainterPath] = {}
    arrows: dict[tuple, QPainterPath] = {}
    pmax = max((s.power for s in res.sources), default=1.0) or 1.0
    for seg in _visible_segments(res, sim):
        if not seg.chief and not show_aux:
            continue
        col = beam_color(seg.wavelength, sim)
        # fade weak branches (log scale) so that ghost reflections stay visible but quiet
        rel = max(seg.power / pmax, 1e-9)
        lvl = int(min(4, max(0, -math.log10(rel)) // 1.5))
        key = (col.rgb(), seg.chief, lvl)
        path = groups.setdefault(key, QPainterPath())
        path.moveTo(_pt(seg.p0))
        path.lineTo(_pt(seg.p1))
        if sim.show_arrows and seg.chief and seg.length * MM > 6:
            m = 0.5 * min(seg.length, 0.15)
            c = (seg.p0[0] + seg.d[0] * m, seg.p0[1] + seg.d[1] * m)
            d = (seg.d[0], -seg.d[1])
            n = (-d[1], d[0])
            tip = QPointF(c[0] * MM, -c[1] * MM)
            a = arrows.setdefault(key, QPainterPath())
            a.addPolygon(QPolygonF([tip + QPointF(d[0] * 1.8, d[1] * 1.8),
                                    tip + QPointF(-d[0] * 1.2 + n[0] * 1.1, -d[1] * 1.2 + n[1] * 1.1),
                                    tip + QPointF(-d[0] * 1.2 - n[0] * 1.1, -d[1] * 1.2 - n[1] * 1.1)]))
            a.closeSubpath()
    out = []
    for (rgb, chief, lvl), path in groups.items():
        col = QColor.fromRgb(rgb)
        col.setAlphaF(max(0.15, sim.beam_opacity * (0.55 ** lvl) * (1.0 if chief else 0.55)))
        pen = QPen(col, sim.beam_width_px * (1.0 if chief else 0.6))
        pen.setCosmetic(True)
        pen.setCapStyle(Qt.RoundCap)
        out.append((path, pen, None))
        if (rgb, chief, lvl) in arrows:
            out.append((arrows[(rgb, chief, lvl)], QPen(Qt.NoPen), QBrush(col)))
    return out


def gaussian_batches(res: SimResult, sim, cavity_overlays: dict, dark: bool = False) -> tuple[list, list]:
    """Envelope fill (merged per colour), edge strokes, waist markers and cavity modes.

    ``dark`` only selects marker colours that contrast with the table."""
    if res.gaussian is None:
        return [], []
    scale = sim.gaussian_scale
    out = []
    grads = []
    groups: dict[int, QPainterPath] = {}
    edges: dict[int, QPainterPath] = {}
    for seg in _visible_segments(res, sim):
        if not seg.chief or seg.id not in res.gaussian.start:
            continue
        s, wt, ws = res.gaussian.sample(seg, 48)
        w = (ws if sim.gaussian_sagittal else wt) * scale
        d = seg.d
        n = (-d[1], d[0])
        up = [QPointF((seg.p0[0] + d[0] * si + n[0] * wi) * MM, -(seg.p0[1] + d[1] * si + n[1] * wi) * MM) for si, wi in zip(s, w)]
        lo = [QPointF((seg.p0[0] + d[0] * si - n[0] * wi) * MM, -(seg.p0[1] + d[1] * si - n[1] * wi) * MM) for si, wi in zip(s, w)]
        col = beam_color(seg.wavelength, sim)
        path = groups.setdefault(col.rgb(), QPainterPath())
        poly = QPolygonF(up + lo[::-1])
        path.addPolygon(poly)
        path.closeSubpath()
        ep = edges.setdefault(col.rgb(), QPainterPath())   # sides only: no caps at segment joints
        for side in (up, lo):
            ep.moveTo(side[0])
            for q in side[1:]:
                ep.lineTo(q)
        if sim.intensity:
            # transverse Gaussian intensity profile: quads with perpendicular gradients
            k = max(1, len(s) // 12)
            for i in range(0, len(s) - 1, k):
                j = min(i + k, len(s) - 1)
                quad = QPolygonF([up[i], up[j], lo[j], lo[i]])
                mid_c = QPointF((seg.p0[0] + d[0] * s[i]) * MM, -(seg.p0[1] + d[1] * s[i]) * MM)
                wv = w[i] * MM
                nn = QPointF(n[0], -n[1])
                g = QLinearGradient(mid_c - nn * wv, mid_c + nn * wv)
                for x in np.linspace(0, 1, 9):
                    r = (x - 0.5) * 2  # -1..1 in units of w
                    I = math.exp(-2 * r * r)
                    c2 = QColor(col)
                    c2.setAlphaF(0.75 * I)
                    g.setColorAt(float(x), c2)
                grads.append((quad, QBrush(g)))
    for rgb, path in groups.items():
        col = QColor.fromRgb(rgb)
        fill = QColor(col)
        fill.setAlphaF(0.0 if sim.intensity else 0.2)
        path.setFillRule(Qt.WindingFill)
        if path.elementCount() < 6000:
            path = path.simplified()      # one merged outline: overlaps are not darkened
        out.append((path, QPen(Qt.NoPen), QBrush(fill)))
        edge = QColor(col)
        edge.setAlphaF(0.8)
        pen = QPen(edge, 1.1)
        pen.setCosmetic(True)
        pen.setCapStyle(Qt.FlatCap)
        out.append((edges[rgb], pen, None))
    # waist markers
    if sim.show_waists:
        from ..physics.raytrace import segment_waists
        wpath = QPainterPath()
        for seg in _visible_segments(res, sim):
            if not seg.chief:
                continue
            for plane, p, w0 in segment_waists(res.gaussian, seg):
                if (plane == "s") != sim.gaussian_sagittal:
                    continue
                n = (-seg.d[1], seg.d[0])
                d = seg.d
                L = max(w0 * scale * 1.8, 0.0015)
                t = L * 0.25
                a = (p[0] - n[0] * L, p[1] - n[1] * L)
                b = (p[0] + n[0] * L, p[1] + n[1] * L)
                wpath.moveTo(_pt(a))
                wpath.lineTo(_pt(b))
                for e in (a, b):   # small end ticks along the beam
                    wpath.moveTo(_pt((e[0] - d[0] * t, e[1] - d[1] * t)))
                    wpath.lineTo(_pt((e[0] + d[0] * t, e[1] + d[1] * t)))
        wc = QColor("#e8edf2") if dark else QColor("#24303c")
        wc.setAlphaF(0.85)
        pen = QPen(wc, 1.3)
        pen.setCosmetic(True)
        pen.setCapStyle(Qt.FlatCap)
        out.append((wpath, pen, None))
    # cavity eigenmodes
    if sim.show_cavity_modes:
        for cid, entry in res.cavities.items():
            reso = entry.get("resonator")
            ov = cavity_overlays.get(cid, {})
            if reso is None or not entry.get("stable"):
                continue
            pts = ov.get("cavity_axis") or ov.get("ring")
            if ov.get("ring_short") and reso.wavelength < ov.get("split_wl", 0.0):
                pts = ov["ring_short"]     # folded cavity: short-wavelength end mirror closes the cavity
            if not pts:
                continue
            plane = "s" if sim.gaussian_sagittal else "t"
            try:
                tr = reso.track(dz=2e-4, plane=plane)
            except Exception:
                continue
            path = QPainterPath()
            if "cavity_axis" in ov:
                segs = [(pts[0], pts[1])]
                L = math.dist(pts[0], pts[1])
                lengths = [L]
            else:
                segs = [(pts[i], pts[(i + 1) % len(pts)]) for i in range(len(pts))]
                lengths = [math.dist(a, b) for a, b in segs]
            s_all, w_all = tr["s"], tr["w"] * scale
            s0 = 0.0
            for (a, b), L in zip(segs, lengths):
                m = (s_all >= s0 - 1e-12) & (s_all <= s0 + L + 1e-12)
                if m.sum() < 2:
                    s0 += L
                    continue
                d = ((b[0] - a[0]) / L, (b[1] - a[1]) / L)
                n = (-d[1], d[0])
                ss = s_all[m] - s0
                ww = w_all[m]
                up = [QPointF((a[0] + d[0] * si + n[0] * wi) * MM, -(a[1] + d[1] * si + n[1] * wi) * MM) for si, wi in zip(ss, ww)]
                lo = [QPointF((a[0] + d[0] * si - n[0] * wi) * MM, -(a[1] + d[1] * si - n[1] * wi) * MM) for si, wi in zip(ss, ww)]
                path.addPolygon(QPolygonF(up + lo[::-1]))
                path.closeSubpath()
                s0 += L
            pen = QPen(QColor("#1f9d55"), 1.5)     # cavity eigenmode: dashed green
            pen.setCosmetic(True)
            pen.setDashPattern([5, 3])
            out.append((path, pen, QBrush(QColor(31, 157, 85, 40))))
    return out, grads
