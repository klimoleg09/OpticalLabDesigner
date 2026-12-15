"""Dock panels: component library, properties, layers, analysis results."""
from __future__ import annotations

import html
import math
from typing import TYPE_CHECKING

from PySide6.QtCore import QByteArray, QMimeData, QSize, Qt
from PySide6.QtGui import QColor, QDrag, QFont, QIcon, QPainter, QPixmap
from PySide6.QtWidgets import (QAbstractItemView, QCheckBox, QComboBox, QFormLayout, QFrame, QGridLayout, QGroupBox,
                               QHBoxLayout, QHeaderView, QLabel, QLineEdit, QMenu, QPlainTextEdit, QPushButton,
                               QScrollArea, QSizePolicy, QTableWidget, QTableWidgetItem, QTabWidget, QTextBrowser,
                               QToolButton, QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget)

from ..model.component import CATEGORIES, REGISTRY, make_component
from ..model.components import capability_text
from ..units import LENGTH_LABELS, LENGTH_UNITS, auto_length
from .canvas import MIME_COMPONENT, MIME_TEMPLATE
from .symbols import paint_icon
from .widgets import ValueEdit, fmt_value
from .placement import LensGapFields
from ..model.lens_placement import lens_routes

if TYPE_CHECKING:  # pragma: no cover
    from .main_window import MainWindow

CAP_COLORS = {"full": QColor("#27ae60"), "geometric": QColor("#f39c12"), "visual": QColor("#95a5a6")}
CAP_SHORT = {"full": "ray + Gaussian model", "geometric": "geometric ray model only", "visual": "drawing only (not simulated)"}


# ---------------------------------------------------------------------------
# library
# ---------------------------------------------------------------------------

class LibTree(QTreeWidget):
    def __init__(self, panel: "LibraryPanel"):
        super().__init__()
        self.panel = panel
        self.setHeaderHidden(True)
        self.setDragEnabled(True)
        self.setDragDropMode(QAbstractItemView.DragOnly)
        self.setIconSize(QSize(36, 36))
        self.setIndentation(12)
        self.setUniformRowHeights(True)

    def startDrag(self, actions):
        it = self.currentItem()
        if it is None:
            return
        data = it.data(0, Qt.UserRole)
        if not data:
            return
        kind, val = data
        md = QMimeData()
        if kind == "type":
            md.setData(MIME_COMPONENT, QByteArray(val.encode()))
        else:
            md.setData(MIME_TEMPLATE, QByteArray(str(val).encode()))
        drag = QDrag(self)
        drag.setMimeData(md)
        if not it.icon(0).isNull():
            drag.setPixmap(it.icon(0).pixmap(48, 48))
        drag.exec(Qt.CopyAction)


class LibraryPanel(QWidget):
    def __init__(self, win: "MainWindow"):
        super().__init__()
        self.win = win
        self._icons: dict[tuple[str, bool], QIcon] = {}
        lay = QVBoxLayout(self)
        lay.setContentsMargins(4, 4, 4, 4)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search components (name, keyword, e.g. 'mirror', 'f=', 'pbs')…")
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self.refresh)
        lay.addWidget(self.search)
        self.tree = LibTree(self)
        self.tree.itemDoubleClicked.connect(self._activate)
        self.tree.setContextMenuPolicy(Qt.CustomContextMenu)
        self.tree.customContextMenuRequested.connect(self._menu)
        lay.addWidget(self.tree, 1)
        legend = QLabel(" ".join(f"<span style='color:{CAP_COLORS[k].name()}'>●</span> {v}" for k, v in CAP_SHORT.items()))
        legend.setWordWrap(True)
        legend.setStyleSheet("font-size: 8pt;")
        lay.addWidget(legend)
        hint = QLabel("Drag onto the table, or double-click to insert at the view centre.")
        hint.setWordWrap(True)
        hint.setStyleSheet("color: gray; font-size: 8pt;")
        lay.addWidget(hint)
        self.refresh()

    def icon(self, tid: str) -> QIcon:
        key = (tid, self.win.dark)
        if key not in self._icons:
            pm = QPixmap(72, 72)
            pm.fill(Qt.transparent)
            qp = QPainter(pm)
            qp.setRenderHint(QPainter.Antialiasing)
            try:
                paint_icon(qp, make_component(tid), 72, self.win.dark)
            except Exception:
                pass
            cap = REGISTRY[tid].capability
            qp.setPen(Qt.NoPen)
            qp.setBrush(CAP_COLORS.get(cap, QColor("gray")))
            qp.drawEllipse(60, 60, 10, 10)
            qp.end()
            self._icons[key] = QIcon(pm)
        return self._icons[key]

    def refresh_icons(self):
        self.refresh()

    def refresh_recent(self):
        self.refresh()

    def _type_item(self, tid: str) -> QTreeWidgetItem:
        ct = REGISTRY[tid]
        it = QTreeWidgetItem([ct.name])
        it.setIcon(0, self.icon(tid))
        it.setData(0, Qt.UserRole, ("type", tid))
        tip = f"<b>{ct.name}</b><br>{ct.description or ''}<br><i>{capability_text(ct.capability)}</i>"
        if ct.capability_note:
            tip += f"<br>{ct.capability_note}"
        it.setToolTip(0, tip)
        return it

    def refresh(self):
        q = self.search.text().strip().lower()
        self.tree.clear()

        def match(tid):
            ct = REGISTRY[tid]
            hay = f"{ct.name} {ct.keywords} {ct.category} {tid}".lower()
            return all(w in hay for w in q.split())

        bold = QFont()
        bold.setBold(True)

        def section(title, tids):
            tids = [t for t in tids if t in REGISTRY and match(t)]
            if not tids:
                return None
            top = QTreeWidgetItem([title])
            top.setFont(0, bold)
            top.setFlags(Qt.ItemIsEnabled)
            self.tree.addTopLevelItem(top)
            for t in tids:
                top.addChild(self._type_item(t))
            top.setExpanded(bool(q) or title in ("★ Favourites", "Recently used", "Light sources", "Mirrors", "Lenses"))
            return top

        section("★ Favourites", self.win.favorites)
        section("Recently used", self.win.recent_types[:8])
        for cat in CATEGORIES:
            section(cat, [t for t, ct in REGISTRY.items() if ct.category == cat])
        from ..model.examples import builtin_assemblies
        temps = builtin_assemblies() + list(self.win.scene_model.templates)
        rows = [(i, t) for i, t in enumerate(temps) if not q or q in t["name"].lower()]
        if rows:
            top = QTreeWidgetItem(["Assemblies & templates"])
            top.setFont(0, bold)
            top.setFlags(Qt.ItemIsEnabled)
            self.tree.addTopLevelItem(top)
            for i, t in rows:
                it = QTreeWidgetItem([t["name"]])
                it.setData(0, Qt.UserRole, ("template", i))
                it.setToolTip(0, t.get("description", f"{len(t['components'])} components"))
                first = t["components"][0]["type"] if t["components"] else None
                if first in REGISTRY:
                    it.setIcon(0, self.icon(first))
                top.addChild(it)
            top.setExpanded(bool(q))

    def _activate(self, it, _col=0):
        data = it.data(0, Qt.UserRole)
        if not data:
            return
        kind, val = data
        p = self.win.view_center_world()
        if kind == "type":
            self.win.add_component_at(val, p)
        else:
            self.win.insert_template(int(val), p)

    def _menu(self, pos):
        it = self.tree.itemAt(pos)
        if it is None or not it.data(0, Qt.UserRole):
            return
        kind, val = it.data(0, Qt.UserRole)
        m = QMenu(self)
        m.addAction("Insert at view centre").triggered.connect(lambda: self._activate(it))
        if kind == "type":
            fav = val in self.win.favorites
            a = m.addAction("Remove from favourites" if fav else "Add to favourites")
            a.triggered.connect(lambda: self._toggle_fav(val))
        m.exec(self.tree.viewport().mapToGlobal(pos))

    def _toggle_fav(self, tid):
        if tid in self.win.favorites:
            self.win.favorites.remove(tid)
        else:
            self.win.favorites.append(tid)
        self.win.settings.setValue("favorites", self.win.favorites)
        self.refresh()


