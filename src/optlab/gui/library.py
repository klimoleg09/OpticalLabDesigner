"""Left sidebar: component gallery (tiles / list), vendor catalogue page and
"My parts" (favourites, recent, frequently used, assemblies).

The gallery is a custom-painted widget so that tiles, category headers,
capability badges and drag-and-drop look and behave consistently.  Icons are
rendered once per (entry, size, theme) and cached.
"""
from __future__ import annotations

import json
import math
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Callable

from PySide6.QtCore import QByteArray, QEvent, QMimeData, QPoint, QPointF, QRect, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QDrag, QFont, QFontMetrics, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (QApplication, QButtonGroup, QHBoxLayout, QLabel, QLineEdit, QMenu, QScrollArea,
                               QSlider, QStackedWidget, QToolButton, QToolTip, QVBoxLayout, QWidget)

from ..model.component import REGISTRY, make_component
from ..model.components import capability_text
from . import icons, theme
from .canvas import MIME_COMPONENT, MIME_PART, MIME_TEMPLATE
from .symbols import paint_icon

if TYPE_CHECKING:  # pragma: no cover
    from .main_window import MainWindow

# Display groups of the gallery (GUI only; the model categories are unchanged).
GROUPS: list[tuple[str, list[str]]] = [
    ("Light sources", ["laser", "gaussian_source", "collimated_source", "diverging_source", "point_source",
                       "fiber_output", "fiber_collimator"]),
    ("Lenses", ["thin_lens_pos", "thin_lens_neg", "plano_convex", "plano_concave", "biconvex", "biconcave",
                "achromat", "aspheric_lens", "thick_lens", "cylindrical_lens", "catalog_lens", "telescope",
                "beam_expander", "objective"]),
    ("Mirrors", ["plane_mirror", "dielectric_mirror", "metallic_mirror", "curved_mirror", "concave_mirror",
                 "convex_mirror", "dichroic_mirror", "partial_mirror", "input_coupler", "output_coupler"]),
    ("Beam splitters", ["plate_bs", "cube_bs", "pbs"]),
    ("Polarization optics", ["hwp", "qwp", "polarizer", "faraday", "isolator"]),
    ("Filters, windows & dispersive", ["nd_filter", "optical_filter", "window", "prism", "grating"]),
    ("Apertures", ["slit", "iris", "aperture", "pinhole", "knife_edge"]),
    ("Detectors", ["photodiode", "camera", "beam_profiler", "screen", "beam_dump"]),
    ("Resonators", ["fabry_perot", "linear_cavity", "ring_cavity", "bowtie_cavity", "folded_cavity"]),
    ("Optical fibres", ["fiber_coupler", "fiber_collimator", "optical_fiber"]),
    ("Modulators & nonlinear", ["aom", "eom", "nonlinear_crystal"]),
    ("Mechanical", ["post", "post_holder", "mirror_mount", "lens_mount", "translation_stage", "rotation_stage",
                    "rail", "breadboard", "table_boundary", "enclosure", "vacuum_chamber"]),
    ("Custom components", ["custom_source", "custom_abcd", "custom_mech"]),
]

# common abbreviations and alternative names for search
ALIASES = {
    "pbs": "polarizing polarising beam splitter cube", "bs": "beam splitter", "hwp": "half wave plate lambda/2",
    "qwp": "quarter wave plate lambda/4", "nd": "neutral density filter", "pd": "photodiode detector",
    "ccd": "camera", "cmos": "camera", "fc": "fibre fiber", "aom": "acousto optic modulator",
    "eom": "electro optic modulator pockels", "fp": "fabry perot cavity etalon", "oc": "output coupler",
    "ic": "input coupler", "pcx": "plano convex", "pcv": "plano concave", "dcx": "biconvex bi-convex",
    "dcv": "biconcave bi-concave", "cyl": "cylindrical", "isolator": "faraday optical diode",
    "shg": "nonlinear crystal second harmonic", "bbo": "nonlinear crystal", "ktp": "nonlinear crystal",
    "lbo": "nonlinear crystal", "iris": "diaphragm aperture", "dump": "beam block", "hene": "laser helium neon",
}


