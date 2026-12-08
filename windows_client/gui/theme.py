"""Google Drive-inspired Light & Dark Material themes for Telegram Drive."""
from __future__ import annotations

import winreg


def detect_system_dark_mode() -> bool:
    """Detect whether Windows 10/11 AppsUseLightTheme is disabled (dark mode)."""
    try:
        key = winreg.OpenKey(
            winreg.HKEY_CURRENT_USER,
            r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize",
        )
        value, _ = winreg.QueryValueEx(key, "AppsUseLightTheme")
        winreg.CloseKey(key)
        return int(value) == 0
    except OSError:
        return True


LIGHT_QSS = """
QMainWindow, QWidget {
    background-color: #f8fafd;
    color: #1f1f1f;
    font-family: "Segoe UI", "Google Sans", system-ui, sans-serif;
    font-size: 13px;
}

QFrame#TopBar {
    background-color: #f8fafd;
    border: none;
}

QLineEdit#DriveSearchBar {
    background-color: #e9eef6;
    color: #1f1f1f;
    border: 1px solid transparent;
    border-radius: 22px;
    padding: 8px 18px;
    font-size: 14px;
    min-height: 24px;
}
QLineEdit#DriveSearchBar:focus {
    background-color: #ffffff;
    border: 1px solid #0b57d0;
}

QFrame#SidebarContainer {
    background-color: #f8fafd;
    border: none;
}
QLabel#BrandTitle {
    font-size: 19px;
    font-weight: 600;
    color: #444746;
}
QLabel#VersionBadge {
    background-color: #e8f0fe;
    color: #0b57d0;
    border: 1px solid #d2e3fc;
    border-radius: 10px;
    padding: 2px 9px;
    font-size: 11px;
    font-weight: 600;
}
QLabel#SidebarVersionFooter {
    color: #747775;
    font-size: 11px;
    padding-left: 6px;
}

QPushButton#NewFabButton {
    background-color: #ffffff;
    color: #1f1f1f;
    border: 1px solid #dadce0;
    border-radius: 16px;
    padding: 11px 20px;
    font-size: 14px;
    font-weight: 600;
    text-align: left;
}
QPushButton#NewFabButton:hover {
    background-color: #edf2fa;
    border-color: #c2d4f0;
}
QPushButton#NewFabButton:pressed {
    background-color: #e1e9f7;
}

QListWidget#Sidebar {
    background-color: transparent;
    border: none;
    outline: none;
}
QListWidget#Sidebar::item {
    color: #444746;
    padding: 8px 16px;
    margin: 2px 6px;
    border-radius: 18px;
    font-size: 13px;
    font-weight: 500;
}
QListWidget#Sidebar::item:hover {
    background-color: #e8edf5;
    color: #1f1f1f;
}
QListWidget#Sidebar::item:selected {
    background-color: #c2e7ff;
    color: #001d35;
    font-weight: 600;
}

QFrame#StorageCard {
    background-color: transparent;
    border: none;
    padding: 4px 8px;
}
QLabel#StorageTitle {
    color: #444746;
    font-size: 12px;
    font-weight: 600;
}
QLabel#StorageDetail {
    color: #5f6368;
    font-size: 11px;
}
QProgressBar#StorageBar {
    background-color: #e1e3e1;
    border: none;
    border-radius: 3px;
    max-height: 5px;
    min-height: 5px;
}
QProgressBar#StorageBar::chunk {
    background-color: #0b57d0;
    border-radius: 3px;
}

QFrame#ContentSurface {
    background-color: #ffffff;
    border: 1px solid #e0e3eb;
    border-radius: 16px;
}
QStackedWidget, QWidget#PageWidget, QLabel, QCheckBox {
    background-color: transparent;
}

QListWidget#DriveGrid {
    background-color: transparent;
    border: none;
    outline: none;
}
QListWidget#DriveGrid::item {
    background-color: #f8fafd;
    color: #1f1f1f;
    border: 1px solid #e0e3eb;
    border-radius: 12px;
    padding: 10px;
    margin: 6px;
}
QListWidget#DriveGrid::item:hover {
    background-color: #edf2fa;
    border-color: #c2d4f0;
}
QListWidget#DriveGrid::item:selected {
    background-color: #c2e7ff;
    color: #001d35;
    border-color: #0b57d0;
}

QPushButton#ViewToggleBtn {
    background-color: #ffffff;
    color: #444746;
    border: 1px solid #dadce0;
    border-radius: 16px;
    padding: 6px 14px;
    font-weight: 500;
}
QPushButton#ViewToggleBtn:hover {
    background-color: #f0f4f9;
}
QPushButton#ViewToggleBtn:checked {
    background-color: #c2e7ff;
    color: #001d35;
    border-color: #0b57d0;
    font-weight: 600;
}

QGroupBox {
    background-color: #f8fafd;
    border: 1px solid #e0e3eb;
    border-radius: 12px;
    margin-top: 14px;
    padding: 14px;
    font-weight: 600;
    color: #1f1f1f;
}
QGroupBox::title {
    subcontrol-origin: margin;
    left: 14px;
    padding: 0 6px;
    color: #444746;
}

QLabel#PageTitle {
    font-size: 22px;
    font-weight: 500;
    color: #1f1f1f;
}
QLabel#BreadcrumbLabel {
    font-size: 13px;
    color: #5f6368;
    padding: 2px 0px;
}
QLabel#MetricValue {
    font-size: 20px;
    font-weight: 600;
    color: #0b57d0;
}

QPushButton {
    background-color: #0b57d0;
    color: #ffffff;
    border: none;
    border-radius: 18px;
    padding: 8px 18px;
    min-height: 20px;
    font-weight: 600;
}
QPushButton:hover {
    background-color: #0842a0;
}
QPushButton:pressed {
    background-color: #062e6f;
}
QPushButton:disabled {
    background-color: #e1e3e1;
    color: #8e918f;
}

QPushButton#SecondaryButton {
    background-color: #ffffff;
    color: #1f1f1f;
    border: 1px solid #dadce0;
    border-radius: 18px;
    padding: 7px 16px;
    min-height: 20px;
    font-weight: 500;
}
QPushButton#SecondaryButton:hover {
    background-color: #f0f4f9;
    border-color: #c7cdd4;
}

QPushButton#DangerButton {
    background-color: #b3261e;
    color: #ffffff;
    border-radius: 18px;
}
QPushButton#DangerButton:hover {
    background-color: #8c1d18;
}

QLineEdit, QComboBox, QSpinBox, QPlainTextEdit {
    background-color: #ffffff;
    color: #1f1f1f;
    border: 1px solid #c4c7c5;
    border-radius: 8px;
    padding: 6px 10px;
}
QLineEdit:focus, QComboBox:focus, QSpinBox:focus, QPlainTextEdit:focus {
    border: 1px solid #0b57d0;
}

QTableWidget, QTableView {
    background-color: #ffffff;
    color: #1f1f1f;
    border: none;
    gridline-color: transparent;
    selection-background-color: #d3e3fd;
    selection-color: #001d35;
    alternate-background-color: #ffffff;
}
QTableWidget::item, QTableView::item {
    border-bottom: 1px solid #eef1f4;
    padding: 6px 8px;
}
QTableWidget::item:hover, QTableView::item:hover {
    background-color: #f0f4f9;
}
QTableWidget::item:selected, QTableView::item:selected {
    background-color: #c2e7ff;
    color: #001d35;
}
QHeaderView::section {
    background-color: #ffffff;
    color: #444746;
    border: none;
    border-bottom: 1px solid #dadce0;
    padding: 8px 10px;
    font-weight: 600;
    font-size: 12px;
    text-align: left;
}

QMenu {
    background-color: #ffffff;
    color: #1f1f1f;
    border: 1px solid #dadce0;
    border-radius: 10px;
    padding: 6px;
}
QMenu::item {
    padding: 8px 18px;
    border-radius: 6px;
}
QMenu::item:selected {
    background-color: #e8f0fe;
    color: #0b57d0;
}

QScrollBar:vertical {
    background: transparent;
    width: 8px;
}
QScrollBar::handle:vertical {
    background: #c4c7c5;
    border-radius: 4px;
    min-height: 24px;
}
"""

