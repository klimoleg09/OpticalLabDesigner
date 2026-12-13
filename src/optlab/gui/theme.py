"""Design system: colour tokens, type scale, spacing and the application
stylesheet (light / dark / system).

The *application* theme styles the widgets only.  The optical-table canvas
has its own appearance (``Scene.table.style``) and never follows this theme;
see ``canvas.CanvasLook``.  All colours used by widgets come from the tokens
below so that a theme change is a single call to :func:`apply_theme`.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from PySide6.QtGui import QColor, QFont, QGuiApplication, QPalette
from PySide6.QtWidgets import QApplication

FONT_FAMILY = "Segoe UI"
FONT_PT = 9.0                 # normal interface text
SPACING = {"xs": 2, "s": 4, "m": 8, "l": 12, "xl": 16}
RADIUS = {"s": 3, "m": 4, "l": 6}
ICON = {"toolbar": 20, "tool": 20, "small": 16}
CONTROL_H = 24                # input / button height (logical px)


@dataclass(frozen=True)
class Tokens:
    name: str
    bg: str               # main application background (behind panels)
    panel: str            # sidebars, docks
    surface: str          # secondary surface: headers, cards, hovered rows
    surface2: str         # pressed / selected rows
    input: str            # text fields
    border: str
    border_strong: str
    text: str
    text2: str            # secondary text
    text3: str            # tertiary / disabled
    accent: str
    accent_text: str      # text on accent
    accent_soft: str      # translucent accent for checked toggles (rgba)
    warning: str
    error: str
    success: str
    tooltip_bg: str
    tooltip_text: str
    extra: dict = field(default_factory=dict)

    @property
    def dark(self) -> bool:
        return QColor(self.bg).lightness() < 128

    def c(self, key: str) -> QColor:
        return QColor(getattr(self, key))


DARK = Tokens(
    name="dark", bg="#171B22", panel="#20262F", surface="#29323E", surface2="#323D4B", input="#151C25",
    border="#394451", border_strong="#4A5768", text="#E7EDF5", text2="#A4B1C0", text3="#6E7B8B",
    accent="#4A9BE0", accent_text="#FFFFFF", accent_soft="rgba(74,155,224,0.22)",
    warning="#E0AC58", error="#E16B72", success="#5DBB7E", tooltip_bg="#29323E", tooltip_text="#E7EDF5")

LIGHT = Tokens(
    name="light", bg="#F3F5F7", panel="#FFFFFF", surface="#E9EDF1", surface2="#DCE3EA", input="#FFFFFF",
    border="#D0D7DE", border_strong="#B5C0CB", text="#24303C", text2="#627180", text3="#9AA5B1",
    accent="#2879BD", accent_text="#FFFFFF", accent_soft="rgba(40,121,189,0.16)",
    warning="#B7791F", error="#C2414B", success="#2F8F57", tooltip_bg="#24303C", tooltip_text="#F3F5F7")

# capability indicators (shared by library, inspector, catalogue)
CAPABILITY = {
    "full": ("#2F9E62", "Ray + Gaussian", "Geometric rays and Gaussian (ABCD) beam propagation are modelled."),
    "geometric": ("#D08A1E", "Rays only", "Geometric ray directions and powers are modelled; the Gaussian beam "
                  "treatment is missing or approximate (see the component's note)."),
    "visual": ("#8A96A3", "Drawing only", "Drawing only: the component has no optical model."),
}

_current: Tokens = LIGHT


def tokens() -> Tokens:
    return _current


def qcolor(value: str):
    """QColor from a token value; understands the CSS ``rgba(r,g,b,a)`` form used by translucent tokens."""
    from PySide6.QtGui import QColor
    v = value.strip()
    if v.startswith("rgba("):
        r, g, b, a = (float(x) for x in v[5:-1].split(","))
        c = QColor(int(r), int(g), int(b))
        c.setAlphaF(a)
        return c
    return QColor(v)


def system_is_dark() -> bool:
    try:
        from PySide6.QtCore import Qt
        return QGuiApplication.styleHints().colorScheme() == Qt.ColorScheme.Dark
    except Exception:  # pragma: no cover - older Qt
        return False


def resolve(mode: str) -> Tokens:
    if mode == "system":
        return DARK if system_is_dark() else LIGHT
    return DARK if mode == "dark" else LIGHT


def ui_font(delta_pt: float = 0.0, bold: bool = False) -> QFont:
    f = QFont(FONT_FAMILY)
    f.setPointSizeF(FONT_PT + delta_pt)
    f.setBold(bold)
    return f


def palette(t: Tokens) -> QPalette:
    pal = QPalette()
    roles = {QPalette.Window: t.bg, QPalette.WindowText: t.text, QPalette.Base: t.input,
             QPalette.AlternateBase: t.surface, QPalette.ToolTipBase: t.tooltip_bg, QPalette.ToolTipText: t.tooltip_text,
             QPalette.Text: t.text, QPalette.Button: t.panel, QPalette.ButtonText: t.text,
             QPalette.BrightText: t.error, QPalette.Highlight: t.accent, QPalette.HighlightedText: t.accent_text,
             QPalette.PlaceholderText: t.text3, QPalette.Link: t.accent, QPalette.LinkVisited: t.accent,
             QPalette.Light: t.surface, QPalette.Midlight: t.border, QPalette.Mid: t.border_strong,
             QPalette.Dark: t.border_strong, QPalette.Shadow: "#000000"}
    for role, col in roles.items():
        pal.setColor(role, QColor(col))
    for role in (QPalette.Text, QPalette.ButtonText, QPalette.WindowText):
        pal.setColor(QPalette.Disabled, role, QColor(t.text3))
    return pal


def stylesheet(t: Tokens) -> str:
    r, rl = RADIUS["m"], RADIUS["l"]
    return f"""