def _type_group(tid: str) -> str:
    for g, tids in GROUPS:
        if tid in tids:
            return g
    return REGISTRY[tid].category


@dataclass
class Entry:
    kind: str              # "type" | "template" | "part"
    key: str               # type id, template index or part number
    name: str
    subtitle: str = ""
    capability: str = ""
    tooltip: str = ""
    favorite: bool = False


@dataclass
class Group:
    key: str
    title: str
    entries: list[Entry] = field(default_factory=list)
    collapsible: bool = True


# ---------------------------------------------------------------------------
# icon rendering (cached)
# ---------------------------------------------------------------------------

_ICON_CACHE: dict[tuple, QPixmap] = {}


def entry_pixmap(win: "MainWindow", e: Entry, size: int) -> QPixmap:
    dark = theme.tokens().dark
    key = (e.kind, e.key, size, dark)
    pm = _ICON_CACHE.get(key)
    if pm is not None:
        return pm
    dpr = 2.0
    pm = QPixmap(int(size * dpr), int(size * dpr))
    pm.setDevicePixelRatio(dpr)
    pm.fill(Qt.transparent)
    qp = QPainter(pm)
    qp.setRenderHint(QPainter.Antialiasing)
    try:
        comp = None
        if e.kind == "type":
            comp = make_component(e.key)
        elif e.kind == "part":
            from ..catalog import find
            p = find(e.key)
            if p is not None:
                tid, prm = p.component()
                comp = make_component(tid, **prm)
        elif e.kind == "template":
            from ..model.examples import builtin_assemblies
            temps = builtin_assemblies() + list(win.scene_model.templates)
            t = temps[int(e.key)]
            first = t["components"][0]["type"] if t["components"] else None
            if first in REGISTRY:
                comp = make_component(first)
        if comp is not None:
            paint_icon(qp, comp, size, dark)
    except Exception:
        pass
    qp.end()
    _ICON_CACHE[key] = pm
    return pm


def clear_icon_cache():
    _ICON_CACHE.clear()


# ---------------------------------------------------------------------------
# gallery widget
# ---------------------------------------------------------------------------

