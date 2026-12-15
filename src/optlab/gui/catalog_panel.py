"""Parts catalogue dock: find real vendor parts by number or description,
read their datasheet values, open the product page, insert them as simulated
components (double click, Insert button or drag onto the table)."""
from __future__ import annotations

import html
import math
from typing import TYPE_CHECKING

from PySide6.QtCore import QByteArray, QMimeData, QPointF, QRect, QRectF, QSize, Qt, QUrl
from PySide6.QtGui import QColor, QDesktopServices, QDrag, QFont, QFontMetrics, QIcon, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (QAbstractItemView, QApplication, QComboBox, QDoubleSpinBox, QFrame, QGridLayout,
                               QHBoxLayout, QHeaderView, QLabel, QLineEdit, QMenu, QPushButton, QSizePolicy,
                               QSplitter, QStyle, QStyledItemDelegate, QTextBrowser, QToolButton, QTreeWidget,
                               QTreeWidgetItem, QVBoxLayout,
                               QWidget)

from ..catalog import parts as P
from ..catalog.paraxial import efl_bfl
from ..model.component import REGISTRY, make_component
from ..model.components import lens_surfaces
from .canvas import MIME_PART
from .symbols import Style, item_rect, paint_component

if TYPE_CHECKING:  # pragma: no cover
    from .main_window import MainWindow


class PartRowDelegate(QStyledItemDelegate):
    ROW_H = 44

    def sizeHint(self, option, index):
        return QSize(200, self.ROW_H)

    def paint(self, qp: QPainter, option, index):
        from . import theme
        t = theme.tokens()
        tree = self.parent()
        it = tree.itemFromIndex(index)
        r = option.rect
        qp.save()
        qp.setRenderHint(QPainter.Antialiasing)
        selected = bool(option.state & QStyle.State_Selected)
        hover = bool(option.state & QStyle.State_MouseOver)
        if selected or hover:
            qp.setPen(Qt.NoPen)
            qp.setBrush(theme.qcolor(t.accent_soft) if selected else theme.qcolor(t.surface))
            qp.drawRoundedRect(QRectF(r).adjusted(2, 1, -2, -1), 4, 4)
            if selected:
                qp.setPen(QPen(QColor(t.accent), 1))
                qp.setBrush(Qt.NoBrush)
                qp.drawRoundedRect(QRectF(r).adjusted(2.5, 1.5, -2.5, -1.5), 4, 4)
        ic = it.icon(0)
        if not ic.isNull():
            ic.paint(qp, QRect(r.left() + 6, r.top() + 4, 36, 36))
        x = r.left() + 48
        val = it.text(2)
        star = it.text(3)
        f = QFont(option.font)
        fm_w = QFontMetrics(f).horizontalAdvance(val) + (18 if star else 0) + 10
        f.setWeight(QFont.DemiBold)
        qp.setFont(f)
        qp.setPen(QColor(t.text))
        qp.drawText(QRect(x, r.top() + 4, r.width() - (x - r.left()) - fm_w, 18), Qt.AlignLeft | Qt.AlignVCenter,
                    it.text(0))
        f2 = QFont(option.font)
        f2.setPointSizeF(max(7.0, f2.pointSizeF() - 0.5))
        qp.setFont(f2)
        qp.setPen(QColor(t.text2))
        desc = QFontMetrics(f2).elidedText(it.text(1), Qt.ElideRight, r.width() - (x - r.left()) - 8)
        qp.drawText(QRect(x, r.top() + 22, r.width() - (x - r.left()) - 8, 18), Qt.AlignLeft | Qt.AlignVCenter, desc)
        qp.setFont(option.font)
        qp.setPen(QColor(t.text))
        qp.drawText(QRect(r.right() - fm_w, r.top() + 4, fm_w - (22 if star else 6), 18),
                    Qt.AlignRight | Qt.AlignVCenter, val)
        if star:
            qp.setPen(QColor("#e0a800"))
            qp.drawText(QRect(r.right() - 20, r.top() + 4, 16, 18), Qt.AlignCenter, "★")
        qp.restore()


