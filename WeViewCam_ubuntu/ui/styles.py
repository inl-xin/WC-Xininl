# -*- coding: utf-8 -*-
"""
WC-Xininl Material Design 3 dark theme (Google UI language), single layer.

Tokens (only these surfaces are painted; everything else is transparent and
inherits its card/panel background, so no mismatched color blocks):
- Canvas #131314 | Surface #1E1F20 | Container #282A2C | Container-high #333537
- Primary #A8C7FA | On-primary #062E6F | Secondary container #004A77 / #C2E7FF
- Text #E3E3E3 | Secondary text #9AA0A6 | Outline/divider #444746
"""

from ui.icons import ensure_indicator_assets

_CHEVRON_URL, _CALENDAR_URL, _CHECK_URL = ensure_indicator_assets()

DARK_THEME_QSS = """
/* ---------- Base: no background on generic widgets ---------- */
QWidget {
    color: #E3E3E3;
    font-family: "Google Sans", Roboto, "Segoe UI", "PingFang SC", "Microsoft YaHei", sans-serif;
    font-size: 14px;
    selection-background-color: #004A77;
    selection-color: #C2E7FF;
}
QMainWindow, QDialog { background-color: #131314; }
QWidget.pageSurface { background-color: #131314; }
QLabel, QCheckBox, QRadioButton, QFrame, QGroupBox, QScrollArea,
QStackedWidget, QTabWidget::pane, QSplitter, QToolBar {
    background-color: transparent;
}
QLabel { color: #E3E3E3; }
QLabel.monoText { font-family: "JetBrains Mono", "Cascadia Mono", Consolas, monospace; color: #9AA0A6; }
QLabel.sectionTitle { font-size: 16px; font-weight: 600; color: #E3E3E3; }
QLabel.sectionHint { font-size: 12px; color: #9AA0A6; }
QWidget:disabled { color: #5F6368; }

/* ---------- Top app bar & segmented navigation ---------- */
QFrame#topNavBar { background-color: #131314; border: none; min-height: 64px; max-height: 64px; }
QLabel#appLogo { font-size: 20px; font-weight: 600; color: #E3E3E3; padding-left: 4px; }
QLabel#brandSubtitle { font-size: 12px; color: #9AA0A6; padding-left: 4px; }
QFrame#navPill { background-color: #1E1F20; border: none; border-radius: 24px; }
QPushButton.navBtn {
    background-color: transparent; color: #9AA0A6; border: none; border-radius: 20px;
    font-size: 14px; font-weight: 500; padding: 0 22px; min-height: 40px;
}
QPushButton.navBtn:hover { background-color: #282A2C; color: #E3E3E3; }
QPushButton.navBtn:checked { background-color: #004A77; color: #C2E7FF; }

/* ---------- Panels & cards (20px radius) ---------- */
.sidePanel, QFrame#playbackLeftPanel {
    background-color: #1E1F20; border: none; border-radius: 20px;
}
QFrame.commandCard { background-color: #1E1F20; border: none; border-radius: 20px; }
QFrame#playbackCtrlBar { background-color: #1E1F20; border: none; border-radius: 24px; }
QFrame#liveToolBar { background-color: #1E1F20; border: none; border-radius: 26px; }
QGroupBox {
    background-color: #1E1F20; border: none; border-radius: 20px;
    margin-top: 14px; padding: 18px 16px 16px 16px;
    font-weight: 600; color: #E3E3E3;
}
QGroupBox::title {
    subcontrol-origin: margin; subcontrol-position: top left;
    left: 16px; top: 2px; padding: 0 4px;
    color: #A8C7FA; background-color: transparent; font-size: 14px;
}

/* ---------- Buttons: pill, 40px touch target ---------- */
QPushButton {
    background-color: #282A2C; color: #E3E3E3; border: none; border-radius: 20px;
    padding: 8px 18px; min-height: 24px; font-weight: 500;
}
QPushButton:hover { background-color: #333537; color: #FFFFFF; }
QPushButton:pressed { background-color: #444746; }
QPushButton:focus { border: 1px solid #A8C7FA; padding: 7px 17px; }
QPushButton:disabled { background-color: #1E1F20; color: #5F6368; }
QPushButton:checked { background-color: #004A77; color: #C2E7FF; }
QPushButton.primaryBtn { background-color: #A8C7FA; color: #062E6F; font-weight: 600; }
QPushButton.primaryBtn:hover { background-color: #C2E7FF; color: #062E6F; }
QPushButton.primaryBtn:pressed { background-color: #7CACF8; color: #062E6F; }
QPushButton.primaryBtn:disabled { background-color: #282A2C; color: #5F6368; }
QPushButton.ghostBtn { background-color: transparent; color: #A8C7FA; }
QPushButton.ghostBtn:hover { background-color: #282A2C; color: #C2E7FF; }
QPushButton.iconBtn {
    background-color: transparent; border: none; border-radius: 20px;
    padding: 0px; min-width: 40px; min-height: 40px;
}
QPushButton.iconBtn:hover { background-color: #282A2C; }
QPushButton.iconBtn:pressed { background-color: #333537; }
QPushButton.dangerBtn { background-color: #8C1D18; color: #F9DEDC; font-weight: 600; }
QPushButton.dangerBtn:hover { background-color: #A50E0E; color: #FFFFFF; }
QPushButton.splitPill {
    background-color: #282A2C; color: #9AA0A6; border-radius: 18px;
    padding: 4px 10px; min-height: 28px;
    font-family: "JetBrains Mono", Consolas, monospace; font-size: 12px; font-weight: 600;
}
QPushButton.splitPill:hover { background-color: #333537; color: #E3E3E3; }
QPushButton.splitPill:checked { background-color: #004A77; color: #C2E7FF; }
QPushButton.ptzBtn {
    background-color: #282A2C; color: #E3E3E3; border-radius: 16px;
    padding: 4px 8px; min-width: 40px; min-height: 36px; font-weight: 600;
}
QPushButton.ptzBtn:hover { background-color: #333537; color: #A8C7FA; }
QPushButton.ptzBtn:pressed { background-color: #004A77; color: #C2E7FF; }
QPushButton.compactBtn { padding: 4px 12px; min-height: 24px; border-radius: 16px; font-size: 13px; }
QToolButton {
    background-color: transparent; color: #E3E3E3; border: none; border-radius: 20px;
    padding: 8px 12px; min-height: 24px;
}
QToolButton:hover { background-color: #282A2C; }
QToolButton:checked { background-color: #004A77; color: #C2E7FF; }

/* ---------- Filled text fields ---------- */
QLineEdit, QSpinBox, QDoubleSpinBox, QDateEdit, QDateTimeEdit, QTimeEdit {
    background-color: #282A2C; color: #E3E3E3;
    border: none; border-bottom: 1px solid #9AA0A6;
    border-radius: 12px 12px 4px 4px;
    padding: 10px 14px; min-height: 22px;
    selection-background-color: #004A77; selection-color: #C2E7FF;
}
QLineEdit:hover, QSpinBox:hover, QDateEdit:hover, QDateTimeEdit:hover { background-color: #333537; }
QLineEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus,
QDateEdit:focus, QDateTimeEdit:focus, QTimeEdit:focus {
    background-color: #333537; border-bottom: 2px solid #A8C7FA; padding-bottom: 9px;
}
QLineEdit:disabled, QSpinBox:disabled, QDateEdit:disabled { background-color: #1E1F20; color: #5F6368; }
QLineEdit.searchPill {
    background-color: #282A2C; border: 1px solid #282A2C; border-bottom: 1px solid #282A2C; border-radius: 22px;
    padding: 10px 18px; font-size: 14px;
}
QLineEdit.searchPill:hover { background-color: #333537; }
QLineEdit.searchPill:focus { background-color: #333537; border: 1px solid #A8C7FA; border-bottom: 1px solid #A8C7FA; border-radius: 22px; padding: 10px 18px; }
QPlainTextEdit, QTextEdit {
    background-color: #282A2C; color: #E3E3E3; border: none; border-radius: 16px;
    padding: 10px 12px; font-family: "JetBrains Mono", Consolas, monospace; font-size: 12px;
    selection-background-color: #004A77; selection-color: #C2E7FF;
}
QPlainTextEdit:focus, QTextEdit:focus { background-color: #333537; }

/* Combo box: filled pill + M3 popup */
QComboBox {
    background-color: #282A2C; color: #E3E3E3; border: none; border-radius: 12px;
    padding: 10px 36px 10px 14px; min-height: 22px;
}
QComboBox:hover, QComboBox:focus { background-color: #333537; }
QComboBox:disabled { background-color: #1E1F20; color: #5F6368; }
QComboBox::drop-down { subcontrol-origin: padding; subcontrol-position: top right; width: 32px; border: none; background: transparent; }
QComboBox::down-arrow { image: url("__CHEVRON_URL__"); width: 12px; height: 12px; }
QComboBox QAbstractItemView {
    background-color: #282A2C; color: #E3E3E3; border: none; border-radius: 16px;
    padding: 8px; outline: none;
    selection-background-color: #004A77; selection-color: #C2E7FF;
}
QComboBox QAbstractItemView::item { min-height: 36px; border-radius: 12px; padding-left: 10px; }
QComboBox QAbstractItemView::item:hover { background-color: #333537; }
QDateEdit::drop-down, QDateTimeEdit::drop-down {
    subcontrol-origin: padding; subcontrol-position: top right; width: 32px; border: none; background: transparent;
}
QDateEdit::down-arrow, QDateTimeEdit::down-arrow { image: url("__CALENDAR_URL__"); width: 13px; height: 13px; }
QSpinBox::up-button, QSpinBox::down-button,
QDoubleSpinBox::up-button, QDoubleSpinBox::down-button {
    subcontrol-origin: border; width: 24px; border: none; background: transparent;
}
QSpinBox::up-button:hover, QSpinBox::down-button:hover { background-color: #333537; border-radius: 8px; }

/* ---------- Checkbox / radio ---------- */
QCheckBox, QRadioButton { spacing: 10px; color: #E3E3E3; min-height: 36px; }
QCheckBox::indicator, QRadioButton::indicator { width: 20px; height: 20px; }
QCheckBox::indicator {
    border: 2px solid #9AA0A6; border-radius: 5px; background-color: transparent;
}
QCheckBox::indicator:hover { border-color: #E3E3E3; background-color: #282A2C; }
QCheckBox::indicator:checked { background-color: #A8C7FA; border-color: #A8C7FA; image: url("__CHECK_URL__"); }
QCheckBox::indicator:disabled { border-color: #444746; }
QRadioButton::indicator { border: 2px solid #9AA0A6; border-radius: 11px; background-color: transparent; }
QRadioButton::indicator:hover { border-color: #E3E3E3; background-color: #282A2C; }
QRadioButton::indicator:checked { background-color: #A8C7FA; border-color: #A8C7FA; }

/* ---------- Lists, trees, tables: 40px rows, pill selection ---------- */
QTreeView, QListView, QTableView, QTreeWidget, QTableWidget, QListWidget {
    background-color: transparent; alternate-background-color: transparent;
    border: none; outline: none; color: #E3E3E3; gridline-color: #444746;
    show-decoration-selected: 1;
}
QTreeView::item, QListView::item, QTreeWidget::item, QListWidget::item {
    min-height: 38px; border-radius: 20px; padding: 2px 10px; margin: 1px 4px;
}
QTableView::item, QTableWidget::item { min-height: 38px; padding: 2px 10px; }
QTreeView::item:hover, QListView::item:hover, QTreeWidget::item:hover,
QListWidget::item:hover, QTableView::item:hover, QTableWidget::item:hover {
    background-color: #282A2C;
}
QTreeView::item:selected, QListView::item:selected, QTreeWidget::item:selected,
QListWidget::item:selected, QTableView::item:selected, QTableWidget::item:selected {
    background-color: #004A77; color: #C2E7FF;
}
QTreeView::branch { background: transparent; }
QHeaderView { background-color: transparent; border: none; }
QHeaderView::section {
    background-color: #1E1F20; color: #9AA0A6; border: none;
    border-bottom: 1px solid #444746;
    padding: 10px 12px; font-weight: 600; font-size: 12px; min-height: 20px;
}
QTableCornerButton::section { background-color: #1E1F20; border: none; }

/* ---------- Tabs ---------- */
QTabWidget::pane { border: none; top: 0px; }
QTabBar { background-color: transparent; }
QTabBar::tab {
    background-color: transparent; color: #9AA0A6; border: none;
    border-bottom: 3px solid transparent; border-radius: 12px 12px 0 0;
    padding: 10px 20px; min-height: 24px; font-weight: 500;
}
QTabBar::tab:hover { background-color: #282A2C; color: #E3E3E3; }
QTabBar::tab:selected { color: #A8C7FA; border-bottom: 3px solid #A8C7FA; }

/* ---------- Slider & progress (M3) ---------- */
QSlider::groove:horizontal { height: 4px; border-radius: 2px; background-color: #444746; }
QSlider::sub-page:horizontal { height: 4px; border-radius: 2px; background-color: #A8C7FA; }
QSlider::add-page:horizontal { height: 4px; border-radius: 2px; background-color: #444746; }
QSlider::handle:horizontal {
    width: 20px; height: 20px; margin: -8px 0; border-radius: 10px;
    background-color: #A8C7FA; border: none;
}
QSlider::handle:horizontal:hover { background-color: #C2E7FF; }
QSlider::groove:vertical { width: 4px; border-radius: 2px; background-color: #444746; }
QSlider::sub-page:vertical { width: 4px; border-radius: 2px; background-color: #444746; }
QSlider::add-page:vertical { width: 4px; border-radius: 2px; background-color: #A8C7FA; }
QSlider::handle:vertical {
    width: 20px; height: 20px; margin: 0 -8px; border-radius: 10px;
    background-color: #A8C7FA; border: none;
}
QProgressBar {
    background-color: #282A2C; border: none; border-radius: 8px;
    min-height: 8px; text-align: center; color: #E3E3E3; font-size: 12px;
}
QProgressBar::chunk { background-color: #A8C7FA; border-radius: 8px; }

/* ---------- Scrollbars: thin, floating ---------- */
QScrollBar:vertical { background: transparent; width: 10px; margin: 4px 2px; }
QScrollBar::handle:vertical { background-color: #444746; border-radius: 5px; min-height: 36px; }
QScrollBar::handle:vertical:hover { background-color: #9AA0A6; }
QScrollBar:horizontal { background: transparent; height: 10px; margin: 2px 4px; }
QScrollBar::handle:horizontal { background-color: #444746; border-radius: 5px; min-width: 36px; }
QScrollBar::handle:horizontal:hover { background-color: #9AA0A6; }
QScrollBar::add-line, QScrollBar::sub-line { width: 0px; height: 0px; background: transparent; }
QScrollBar::add-page, QScrollBar::sub-page { background: transparent; }

/* ---------- Video slots & OSD ---------- */
QFrame.videoSlot, QFrame#videoSlot {
    background-color: #131314; border: 1px solid #282A2C; border-radius: 16px;
}
QFrame.videoSlot[selected="true"], QFrame#videoSlot[selected="true"] {
    border: 2px solid #A8C7FA;
}
QFrame.videoOsd { background-color: rgba(19, 19, 20, 0.72); border: none; border-radius: 12px; }

/* ---------- Menus, tooltips, calendar, dialogs ---------- */
QMenu { background-color: #282A2C; color: #E3E3E3; border: none; border-radius: 16px; padding: 8px; }
QMenu::item { border-radius: 10px; padding: 8px 28px 8px 14px; min-height: 24px; }
QMenu::item:selected { background-color: #333537; color: #E3E3E3; }
QMenu::item:disabled { color: #5F6368; }
QMenu::separator { height: 1px; background-color: #444746; margin: 6px 10px; }
QToolTip {
    background-color: #E3E3E3; color: #131314; border: none;
    border-radius: 8px; padding: 6px 10px; font-size: 12px;
}
QCalendarWidget { background-color: #282A2C; border: none; border-radius: 20px; }
QCalendarWidget QWidget { background-color: #282A2C; }
QCalendarWidget QWidget#qt_calendar_navigationbar { background-color: #282A2C; border-bottom: 1px solid #444746; }
QCalendarWidget QToolButton { color: #E3E3E3; background-color: transparent; border-radius: 16px; padding: 6px 10px; }
QCalendarWidget QToolButton:hover { background-color: #333537; }
QCalendarWidget QAbstractItemView {
    background-color: #282A2C; color: #E3E3E3; border: none; outline: none;
    selection-background-color: #004A77; selection-color: #C2E7FF;
}
QMessageBox { background-color: #1E1F20; }
QMessageBox QLabel { background-color: transparent; color: #E3E3E3; }
QDialogButtonBox QPushButton { min-width: 88px; }

/* ---------- Status bar & splitter ---------- */
QStatusBar { background-color: #1E1F20; color: #9AA0A6; border: none; font-size: 12px; min-height: 32px; }
QStatusBar::item { border: none; }
QStatusBar QLabel { background-color: transparent; color: #9AA0A6; }
QSplitter::handle { background-color: transparent; width: 8px; height: 8px; }
QSplitter::handle:hover { background-color: #282A2C; border-radius: 4px; }
""".replace("__CHEVRON_URL__", _CHEVRON_URL).replace("__CALENDAR_URL__", _CALENDAR_URL).replace("__CHECK_URL__", _CHECK_URL)
