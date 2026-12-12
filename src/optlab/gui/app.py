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


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