# ---------------------------------------------------------------------------
# properties
# ---------------------------------------------------------------------------

class Section(QWidget):
    """Collapsible inspector section; its open/closed state is remembered per title."""

    def __init__(self, win, title: str, body: QWidget | None = None, collapsed: bool | None = None):
        super().__init__()
        from . import icons
        self.win = win
        self.title = title
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        self.head = QToolButton()
        self.head.setProperty("role", "section")
        self.head.setText(title)
        self.head.setCheckable(True)
        self.head.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        self.head.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.head.setIconSize(QSize(14, 14))
        lay.addWidget(self.head)
        self.body = body or QWidget()
        lay.addWidget(self.body)
        line = QFrame()
        line.setProperty("role", "divider")
        line.setFixedHeight(1)
        lay.addWidget(line)
        stored = _collapsed_sections(win)
        if collapsed is None:
            collapsed = title in stored
        self.head.setChecked(not collapsed)
        self.body.setVisible(not collapsed)
        self.head.setIcon(icons.icon("chevron_down" if not collapsed else "chevron_right", 14))
        self.head.toggled.connect(self._toggle)

    def _toggle(self, open_: bool):
        from . import icons
        self.body.setVisible(open_)
        self.head.setIcon(icons.icon("chevron_down" if open_ else "chevron_right", 14))
        stored = _collapsed_sections(self.win)
        stored.discard(self.title) if open_ else stored.add(self.title)
        self.win.settings.setValue("inspector_collapsed", sorted(stored))


def _collapsed_sections(win) -> set:
    v = win.settings.value("inspector_collapsed", [])
    if isinstance(v, str):
        v = [v]
    return set(v or [])


def _form(parent: QWidget | None = None) -> tuple[QWidget, QFormLayout]:
    w = parent or QWidget()
    f = QFormLayout(w)
    f.setContentsMargins(2, 2, 2, 8)
    f.setHorizontalSpacing(10)
    f.setVerticalSpacing(5)
    f.setLabelAlignment(Qt.AlignLeft | Qt.AlignVCenter)
    f.setFieldGrowthPolicy(QFormLayout.AllNonFixedFieldsGrow)
    return w, f


def _secondary(text: str, wrap=True) -> QLabel:
    lab = QLabel(text)
    lab.setProperty("role", "secondary")
    lab.setWordWrap(wrap)
    return lab


def _chip(text: str, color: str) -> QLabel:
    from . import theme
    t = theme.tokens()
    lab = QLabel(f"<span style='color:{color}'>●</span>&nbsp;{html.escape(text)}")
    lab.setProperty("role", "badge")
    lab.setStyleSheet(f"QLabel {{ background: {t.surface2}; border-radius: 9px; padding: 2px 8px; color: {t.text}; }}")
    return lab


