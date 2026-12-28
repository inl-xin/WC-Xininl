# -*- coding: utf-8 -*-
"""
WC-Xininl Material Design 3 dark theme (Google UI language).
Tokens:
- Canvas: #131314
- Surface / Panel / Card: #1E1F20
- Elevated / Hover: #282A2C
- Border: #444746
- Primary Accent: #A8C7FA (Hover: #7CACF8)
- Status: Online #22C55E | Warning #F59E0B | Error/REC #EF4444
"""

from ui.icons import ensure_indicator_assets

_CHEVRON_URL, _CALENDAR_URL = ensure_indicator_assets()

DARK_THEME_QSS = """
/* Global Application Styles */
QWidget {
    background-color: #131314;
    color: #E3E3E3;
    font-family: "Google Sans", Roboto, "Segoe UI", "PingFang SC", "Microsoft YaHei", sans-serif;
    font-size: 13px;
    selection-background-color: #A8C7FA;
    selection-color: #FFFFFF;
}

/* Main Window & Dialogs */
QMainWindow, QDialog {
    background-color: #131314;
}

/* Top Navigation Bar */
QFrame#topNavBar {
    background-color: #131314;
    border-bottom: 1px solid #444746;
    min-height: 54px;
    max-height: 54px;
}

QLabel#appLogo {
    font-size: 16px;
    font-weight: 700;
    color: #E3E3E3;
    padding-left: 12px;
    letter-spacing: 0.3px;
}

QPushButton.navBtn {
    background-color: transparent;
    color: #9AA0A6;
    border: none;
    border: none;
    border-radius: 0px;
    font-size: 13px;
    font-weight: 600;
    padding: 0 14px;
    min-height: 46px;
}

QPushButton.navBtn:hover {
    color: #E3E3E3;
    background-color: rgba(168, 199, 250, 0.08);
}

QPushButton.navBtn:checked {
    color: #D3E3FD;
    border: none;
    border-radius: 20px;
    background-color: rgba(168, 199, 250, 0.18);
}

/* Sidebar & Cards */
QFrame.sidePanel {
    background-color: #1E1F20;
    border-right: 1px solid #444746;
}

QFrame.commandCard {
    background-color: #1E1F20;
    border: 1px solid #444746;
    border-radius: 16px;
}

QGroupBox {
    background-color: #1E1F20;
    border: 1px solid #444746;
    border-radius: 16px;
    margin-top: 14px;
    padding: 14px 10px 10px 10px;
    font-weight: 600;
    color: #C4C7C5;
}

QGroupBox::title {
    subcontrol-origin: margin;
    subcontrol-position: top left;
    left: 10px;
    padding: 0 6px;
    color: #A8C7FA;
    background-color: #131314;
    border-radius: 8px;
}

/* Push Buttons */
QPushButton {
    background-color: #282A2C;
    color: #E3E3E3;
    border: 1px solid #444746;
    border-radius: 20px;
    padding: 4px 10px;
    font-weight: 500;
}

QPushButton:hover {
    background-color: #333537;
    border-color: #A8C7FA;
    color: #FFFFFF;
}

QPushButton:pressed {
    background-color: #152038;
}

QPushButton:focus {
    border-color: #A8C7FA;
}

QPushButton:disabled {
    background-color: #111827;
    color: #9AA0A6;
    border-color: #444746;
}

/* Ghost & Compact Icon Buttons (Tier 3) */
QPushButton.ghostBtn {
    background-color: transparent;
    color: #C4C7C5;
    border: 1px solid transparent;
    border-radius: 20px;
    padding: 4px 8px;
    font-weight: 500;
}

QPushButton.ghostBtn:hover {
    background-color: #282A2C;
    border-color: #444746;
    color: #E3E3E3;
}

QPushButton.iconBtn {
    background-color: #282A2C;
    color: #E3E3E3;
    border: 1px solid #444746;
    border-radius: 20px;
    padding: 0px;
}

QPushButton.iconBtn:hover {
    background-color: #333537;
    border-color: #A8C7FA;
    color: #FFFFFF;
}

/* Tabular Monospace Metadata */
QLabel.monoText {
    font-family: "JetBrains Mono", "Cascadia Mono", "Consolas", monospace;
    color: #9AA0A6;
}

/* Split Screen Pill Buttons */
QPushButton.splitPill {
    background-color: #131314;
    color: #9AA0A6;
    border: 1px solid #444746;
    border-radius: 20px;
    padding: 2px 8px;
    font-family: "JetBrains Mono", "Consolas", monospace;
    font-size: 12px;
    font-weight: 600;
}

QPushButton.splitPill:hover {
    color: #E3E3E3;
    border-color: #A8C7FA;
}

QPushButton.splitPill:checked {
    background-color: #A8C7FA;
    color: #FFFFFF;
    border-color: #A8C7FA;
}

/* Primary Action Buttons */
QPushButton.primaryBtn {
    background-color: #A8C7FA;
    color: #062E6F;
    border: 1px solid #A8C7FA;
    border-radius: 20px;
    font-weight: 600;
}

QPushButton.primaryBtn:hover {
    background-color: #7CACF8;
    border-color: #7CACF8;
}

QPushButton.primaryBtn:pressed {
    background-color: #1D4ED8;
}

/* Danger Buttons */
QPushButton.dangerBtn {
    background-color: rgba(239, 68, 68, 0.16);
    color: #F87171;
    border: 1px solid rgba(239, 68, 68, 0.45);
    border-radius: 20px;
    font-weight: 600;
}

QPushButton.dangerBtn:hover {
    background-color: #EF4444;
    color: #FFFFFF;
    border-color: #EF4444;
}

/* Tree, List & Table Views */
QTreeView, QListView, QTableView, QTreeWidget, QTableWidget {
    background-color: #1E1F20;
    alternate-background-color: #1E1F20;
    border: 1px solid #444746;
    border-radius: 16px;
    color: #E3E3E3;
    gridline-color: #444746;
    show-decoration-selected: 1;
}

QTreeView::item, QListView::item, QTreeWidget::item {
    padding: 6px 6px;
    border-radius: 8px;
}

QTreeView::item:hover, QListView::item:hover, QTreeWidget::item:hover {
    background-color: #282A2C;
}

QTreeView::item:selected, QListView::item:selected, QTreeWidget::item:selected {
    background-color: rgba(168, 199, 250, 0.22);
    color: #FFFFFF;
}

QHeaderView::section {
    background-color: #1E1F20;
    color: #9AA0A6;
    padding: 6px 8px;
    border: none;
    border-bottom: 1px solid #444746;
    border-right: 1px solid #444746;
    font-size: 12px;
    font-weight: 600;
}

/* Inputs, Combos & Monospace Logs */
QLineEdit, QSpinBox, QDateTimeEdit, QComboBox {
    background-color: #131314;
    border: 1px solid #444746;
    border-radius: 20px;
    padding: 3px 8px;
    color: #E3E3E3;
    min-height: 18px;
}

QLineEdit:focus, QSpinBox:focus, QDateTimeEdit:focus, QComboBox:focus {
    border: 1px solid #A8C7FA;
}

QComboBox::drop-down, QDateTimeEdit::drop-down {
    subcontrol-origin: padding;
    subcontrol-position: top right;
    width: 24px;
    border: none;
    border-left: 1px solid #444746;
    background: #1E1F20;
    border-top-right-radius: 5px;
    border-bottom-right-radius: 5px;
}

QComboBox::drop-down:hover, QDateTimeEdit::drop-down:hover {
    background: #282A2C;
}

QComboBox::down-arrow {
    image: url("__CHEVRON_URL__");
    width: 12px;
    height: 12px;
}

QDateTimeEdit::down-arrow {
    image: url("__CALENDAR_URL__");
    width: 13px;
    height: 13px;
}

/* Calendar Popup */
QCalendarWidget {
    background-color: #1E1F20;
    border: 1px solid #444746;
    border-radius: 16px;
}

QCalendarWidget QWidget#qt_calendar_navigationbar {
    background-color: #1E1F20;
    border-bottom: 1px solid #444746;
    padding: 4px;
}

QCalendarWidget QToolButton {
    color: #E3E3E3;
    background-color: #282A2C;
    border: 1px solid #444746;
    border-radius: 8px;
    padding: 3px 8px;
    font-weight: 600;
}

QCalendarWidget QToolButton:hover {
    border-color: #A8C7FA;
    background-color: #333537;
}

QCalendarWidget QAbstractItemView:enabled {
    background-color: #131314;
    color: #E3E3E3;
    selection-background-color: #A8C7FA;
    selection-color: #FFFFFF;
    border: none;
}

QPlainTextEdit, QTextEdit {
    background-color: #090E1A;
    border: 1px solid #444746;
    border-radius: 16px;
    color: #9AA0A6;
    font-family: "JetBrains Mono", "Consolas", monospace;
    font-size: 12px;
    padding: 6px;
}

/* Scrollbars */
QScrollBar:vertical {
    background: #131314;
    width: 8px;
    margin: 0px;
}

QScrollBar::handle:vertical {
    background: #444746;
    min-height: 24px;
    border-radius: 8px;
}

QScrollBar::handle:vertical:hover {
    background: #A8C7FA;
}

QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {
    height: 0px;
}

QScrollBar:horizontal {
    background: #131314;
    height: 8px;
    margin: 0px;
}

QScrollBar::handle:horizontal {
    background: #444746;
    min-width: 24px;
    border-radius: 8px;
}

QScrollBar::handle:horizontal:hover {
    background: #A8C7FA;
}

/* Video Tile Widget (Keep inner viewport clean for HWND/X11 hardware rendering) */
QFrame.videoSlot {
    background-color: #060911;
    border: 1px solid #282A2C;
    border-radius: 8px;
}

QFrame.videoSlot[selected="true"] {
    border: 2px solid #A8C7FA;
}

/* Menus & Tooltips */
QMenu {
    background-color: #1E1F20;
    color: #E3E3E3;
    border: 1px solid #444746;
    border-radius: 16px;
    padding: 4px;
}

QMenu::item {
    padding: 6px 18px 6px 10px;
    border-radius: 8px;
}

QMenu::item:selected {
    background-color: rgba(168, 199, 250, 0.22);
    color: #FFFFFF;
}

QMenu::separator {
    height: 1px;
    background: #444746;
    margin: 4px 8px;
}

QToolTip {
    background-color: #1E1F20;
    color: #E3E3E3;
    border: 1px solid #444746;
    border-radius: 20px;
    padding: 4px 8px;
    font-size: 12px;
}

/* PTZ Directional Buttons */
QPushButton.ptzBtn {
    background-color: #282A2C;
    border: 1px solid #444746;
    border-radius: 16px;
    font-size: 13px;
    font-weight: 700;
    padding: 2px 6px;
    min-width: 34px;
    min-height: 30px;
    color: #C4C7C5;
}

QPushButton.ptzBtn:hover {
    background-color: #333537;
    border-color: #A8C7FA;
    color: #A8C7FA;
}

QPushButton.ptzBtn:pressed {
    background-color: #A8C7FA;
    color: #FFFFFF;
}

/* Splitter Handles */
QSplitter::handle {
    background-color: #444746;
}

QSplitter::handle:hover {
    background-color: #A8C7FA;
}

/* Status Bar */
QStatusBar {
    background-color: #1E1F20;
    color: #9AA0A6;
    border-top: 1px solid #444746;
    font-size: 12px;
}

QStatusBar::item {
    border: none;
}

/* ===== WC-Xininl Material Design 3 redesign layer (Google UI) ===== */
QWidget { font-size: 14px; }
QMainWindow, QDialog { background-color: #131314; }

/* Top app bar */
QFrame#topNavBar {
    background-color: #131314;
    border-bottom: none;
    min-height: 64px; max-height: 64px;
}
QLabel#appLogo { font-size: 20px; font-weight: 600; color: #E3E3E3; padding-left: 4px; letter-spacing: 0px; }
QLabel#brandSubtitle { font-size: 12px; color: #9AA0A6; padding-left: 4px; }

/* Segmented navigation pill */
QFrame#navPill {
    background-color: #1E1F20;
    border: none;
    border-radius: 24px;
}
QPushButton.navBtn {
    background-color: transparent; color: #C4C7C5;
    border: none; border-radius: 20px;
    font-size: 14px; font-weight: 500;
    padding: 0 22px; min-height: 40px;
}
QPushButton.navBtn:hover { background-color: rgba(227,227,227,0.08); color: #E3E3E3; }
QPushButton.navBtn:checked { background-color: #004A77; color: #C2E7FF; border: none; border-radius: 20px; }

/* Side panel as surface container card */
QFrame.sidePanel { background-color: #1E1F20; border-right: none; border-radius: 0px; }
QLabel.sectionTitle { font-size: 16px; font-weight: 600; color: #E3E3E3; }
QLabel.sectionHint { font-size: 12px; color: #9AA0A6; }


/* Buttons: filled / tonal / text */
QPushButton {
    background-color: #282A2C; color: #E3E3E3;
    border: none; border-radius: 20px;
    padding: 8px 18px; font-weight: 500; min-height: 24px;
}
QPushButton:hover { background-color: #333537; color: #FFFFFF; }
QPushButton:pressed { background-color: #3C4043; }
QPushButton:disabled { background-color: #1E1F20; color: #5F6368; }
QPushButton.primaryBtn { background-color: #A8C7FA; color: #062E6F; font-weight: 600; }
QPushButton.primaryBtn:hover { background-color: #C2E7FF; color: #062E6F; }
QPushButton.primaryBtn:pressed { background-color: #7CACF8; }
QPushButton.ghostBtn { background-color: transparent; color: #A8C7FA; }
QPushButton.ghostBtn:hover { background-color: rgba(168,199,250,0.10); }
QPushButton.iconBtn {
    background-color: transparent; border: none; border-radius: 20px;
    padding: 0px; min-height: 36px; min-width: 36px;
}
QPushButton.iconBtn:hover { background-color: rgba(227,227,227,0.08); }
QPushButton.dangerBtn { background-color: #8C1D18; color: #F9DEDC; }
QPushButton.dangerBtn:hover { background-color: #A50E0E; color: #FFFFFF; }
QPushButton.splitPill { border-radius: 16px; padding: 6px 12px; }
QPushButton.splitPill:checked { background-color: #004A77; color: #C2E7FF; }
QPushButton.ptzBtn { border-radius: 16px; background-color: #282A2C; }
QPushButton.ptzBtn:pressed { background-color: #004A77; color: #C2E7FF; }

/* Filled text fields */
QLineEdit, QSpinBox, QDateTimeEdit, QComboBox {
    background-color: #282A2C; color: #E3E3E3;
    border: none; border-bottom: 1px solid #8E918F;
    border-radius: 12px 12px 4px 4px;
    padding: 10px 14px; min-height: 22px;
}
QLineEdit:focus, QSpinBox:focus, QDateTimeEdit:focus {
    border-bottom: 2px solid #A8C7FA; padding-bottom: 9px;
}
QComboBox {
    border: none; border-bottom: none; border-radius: 12px;
}
QComboBox:focus { background-color: #333537; }
QComboBox::drop-down { border: none; background: transparent; }
QComboBox::drop-down, QDateTimeEdit::drop-down { border: none; width: 28px; }

/* Lists & tree: 40px rows, pill selection */
QTreeView, QListView, QTableView, QTreeWidget, QTableWidget {
    background-color: transparent; border: none; outline: none;
}
QTreeView::item, QListView::item, QTreeWidget::item {
    min-height: 38px; border-radius: 20px; padding-left: 8px; margin: 1px 6px;
}
QTreeView::item:hover, QListView::item:hover, QTreeWidget::item:hover {
    background-color: rgba(227,227,227,0.06);
}
QTreeView::item:selected, QListView::item:selected, QTreeWidget::item:selected {
    background-color: #004A77; color: #C2E7FF;
}
QHeaderView::section {
    background-color: #1E1F20; color: #9AA0A6; border: none;
    padding: 10px 12px; font-weight: 600; font-size: 12px;
}

/* Cards & group boxes */
QFrame.commandCard { background-color: #1E1F20; border: none; border-radius: 20px; }
QGroupBox {
    background-color: #1E1F20; border: none; border-radius: 20px;
    margin-top: 16px; padding: 20px 14px 14px 14px; font-weight: 600;
}
QGroupBox::title { color: #A8C7FA; background-color: transparent; left: 14px; }

/* Video slots */
QFrame.videoSlot { background-color: #0E0E0F; border: 1px solid #282A2C; border-radius: 16px; }
QFrame.videoSlot[selected="true"] { border: 2px solid #A8C7FA; }

/* Menus, tooltips, calendar */
QMenu { background-color: #282A2C; border: none; border-radius: 16px; padding: 8px; }
QMenu::item { border-radius: 10px; padding: 8px 28px 8px 14px; min-height: 24px; }
QMenu::item:selected { background-color: #333537; color: #E3E3E3; }
QMenu::separator { height: 1px; background-color: #444746; margin: 6px 10px; }
QToolTip {
    background-color: #E3E3E3; color: #1F1F1F; border: none;
    border-radius: 8px; padding: 6px 10px; font-size: 12px;
}
QCalendarWidget { background-color: #282A2C; border: none; border-radius: 20px; }

/* Scrollbars */
QScrollBar:vertical { background: transparent; width: 10px; margin: 4px 2px; }
QScrollBar::handle:vertical { background-color: #444746; border-radius: 5px; min-height: 36px; }
QScrollBar::handle:vertical:hover { background-color: #5F6368; }
QScrollBar:horizontal { background: transparent; height: 10px; margin: 2px 4px; }
QScrollBar::handle:horizontal { background-color: #444746; border-radius: 5px; min-width: 36px; }

/* Status bar */
QStatusBar { background-color: #1E1F20; color: #9AA0A6; border-top: none; font-size: 12px; }
QSplitter::handle { background-color: #131314; width: 6px; }
QSplitter::handle:hover { background-color: #282A2C; }
/* Search pill (Google search bar) */
QLineEdit.searchPill {
    background-color: #282A2C; color: #E3E3E3;
    border: none; border-bottom: none; border-radius: 24px;
    padding: 10px 18px; font-size: 14px;
    selection-background-color: #004A77; selection-color: #C2E7FF;
}
QLineEdit.searchPill:focus { background-color: #333537; border: 1px solid #A8C7FA; padding: 9px 17px; }
""".replace("__CHEVRON_URL__", _CHEVRON_URL).replace("__CALENDAR_URL__", _CALENDAR_URL)