class PartTree(QTreeWidget):
    def __init__(self):
        super().__init__()
        self.setColumnCount(4)
        self.setHeaderLabels(["Part", "Description", "f / R", ""])
        self.setRootIsDecorated(False)
        self.setUniformRowHeights(True)
        self.setDragEnabled(True)
        self.setDragDropMode(QAbstractItemView.DragOnly)
        self.setSelectionMode(QAbstractItemView.SingleSelection)
        h = self.header()
        h.setSectionResizeMode(0, QHeaderView.ResizeToContents)
        h.setSectionResizeMode(1, QHeaderView.Stretch)
        h.setSectionResizeMode(2, QHeaderView.ResizeToContents)
        h.setSectionResizeMode(3, QHeaderView.ResizeToContents)
        self.setAlternatingRowColors(False)
        self.setIndentation(0)
        # compact two-line rows: the delegate paints part number, description, value and star in column 0
        h.setSectionResizeMode(0, QHeaderView.Stretch)
        for col in (1, 2, 3):
            self.setColumnHidden(col, True)
        self.setHeaderHidden(True)
        self.setMouseTracking(True)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setItemDelegateForColumn(0, PartRowDelegate(self))

    def startDrag(self, actions):
        it = self.currentItem()
        if it is None:
            return
        md = QMimeData()
        md.setData(MIME_PART, QByteArray(it.data(0, Qt.UserRole).encode()))
        drag = QDrag(self)
        drag.setMimeData(md)
        drag.exec(Qt.CopyAction)


def computed_focus_text(part: P.Part, wavelength: float) -> str:
    """EFL / BFL computed from the datasheet surfaces at the given wavelength."""
    tid, prm = part.component()
    if tid != "catalog_lens":
        return ""
    c = make_component(tid, **prm)
    radii, thick, mats = lens_surfaces(c)
    f, bfl, _ffl = efl_bfl(radii, thick, mats, wavelength)
    f0, b0, _ = efl_bfl(radii, thick, mats, part.specs["design_wavelength"])
    return (f"<p><b>Computed from the surfaces</b> (paraxial):<br>"
            f"at the design wavelength {part.specs['design_wavelength'] * 1e9:g} nm: EFL = {f0 * 1e3:.2f} mm, "
            f"BFL = {b0 * 1e3:.2f} mm<br>"
            f"at {wavelength * 1e9:g} nm: EFL = {f * 1e3:.2f} mm, BFL = {bfl * 1e3:.2f} mm</p>")


def part_html(part: P.Part, wavelength: float | None = None) -> str:
    from . import theme
    t2 = theme.tokens().text2
    rows = "".join(f"<tr><td style='color:{t2};padding-right:10px'>{html.escape(k)}</td>"
                   f"<td>{_cell(k, v)}</td></tr>" for k, v in part.spec_rows())
    notes = "".join(f"<li>{html.escape(n)}</li>" for n in part.notes)
    tid, _ = part.component()
    model = {"catalog_lens": "real spherical surfaces with the glass dispersion of the datasheet (ray trace + Gaussian ABCD)",
             "concave_mirror": "spherical mirror with the published radius and average reflectance",
             "dielectric_mirror": "flat mirror with the published average reflectance",
             "metallic_mirror": "flat metallic mirror with the published average reflectance"}.get(tid, tid)
    extra = computed_focus_text(part, wavelength) if wavelength else ""
    return (f"<h3 style='margin-bottom:2px'>{html.escape(part.part_no)}</h3>"
            f"<div style='color:{t2}'>{html.escape(part.title)}</div>"
            f"<p><a href='{part.url}'>Product page on thorlabs.com</a></p>"
            f"<table cellspacing=0 cellpadding=1>{rows}</table>{extra}"
            f"<p><b>Simulation model:</b> {html.escape(model)}.</p>"
            + (f"<p><b>Notes</b></p><ul>{notes}</ul>" if notes else ""))


def _cell(key: str, v: str) -> str:
    if key == "Source":
        return f"<a href='{html.escape(v)}'>{html.escape(v)}</a>"
    return html.escape(v)