def _header_card(win, c=None, title="", subtitle="") -> QFrame:
    from . import theme
    t = theme.tokens()
    card = QFrame()
    card.setProperty("role", "card")
    h = QHBoxLayout(card)
    h.setContentsMargins(10, 8, 10, 8)
    h.setSpacing(10)
    if c is not None:
        pm = QPixmap(88, 88)
        pm.setDevicePixelRatio(2.0)
        pm.fill(Qt.transparent)
        qp = QPainter(pm)
        qp.setRenderHint(QPainter.Antialiasing)
        paint_icon(qp, c, 44, t.dark)
        qp.end()
        ic = QLabel()
        ic.setPixmap(pm)
        ic.setFixedSize(46, 46)
        h.addWidget(ic, 0, Qt.AlignTop)
    v = QVBoxLayout()
    v.setSpacing(2)
    tl = QLabel(title)
    tl.setProperty("role", "title")
    tl.setWordWrap(True)
    v.addWidget(tl)
    if subtitle:
        v.addWidget(_secondary(subtitle))
    if c is not None:
        cap = theme.CAPABILITY[c.ctype.capability]
        row = QHBoxLayout()
        row.setSpacing(4)
        chip = _chip(cap[1], cap[0])
        chip.setToolTip(capability_text(c.ctype.capability) +
                        (f"\n{c.ctype.capability_note}" if c.ctype.capability_note else ""))
        row.addWidget(chip)
        if c.catalog:
            pc = _chip(str(c.catalog.get("vendor", "Vendor part")), t.accent)
            pc.setToolTip(f"{c.catalog.get('part', '')}: {c.catalog.get('title', '')}")
            row.addWidget(pc)
        if not c.simulate:
            row.addWidget(_chip("excluded", t.warning))
        if c.locked:
            row.addWidget(_chip("locked", t.text3))
        row.addStretch(1)
        v.addLayout(row)
    h.addLayout(v, 1)
    return card


