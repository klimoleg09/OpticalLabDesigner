"""Application entry point (``optlab`` command / OpticalLabDesigner.exe)."""
from __future__ import annotations

import os
import sys
import traceback


def _excepthook(etype, value, tb):  # pragma: no cover - interactive safety net
    msg = "".join(traceback.format_exception(etype, value, tb))
    sys.stderr.write(msg)
    try:
        from PySide6.QtWidgets import QApplication, QMessageBox
        if QApplication.instance() is not None:
            QMessageBox.critical(None, "Unexpected error",
                                 "An unexpected error occurred. Your work is autosaved every minute.\n\n" + msg[-2000:])
    except Exception:
        pass


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv if argv is None else argv)
    os.environ.setdefault("QT_ENABLE_HIGHDPI_SCALING", "1")
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QGuiApplication, QIcon
    from PySide6.QtWidgets import QApplication

    from .. import APP_NAME
    QGuiApplication.setHighDpiScaleFactorRoundingPolicy(Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
    app = QApplication.instance() or QApplication(argv)
    app.setApplicationName("OpticalLabDesigner")
    app.setOrganizationName("OpticalLabDesigner")
    app.setApplicationDisplayName(APP_NAME)
    icon_path = os.path.join(os.path.dirname(__file__), "..", "resources", "app.ico")
    if os.path.exists(icon_path):
        app.setWindowIcon(QIcon(icon_path))
    sys.excepthook = _excepthook
    from .main_window import MainWindow
    if "--selftest" in argv:
        return _selftest(app, MainWindow, argv)
    path = next((a for a in argv[1:] if not a.startswith("-")), None)
    win = MainWindow()
    if path and os.path.exists(path):
        win.open_project(path)
    elif "--example" in argv:
        from ..model.examples import EXAMPLES
        key = argv[argv.index("--example") + 1] if argv.index("--example") + 1 < len(argv) else "full_table"
        if key in EXAMPLES:
            win.open_example(key)
    win.show()
    return app.exec()


def _selftest(app, MainWindow, argv) -> int:
    """Open every example, simulate, optimise briefly, export PNG/SVG/PDF; write a report.

    ``--selftest <report.txt>`` - used to verify the frozen executable."""
    import tempfile
    i = argv.index("--selftest")
    report = argv[i + 1] if i + 1 < len(argv) else os.path.join(tempfile.gettempdir(), "optlab_selftest.txt")
    lines = []
    ok = True
    try:
        from ..model import optimize as O
        from ..model.examples import EXAMPLES
        from .dialogs import export_image, setup_bounds
        win = MainWindow(restore_prompt=False)
        win.show()
        out_dir = tempfile.mkdtemp(prefix="optlab_selftest_")
        for key in EXAMPLES:
            win.open_example(key)
            app.processEvents()
            n = len(win.result.trace.segments)
            lines.append(f"example {key}: {n} segments, {len(win.result.warnings)} warnings")
        win.open_example("mode_matching")
        cav = next(c.id for c in win.scene_model.components.values() if c.ctype.is_cavity)
        lens = [c.id for c in win.scene_model.components.values() if c.type_id == "thin_lens_pos"]
        vs = [O.OptVariable(cid, "axial", lower=-0.05, upper=0.05) for cid in lens]
        res = O.optimise(win.scene_model.clone(), vs, O.OptSettings(cav, maxiter=8, popsize=6))
        lines.append(f"optimiser: eta {res.eta0:.4f} -> {res.eta_best:.4f}")
        r = setup_bounds(win)
        for ext in ("png", "svg", "pdf"):
            p = os.path.join(out_dir, f"selftest.{ext}")
            export_image(win, p, r, width_px=1200 if ext == "png" else None)
            lines.append(f"export {ext}: {os.path.getsize(p)} bytes")
        import matplotlib
        lines.append(f"matplotlib backend module ok ({matplotlib.__version__})")
        from ..catalog import all_parts
        n_parts = len(all_parts())
        c = win.add_catalog_part("AC254-100-B", (0.2, 0.2))
        if n_parts < 500 or c is None or c.catalog is None:
            raise RuntimeError(f"parts catalogue not available ({n_parts} parts)")
        win.on_model_changed()
        lines.append(f"parts catalogue: {n_parts} parts; inserted {c.name} ({c.type_id})")
        win.undo_stack.setClean()
        win.close()
        win.dispose()
    except Exception:
        ok = False
        lines.append(traceback.format_exc())
    lines.append("SELFTEST " + ("PASSED" if ok else "FAILED"))
    with open(report, "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines) + "\n")
    return 0 if ok else 1


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