class Gallery(QWidget):
    activated = Signal(object)          # Entry
    contextRequested = Signal(object, QPoint)

    HEADER_H = 28
    PAD = 8
    GAP = 6

    def __init__(self, win: "MainWindow", parent=None):
        super().__init__(parent)
        self.win = win
        self.groups: list[Group] = []
        self.collapsed: set[str] = set(json.loads(win.settings.value("gallery_collapsed", "[]") or "[]"))
        self.mode = win.settings.value("gallery_mode", "grid")
        self.tile = int(win.settings.value("gallery_tile", 64) or 64)
        self._rects: list[tuple[QRect, str, object]] = []   # (rect, "header"/"entry", payload)
        self._hover = None
        self._selected: Entry | None = None
        self._press: QPoint | None = None
        self._press_entry: Entry | None = None
        self.setMouseTracking(True)
        self.setAttribute(Qt.WA_Hover)
        self.setFocusPolicy(Qt.StrongFocus)

    # ----- data -----
    def set_groups(self, groups: list[Group]):
        self.groups = [g for g in groups if g.entries]
        self._relayout()
        self.update()

    def set_mode(self, mode: str):
        self.mode = mode
        self.win.settings.setValue("gallery_mode", mode)
        self._relayout()
        self.update()

    def set_tile(self, px: int):
        self.tile = int(px)
        self.win.settings.setValue("gallery_tile", self.tile)
        self._relayout()
        self.update()

    def entries(self) -> list[Entry]:
        return [e for g in self.groups for e in g.entries]

    # ----- layout -----
    def _relayout(self):
        w = max(self.width(), 120)
        self._rects = []
        y = 4
        fm = QFontMetrics(theme.ui_font(-0.5))
        for g in self.groups:
            self._rects.append((QRect(0, y, w, self.HEADER_H), "header", g))
            y += self.HEADER_H
            if g.key in self.collapsed and g.collapsible:
                continue
            if self.mode == "list":
                rh = 30
                for e in g.entries:
                    self._rects.append((QRect(self.PAD, y, w - 2 * self.PAD, rh), "entry", e))
                    y += rh
                y += 4
                continue
            tw_min = self.tile + 14
            cols = max(1, (w - 2 * self.PAD + self.GAP) // (tw_min + self.GAP))
            tw = (w - 2 * self.PAD - (cols - 1) * self.GAP) // cols
            th = self.tile + 2 * fm.height() + 12
            for i, e in enumerate(g.entries):
                r, c = divmod(i, cols)
                self._rects.append((QRect(self.PAD + c * (tw + self.GAP), y + r * (th + self.GAP), tw, th), "entry", e))
            rows = math.ceil(len(g.entries) / cols)
            y += rows * (th + self.GAP) + 6
        self.setMinimumHeight(y + 8)

    def resizeEvent(self, ev):
        self._relayout()
        super().resizeEvent(ev)

    def _hit(self, pos: QPoint):
        for r, kind, payload in self._rects:
            if r.contains(pos):
                return kind, payload, r
        return None, None, None

    # ----- painting -----
    def paintEvent(self, ev):
        t = theme.tokens()
        qp = QPainter(self)
        qp.setRenderHint(QPainter.Antialiasing)
        qp.fillRect(self.rect(), QColor(t.panel))
        name_font = theme.ui_font(-0.5)
        head_font = theme.ui_font(0, bold=True)
        small = theme.ui_font(-1.5)
        fm = QFontMetrics(name_font)
        clip = ev.rect()
        for r, kind, payload in self._rects:
            if not r.intersects(clip):
                continue
            if kind == "header":
                g: Group = payload
                qp.setFont(head_font)
                qp.setPen(QColor(t.text))
                collapsed = g.key in self.collapsed and g.collapsible
                if g.collapsible:
                    pm = icons.pixmap("chevron_right" if collapsed else "chevron_down", 14, t.text2)
                    qp.drawPixmap(self.PAD, r.top() + (r.height() - 14) // 2, pm)
                qp.drawText(QRect(self.PAD + 18, r.top(), r.width() - 60, r.height()), Qt.AlignVCenter | Qt.AlignLeft,
                            g.title)
                qp.setFont(small)
                qp.setPen(QColor(t.text3))
                qp.drawText(QRect(r.right() - 48, r.top(), 40, r.height()), Qt.AlignVCenter | Qt.AlignRight,
                            str(len(g.entries)))
                continue
            e: Entry = payload
            hovered = self._hover is e
            selected = self._selected is e
            if selected or hovered:
                qp.setPen(QPen(QColor(t.accent), 1.0) if selected else Qt.NoPen)
                bg = QColor(t.accent)
                bg.setAlphaF(0.16 if selected else 0.0)
                qp.setBrush(bg if selected else QColor(t.surface))
                qp.drawRoundedRect(QRectF(r).adjusted(0.5, 0.5, -0.5, -0.5), 6, 6)
            if self.mode == "list":
                pm = entry_pixmap(self.win, e, 26)
                qp.drawPixmap(r.left() + 4, r.top() + 2, pm)
                qp.setFont(name_font)
                qp.setPen(QColor(t.text))
                txt_r = QRect(r.left() + 38, r.top(), r.width() - 60, r.height())
                label = e.name + (f"  ·  {e.subtitle}" if e.subtitle else "")
                qp.drawText(txt_r, Qt.AlignVCenter | Qt.AlignLeft, fm.elidedText(label, Qt.ElideRight, txt_r.width()))
                self._badge(qp, e, QPointF(r.right() - 10, r.center().y()))
                continue
            pm = entry_pixmap(self.win, e, self.tile)
            qp.drawPixmap(r.left() + (r.width() - self.tile) // 2, r.top() + 6, pm)
            qp.setFont(name_font)
            qp.setPen(QColor(t.text))
            tr = QRect(r.left() + 3, r.top() + self.tile + 8, r.width() - 6, 2 * fm.height() + 2)
            text = e.name
            # two-line elision
            lines = _wrap2(text, fm, tr.width())
            qp.drawText(tr, Qt.AlignHCenter | Qt.AlignTop, "\n".join(lines))
            self._badge(qp, e, QPointF(r.right() - 8, r.top() + 8))
            if e.favorite:
                qp.drawPixmap(r.left() + 4, r.top() + 4, icons.pixmap("star_on", 12, t.warning))
        qp.end()

    def _badge(self, qp, e: Entry, c: QPointF):
        if not e.capability:
            return
        col = QColor(theme.CAPABILITY.get(e.capability, ("#888",))[0])
        qp.setPen(QPen(QColor(theme.tokens().panel), 1.5))
        qp.setBrush(col)
        qp.drawEllipse(c, 4.0, 4.0)

    # ----- interaction -----
    def mouseMoveEvent(self, ev):
        pos = ev.position().toPoint()
        if self._press is not None and self._press_entry is not None and (
                (pos - self._press).manhattanLength() > QApplication.startDragDistance()):
            self._start_drag(self._press_entry)
            self._press = None
            return
        kind, payload, _r = self._hit(pos)
        new = payload if kind == "entry" else None
        if new is not self._hover:
            self._hover = new
            self.setCursor(Qt.PointingHandCursor if kind else Qt.ArrowCursor)
            self.update()

    def leaveEvent(self, ev):
        self._hover = None
        self.update()

    def mousePressEvent(self, ev):
        kind, payload, _r = self._hit(ev.position().toPoint())
        if ev.button() == Qt.LeftButton:
            if kind == "header" and payload.collapsible:
                if payload.key in self.collapsed:
                    self.collapsed.discard(payload.key)
                else:
                    self.collapsed.add(payload.key)
                self.win.settings.setValue("gallery_collapsed", json.dumps(sorted(self.collapsed)))
                self._relayout()
                self.update()
                return
            if kind == "entry":
                self._selected = payload
                self._press = ev.position().toPoint()
                self._press_entry = payload
                self.update()

    def mouseReleaseEvent(self, ev):
        self._press = None
        self._press_entry = None

    def mouseDoubleClickEvent(self, ev):
        kind, payload, _r = self._hit(ev.position().toPoint())
        if kind == "entry":
            self.activated.emit(payload)

    def contextMenuEvent(self, ev):
        kind, payload, _r = self._hit(ev.pos())
        if kind == "entry":
            self._selected = payload
            self.update()
            self.contextRequested.emit(payload, ev.globalPos())

    def keyPressEvent(self, ev):
        if ev.key() in (Qt.Key_Return, Qt.Key_Enter) and self._selected is not None:
            self.activated.emit(self._selected)
            return
        super().keyPressEvent(ev)

    def event(self, ev):
        if ev.type() == QEvent.ToolTip:
            kind, payload, _r = self._hit(ev.pos())
            if kind == "entry" and payload.tooltip:
                QToolTip.showText(ev.globalPos(), payload.tooltip, self)
            else:
                QToolTip.hideText()
            return True
        return super().event(ev)

    def _start_drag(self, e: Entry):
        md = QMimeData()
        mime = {"type": MIME_COMPONENT, "template": MIME_TEMPLATE, "part": MIME_PART}[e.kind]
        md.setData(mime, QByteArray(str(e.key).encode()))
        drag = QDrag(self)
        drag.setMimeData(md)
        pm = entry_pixmap(self.win, e, 56)
        drag.setPixmap(pm)
        drag.setHotSpot(QPoint(28, 28))
        drag.exec(Qt.CopyAction)


def _wrap2(text: str, fm: QFontMetrics, width: int) -> list[str]:
    if fm.horizontalAdvance(text) <= width:
        return [text]
    words = text.split()
    line = ""
    for i, w in enumerate(words):
        cand = (line + " " + w).strip()
        if fm.horizontalAdvance(cand) > width and line:
            rest = " ".join(words[i:])
            return [line, fm.elidedText(rest, Qt.ElideRight, width)]
        line = cand
    return [fm.elidedText(text, Qt.ElideRight, width)]


def _scroll(widget: QWidget) -> QScrollArea:
    sa = QScrollArea()
    sa.setWidgetResizable(True)
    sa.setWidget(widget)
    sa.setFrameShape(QScrollArea.NoFrame)
    sa.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
    return sa


# ---------------------------------------------------------------------------
# entries
# ---------------------------------------------------------------------------

def type_entry(win, tid: str) -> Entry:
    ct = REGISTRY[tid]
    tip = f"<b>{ct.name}</b>"
    if ct.description:
        tip += f"<br>{ct.description}"
    col, short, long = theme.CAPABILITY.get(ct.capability, ("#888", ct.capability, ""))
    tip += f"<br><span style='color:{col}'>●</span> {short}: {capability_text(ct.capability)}"
    if ct.capability_note:
        tip += f"<br><i>{ct.capability_note}</i>"
    tip += "<br><span style='color:gray'>Drag onto the table, or double-click to insert.</span>"
    return Entry("type", tid, ct.name, ct.category, ct.capability, tip, tid in win.favorites)


def part_entry(win, part) -> Entry:
    s = part.specs
    sub = ""
    if "f" in s and part.family != "flat_mirror":
        sub = f"f {s['f'] * 1e3:g} mm"
    elif "roc" in s:
        sub = f"R {s['roc'] * 1e3:g} mm"
    tip = (f"<b>{part.part_no}</b><br>{part.title}<br><span style='color:gray'>{part.vendor} catalogue part with "
           "datasheet geometry. Drag onto the table or double-click to insert.</span>")
    return Entry("part", part.part_no, part.part_no, sub, "full", tip, part.part_no in win.favorite_parts)


def template_entries(win, query: str = "") -> list[Entry]:
    from ..model.examples import builtin_assemblies
    temps = builtin_assemblies() + list(win.scene_model.templates)
    out = []
    for i, t in enumerate(temps):
        if query and query not in t["name"].lower():
            continue
        n = len(t["components"])
        out.append(Entry("template", str(i), t["name"], f"{n} components", "",
                         f"<b>{t['name']}</b><br>{t.get('description', f'{n} components')}"))
    return out


def match_type(tid: str, words: list[str]) -> bool:
    ct = REGISTRY[tid]
    hay = f"{ct.name} {ct.keywords} {ct.category} {_type_group(tid)} {tid} {ct.description or ''}".lower()
    for w in words:
        if w in hay:
            continue
        alias = ALIASES.get(w)
        if alias and any(a in hay for a in alias.split()):
            continue
        return False
    return True


# ---------------------------------------------------------------------------
# pages
# ---------------------------------------------------------------------------

class GalleryPage(QWidget):
    """Search field + view controls + gallery."""

    def __init__(self, win: "MainWindow", placeholder: str):
        super().__init__()
        self.win = win
        self.setProperty("role", "panel")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 6, 0, 0)
        lay.setSpacing(4)
        top = QHBoxLayout()
        top.setContentsMargins(8, 0, 8, 0)
        self.search = QLineEdit()
        self.search.setProperty("role", "search")
        self.search.setPlaceholderText(placeholder)
        self.search.setClearButtonEnabled(True)
        self.search.addAction(icons.icon("search", 16), QLineEdit.LeadingPosition)
        self.search.textChanged.connect(self.refresh)
        self.search.returnPressed.connect(self._insert_first)
        top.addWidget(self.search, 1)
        self.b_grid = QToolButton()
        self.b_list = QToolButton()
        grp = QButtonGroup(self)
        for b, name, tip in ((self.b_grid, "grid", "Thumbnail gallery"), (self.b_list, "list", "Compact list")):
            b.setCheckable(True)
            b.setIcon(icons.icon(name, 16))
            b.setToolTip(tip)
            grp.addButton(b)
            top.addWidget(b)
        lay.addLayout(top)
        self.gallery = Gallery(win)
        self.b_grid.setChecked(self.gallery.mode != "list")
        self.b_list.setChecked(self.gallery.mode == "list")
        self.b_grid.clicked.connect(lambda: (self.gallery.set_mode("grid"), self.size.setEnabled(True)))
        self.b_list.clicked.connect(lambda: (self.gallery.set_mode("list"), self.size.setEnabled(False)))
        row = QHBoxLayout()
        row.setContentsMargins(10, 0, 10, 0)
        lbl = QLabel("Size")
        lbl.setProperty("role", "tertiary")
        row.addWidget(lbl)
        self.size = QSlider(Qt.Horizontal)
        self.size.setRange(40, 112)
        self.size.setValue(self.gallery.tile)
        self.size.setEnabled(self.gallery.mode != "list")
        self.size.valueChanged.connect(self.gallery.set_tile)
        self.size.setToolTip("Thumbnail size")
        row.addWidget(self.size, 1)
        lay.addLayout(row)
        lay.addWidget(_scroll(self.gallery), 1)
        self.gallery.activated.connect(self.activate)
        self.gallery.contextRequested.connect(self.menu)

    def _insert_first(self):
        es = self.gallery.entries()
        if es:
            self.activate(es[0])

    def activate(self, e: Entry):
        self.win.insert_entry(e.kind, e.key)

    def menu(self, e: Entry, gpos):
        m = QMenu(self)
        m.addAction(icons.icon("plus", 16), "Insert at view centre").triggered.connect(lambda: self.activate(e))
        if e.kind == "type":
            fav = e.key in self.win.favorites
            m.addAction(icons.icon("star_on" if fav else "star", 16),
                        "Remove from favourites" if fav else "Add to favourites").triggered.connect(
                lambda: self.win.toggle_favorite("type", e.key))
        elif e.kind == "part":
            fav = e.key in self.win.favorite_parts
            m.addAction(icons.icon("star_on" if fav else "star", 16),
                        "Remove from favourites" if fav else "Add to favourites").triggered.connect(
                lambda: self.win.toggle_favorite("part", e.key))
            m.addAction(icons.icon("catalog", 16), "Show in vendor catalogue").triggered.connect(
                lambda: self.win.show_catalog(e.key))
        m.exec(gpos)

    def refresh(self):  # pragma: no cover - overridden
        pass


class LibraryPanel(GalleryPage):
    """Generic component library."""

    def __init__(self, win: "MainWindow"):
        super().__init__(win, "Search components, functions, abbreviations, part numbers…")
        self.refresh()

    def refresh(self):
        q = self.search.text().strip().lower()
        words = q.split()
        win = self.win
        groups: list[Group] = []
        if words:
            hits = [type_entry(win, t) for t in REGISTRY if match_type(t, words)]
            groups.append(Group("results", f"Components", hits, collapsible=False))
            try:
                from ..catalog import search
                parts = search(q, limit=24)
            except Exception:
                parts = []
            if parts:
                groups.append(Group("parts", "Vendor parts", [part_entry(win, p) for p in parts], collapsible=False))
            groups.append(Group("assemblies", "Assemblies & templates", template_entries(win, q), collapsible=False))
        else:
            fav = [type_entry(win, t) for t in win.favorites if t in REGISTRY]
            groups.append(Group("favorites", "Favourites", fav))
            groups.append(Group("recent", "Recently used", [type_entry(win, t) for t in win.recent_types[:8]
                                                           if t in REGISTRY]))
            seen = set()
            for title, tids in GROUPS:
                es = [type_entry(win, t) for t in tids if t in REGISTRY]
                seen.update(tids)
                groups.append(Group(title, title, es))
            rest = [type_entry(win, t) for t in REGISTRY if t not in seen]
            groups.append(Group("other", "Other", rest))
            groups.append(Group("assemblies", "Assemblies & templates", template_entries(win)))
        self.gallery.set_groups(groups)

    # compatibility with the previous panel API
    def refresh_icons(self):
        clear_icon_cache()
        self.refresh()

    def refresh_recent(self):
        self.refresh()


class MyPartsPanel(GalleryPage):
    """Favourites, recently inserted, frequently used and saved assemblies / presets."""

    def __init__(self, win: "MainWindow"):
        super().__init__(win, "Filter my parts…")
        hint = QLabel("Right-click a component or part to add it to the favourites. Save a selection as an assembly "
                      "(Edit → Save selection as assembly) to reuse it as a preset.")
        hint.setWordWrap(True)
        hint.setProperty("role", "tertiary")
        hint.setContentsMargins(10, 4, 10, 8)
        self.layout().addWidget(hint)
        self.refresh()

    def refresh(self):
        q = self.search.text().strip().lower()
        win = self.win
        from ..catalog import find

        def ok(e: Entry):
            return not q or q in e.name.lower() or q in e.subtitle.lower()
        fav = [type_entry(win, t) for t in win.favorites if t in REGISTRY]
        fav += [part_entry(win, p) for p in (find(x) for x in win.favorite_parts) if p is not None]
        recent = [part_entry(win, p) for p in (find(x) for x in win.recent_parts[:8]) if p is not None]
        recent += [type_entry(win, t) for t in win.recent_types[:8] if t in REGISTRY]
        freq = sorted(win.type_counts.items(), key=lambda kv: -kv[1])
        frequent = [type_entry(win, t) for t, n in freq[:10] if t in REGISTRY and n >= 2]
        groups = [Group("my_fav", "Favourites", [e for e in fav if ok(e)]),
                  Group("my_recent", "Recently inserted", [e for e in recent if ok(e)]),
                  Group("my_freq", "Frequently used", [e for e in frequent if ok(e)]),
                  Group("my_asm", "Assemblies & presets", template_entries(win, q))]
        if not any(g.entries for g in groups[:3]):
            groups.insert(0, Group("my_empty", "Nothing here yet", [], collapsible=False))
        self.gallery.set_groups(groups)


class LeftSidebar(QWidget):
    """Segmented sidebar: Components · Catalogue · My parts."""

    def __init__(self, win: "MainWindow", library: LibraryPanel, catalog: QWidget, mine: MyPartsPanel):
        super().__init__()
        self.win = win
        self.setProperty("role", "panel")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        bar = QWidget()
        bar.setProperty("role", "panel")
        hb = QHBoxLayout(bar)
        hb.setContentsMargins(6, 4, 6, 0)
        hb.setSpacing(0)
        self.stack = QStackedWidget()
        self.buttons: dict[str, QToolButton] = {}
        self.pages: dict[str, QWidget] = {}
        grp = QButtonGroup(self)
        for key, title, icon_name, w in (("components", "Components", "components", library),
                                         ("thorlabs", "Catalogue", "catalog", catalog),
                                         ("mine", "My parts", "star", mine)):
            b = QToolButton()
            b.setText(title)
            b.setIcon(icons.icon(icon_name, 16))
            b.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
            b.setProperty("role", "tab")
            b.setCheckable(True)
            b.clicked.connect(lambda _=False, k=key: self.show_page(k))
            grp.addButton(b)
            hb.addWidget(b)
            self.buttons[key] = b
            self.pages[key] = w
            self.stack.addWidget(w)
        hb.addStretch(1)
        lay.addWidget(bar)
        div = QWidget()
        div.setFixedHeight(1)
        div.setStyleSheet(f"background: {theme.tokens().border};")
        self._div = div
        lay.addWidget(div)
        lay.addWidget(self.stack, 1)
        self.show_page(win.settings.value("sidebar_page", "components") or "components")

    def restyle(self):
        self._div.setStyleSheet(f"background: {theme.tokens().border};")
        for key, icon_name in (("components", "components"), ("thorlabs", "catalog"), ("mine", "star")):
            self.buttons[key].setIcon(icons.icon(icon_name, 16))

    def show_page(self, key: str):
        if key not in self.pages:
            key = "components"
        self.stack.setCurrentWidget(self.pages[key])
        self.buttons[key].setChecked(True)
        self.win.settings.setValue("sidebar_page", key)
        if key == "mine":
            self.pages[key].refresh()

    def current(self) -> str:
        for k, w in self.pages.items():
            if self.stack.currentWidget() is w:
                return k
        return "components"