class PropertiesPanel(QScrollArea):
    def __init__(self, win: "MainWindow"):
        super().__init__()
        self.win = win
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.fields: dict[str, tuple] = {}
        self.cid: str | None = None
        self.readout: QLabel | None = None
        self.mount_label = None
        self._build_empty()
        self._compact()

    # -- helpers
    def _unit(self, pd=None):
        u = self.win.scene_model.view.units
        if pd is not None and pd.unit_hint and pd.kind in ("length", "radius"):
            # small quantities (waists, thicknesses) keep their natural unit if finer than the display unit
            if LENGTH_UNITS.get(pd.unit_hint, 1) < LENGTH_UNITS[u]:
                return pd.unit_hint
        return u

    def _clear(self):
        self.fields = {}
        self.readout = None
        self.mount_label = None
        self.lens_gaps = None
        w = QWidget()
        w.setProperty("role", "panel")
        self.setWidget(w)
        return w

    def _outer(self) -> QVBoxLayout:
        w = self._clear()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(10, 10, 10, 10)
        lay.setSpacing(8)
        return lay

    def _build_empty(self):
        lay = self._outer()
        sc = self.win.scene_model
        def n(k, word):
            return f"{k} {word}{'' if k == 1 else 's'}"
        lay.addWidget(_header_card(self.win, None, "No selection",
                                   f"{n(len(sc.components), 'component')} · {n(len(sc.constraints), 'constraint')} · "
                                   f"{n(len(sc.dimensions), 'dimension')}"))
        body, f = _form()
        style = QComboBox()
        for k, v in (("optical_table", "Optical table (stainless)"), ("breadboard", "Breadboard (anodised)"),
                     ("grid", "Grid"), ("white", "Plain white"), ("dark", "Dark table")):
            style.addItem(v, k)
        style.setCurrentIndex(max(0, style.findData(sc.table.style)))
        style.currentIndexChanged.connect(lambda i: self.win.set_table_style(style.itemData(i)))
        f.addRow("Appearance", style)
        sp = QComboBox()
        sp.addItem("25 mm (metric)", 0.025)
        sp.addItem("1 inch (imperial)", 0.0254)
        sp.addItem("12.5 mm", 0.0125)
        idx = sp.findData(sc.table.hole_spacing)
        if idx < 0:
            sp.addItem(f"{sc.table.hole_spacing * 1e3:g} mm (custom)", sc.table.hole_spacing)
            idx = sp.count() - 1
        sp.setCurrentIndex(idx)
        sp.currentIndexChanged.connect(lambda i: self._table_set("hole_spacing", sp.itemData(i)))
        f.addRow("Hole spacing", sp)
        b = QPushButton("More table settings…")
        b.clicked.connect(self.win.table_dialog)
        f.addRow(b)
        lay.addWidget(Section(self.win, "Optical table", body))
        tips = _secondary("Drag components from the library onto the table; dropped on a beam they align "
                          "automatically. Move around with W A S D (Shift: faster) or by dragging with the right "
                          "mouse button. Arrow keys nudge the selection, R rotates, Alt suspends snapping, "
                          "Tab shows the canvas only. The table appearance is independent of the app theme and "
                          "never changes the simulation.")
        tb = QWidget()
        tl = QVBoxLayout(tb)
        tl.setContentsMargins(2, 2, 2, 8)
        tl.addWidget(tips)
        lay.addWidget(Section(self.win, "Tips", tb))
        lay.addStretch(1)

    def _table_set(self, key, val):
        self.win.set_table_attr(key, val)

    def refresh(self):
        ids = self.win.selected_ids()
        if not ids:
            self.cid = None
            self._build_empty()
        elif len(ids) > 1:
            self.cid = None
            self._build_multi(ids)
        else:
            self.cid = ids[0]
            self._build_single(self.win.scene_model.components[ids[0]])
        self._compact()

    def _compact(self):
        """Let combo boxes shrink with the dock (long glass / layer names elide instead of widening the panel)."""
        for cb in self.widget().findChildren(QComboBox):
            cb.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
            cb.setMinimumContentsLength(8)
            cb.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)

    def focus_first(self):
        for key in ("name",):
            if key in self.fields:
                self.fields[key][0].setFocus()
                self.fields[key][0].selectAll()

    def _build_multi(self, ids):
        lay = self._outer()
        comps = [self.win.scene_model.components[i] for i in ids]
        kinds = sorted({c.ctype.name for c in comps})
        lay.addWidget(_header_card(self.win, None, f"{len(ids)} components selected",
                                   ", ".join(kinds[:4]) + (" …" if len(kinds) > 4 else "")))
        body = QWidget()
        v = QVBoxLayout(body)
        v.setContentsMargins(2, 2, 2, 8)
        for attr, label in (("simulate", "Include in simulation"), ("locked", "Locked"), ("show_label", "Show labels"),
                            ("visible", "Visible")):
            cb = QCheckBox(label)
            vals = {getattr(c, attr) for c in comps}
            cb.setTristate(len(vals) > 1)
            cb.setCheckState(Qt.PartiallyChecked if len(vals) > 1 else (Qt.Checked if vals.pop() else Qt.Unchecked))
            cb.clicked.connect(lambda v, a=attr: self.win.set_params_many(ids, a, bool(v)))
            v.addWidget(cb)
        lay.addWidget(Section(self.win, "Properties", body))
        body = QWidget()
        g = QGridLayout(body)
        g.setContentsMargins(2, 2, 2, 8)
        g.setSpacing(4)
        for i, (key, txt) in enumerate((("hcenter", "Same y"), ("vcenter", "Same x"), ("dist_h", "Distribute ↔"),
                                        ("dist_v", "Distribute ↕"))):
            b = QPushButton(txt)
            b.clicked.connect(lambda _=False, k=key: self.win.align(k))
            g.addWidget(b, i // 2, i % 2)
        for i, (txt, fn) in enumerate((("Group", self.win.group_selection), ("Ungroup", self.win.ungroup_selection))):
            b = QPushButton(txt)
            b.clicked.connect(fn)
            g.addWidget(b, 2, i)
        b = QPushButton("Place relative…")
        b.clicked.connect(self.win.place_relative_dialog)
        g.addWidget(b, 3, 0, 1, 2)
        lay.addWidget(Section(self.win, "Arrange", body))
        if len(ids) == 2:
            from ..model import constraints as K
            a, b = ids
            body, f = _form()
            f.setRowWrapPolicy(QFormLayout.WrapAllRows)
            for mode, label in K.MODE_LABELS.items():
                try:
                    val = K.measure(self.win.scene_model, a, b, mode, self.win.result)
                except Exception:
                    val = None
                lab = QLabel(self.win.fmt(val) if val is not None else "— (not on a common beam path)")
                if val is None:
                    lab.setProperty("role", "secondary")
                lab.setTextInteractionFlags(Qt.TextSelectableByMouse)
                f.addRow(_secondary(label), lab)
            bt = QPushButton("Add distance constraint…")
            bt.clicked.connect(lambda: self.win.constraint_dialog(a, b))
            f.addRow(bt)
            lay.addWidget(Section(self.win, "Distances", body))
        lay.addStretch(1)

    def _value_edit(self, kind, value, pd=None, minimum=None, maximum=None, tip=""):
        unit = self._unit(pd)
        dec = self.win.scene_model.view.decimals
        if unit == "um":
            dec = max(1, dec - 2)
        e = ValueEdit(kind, value, unit, dec, minimum, maximum, tip)
        return e

    def _catalog_box(self, c) -> QWidget:
        from ..catalog import find
        from . import theme
        t = theme.tokens()
        cat = c.catalog
        body = QWidget()
        v = QVBoxLayout(body)
        v.setContentsMargins(2, 2, 2, 8)
        modified = False
        part = find(str(cat.get("part", "")))
        if part is not None:
            _tid, prm = part.component()
            for k, val in prm.items():
                cur = c.params.get(k)
                if isinstance(val, float) and isinstance(cur, (int, float)):
                    if not (math.isinf(val) and math.isinf(cur)) and abs(float(cur) - val) > 1e-12 * max(1.0, abs(val)):
                        modified = k != "reversed"
                        if modified:
                            break
                elif k not in ("reversed",) and cur != val:
                    modified = True
                    break
        txt = (f"{html.escape(str(cat.get('title', '')))}<br><a href='{cat.get('url', '')}'>Product page</a> · "
               f"<a href='{cat.get('source', '')}'>datasheet table</a>"
               f"<br><span style='color:{t.text3}'>Data retrieved {cat.get('retrieved', '')}</span>")
        if modified:
            txt += (f"<br><span style='color:{t.error}'>Parameters were edited: the component no longer matches the "
                    "datasheet.</span>")
        lab = QLabel(txt)
        lab.setWordWrap(True)
        lab.setOpenExternalLinks(True)
        lab.setTextInteractionFlags(Qt.TextBrowserInteraction)
        v.addWidget(lab)
        rows = cat.get("specs") or []
        if rows:
            tb = QTextBrowser()
            tb.setOpenExternalLinks(True)
            tb.setFrameShape(QFrame.NoFrame)
            tb.setHtml("<table cellspacing=0 cellpadding=1>" + "".join(
                f"<tr><td style='color:{t.text2};padding-right:8px'>{html.escape(str(k))}</td>"
                f"<td>{html.escape(str(val))}</td></tr>"
                for k, val in rows if k not in ("Source",)) + "</table>"
                + "".join(f"<p style='color:{t.text3}'>{html.escape(str(n))}</p>" for n in cat.get("notes") or []))
            tb.setMaximumHeight(170)
            v.addWidget(tb)
        return Section(self.win, f"Vendor part · {cat.get('vendor', '')} {cat.get('part', '')}", body)

    def _build_single(self, c):
        lay = self._outer()
        ct = c.ctype
        lay.addWidget(_header_card(self.win, c, html.escape(c.name), f"{ct.name} · {ct.category}"))
        if ct.capability_note:
            lay.addWidget(_secondary(ct.capability_note))
        if c.catalog:
            lay.addWidget(self._catalog_box(c))

        body, f = _form()
        name = QLineEdit(c.name)
        name.editingFinished.connect(lambda: self.win.set_component_attr(c.id, "name", name.text().strip() or c.name, "Rename"))
        self.fields["name"] = (name, "text")
        f.addRow("Name", name)
        for attr, label in (("x", "x"), ("y", "y")):
            e = self._value_edit("length", getattr(c, attr), tip="Position of the optical reference point; "
                                 "units may be typed (e.g. 3 in, 12.5 cm)")
            e.committed.connect(lambda v, a=attr: self.win.set_component_attr(c.id, a, v, f"Move ({a})"))
            self.fields[attr] = (e, "length")
            f.addRow(label, e)
        e = ValueEdit("angle", c.angle, decimals=3, tooltip="Direction of the component's optical axis, "
                      "counter-clockwise from +x")
        e.committed.connect(lambda v: self.win.set_component_attr(c.id, "angle", ((v + 180) % 360) - 180, "Rotate"))
        self.fields["angle"] = (e, "angle")
        f.addRow("Angle", e)
        row = QGridLayout()
        row.setSpacing(3)
        for i, (txt, val, ab) in enumerate((("0°", 0, True), ("45°", 45, True), ("90°", 90, True),
                                            ("−45°", -45, True), ("+90°", 90, False), ("+180°", 180, False))):
            b = QToolButton()
            b.setText(txt)
            b.setProperty("role", "chip")
            b.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
            b.setToolTip(f"Set the angle to {txt}" if ab else f"Rotate by {txt}")
            b.clicked.connect(lambda _=False, v=val, a=ab: self.win.rotate_selection(v, absolute=a))
            row.addWidget(b, i // 3, i % 3)
        f.addRow("", row)
        self.mount_label = QLabel()
        self.mount_label.setProperty("role", "secondary")
        self.mount_label.setToolTip("Mechanical mount point (blue cross when selected). Table-hole snapping uses this "
                                    "point by default; the optical reference point (red circle) defines the optics.")
        self.mount_label.setWordWrap(True)
        f.addRow("Mount", self.mount_label)
        layer = QComboBox()
        for l in self.win.scene_model.layers:
            if l.id in ("table", "rays", "gaussian", "measure"):
                continue
            layer.addItem(l.name, l.id)
        layer.setCurrentIndex(max(0, layer.findData(c.layer)))
        layer.currentIndexChanged.connect(lambda i: self.win.set_component_attr(c.id, "layer", layer.itemData(i), "Layer"))
        f.addRow("Layer", layer)
        grid = QGridLayout()
        grid.setSpacing(2)
        for i, (attr, label, tip) in enumerate((
                ("simulate", "Simulate", "Include in ray tracing (independent of visibility)"),
                ("locked", "Locked", "Prevent moving / editing on the canvas"),
                ("visible", "Visible", "Hidden components are still simulated unless 'Simulate' is off"),
                ("show_label", "Label", "Show the name label"))):
            cb = QCheckBox(label)
            cb.setChecked(getattr(c, attr))
            cb.setToolTip(tip)
            cb.toggled.connect(lambda v, a=attr: self.win.set_component_attr(c.id, a, bool(v), a.capitalize()))
            grid.addWidget(cb, i // 2, i % 2)
        f.addRow(grid)
        if ct.category == "Lenses":
            self.lens_gaps = LensGapFields(self.win, [])
            f.addRow(self.lens_gaps)
        lay.addWidget(Section(self.win, "Placement", body))
        self.refresh_values()

        groups: dict[str, list] = {}
        for pd in ct.params:
            groups.setdefault(pd.group, []).append(pd)
        for gname, pds in groups.items():
            body, f = _form()
            for pd in pds:
                val = c.p(pd.key)
                wdg = self._param_widget(c, pd, val)
                lab = QLabel(pd.label)
                lab.setWordWrap(True)
                if pd.tooltip:
                    lab.setToolTip(pd.tooltip)
                    wdg.setToolTip(pd.tooltip)
                f.addRow(lab, wdg)
            lay.addWidget(Section(self.win, gname, body))

        body = QWidget()
        v = QVBoxLayout(body)
        v.setContentsMargins(2, 2, 2, 8)
        self.readout = QLabel()
        self.readout.setWordWrap(True)
        self.readout.setTextFormat(Qt.RichText)
        self.readout.setTextInteractionFlags(Qt.TextSelectableByMouse)
        v.addWidget(self.readout)
        lay.addWidget(Section(self.win, "Beam at this component", body))
        body = QWidget()
        v = QVBoxLayout(body)
        v.setContentsMargins(2, 2, 2, 8)
        notes = QPlainTextEdit(c.notes)
        notes.setPlaceholderText("Notes (part number, coating, alignment remarks…)")
        notes.setMaximumHeight(70)
        notes.focusOutEvent = lambda ev, n=notes: (self.win.set_component_attr(c.id, "notes", n.toPlainText(), "Notes"),
                                                  QPlainTextEdit.focusOutEvent(n, ev))
        v.addWidget(notes)
        lay.addWidget(Section(self.win, "Notes", body))
        lay.addStretch(1)
        self.refresh_readouts()

    def _param_widget(self, c, pd, val):
        if pd.kind == "bool":
            w = QCheckBox()
            w.setChecked(bool(val))
            w.toggled.connect(lambda v: self.win.set_param(c.id, pd.key, bool(v)))
        elif pd.kind == "choice":
            w = QComboBox()
            for ch in pd.choices or []:
                w.addItem(str(ch), ch)
            w.setCurrentIndex(max(0, w.findData(val)))
            w.currentIndexChanged.connect(lambda i: self.win.set_param(c.id, pd.key, w.itemData(i)))
        elif pd.kind in ("text", "orders"):
            w = QLineEdit(str(val))
            w.editingFinished.connect(lambda: self.win.set_param(c.id, pd.key, w.text()))
        else:
            w = self._value_edit(pd.kind, val, pd, pd.minimum, pd.maximum)
            w.committed.connect(lambda v: self.win.set_param(c.id, pd.key, v))
        self.fields["p:" + pd.key] = (w, pd.kind)
        return w

    def refresh_values(self):
        """Cheap update of placement values while dragging."""
        if not self.cid:
            return
        c = self.win.scene_model.get(self.cid)
        if c is None:
            return
        for attr in ("x", "y", "angle"):
            if attr in self.fields:
                self.fields[attr][0].set_value(getattr(c, attr))
        if self.mount_label is not None:
            try:
                mp = c.mount_point()
                mo = c.effective_mount_offset()
                self.mount_label.setText(f"at ({self.win.fmt(mp[0])}, {self.win.fmt(mp[1])}) · offset "
                                         f"({self.win.fmt(mo[0])}, {self.win.fmt(mo[1])})")
            except RuntimeError:
                pass

    def refresh_readouts(self):
        if self.lens_gaps is not None and self.cid:
            res = self.win.result
            self.lens_gaps.set_routes(lens_routes(self.win.scene_model, res.trace, self.cid) if res else [])
        if self.readout is None or not self.cid:
            return
        try:
            self.readout.text()
        except RuntimeError:
            self.readout = None
            return
        from . import theme
        t = theme.tokens()
        res = self.win.result
        c = self.win.scene_model.get(self.cid)
        if res is None or c is None:
            self.readout.setText("—")
            return

        def row(k, v):
            return (f"<tr><td style='color:{t.text2};padding:1px 10px 1px 0'>{k}</td>"
                    f"<td style='padding:1px 0'>{v}</td></tr>")
        blocks = []
        hits = [s for s in res.trace.segments if s.chief and s.end_comp == c.id]
        for s in hits[:4]:
            power = res.gaussian.power_at(s) if res.gaussian is not None else s.power
            rows = [row("λ", f"{s.wavelength * 1e9:.1f} nm"), row("Power", f"{power:.4g}"),
                    row("Incidence", f"{math.degrees(s.end_theta):.2f}°"),
                    row("Offset from centre", self.win.fmt(s.end_h)),
                    row("Path from source", self.win.fmt(s.cum_geom + s.length))]
            if res.gaussian is not None:
                gs = res.gaussian.end_state(s)
                if gs is not None:
                    rows.append(row("w<sub>t</sub> / w<sub>s</sub>", f"{auto_length(gs.wt)} / {auto_length(gs.ws)}"))
                    rows.append(row("R<sub>t</sub>", auto_length(gs.Rt)))
                    v = res.gaussian.notes.get(s.id, {}).get("clip_transmission")
                    if v is not None:
                        rows.append(row("Clipping T", f"{v * 100:.2f} %"))
            blocks.append("<table cellspacing=0>" + "".join(rows) + "</table>")
        if not hits:
            blocks.append(f"<span style='color:{t.text2}'>" +
                          ("No chief ray reaches this component." if c.simulate else "Excluded from simulation.") +
                          "</span>")
        extra = []
        if c.id in res.detectors:
            for d in res.detectors[c.id][:4]:
                extra.append(row("Detector power", f"{d['power']:.4g}" + (f", w = {auto_length(d['w_t'])}" if 'w_t' in d else "")))
        if c.id in res.fiber_coupling:
            for sid, d in res.fiber_coupling[c.id].items():
                extra.append(row("Fibre coupling η", f"<b>{d['eta'] * 100:.2f} %</b> — {html.escape(str(d['note']))}"))
        if c.id in res.cavities:
            cav = res.cavities[c.id]
            if cav.get("error"):
                extra.append(f"<tr><td colspan=2 style='color:{t.error}'>{html.escape(str(cav['error']))}</td></tr>")
            mm = res.mode_matching.get(c.id)
            if mm:
                extra.append(row("Mode matching η", f"<b>{mm['eta'] * 100:.2f} %</b> (aligned {mm['eta_aligned'] * 100:.2f} %)"))
        if extra:
            blocks.append("<table cellspacing=0>" + "".join(extra) + "</table>")
        self.readout.setText(f"<hr style='border:0;color:{t.border}'>".join(blocks))


# ---------------------------------------------------------------------------
# layers
# ---------------------------------------------------------------------------

class LayersPanel(QWidget):
    def __init__(self, win: "MainWindow"):
        super().__init__()
        self.win = win
        lay = QVBoxLayout(self)
        lay.setContentsMargins(4, 4, 4, 4)
        self.table = QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels(["Layer", "Visible", "Locked", "Export"])
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        self.table.verticalHeader().hide()
        self.table.itemChanged.connect(self._changed)
        lay.addWidget(self.table)
        note = QLabel("Visibility is independent of simulation: a hidden layer is still simulated. "
                      "Use a component's 'Simulate' switch to exclude it from ray tracing.")
        note.setWordWrap(True)
        note.setStyleSheet("color: gray;")
        lay.addWidget(note)
        self.refresh()

    def refresh(self):
        self.table.blockSignals(True)
        layers = self.win.scene_model.layers
        self.table.setRowCount(len(layers))
        for r, l in enumerate(layers):
            it = QTableWidgetItem(l.name)
            it.setData(Qt.UserRole, l.id)
            self.table.setItem(r, 0, it)
            for col, attr in ((1, "visible"), (2, "locked"), (3, "export")):
                cb = QTableWidgetItem()
                cb.setFlags(Qt.ItemIsUserCheckable | Qt.ItemIsEnabled)
                cb.setCheckState(Qt.Checked if getattr(l, attr) else Qt.Unchecked)
                self.table.setItem(r, col, cb)
        self.table.blockSignals(False)

    def _changed(self, item):
        r, col = item.row(), item.column()
        l = self.win.scene_model.layers[r]
        if col == 0:
            l.name = item.text()
            return
        attr = {1: "visible", 2: "locked", 3: "export"}[col]
        setattr(l, attr, item.checkState() == Qt.Checked)
        self.win.full_sync()
        self.win.update_beam_graphics()
        self.win.lab.update()


# ---------------------------------------------------------------------------
# analysis results
# ---------------------------------------------------------------------------

def _fmt_q(x):
    if x is None:
        return "—"
    if isinstance(x, float) and not math.isfinite(x):
        return "∞"
    return auto_length(x)


def _tok():
    from . import theme
    return theme.tokens()


class ResultsPanel(QTabWidget):
    def __init__(self, win: "MainWindow"):
        super().__init__()
        self.win = win
        self.warn = QTextBrowser()
        self.cav = QTextBrowser()
        self.cav.setOpenLinks(False)
        self.cav.anchorClicked.connect(self._link)
        self.det = QTextBrowser()
        self.con = QTextBrowser()
        from .analysis_cards import CavityPage
        self.addTab(self.cav, "Resonators && mode matching")
        self.addTab(self.warn, "Warnings")
        self.addTab(self.det, "Detectors && fibres")
        self.addTab(self.con, "Constraints")
        self._tabs = {"cavities": 0, "warnings": 1, "detectors": 2, "constraints": 3}
        self.cav_page = CavityPage(win, self.cav)     # drawer page: summary cards + these detail tables

    def show_tab(self, key):
        self.setCurrentIndex(self._tabs.get(key, 0))

    def _link(self, url):
        s = url.toString()
        if s.startswith("opt:"):
            self.win.optimizer_dialog(s[4:])
        elif s == "gauss:on":
            self.win.a_gauss.setChecked(True)

    def refresh(self):
        res = self.win.result
        if res is None:
            return
        ws = res.warnings
        self.warn.setHtml("<ul>" + "".join(f"<li>{w}</li>" for w in ws) + "</ul>" if ws else "<p>No warnings.</p>")
        self.cav.setHtml(self._cavity_html(res))
        self.cav_page.refresh(res)
        self.det.setHtml(self._detector_html(res))
        self.con.setHtml(self._constraint_html())

    def _cavity_html(self, res) -> str:
        sc = self.win.scene_model
        if not res.cavities:
            return ("<p>No resonator in the setup. Add a Fabry–Pérot, linear, ring or bow-tie cavity from the "
                    "<i>Advanced</i> library section.</p>")
        h = ""
        for cid, cav in res.cavities.items():
            c = sc.get(cid)
            h += f"<h3>{cav.get('name', cid)}</h3>"
            summ = cav.get("summary")
            if summ is None:
                h += f"<p style='color:{_tok().error}'>{cav.get('error', 'no result')}</p>"
                continue
            if not cav.get("stable"):
                h += (f"<p style='color:{_tok().error}'><b>Unstable resonator</b> – no Gaussian eigenmode exists "
                      "(|m| ≥ 1 in at least one plane).</p>")
            h += "<table cellspacing=4><tr><th></th><th>tangential (table)</th><th>sagittal (vertical)</th></tr>"

            def row(label, key, f=_fmt_q):
                t = summ["t"].get(key)
                s_ = summ["s"].get(key)
                return f"<tr><td>{label}</td><td>{f(t) if t is not None else '—'}</td><td>{f(s_) if s_ is not None else '—'}</td></tr>"
            h += row("stability m = (A+D)/2", "m", lambda v: f"{v:.6f}")
            h += row("w at reference plane", "w_ref")
            h += row("waist w₀", "w0")
            h += row("waist from reference", "waist_from_ref")
            h += row("Rayleigh range", "zR")
            h += row("round-trip Gouy phase", "gouy_rt", lambda v: f"{math.degrees(v):.3f}°")
            h += row("transverse mode spacing", "tms", lambda v: f"{v / 1e6:.4f} MHz")
            h += "</table>"
            fsr = summ.get("FSR")
            h += f"<p>Geometric round trip {_fmt_q(summ.get('L_rt_geom'))}, optical {_fmt_q(summ.get('L_rt_opt'))}; "
            h += f"FSR = {fsr / 1e6:.4f} MHz" if fsr else ""
            fin = summ.get("finesse")
            if fin:
                h += f"; finesse F = {fin:.1f}; linewidth (FWHM) = {summ.get('linewidth', 0) / 1e3:.2f} kHz"
            else:
                h += "; finesse not computed (mirror reflectivities missing)"
            h += "</p>"
            notes = ["Finesse/linewidth: from the entered mirror reflectivities and extra round-trip loss only "
                     "(no scatter, absorption in substrates or dispersion)."]
            reso = cav.get("resonator")
            if reso is not None:
                nm = sum(1 for e in reso.elements if e.kind == "mirror")
                if nm % 2 == 1 and nm > 2:
                    notes.append("Odd number of mirrors: the tangential image flip adds π per round trip for odd "
                                 "tangential mode orders; the mode spacing shown does not include it.")
                if any(e.kind == "space" and e.n != 1.0 for e in reso.elements):
                    notes.append("Intracavity medium: mirrors are treated as reflecting inside that medium.")
            h += f"<p style='color:{_tok().text2}'>" + " ".join(notes) + "</p>"
            mm = res.mode_matching.get(cid)
            if mm:
                h += "<h4>Mode matching of the incoming beam (spatial overlap)</h4>"
                h += (f"<p><b>η = {mm['eta'] * 100:.3f} %</b> &nbsp; (perfectly aligned: {mm['eta_aligned'] * 100:.3f} %, "
                      f"misalignment factor {mm['eta_misalignment_factor']:.4f}; offset {self.win.fmt(mm['dx'])}, "
                      f"tilt {mm['dtheta'] * 1e3:.3f} mrad)</p>")
                h += "<table cellspacing=4><tr><th></th><th>incoming t</th><th>cavity t</th><th>incoming s</th><th>cavity s</th></tr>"
                for label, ki, kc in (("w at input mirror", "w_in", "w_cav"), ("R at input mirror", "R_in", "R_cav"),
                                      ("waist w₀", "w0_in", "w0_cav"), ("waist position", "waist_pos_in", "waist_pos_cav")):
                    h += (f"<tr><td>{label}</td><td>{_fmt_q(mm['t'][ki])}</td><td>{_fmt_q(mm['t'][kc])}</td>"
                          f"<td>{_fmt_q(mm['s'][ki])}</td><td>{_fmt_q(mm['s'][kc])}</td></tr>")
                h += (f"<tr><td>1-D overlap</td><td colspan=2>{mm['t']['eta_1d'] * 100:.3f} %</td>"
                      f"<td colspan=2>{mm['s']['eta_1d'] * 100:.3f} %</td></tr></table>")
                h += f"<p style='color:{_tok().text2}'>Assumptions: " + " ".join(mm.get("assumptions", [])) + "</p>"
                h += f"<p><a href='opt:{cid}'>Optimise mode matching…</a></p>"
            elif res.gaussian is None:
                h += ("<p>Mode matching needs Gaussian propagation of the input beam: "
                      "<a href='gauss:on'>enable Gaussian propagation</a>.</p>")
            elif cav.get("beam_hits", 0) == 0:
                h += "<p>No beam enters this cavity through its input coupler (from outside).</p>"
        return h

    def _detector_html(self, res) -> str:
        sc = self.win.scene_model
        h = ""
        for cid, rows in res.detectors.items():
            c = sc.get(cid)
            h += f"<h4>{c.name if c else cid}</h4><ul>"
            for d in rows:
                h += (f"<li>{'chief' if d['chief'] else 'aux'} ray, λ = {d['wavelength'] * 1e9:.1f} nm, "
                      f"P = {d['power']:.4g}, offset {self.win.fmt(d['offset'])}")
                if "w_t" in d:
                    h += f", w_t = {auto_length(d['w_t'])}, w_s = {auto_length(d['w_s'])}"
                h += "</li>"
            h += "</ul>"
        for cid, rows in res.fiber_coupling.items():
            c = sc.get(cid)
            for sid, d in rows.items():
                h += (f"<p><b>{c.name if c else cid}</b>: fibre mode overlap η = {d['eta'] * 100:.2f} % "
                      f"(beam w_t {auto_length(d['w_t'])}, fibre mode radius {auto_length(d['w_fiber'])}), "
                      f"coupled P = {d['coupled_power']:.4g}. {d['note']}</p>")
        return h or "<p>No detector, screen, camera or fibre coupler is hit by a beam.</p>"

    def _constraint_html(self) -> str:
        from ..model import constraints as K
        sc = self.win.scene_model
        if not sc.constraints:
            return "<p>No distance constraints. Select two components and use Edit → Add distance constraint (Ctrl+K).</p>"
        h = "<table cellspacing=4><tr><th>A</th><th>B</th><th>mode</th><th>target</th><th>current</th><th>locked</th></tr>"
        for k in sc.constraints:
            a, b = sc.get(k.a), sc.get(k.b)
            try:
                cur = K.measure(sc, k.a, k.b, k.mode, self.win.result)
            except Exception:
                cur = None
            ok = cur is not None and abs(cur - k.target) < 1e-7
            col = _tok().success if ok else _tok().error
            h += (f"<tr><td>{a.name if a else '?'}</td><td>{b.name if b else '?'}</td><td>{K.MODE_LABELS[k.mode]}</td>"
                  f"<td>{self.win.fmt(k.target)}</td><td style='color:{col}'>{self.win.fmt(cur) if cur is not None else 'unresolved'}</td>"
                  f"<td>{'yes' if k.locked else 'no'}</td></tr>")
        return h + "</table>"