class PartPreview(QWidget):
    """Large true-scale profile of the selected part with its paraxial focus (design wavelength)."""

    def __init__(self):
        super().__init__()
        self.part: P.Part | None = None
        self.setMinimumHeight(150)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)

    def set_part(self, part: P.Part | None):
        self.part = part
        self.update()

    def sizeHint(self):
        return QSize(300, 170)

    def paintEvent(self, ev):
        from . import theme
        t = theme.tokens()
        qp = QPainter(self)
        qp.setRenderHint(QPainter.Antialiasing)
        r = self.rect().adjusted(1, 1, -1, -1)
        qp.setPen(QPen(QColor(t.border), 1))
        qp.setBrush(QColor(t.surface))
        qp.drawRoundedRect(r, 6, 6)
        p = self.part
        if p is None:
            qp.setPen(QColor(t.text3))
            qp.drawText(r, Qt.AlignCenter, "Select a part to preview its profile")
            return
        tid, prm = p.component()
        c = make_component(tid, **prm)
        ir = item_rect(c)
        s = p.specs
        bfl = None
        if tid == "catalog_lens":
            try:
                radii, thick, mats = lens_surfaces(c)
                _f, bfl, _ = efl_bfl(radii, thick, mats, s["design_wavelength"])
            except Exception:
                bfl = None
        lens_w = r.width() * 0.34
        scale = min(lens_w / max(ir.width(), 1e-3), (r.height() - 44) / max(ir.height(), 1e-3))
        cx = r.left() + r.width() * 0.3
        cy = r.top() + (r.height() - 22) / 2 + 4
        # optical axis
        pen = QPen(QColor(t.text3), 1, Qt.DashLine)
        qp.setPen(pen)
        qp.drawLine(QPointF(r.left() + 10, cy), QPointF(r.right() - 10, cy))
        # paraxial rays to the back focus
        if bfl is not None and math.isfinite(bfl):
            back = cx + ir.right() * scale
            fx = back + bfl * 1000 * scale
            limit = r.right() - 14
            col = QColor("#d1453b")
            col.setAlpha(200)
            qp.setPen(QPen(col, 1.2))
            h = ir.height() / 2 * scale * 0.7
            for yy in (-h, -h / 2, h / 2, h):
                y0 = cy + yy
                qp.drawLine(QPointF(r.left() + 12, y0), QPointF(cx, y0))
                if fx > back + 1:
                    if fx <= limit:
                        qp.drawLine(QPointF(cx, y0), QPointF(fx, cy))
                    else:
                        k = (limit - cx) / (fx - cx)
                        qp.drawLine(QPointF(cx, y0), QPointF(limit, y0 + (cy - y0) * k))
                else:   # diverging lens: virtual focus in front
                    k = (limit - cx) / max(abs(fx - cx), 1e-6)
                    qp.drawLine(QPointF(cx, y0), QPointF(limit, y0 + (y0 - cy) * k))
            if back + 1 < fx <= limit:
                qp.setBrush(col)
                qp.setPen(Qt.NoPen)
                qp.drawEllipse(QPointF(fx, cy), 3, 3)
        qp.save()
        qp.translate(cx, cy)
        qp.scale(scale, scale)
        paint_component(qp, c, Style(t.dark), False)
        qp.restore()
        # dimension caption
        bits = []
        if isinstance(s.get("diameter"), (int, float)):
            bits.append(f"Ø {s['diameter'] * 1e3:g} mm")
        if isinstance(s.get("f"), (int, float)):
            bits.append(f"f {s['f'] * 1e3:g} mm")
        if bfl is not None and math.isfinite(bfl):
            bits.append(f"BFL {bfl * 1e3:.2f} mm @ {s['design_wavelength'] * 1e9:g} nm")
        if isinstance(s.get("roc"), (int, float)):
            bits.append(f"R {s['roc'] * 1e3:g} mm")
        qp.setPen(QColor(t.text2))
        f = QFont(self.font())
        f.setPointSizeF(8)
        qp.setFont(f)
        qp.drawText(QRectF(r.left() + 8, r.bottom() - 22, r.width() - 16, 18), Qt.AlignLeft | Qt.AlignVCenter,
                    "  ·  ".join(bits))


_THUMBS: dict[tuple, QIcon] = {}