DARK_QSS = """
QMainWindow, QWidget {
    background-color: #131314;
    color: #e3e3e3;
    font-family: "Segoe UI", "Google Sans", system-ui, sans-serif;
    font-size: 13px;
}

QFrame#TopBar {
    background-color: #131314;
    border: none;
}

QLineEdit#DriveSearchBar {
    background-color: #282a2c;
    color: #e3e3e3;
    border: 1px solid transparent;
    border-radius: 22px;
    padding: 8px 18px;
    font-size: 14px;
    min-height: 24px;
}
QLineEdit#DriveSearchBar:focus {
    background-color: #1e1f20;
    border: 1px solid #a8c7fa;
}

QFrame#SidebarContainer {
    background-color: #131314;
    border: none;
}
QLabel#BrandTitle {
    font-size: 19px;
    font-weight: 600;
    color: #e3e3e3;
}
QLabel#VersionBadge {
    background-color: #004a77;
    color: #c2e7ff;
    border: 1px solid #00639b;
    border-radius: 10px;
    padding: 2px 9px;
    font-size: 11px;
    font-weight: 600;
}
QLabel#SidebarVersionFooter {
    color: #8e918f;
    font-size: 11px;
    padding-left: 6px;
}

QPushButton#NewFabButton {
    background-color: #37393b;
    color: #e3e3e3;
    border: 1px solid #444746;
    border-radius: 16px;
    padding: 11px 20px;
    font-size: 14px;
    font-weight: 600;
    text-align: left;
}
QPushButton#NewFabButton:hover {
    background-color: #424447;
    border-color: #5f6368;
}
QPushButton#NewFabButton:pressed {
    background-color: #4b4d50;
}

QListWidget#Sidebar {
    background-color: transparent;
    border: none;
    outline: none;
}
QListWidget#Sidebar::item {
    color: #c4c7c5;
    padding: 8px 16px;
    margin: 2px 6px;
    border-radius: 18px;
    font-size: 13px;
    font-weight: 500;
}
QListWidget#Sidebar::item:hover {
    background-color: #282a2c;
    color: #e3e3e3;
}
QListWidget#Sidebar::item:selected {
    background-color: #004a77;
    color: #c2e7ff;
    font-weight: 600;
}

QFrame#StorageCard {
    background-color: transparent;
    border: none;
    padding: 4px 8px;
}
QLabel#StorageTitle {
    color: #c4c7c5;
    font-size: 12px;
    font-weight: 600;
}
QLabel#StorageDetail {
    color: #8e918f;
    font-size: 11px;
}
QProgressBar#StorageBar {
    background-color: #3c4043;
    border: none;
    border-radius: 3px;
    max-height: 5px;
    min-height: 5px;
}
QProgressBar#StorageBar::chunk {
    background-color: #a8c7fa;
    border-radius: 3px;
}

QFrame#ContentSurface {
    background-color: #1e1f20;
    border: 1px solid #2d2e30;
    border-radius: 16px;
}
QStackedWidget, QWidget#PageWidget, QLabel, QCheckBox {
    background-color: transparent;
}

QListWidget#DriveGrid {
    background-color: transparent;
    border: none;
    outline: none;
}
QListWidget#DriveGrid::item {
    background-color: #252628;
    color: #e3e3e3;
    border: 1px solid #353739;
    border-radius: 12px;
    padding: 10px;
    margin: 6px;
}
QListWidget#DriveGrid::item:hover {
    background-color: #2e3033;
    border-color: #5f6368;
}
QListWidget#DriveGrid::item:selected {
    background-color: #004a77;
    color: #c2e7ff;
    border-color: #a8c7fa;
}

QPushButton#ViewToggleBtn {
    background-color: #282a2c;
    color: #c4c7c5;
    border: 1px solid #3c4043;
    border-radius: 16px;
    padding: 6px 14px;
    font-weight: 500;
}
QPushButton#ViewToggleBtn:hover {
    background-color: #323538;
}
QPushButton#ViewToggleBtn:checked {
    background-color: #004a77;
    color: #c2e7ff;
    border-color: #a8c7fa;
    font-weight: 600;
}

QGroupBox {
    background-color: #252628;
    border: 1px solid #353739;
    border-radius: 12px;
    margin-top: 14px;
    padding: 14px;
    font-weight: 600;
    color: #e3e3e3;
}
QGroupBox::title {
    subcontrol-origin: margin;
    left: 14px;
    padding: 0 6px;
    color: #c4c7c5;
}

QLabel#PageTitle {
    font-size: 22px;
    font-weight: 500;
    color: #e3e3e3;
}
QLabel#BreadcrumbLabel {
    font-size: 13px;
    color: #9aa0a6;
    padding: 2px 0px;
}
QLabel#MetricValue {
    font-size: 20px;
    font-weight: 600;
    color: #a8c7fa;
}

QPushButton {
    background-color: #a8c7fa;
    color: #062e6f;
    border: none;
    border-radius: 18px;
    padding: 8px 18px;
    min-height: 20px;
    font-weight: 600;
}
QPushButton:hover {
    background-color: #8ab4f8;
}
QPushButton:pressed {
    background-color: #669df6;
}
QPushButton:disabled {
    background-color: #2d2e30;
    color: #6f7173;
}

QPushButton#SecondaryButton {
    background-color: #282a2c;
    color: #e3e3e3;
    border: 1px solid #3c4043;
    border-radius: 18px;
    padding: 7px 16px;
    min-height: 20px;
    font-weight: 500;
}
QPushButton#SecondaryButton:hover {
    background-color: #323538;
    border-color: #5f6368;
}

QPushButton#DangerButton {
    background-color: #f2b8b5;
    color: #601410;
    border-radius: 18px;
}
QPushButton#DangerButton:hover {
    background-color: #ec928e;
}

QLineEdit, QComboBox, QSpinBox, QPlainTextEdit {
    background-color: #131314;
    color: #e3e3e3;
    border: 1px solid #444746;
    border-radius: 8px;
    padding: 6px 10px;
}
QLineEdit:focus, QComboBox:focus, QSpinBox:focus, QPlainTextEdit:focus {
    border: 1px solid #a8c7fa;
}

QTableWidget, QTableView {
    background-color: #1e1f20;
    color: #e3e3e3;
    border: none;
    gridline-color: transparent;
    selection-background-color: #004a77;
    selection-color: #c2e7ff;
    alternate-background-color: #1e1f20;
}
QTableWidget::item, QTableView::item {
    border-bottom: 1px solid #2d2e30;
    padding: 6px 8px;
}
QTableWidget::item:hover, QTableView::item:hover {
    background-color: #282a2c;
}
QTableWidget::item:selected, QTableView::item:selected {
    background-color: #004a77;
    color: #c2e7ff;
}
QHeaderView::section {
    background-color: #1e1f20;
    color: #c4c7c5;
    border: none;
    border-bottom: 1px solid #3c4043;
    padding: 8px 10px;
    font-weight: 600;
    font-size: 12px;
    text-align: left;
}

QMenu {
    background-color: #282a2c;
    color: #e3e3e3;
    border: 1px solid #3c4043;
    border-radius: 10px;
    padding: 6px;
}
QMenu::item {
    padding: 8px 18px;
    border-radius: 6px;
}
QMenu::item:selected {
    background-color: #004a77;
    color: #c2e7ff;
}

QScrollBar:vertical {
    background: transparent;
    width: 8px;
}
QScrollBar::handle:vertical {
    background: #444746;
    border-radius: 4px;
    min-height: 24px;
}
"""