* {{ font-family: "{FONT_FAMILY}"; font-size: {FONT_PT}pt; }}
QMainWindow, QDialog {{ background: {t.bg}; }}
QMainWindow::separator {{ background: {t.border}; width: 1px; height: 1px; }}
QMainWindow::separator:hover {{ background: {t.accent}; }}
QToolTip {{ background: {t.tooltip_bg}; color: {t.tooltip_text}; border: 1px solid {t.border_strong};
            padding: 4px 6px; border-radius: {r}px; }}

/* ---- menus ---- */
QMenuBar {{ background: {t.panel}; color: {t.text}; border-bottom: 1px solid {t.border}; padding: 1px 4px; }}
QMenuBar::item {{ padding: 4px 8px; border-radius: {r}px; background: transparent; }}
QMenuBar::item:selected {{ background: {t.surface}; }}
QMenu {{ background: {t.panel}; color: {t.text}; border: 1px solid {t.border_strong}; padding: 4px; }}
QMenu::item {{ padding: 5px 26px 5px 24px; border-radius: {r}px; }}
QMenu::item:selected {{ background: {t.accent}; color: {t.accent_text}; }}
QMenu::item:disabled {{ color: {t.text3}; }}
QMenu::separator {{ height: 1px; background: {t.border}; margin: 4px 6px; }}
QMenu::section {{ color: {t.text2}; padding: 4px 8px; font-weight: 600; }}
QMenu::indicator {{ width: 14px; height: 14px; left: 5px; }}

/* ---- toolbars ---- */
QToolBar {{ background: {t.panel}; border: none; border-bottom: 1px solid {t.border}; padding: 3px 6px; spacing: 2px; }}
QToolBar[role="tools"] {{ border-bottom: none; border-right: 1px solid {t.border}; padding: 6px 4px; spacing: 3px; }}
QToolBar::separator {{ background: {t.border}; width: 1px; height: 1px; margin: 5px 6px; }}
QToolButton {{ color: {t.text}; background: transparent; border: 1px solid transparent; border-radius: {r}px;
               padding: 3px; }}
QToolButton:hover {{ background: {t.surface}; }}
QToolButton:pressed {{ background: {t.surface2}; }}
QToolButton:checked {{ background: {t.accent_soft}; border-color: {t.accent}; color: {t.text}; }}
QToolButton:disabled {{ color: {t.text3}; }}
QToolButton[popupMode="1"] {{ padding-right: 13px; }}
QToolButton::menu-button {{ border: none; width: 12px; }}
QToolButton::menu-indicator {{ image: none; width: 0px; }}
QToolButton[role="chip"] {{ border: 1px solid {t.border}; padding: 2px 8px; }}
QToolButton[role="chip"]:checked {{ border-color: {t.accent}; }}
QToolButton[role="tab"] {{ border: none; border-radius: 0px; padding: 5px 10px; color: {t.text2};
                           border-bottom: 2px solid transparent; }}