def part_icon(part: P.Part, dark: bool) -> QIcon:
    key = (part.part_no, dark)
    ic = _THUMBS.get(key)
    if ic is not None:
        return ic
    tid, prm = part.component()
    c = make_component(tid, **prm)
    ir = item_rect(c)
    size, dpr = 36, 2.0
    pm = QPixmap(int(size * dpr), int(size * dpr))
    pm.setDevicePixelRatio(dpr)
    pm.fill(Qt.transparent)
    qp = QPainter(pm)
    qp.setRenderHint(QPainter.Antialiasing)
    sc = (size - 6) / max(ir.width(), ir.height(), 1e-3)
    qp.translate(size / 2 - ir.center().x() * sc, size / 2 - ir.center().y() * sc)
    qp.scale(sc, sc)
    paint_component(qp, c, Style(dark), False)
    qp.end()
    ic = QIcon(pm)
    _THUMBS[key] = ic
    return ic


def _coating_label(p: P.Part) -> str:
    s = p.specs
    if not s.get("coated") and p.family not in ("flat_mirror", "concave_mirror"):
        return "Uncoated"
    c = str(s.get("coating", "")).strip()
    return c.split("(")[0].strip() or "Coated"


def _material_label(p: P.Part) -> str:
    m = p.specs.get("materials") or []
    return " / ".join(m) if m else "—"


