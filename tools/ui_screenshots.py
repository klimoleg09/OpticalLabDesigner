"""Capture the UI states required by the redesign review (docs/screenshots/ui_redesign).

Usage::

    .venv\\Scripts\\python.exe tools\\ui_screenshots.py [out_dir] [--prefix after] [--only 01,03]

The window is grabbed off-screen at 1920 x 1080 logical pixels (state 14:
1366 x 768).  Every value visible in the screenshots is produced by the
real simulation of the bundled example projects - nothing is staged.
Settings are written to a temporary directory, never to the user's profile.
"""
from __future__ import annotations

import argparse
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
os.environ.setdefault("OPTLAB_DATA_DIR", tempfile.mkdtemp(prefix="optlab_shots_"))

from PySide6.QtCore import QPointF, QRectF, QTimer  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from optlab.gui.main_window import MainWindow  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("out", nargs="?", default=str(ROOT / "docs" / "screenshots" / "ui_redesign"))
    ap.add_argument("--prefix", default="after")
    ap.add_argument("--only", default="")
    ap.add_argument("--theme", default="light", choices=("light", "dark"),
                    help="theme for every shot except 01/02 (which always show both)")
    args = ap.parse_args()
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    only = {s.strip() for s in args.only.split(",") if s.strip()}

    app = QApplication.instance() or QApplication(sys.argv)
    win = MainWindow(restore_prompt=False)
    win.animations = False
    win.resize(1920, 1080)
    win.show()
    win.set_theme(args.theme)
    _open_example = win.open_example

    def open_example(key):
        win.undo_stack.setClean()      # shots modify scenes; never stop at the "discard changes?" prompt
        _open_example(key)
    win.open_example = open_example

    def pump(n=10):
        for _ in range(n):
            app.processEvents()

    def shot(key: str, name: str, widget=None):
        if only and key not in only:
            return
        pump()
        (widget or win).grab().save(str(out / f"{args.prefix}_{key}_{name}.png"))
        print("saved", f"{args.prefix}_{key}_{name}.png")

    def want(*keys):
        return not only or any(k in only for k in keys)

    def fresh():
        win.undo_stack.setClean()
        win.new_project()
        win.drawer.collapse()
        pump()

    pump()
    # 01 / 02 empty project in both themes
    if want("01", "02"):
        fresh()
        win.set_theme("light")
        shot("01", "empty_light")
        win.set_theme("dark")
        shot("02", "empty_dark")
        win.set_theme(args.theme)

    # 03 table with lenses and mirrors
    if want("03"):
        win.open_example("full_table")
        win.drawer.collapse()
        win.fit_setup(animate=False)
        shot("03", "table_lenses_mirrors")

    # 04 component gallery
    if want("04"):
        win.open_example("telescope")
        win.drawer.collapse()
        win.sidebar.show_page("components")
        win.library.search.clear()
        shot("04", "component_gallery")

    # 05 / 06 catalogue
    if want("05", "06"):
        win.set_scene(win.default_scene(), None)
        win.drawer.collapse()
        win.show_catalog()
        win.catalog.search.setText("100 mm achromat")
        if hasattr(win.catalog, "btn_filters"):
            win.catalog.btn_filters.setChecked(True)
        pump(20)
        shot("05", "catalogue_search")
        if hasattr(win.catalog, "btn_filters"):
            win.catalog.btn_filters.setChecked(False)
        # 06: the doublet inserted into a real setup and selected (inspector shows the vendor-part card)
        win.open_example("telescope")
        win.drawer.collapse()
        win.show_catalog()
        win.catalog.search.setText("100 mm achromat")
        if hasattr(win.catalog, "select_part"):
            win.catalog.select_part("AC254-100-B")
        comps = sorted(win.scene_model.components.values(), key=lambda c: c.x)
        lenses = [c for c in comps if c.ctype.category == "Lenses"]
        if lenses and comps[-1] is not lenses[-1]:     # free space between the last lens and the detector
            win.add_catalog_part("AC254-100-B", ((lenses[-1].x + comps[-1].x) / 2, lenses[-1].y))
        else:
            win.catalog.insert_current()
        pump(10)
        win.fit_setup(animate=False)
        pump(20)
        shot("06", "catalogue_achromat")
        win.catalog.search.clear()
        win.sidebar.show_page("components")

    # 07 exact placement and distance editing
    if want("07"):
        win.open_example("telescope")
        win.drawer.collapse()
        win.fit_setup(animate=False)
        lenses = [c for c in win.scene_model.components.values() if c.ctype.category == "Lenses"]
        if lenses:
            win._select_ids([lenses[-1].id])
            if hasattr(win, "placement"):
                win.placement.show_for(lenses[-1].id)
        shot("07", "placement_distance")
        if hasattr(win, "placement"):
            win.placement.hide()

    # 08 folded beam path
    if want("08"):
        win.open_example("folded_path")
        win.drawer.collapse()
        win.fit_setup(animate=False)
        shot("08", "folded_path")

    # 09 / 10 / 11 Gaussian beam, plots, collapsed drawer
    if want("09", "10", "11"):
        win.open_example("telescope")
        win.a_gauss.setChecked(True)
        # radii of 0.03-1.3 mm are sub-pixel at a whole-setup zoom: draw them x10 (the canvas badge
        # states "display only"; the computed radii are unchanged - see tests/test_graphics_regression.py)
        win.scale_spin.setValue(10)
        win.drawer.collapse()
        win.fit_setup(animate=False)
        shot("09", "gaussian_beam")
        win.drawer.open("plots")
        pump(20)
        win.fit_setup(animate=False)
        shot("10", "beam_plots_expanded")
        win.drawer.collapse()
        pump()
        shot("11", "drawer_collapsed")

    # 12 cavity mode matching
    if want("12"):
        win.open_example("mode_matching")
        win.a_gauss.setChecked(True)
        win.drawer.open("cavities")
        pump(20)
        win.fit_setup(animate=False)
        shot("12", "mode_matching")
        win.drawer.collapse()

    # 13 selected-region PNG export
    if want("13"):
        win.open_example("four_f")
        win.drawer.collapse()
        win.fit_setup(animate=False)
        r = win.setup_rect() or QRectF(0, -300, 600, 300)
        r = QRectF(r.left(), r.top(), r.width() * 0.6, r.height())
        from optlab.gui.dialogs import ExportDialog
        dlg = ExportDialog(win, r)
        dlg.show()
        pump(20)
        shot("13", "region_export_dialog", dlg)
        dlg.reject()
        from optlab.gui.dialogs import export_image
        p = export_image(win, str(out / f"{args.prefix}_13_region_export_result.png"), r, width_px=1600)
        print("saved", Path(p).name)

    # 14 laptop resolution
    if want("14"):
        win.open_example("telescope")
        win.drawer.collapse()
        win.resize(1366, 768)
        pump(20)
        win.fit_setup(animate=False)
        shot("14", "laptop_1366x768")
        win.resize(1920, 1080)
        pump()

    # 15 canvas-only mode
    if want("15"):
        win.open_example("full_table")
        win.toggle_canvas_only(True)
        pump(20)
        win.fit_setup(animate=False)
        shot("15", "canvas_only")
        win.toggle_canvas_only(False)

    win.undo_stack.setClean()
    win.close()
    win.dispose()
    QTimer.singleShot(0, app.quit)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