QToolButton[role="tab"]:hover {{ color: {t.text}; background: transparent; }}
QToolButton[role="tab"]:checked {{ color: {t.text}; background: transparent; border-bottom: 2px solid {t.accent}; }}
QToolButton[role="segment"] {{ border: 1px solid {t.border}; border-radius: 0px; padding: 4px 8px; color: {t.text2}; }}
QToolButton[role="segment"]:checked {{ background: {t.accent}; color: {t.accent_text}; border-color: {t.accent}; }}

/* ---- docks ---- */
QDockWidget {{ color: {t.text}; titlebar-close-icon: none; }}
QDockWidget::title {{ background: {t.panel}; padding: 6px 8px; border-bottom: 1px solid {t.border}; text-align: left; }}
QDockWidget > QWidget {{ background: {t.panel}; }}
QWidget[role="panel"] {{ background: {t.panel}; }}
QTabBar {{ qproperty-drawBase: 0; background: {t.panel}; }}
QTabBar::tab {{ background: transparent; color: {t.text2}; padding: 6px 12px; border: none;
               border-bottom: 2px solid transparent; }}
QTabBar::tab:selected {{ color: {t.text}; border-bottom: 2px solid {t.accent}; }}
QTabBar::tab:hover {{ color: {t.text}; }}
QTabWidget::pane {{ border: none; }}

/* ---- inputs ---- */
QLineEdit, QComboBox, QDoubleSpinBox, QSpinBox, QPlainTextEdit, QTextEdit {{
    background: {t.input}; color: {t.text}; border: 1px solid {t.border}; border-radius: {r}px;
    padding: 2px 6px; min-height: {CONTROL_H - 6}px; selection-background-color: {t.accent};
    selection-color: {t.accent_text}; }}
QPlainTextEdit, QTextEdit {{ padding: 4px; }}
QLineEdit:hover, QComboBox:hover, QDoubleSpinBox:hover, QSpinBox:hover {{ border-color: {t.border_strong}; }}
QLineEdit:focus, QComboBox:focus, QDoubleSpinBox:focus, QSpinBox:focus, QPlainTextEdit:focus {{ border-color: {t.accent}; }}
QLineEdit:disabled, QComboBox:disabled, QSpinBox:disabled, QDoubleSpinBox:disabled {{ color: {t.text3};
    background: {t.surface}; }}
QLineEdit[role="search"] {{ padding-left: 8px; border-radius: {rl}px; }}
QLineEdit[role="number"] {{ font-family: "{FONT_FAMILY}"; }}
QComboBox::drop-down {{ border: none; width: 18px; }}
QComboBox QAbstractItemView {{ background: {t.panel}; color: {t.text}; border: 1px solid {t.border_strong};
                               selection-background-color: {t.accent}; selection-color: {t.accent_text}; outline: 0; }}
QAbstractSpinBox::up-button, QAbstractSpinBox::down-button {{ width: 14px; border: none; }}
QPushButton {{ background: {t.surface}; color: {t.text}; border: 1px solid {t.border}; border-radius: {r}px;
               padding: 3px 12px; min-height: {CONTROL_H - 6}px; }}
QPushButton:hover {{ border-color: {t.border_strong}; background: {t.surface2}; }}
QPushButton:pressed {{ background: {t.border}; }}
QPushButton:default, QPushButton[role="primary"] {{ background: {t.accent}; color: {t.accent_text}; border-color: {t.accent}; }}
QPushButton[role="primary"]:hover {{ background: {t.accent}; border-color: {t.text2}; }}
QPushButton:disabled {{ color: {t.text3}; }}
QPushButton[role="flat"] {{ background: transparent; border-color: transparent; color: {t.accent}; padding: 3px 6px; }}
QPushButton[role="flat"]:hover {{ background: {t.surface}; }}
QCheckBox, QRadioButton {{ color: {t.text}; spacing: 6px; }}
QGroupBox {{ border: none; margin-top: 18px; padding: 0px; color: {t.text}; font-weight: 600; }}
QGroupBox::title {{ subcontrol-origin: margin; left: 0px; padding: 0px; color: {t.text2}; }}