class CatalogPanel(QWidget):
    def __init__(self, win: "MainWindow", *, lens_picker=None):
        super().__init__()
        self.win = win
        self.lens_picker = lens_picker
        lay = QVBoxLayout(self)
        lay.setContentsMargins(8, 8, 8, 6)
        lay.setSpacing(6)
        top = QHBoxLayout()
        top.setSpacing(4)
        self.search = QLineEdit()
        self.search.setProperty("role", "search")
        self.search.setPlaceholderText("Part no. or e.g. '100 mm achromat', '780 nm mirror', 'UVFS'")
        self.search.setClearButtonEnabled(True)
        self._search_action = self.search.addAction(QIcon(), QLineEdit.LeadingPosition)
        self.search.textChanged.connect(self.refresh)
        self.search.returnPressed.connect(self.insert_current)
        top.addWidget(self.search, 1)
        self.btn_filters = QToolButton()
        self.btn_filters.setCheckable(True)
        self.btn_filters.setToolTip("Show filters (type, diameter, glass, coating, focal length, wavelength)")
        self.btn_filters.toggled.connect(lambda v: self.filters.setVisible(v))
        top.addWidget(self.btn_filters)
        lay.addLayout(top)
        self.vendor = QComboBox()
        self.vendor.addItem("All manufacturers", None)
        for vendor in ("Thorlabs", "Hamamatsu"):
            self.vendor.addItem(vendor, vendor)
        lay.addWidget(self.vendor)
        # ---- filters
        self.filters = QFrame()
        self.filters.setProperty("role", "card")
        g = QGridLayout(self.filters)
        g.setContentsMargins(8, 6, 8, 6)
        g.setHorizontalSpacing(6)
        g.setVerticalSpacing(4)
        parts = P.all_parts()
        self.family = QComboBox()
        self.family.addItem("All types", None)
        for k, v in P.FAMILY_NAMES.items():
            self.family.addItem(v, k)
        self.diameter = QComboBox()
        self.diameter.addItem("Any Ø", None)
        for d in sorted({round(p.specs["diameter"] * 1e3, 1) for p in parts if isinstance(p.specs.get("diameter"), (int, float))}):
            inch = {12.7: ' (½")', 25.4: ' (1")', 50.8: ' (2")', 76.2: ' (3")', 6.0: "", 9.0: ""}.get(d, "")
            self.diameter.addItem(f"Ø {d:g} mm{inch}", d)
        self.material = QComboBox()
        self.material.addItem("Any glass", None)
        for m in sorted({_material_label(p) for p in parts}):
            self.material.addItem(m, m)
        self.coating = QComboBox()
        self.coating.addItem("Any coating", None)
        for m in sorted({_coating_label(p) for p in parts}):
            self.coating.addItem(m, m)
        self.sign = QComboBox()
        for lab, v in (("Any sign", None), ("Positive f", 1), ("Negative f", -1)):
            self.sign.addItem(lab, v)
        self.f_min = QDoubleSpinBox()
        self.f_max = QDoubleSpinBox()
        for sp, tip in ((self.f_min, "Minimum |f| in mm (0 = no limit)"), (self.f_max, "Maximum |f| in mm (0 = no limit)")):
            sp.setRange(0, 5000)
            sp.setDecimals(0)
            sp.setSuffix(" mm")
            sp.setSpecialValueText("—")
            sp.setToolTip(tip)
        self.wavelength = QDoubleSpinBox()
        self.wavelength.setRange(0, 20000)
        self.wavelength.setDecimals(0)
        self.wavelength.setSuffix(" nm")
        self.wavelength.setSpecialValueText("any λ")
        self.wavelength.setToolTip("Only parts whose coating band contains this wavelength (uncoated glass always matches)")
        lab = QLabel("|f|")
        lab.setProperty("role", "secondary")
        g.addWidget(self.family, 0, 0, 1, 2)
        g.addWidget(self.diameter, 0, 2, 1, 2)
        g.addWidget(self.material, 1, 0, 1, 2)
        g.addWidget(self.coating, 1, 2, 1, 2)
        g.addWidget(lab, 2, 0)
        frow = QHBoxLayout()
        frow.setSpacing(4)
        frow.addWidget(self.f_min, 1)
        dash = QLabel("–")
        dash.setProperty("role", "secondary")
        frow.addWidget(dash)
        frow.addWidget(self.f_max, 1)
        g.addLayout(frow, 2, 1, 1, 3)
        g.addWidget(self.sign, 3, 0, 1, 2)
        g.addWidget(self.wavelength, 3, 2, 1, 2)
        self.btn_reset = QPushButton("Reset filters")
        self.btn_reset.setProperty("role", "flat")
        self.btn_reset.clicked.connect(self.reset_filters)
        g.addWidget(self.btn_reset, 4, 2, 1, 2, Qt.AlignRight)
        for w in (self.vendor, self.family, self.diameter, self.material, self.coating, self.sign):
            w.currentIndexChanged.connect(self.refresh)
            # long coating / glass names elide instead of widening the sidebar
            w.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
            w.setMinimumContentsLength(6)
            w.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
            w.view().setMinimumWidth(260)
        for w in (self.f_min, self.f_max, self.wavelength):
            w.setMinimumWidth(60)
            w.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        for w in (self.f_min, self.f_max, self.wavelength):
            w.valueChanged.connect(self.refresh)
        self.filters.setVisible(False)
        lay.addWidget(self.filters)
        # ---- results / details
        split = QSplitter(Qt.Vertical)
        split.setChildrenCollapsible(False)
        self.tree = PartTree()
        if lens_picker is not None:
            self.tree.setDragEnabled(False)
        self.tree.setIconSize(QSize(36, 36))
        self.tree.currentItemChanged.connect(lambda *_: self.show_details())
        self.tree.itemDoubleClicked.connect(lambda *_: self.insert_current())
        self.tree.setContextMenuPolicy(Qt.CustomContextMenu)
        self.tree.customContextMenuRequested.connect(self._menu)
        split.addWidget(self.tree)
        det = QWidget()
        dl = QVBoxLayout(det)
        dl.setContentsMargins(0, 4, 0, 0)
        dl.setSpacing(6)
        self.preview = PartPreview()
        dl.addWidget(self.preview)
        acts = QHBoxLayout()
        acts.setSpacing(4)
        self.btn_insert = QPushButton("Replace lens" if lens_picker is not None else "Insert")
        self.btn_insert.setProperty("role", "primary")
        self.btn_insert.setToolTip("Use the selected lens at the current optical reference point"
                                   if lens_picker is not None
                                   else "Insert at the centre of the view (Enter), or drag the part onto the table")
        self.btn_insert.clicked.connect(self.insert_current)
        acts.addWidget(self.btn_insert)
        self.btn_fav = QToolButton()
        self.btn_fav.setCheckable(True)
        self.btn_fav.setToolTip("Add to / remove from favourites (My parts)")
        self.btn_fav.clicked.connect(self.toggle_favorite)
        acts.addWidget(self.btn_fav)
        self.btn_copy = QToolButton()
        self.btn_copy.setToolTip("Copy the part number")
        self.btn_copy.clicked.connect(self.copy_part_no)
        acts.addWidget(self.btn_copy)
        self.btn_link = QToolButton()
        self.btn_link.setToolTip("Open the product page on thorlabs.com")
        self.btn_link.clicked.connect(self.open_link)
        acts.addWidget(self.btn_link)
        acts.addStretch(1)
        self.count = QLabel()
        self.count.setProperty("role", "secondary")
        acts.addWidget(self.count)
        dl.addLayout(acts)
        self.details = QTextBrowser()
        self.details.setOpenLinks(False)
        self.details.setFrameShape(QFrame.NoFrame)
        self.details.anchorClicked.connect(lambda url: QDesktopServices.openUrl(url))
        dl.addWidget(self.details, 1)
        split.addWidget(det)
        split.setSizes([300, 360])
        lay.addWidget(split, 1)
        src = QLabel("Data: Thorlabs and Hamamatsu product tables. "
                     "Check the product page for current specifications.")
        src.setWordWrap(True)
        src.setProperty("role", "tertiary")
        lay.addWidget(src)
        self.restyle()
        self.refresh()

    # ------------------------------------------------------------------ appearance
    def restyle(self):
        from . import icons
        self._search_action.setIcon(icons.icon("search", 16))
        self.btn_filters.setIcon(icons.icon("settings", 16))
        self.btn_copy.setIcon(icons.icon("copy", 16))
        self.btn_link.setIcon(icons.icon("link", 16))
        self.refresh_favorites()
        if getattr(self, "_thumb_dark", None) not in (None, self.win.dark):
            self.refresh()          # thumbnails are cached per theme
        self._thumb_dark = self.win.dark
        self.preview.update()

    def refresh_favorites(self):
        from . import icons
        p = self.current_part()
        fav = p is not None and p.part_no in self.win.favorite_parts
        self.btn_fav.setChecked(fav)
        self.btn_fav.setIcon(icons.icon("star_on" if fav else "star", 16))
        for i in range(self.tree.topLevelItemCount()):
            it = self.tree.topLevelItem(i)
            it.setText(3, "★" if it.data(0, Qt.UserRole) in self.win.favorite_parts else "")

    # ------------------------------------------------------------------ data
    def current_part(self) -> P.Part | None:
        it = self.tree.currentItem()
        return P.find(it.data(0, Qt.UserRole)) if it is not None else None

    def reset_filters(self):
        for w in (self.vendor, self.family, self.diameter, self.material, self.coating, self.sign):
            w.blockSignals(True)
            w.setCurrentIndex(0)
            w.blockSignals(False)
        for w in (self.f_min, self.f_max, self.wavelength):
            w.blockSignals(True)
            w.setValue(0)
            w.blockSignals(False)
        self.refresh()

    def _filtered(self) -> list[P.Part]:
        res = P.search(self.search.text(), self.family.currentData(), limit=len(P.all_parts()) + 1,
                       vendor=self.vendor.currentData())
        d, mat, coat, sign = (self.diameter.currentData(), self.material.currentData(), self.coating.currentData(),
                              self.sign.currentData())
        fmin, fmax, wl = self.f_min.value(), self.f_max.value(), self.wavelength.value()
        out = []
        for p in res:
            if self.lens_picker is not None and not is_catalogue_lens(p):
                continue
            s = p.specs
            f = s.get("f") if isinstance(s.get("f"), (int, float)) else None
            if d is not None and not (isinstance(s.get("diameter"), (int, float)) and abs(s["diameter"] * 1e3 - d) < 0.05):
                continue
            if mat is not None and _material_label(p) != mat:
                continue
            if coat is not None and _coating_label(p) != coat:
                continue
            if sign is not None and (f is None or f * sign <= 0):
                continue
            if fmin > 0 and (f is None or abs(f) * 1e3 < fmin):
                continue
            if fmax > 0 and (f is None or abs(f) * 1e3 > fmax):
                continue
            if wl > 0 and not P._token_matches(p, "nm", wl):
                continue
            out.append(p)
        return out

    def active_filter_count(self) -> int:
        n = sum(1 for w in (self.vendor, self.family, self.diameter, self.material, self.coating, self.sign)
                if w.currentIndex() > 0)
        return n + sum(1 for w in (self.f_min, self.f_max, self.wavelength) if w.value() > 0)

    def refresh(self):
        prev = self.current_part()
        res = self._filtered()
        dark = self.win.dark
        self.tree.setUpdatesEnabled(False)
        self.tree.clear()
        favs = set(self.win.favorite_parts)
        for p in res:
            s = p.specs
            if "f" in s and p.family != "flat_mirror":
                val = f"f {s['f'] * 1e3:g} mm"
            elif "roc" in s:
                val = f"R {s['roc'] * 1e3:g} mm"
            else:
                val = s.get("band_text", "")
            it = QTreeWidgetItem([p.part_no, p.title, val, "★" if p.part_no in favs else ""])
            it.setData(0, Qt.UserRole, p.part_no)
            it.setIcon(0, part_icon(p, dark))
            it.setToolTip(0, f"{p.part_no}: {p.title}\nDouble-click or Enter to insert; drag onto the table.")
            it.setToolTip(1, p.title)
            self.tree.addTopLevelItem(it)
        self.tree.setUpdatesEnabled(True)
        nf = self.active_filter_count()
        self.count.setText(f"{len(res)} part{'s' if len(res) != 1 else ''}" + (f" · {nf} filter{'s' if nf > 1 else ''}" if nf else ""))
        self.btn_filters.setText(f" {nf}" if nf else "")
        self.btn_filters.setToolButtonStyle(Qt.ToolButtonTextBesideIcon if nf else Qt.ToolButtonIconOnly)
        if res:
            idx = 0
            if prev is not None:
                for i, p in enumerate(res):
                    if p.part_no == prev.part_no:
                        idx = i
                        break
            self.tree.setCurrentItem(self.tree.topLevelItem(idx))
        else:
            self.preview.set_part(None)
            self.details.setHtml("<p>No part found. Try fewer words or reset the filters.</p>")
            self.btn_insert.setEnabled(False)

    def select_part(self, part_no: str):
        for i in range(self.tree.topLevelItemCount()):
            it = self.tree.topLevelItem(i)
            if it.data(0, Qt.UserRole) == part_no:
                self.tree.setCurrentItem(it)
                self.tree.scrollToItem(it)
                return True
        self.reset_filters()
        self.search.setText(part_no)
        return self.current_part() is not None and self.current_part().part_no == part_no

    def _wavelength(self) -> float | None:
        for c in self.win.scene_model.components.values():
            wl = c.params.get("wavelength") if c.ctype.category == "Light sources" else None
            if isinstance(wl, (int, float)) and wl > 0:
                return float(wl)
        return None

    def show_details(self):
        p = self.current_part()
        for b in (self.btn_insert, self.btn_link, self.btn_copy, self.btn_fav):
            b.setEnabled(p is not None)
        self.preview.set_part(p)
        self.refresh_favorites()
        if p is None:
            return
        self.details.setHtml(part_html(p, self._wavelength()))

    # ------------------------------------------------------------------ actions
    def open_link(self):
        p = self.current_part()
        if p is not None:
            QDesktopServices.openUrl(QUrl(p.url))

    def copy_part_no(self):
        p = self.current_part()
        if p is not None:
            QApplication.clipboard().setText(p.part_no)
            self.win.message(f"Copied {p.part_no}", 2500)

    def toggle_favorite(self):
        p = self.current_part()
        if p is not None:
            self.win.toggle_favorite("part", p.part_no)

    def _menu(self, pos):
        it = self.tree.itemAt(pos)
        if it is None:
            return
        self.tree.setCurrentItem(it)
        p = self.current_part()
        m = QMenu(self)
        m.addAction(self.btn_insert.text(), self.insert_current)
        if self.lens_picker is None and is_catalogue_lens(p):
            selection = self.win.selected_components()
            if len(selection) == 1 and selection[0].ctype.category == "Lenses":
                m.addAction("Replace selected lens", lambda: self.win.replace_lens_from_catalogue(selection[0].id, p))
        m.addAction("Remove from favourites" if p.part_no in self.win.favorite_parts else "Add to favourites",
                    self.toggle_favorite)
        m.addAction("Copy part number", self.copy_part_no)
        m.addAction("Open product page", self.open_link)
        m.exec(self.tree.viewport().mapToGlobal(pos))

    def insert_current(self):
        p = self.current_part()
        if p is None:
            return
        if self.lens_picker is None:
            self.win.add_catalog_part(p.part_no, None)
        elif is_catalogue_lens(p):
            self.lens_picker(p)


def is_catalogue_lens(part):
    tid, _ = part.component()
    return REGISTRY[tid].category == "Lenses"
