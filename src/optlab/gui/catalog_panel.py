"""Parts catalogue dock: find real vendor parts by number or description,
read their datasheet values, open the product page, insert them as simulated
components (double click, Insert button or drag onto the table)."""
from __future__ import annotations

import html
import math
from typing import TYPE_CHECKING

from PySide6.QtCore import QByteArray, QMimeData, Qt, QUrl
from PySide6.QtGui import QDesktopServices, QDrag
from PySide6.QtWidgets import (QAbstractItemView, QComboBox, QHBoxLayout, QHeaderView, QLabel, QLineEdit, QPushButton,
                               QSplitter, QTextBrowser, QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget)

from ..catalog import parts as P
from ..catalog.paraxial import efl_bfl
from ..model.component import make_component
from ..model.components import lens_surfaces
from .canvas import MIME_PART

if TYPE_CHECKING:  # pragma: no cover
    from .main_window import MainWindow


class PartTree(QTreeWidget):
    def __init__(self):
        super().__init__()
        self.setColumnCount(3)
        self.setHeaderLabels(["Part", "Description", "f / R"])
        self.setRootIsDecorated(False)
        self.setUniformRowHeights(True)
        self.setDragEnabled(True)
        self.setDragDropMode(QAbstractItemView.DragOnly)
        self.setSelectionMode(QAbstractItemView.SingleSelection)
        h = self.header()
        h.setSectionResizeMode(0, QHeaderView.ResizeToContents)
        h.setSectionResizeMode(1, QHeaderView.Stretch)
        h.setSectionResizeMode(2, QHeaderView.ResizeToContents)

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
    rows = "".join(f"<tr><td style='color:#555;padding-right:8px'>{html.escape(k)}</td>"
                   f"<td>{_cell(k, v)}</td></tr>" for k, v in part.spec_rows())
    notes = "".join(f"<li>{html.escape(n)}</li>" for n in part.notes)
    tid, _ = part.component()
    model = {"catalog_lens": "real spherical surfaces with the glass dispersion of the datasheet (ray trace + Gaussian ABCD)",
             "concave_mirror": "spherical mirror with the published radius and average reflectance",
             "dielectric_mirror": "flat mirror with the published average reflectance",
             "metallic_mirror": "flat metallic mirror with the published average reflectance"}.get(tid, tid)
    extra = computed_focus_text(part, wavelength) if wavelength else ""
    return (f"<h3 style='margin-bottom:2px'>{html.escape(part.part_no)}</h3>"
            f"<div>{html.escape(part.title)}</div>"
            f"<p><a href='{part.url}'>Open product page on thorlabs.com</a></p>"
            f"<table cellspacing=0 cellpadding=1>{rows}</table>{extra}"
            f"<p><b>Simulation model:</b> {html.escape(model)}.</p>"
            + (f"<p><b>Notes</b></p><ul>{notes}</ul>" if notes else ""))


def _cell(key: str, v: str) -> str:
    if key == "Source":
        return f"<a href='{html.escape(v)}'>{html.escape(v)}</a>"
    return html.escape(v)


class CatalogPanel(QWidget):
    def __init__(self, win: "MainWindow"):
        super().__init__()
        self.win = win
        lay = QVBoxLayout(self)
        lay.setContentsMargins(4, 4, 4, 4)
        top = QHBoxLayout()
        self.search = QLineEdit()
        self.search.setPlaceholderText("Part number or description, e.g. LA1509, AC254-100-B, 'plano convex 100', BB1-E03")
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self.refresh)
        self.search.returnPressed.connect(self.insert_current)
        top.addWidget(self.search, 1)
        self.family = QComboBox()
        self.family.addItem("All types", None)
        for k, v in P.FAMILY_NAMES.items():
            self.family.addItem(v, k)
        self.family.currentIndexChanged.connect(self.refresh)
        top.addWidget(self.family)
        lay.addLayout(top)
        split = QSplitter(Qt.Vertical)
        self.tree = PartTree()
        self.tree.currentItemChanged.connect(lambda *_: self.show_details())
        self.tree.itemDoubleClicked.connect(lambda *_: self.insert_current())
        split.addWidget(self.tree)
        self.details = QTextBrowser()
        self.details.setOpenLinks(False)
        self.details.anchorClicked.connect(lambda url: QDesktopServices.openUrl(url))
        split.addWidget(self.details)
        split.setSizes([260, 260])
        lay.addWidget(split, 1)
        btns = QHBoxLayout()
        self.count = QLabel()
        self.count.setStyleSheet("color: gray")
        btns.addWidget(self.count, 1)
        self.btn_link = QPushButton("Product page")
        self.btn_link.clicked.connect(self.open_link)
        btns.addWidget(self.btn_link)
        self.btn_insert = QPushButton("Insert")
        self.btn_insert.setToolTip("Insert the part at the centre of the view (or drag it onto the table)")
        self.btn_insert.clicked.connect(self.insert_current)
        btns.addWidget(self.btn_insert)
        lay.addLayout(btns)
        src = QLabel("Data: Thorlabs product tables (retrieved 2026-12-12). Values as published; check the product "
                     "page for current specifications.")
        src.setWordWrap(True)
        src.setStyleSheet("color: gray; font-size: 8pt")
        lay.addWidget(src)
        self.refresh()

    # ------------------------------------------------------------------
    def current_part(self) -> P.Part | None:
        it = self.tree.currentItem()
        return P.find(it.data(0, Qt.UserRole)) if it is not None else None

    def refresh(self):
        q = self.search.text()
        fam = self.family.currentData()
        res = P.search(q, fam)
        self.tree.clear()
        for p in res:
            s = p.specs
            if "f" in s and p.family != "flat_mirror":
                val = f"{s['f'] * 1e3:g} mm"
            elif "roc" in s:
                val = f"R {s['roc'] * 1e3:g} mm"
            else:
                val = s.get("band_text", "")
            it = QTreeWidgetItem([p.part_no, p.title, val])
            it.setData(0, Qt.UserRole, p.part_no)
            it.setToolTip(1, p.title)
            self.tree.addTopLevelItem(it)
        self.count.setText(f"{len(res)} parts")
        if res:
            self.tree.setCurrentItem(self.tree.topLevelItem(0))
        else:
            self.details.setHtml("<p style='color:gray'>No part found. The catalogue currently holds Thorlabs "
                                 "spherical singlets (N-BK7, UV fused silica), achromatic doublets (-A, -B, -C), "
                                 "concave mirrors and flat broadband dielectric / protected silver mirrors.</p>")

    def _wavelength(self) -> float | None:
        for c in self.win.scene_model.components.values():
            wl = c.params.get("wavelength") if c.ctype.category == "Light sources" else None
            if isinstance(wl, (int, float)) and wl > 0:
                return float(wl)
        return None

    def show_details(self):
        p = self.current_part()
        self.btn_insert.setEnabled(p is not None)
        self.btn_link.setEnabled(p is not None)
        if p is None:
            return
        self.details.setHtml(part_html(p, self._wavelength()))

    def open_link(self):
        p = self.current_part()
        if p is not None:
            QDesktopServices.openUrl(QUrl(p.url))

    def insert_current(self):
        p = self.current_part()
        if p is None:
            return
        self.win.add_catalog_part(p.part_no, None)