/* ---- item views ---- */
QTreeView, QListView, QTableView, QTableWidget, QTreeWidget, QListWidget {{
    background: {t.panel}; color: {t.text}; border: none; alternate-background-color: {t.surface};
    selection-background-color: {t.accent_soft}; selection-color: {t.text}; outline: 0; }}
QTreeView::item, QListView::item {{ padding: 2px 0px; }}
QTreeView::item:hover, QListView::item:hover {{ background: {t.surface}; }}
QTreeView::item:selected, QListView::item:selected, QTableView::item:selected {{ background: {t.accent_soft}; color: {t.text}; }}
QHeaderView::section {{ background: {t.panel}; color: {t.text2}; border: none; border-bottom: 1px solid {t.border};
                        padding: 4px 6px; font-weight: 600; }}
QTextBrowser {{ background: {t.panel}; color: {t.text}; border: none; }}
QScrollArea {{ background: {t.panel}; border: none; }}
QScrollArea > QWidget > QWidget {{ background: {t.panel}; }}

/* ---- scroll bars: slim ---- */
QScrollBar:vertical {{ background: transparent; width: 10px; margin: 0; }}
QScrollBar:horizontal {{ background: transparent; height: 10px; margin: 0; }}
QScrollBar::handle {{ background: {t.border_strong}; border-radius: 4px; min-height: 24px; min-width: 24px; margin: 2px; }}
QScrollBar::handle:hover {{ background: {t.text3}; }}
QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}

/* ---- splitter, status bar, sliders ---- */
QSplitter::handle {{ background: {t.border}; }}
QSplitter::handle:hover {{ background: {t.accent}; }}
QStatusBar {{ background: {t.panel}; color: {t.text2}; border-top: 1px solid {t.border}; }}
QStatusBar::item {{ border: none; }}
QStatusBar QLabel {{ color: {t.text2}; padding: 0px 6px; }}
QStatusBar QComboBox {{ min-height: 16px; padding: 0px 4px; }}
QSlider::groove:horizontal {{ height: 4px; background: {t.border}; border-radius: 2px; }}
QSlider::handle:horizontal {{ width: 12px; margin: -5px 0; border-radius: 6px; background: {t.accent}; }}

/* ---- roles ---- */
QLabel[role="secondary"] {{ color: {t.text2}; }}
QLabel[role="tertiary"] {{ color: {t.text3}; font-size: {FONT_PT - 0.5}pt; }}
QLabel[role="title"] {{ color: {t.text}; font-size: {FONT_PT + 2}pt; font-weight: 600; }}
QLabel[role="section"] {{ color: {t.text2}; font-weight: 600; }}
QLabel[role="metric"] {{ color: {t.text}; font-size: {FONT_PT + 11}pt; font-weight: 600; }}
QLabel[role="badge"] {{ color: {t.text2}; border: 1px solid {t.border}; border-radius: {r}px; padding: 1px 6px; }}
QFrame[role="card"] {{ background: {t.panel}; border: 1px solid {t.border}; border-radius: {rl}px; }}
QFrame[role="overlay"] {{ background: {t.panel}; border: 1px solid {t.border}; border-radius: {rl}px; }}
QFrame[role="header"] {{ background: {t.panel}; border-bottom: 1px solid {t.border}; }}
QFrame[role="divider"] {{ background: {t.border}; max-height: 1px; min-height: 1px; border: none; }}
QToolButton[role="section"] {{ border: none; color: {t.text}; font-weight: 600; padding: 6px 2px; text-align: left; }}
QToolButton[role="section"]:hover {{ background: transparent; color: {t.accent}; }}
QToolButton[role="section"]:checked {{ background: transparent; border: none; }}
QWidget[role="drawerbar"] {{ background: {t.panel}; border-top: 1px solid {t.border}; }}
"""


def apply_theme(mode: str) -> Tokens:
    """Apply ``light`` / ``dark`` / ``system`` to the running QApplication."""
    global _current
    t = resolve(mode)
    _current = t
    app = QApplication.instance()
    if app is None:
        return t
    qss = stylesheet(t)
    if app.property("optlab_qss") == qss:     # unchanged: re-polishing every widget is expensive
        return t
    if app.style().name().lower() != "fusion":
        app.setStyle("Fusion")
    app.setPalette(palette(t))
    app.setFont(ui_font())
    app.setStyleSheet(qss)
    app.setProperty("optlab_qss", qss)
    from . import icons
    icons.clear_cache()
    return t
