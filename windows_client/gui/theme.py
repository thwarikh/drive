"""Modern Google Drive-inspired Light & Dark Material themes for Telegram Drive."""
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
QMainWindow, QWidget#Central {
    background-color: #f3f6fc;
    color: #0f172a;
    font-family: "Segoe UI", system-ui, sans-serif;
    font-size: 13px;
}

QWidget {
    color: #0f172a;
    font-family: "Segoe UI", system-ui, sans-serif;
    font-size: 13px;
}

QFrame#SidebarContainer {
    background-color: #f3f6fc;
    border: none;
}

QLabel#BrandTitle {
    font-size: 17px;
    font-weight: 700;
    color: #0f172a;
    background: transparent;
}

QPushButton#NewFabButton {
    background-color: #ffffff;
    color: #0f172a;
    border: 1px solid #dbe2ef;
    border-radius: 14px;
    padding: 10px 18px;
    min-height: 22px;
    font-size: 14px;
    font-weight: 600;
    text-align: left;
}
QPushButton#NewFabButton:hover {
    background-color: #e8f0fe;
    border-color: #93c5fd;
    color: #1d4ed8;
}
QPushButton#NewFabButton:pressed {
    background-color: #dbeafe;
}

QListWidget#Sidebar {
    background-color: transparent;
    border: none;
    outline: none;
}
QListWidget#Sidebar::item {
    color: #475569;
    padding: 7px 14px;
    margin: 1px 2px;
    border-radius: 12px;
    font-size: 13px;
    font-weight: 500;
}
QListWidget#Sidebar::item:hover {
    background-color: #e2e8f0;
    color: #0f172a;
}
QListWidget#Sidebar::item:selected {
    background-color: #dbeafe;
    color: #1d4ed8;
    font-weight: 600;
}

QFrame#StorageCard {
    background-color: #ffffff;
    border: 1px solid #e2e8f0;
    border-radius: 12px;
}
QLabel#StorageTitle {
    color: #334155;
    font-size: 12px;
    font-weight: 600;
    background: transparent;
}
QLabel#StorageDetail {
    color: #64748b;
    font-size: 11px;
    background: transparent;
}
QLabel#SidebarVersionFooter {
    color: #64748b;
    font-size: 11px;
    padding-left: 4px;
    background: transparent;
}
QProgressBar#StorageBar {
    background-color: #e2e8f0;
    border: none;
    border-radius: 3px;
    max-height: 6px;
    min-height: 6px;
}
QProgressBar#StorageBar::chunk {
    background-color: #2563eb;
    border-radius: 3px;
}

QFrame#TopBar {
    background-color: transparent;
    border: none;
}

QLabel#VersionBadge {
    background-color: #eff6ff;
    color: #1d4ed8;
    border: 1px solid #bfdbfe;
    border-radius: 11px;
    padding: 4px 10px;
    font-size: 11px;
    font-weight: 700;
}

QFrame#ContentSurface {
    background-color: #ffffff;
    border: 1px solid #e2e8f0;
    border-radius: 18px;
}
QStackedWidget, QWidget#PageWidget, QLabel, QCheckBox {
    background-color: transparent;
}

QFrame#Card, QFrame#SectionCard {
    background-color: #f8fafc;
    border: 1px solid #e2e8f0;
    border-radius: 14px;
}
QFrame#Card:hover {
    border-color: #cbd5e1;
    background-color: #f1f5f9;
}
QLabel#CardTitle {
    color: #64748b;
    font-size: 12px;
    font-weight: 600;
}
QLabel#CardValue {
    color: #0f172a;
    font-size: 20px;
    font-weight: 700;
}
QLabel#PageTitle {
    font-size: 22px;
    font-weight: 700;
    color: #0f172a;
}
QLabel#PageSubtitle, QLabel#BreadcrumbLabel {
    font-size: 13px;
    color: #64748b;
}
QLabel#SectionTitle {
    font-size: 14px;
    font-weight: 600;
    color: #334155;
}

QLineEdit, QComboBox, QSpinBox, QPlainTextEdit {
    background-color: #ffffff;
    color: #0f172a;
    border: 1px solid #cbd5e1;
    border-radius: 10px;
    padding: 7px 12px;
    min-height: 20px;
}
QLineEdit:focus, QComboBox:focus, QSpinBox:focus, QPlainTextEdit:focus {
    border: 1px solid #2563eb;
}

QLineEdit#DriveSearchBar {
    background-color: #e9eef6;
    color: #0f172a;
    border: 1px solid transparent;
    border-radius: 20px;
    padding: 8px 18px;
    font-size: 14px;
    min-height: 22px;
}
QLineEdit#DriveSearchBar:focus {
    background-color: #ffffff;
    border: 1px solid #2563eb;
}

QPushButton {
    background-color: #2563eb;
    color: #ffffff;
    border: none;
    border-radius: 18px;
    padding: 8px 18px;
    min-height: 20px;
    font-weight: 600;
}
QPushButton:hover {
    background-color: #1d4ed8;
}
QPushButton:pressed {
    background-color: #1e40af;
}
QPushButton:disabled {
    background-color: #e2e8f0;
    color: #94a3b8;
}

QPushButton#SecondaryButton {
    background-color: #ffffff;
    color: #1e293b;
    border: 1px solid #cbd5e1;
    border-radius: 18px;
    padding: 7px 16px;
    min-height: 20px;
    font-weight: 500;
}
QPushButton#SecondaryButton:hover {
    background-color: #f1f5f9;
    border-color: #94a3b8;
}

QPushButton#DangerButton {
    background-color: #dc2626;
    color: #ffffff;
    border: none;
    border-radius: 18px;
    padding: 7px 16px;
    min-height: 20px;
    font-weight: 600;
}
QPushButton#DangerButton:hover {
    background-color: #b91c1c;
}

QPushButton#ViewToggleBtn {
    background-color: #ffffff;
    color: #475569;
    border: 1px solid #cbd5e1;
    border-radius: 16px;
    padding: 6px 14px;
    min-height: 18px;
    font-weight: 500;
}
QPushButton#ViewToggleBtn:hover {
    background-color: #f1f5f9;
}
QPushButton#ViewToggleBtn:checked {
    background-color: #dbeafe;
    color: #1d4ed8;
    border-color: #93c5fd;
    font-weight: 600;
}

QTableWidget, QTableView {
    background-color: #ffffff;
    color: #0f172a;
    border: 1px solid #e2e8f0;
    border-radius: 12px;
    gridline-color: transparent;
    selection-background-color: #dbeafe;
    selection-color: #1e3a8a;
}
QTableWidget::item, QTableView::item {
    border-bottom: 1px solid #f1f5f9;
    padding: 6px 10px;
}
QTableWidget::item:hover, QTableView::item:hover {
    background-color: #f8fafc;
}
QTableWidget::item:selected, QTableView::item:selected {
    background-color: #dbeafe;
    color: #1e3a8a;
}
QHeaderView::section {
    background-color: #f8fafc;
    color: #475569;
    border: none;
    border-bottom: 1px solid #e2e8f0;
    padding: 9px 12px;
    font-weight: 600;
    font-size: 12px;
    text-align: left;
}

QListWidget#DriveGrid {
    background-color: transparent;
    border: none;
    outline: none;
}
QListWidget#DriveGrid::item {
    background-color: #f8fafc;
    color: #0f172a;
    border: 1px solid #e2e8f0;
    border-radius: 14px;
    padding: 10px;
    margin: 6px;
}
QListWidget#DriveGrid::item:hover {
    background-color: #eff6ff;
    border-color: #93c5fd;
}
QListWidget#DriveGrid::item:selected {
    background-color: #dbeafe;
    color: #1e3a8a;
    border-color: #2563eb;
}

QMenu {
    background-color: #ffffff;
    color: #0f172a;
    border: 1px solid #cbd5e1;
    border-radius: 12px;
    padding: 6px;
}
QMenu::item {
    padding: 8px 18px;
    border-radius: 8px;
}
QMenu::item:selected {
    background-color: #eff6ff;
    color: #1d4ed8;
}

QScrollBar:vertical {
    background: transparent;
    width: 6px;
}
QScrollBar::handle:vertical {
    background: #cbd5e1;
    border-radius: 3px;
    min-height: 24px;
}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {
    height: 0px;
}
"""

DARK_QSS = """
QMainWindow, QWidget#Central {
    background-color: #0d1017;
    color: #e2e8f0;
    font-family: "Segoe UI", system-ui, sans-serif;
    font-size: 13px;
}

QWidget {
    color: #e2e8f0;
    font-family: "Segoe UI", system-ui, sans-serif;
    font-size: 13px;
}

QFrame#SidebarContainer {
    background-color: #0d1017;
    border: none;
}

QLabel#BrandTitle {
    font-size: 17px;
    font-weight: 700;
    color: #f8fafc;
    background: transparent;
}

QPushButton#NewFabButton {
    background-color: #1b2232;
    color: #f1f5f9;
    border: 1px solid #2d3748;
    border-radius: 14px;
    padding: 10px 18px;
    min-height: 22px;
    font-size: 14px;
    font-weight: 600;
    text-align: left;
}
QPushButton#NewFabButton:hover {
    background-color: #242e42;
    border-color: #60a5fa;
    color: #ffffff;
}
QPushButton#NewFabButton:pressed {
    background-color: #2d3a54;
}

QListWidget#Sidebar {
    background-color: transparent;
    border: none;
    outline: none;
}
QListWidget#Sidebar::item {
    color: #94a3b8;
    padding: 7px 14px;
    margin: 1px 2px;
    border-radius: 12px;
    font-size: 13px;
    font-weight: 500;
}
QListWidget#Sidebar::item:hover {
    background-color: #181e2c;
    color: #f1f5f9;
}
QListWidget#Sidebar::item:selected {
    background-color: #1e3a5f;
    color: #93c5fd;
    font-weight: 600;
}

QFrame#StorageCard {
    background-color: #141923;
    border: 1px solid #222938;
    border-radius: 12px;
}
QLabel#StorageTitle {
    color: #cbd5e1;
    font-size: 12px;
    font-weight: 600;
    background: transparent;
}
QLabel#StorageDetail {
    color: #94a3b8;
    font-size: 11px;
    background: transparent;
}
QLabel#SidebarVersionFooter {
    color: #64748b;
    font-size: 11px;
    padding-left: 4px;
    background: transparent;
}
QProgressBar#StorageBar {
    background-color: #263042;
    border: none;
    border-radius: 3px;
    max-height: 6px;
    min-height: 6px;
}
QProgressBar#StorageBar::chunk {
    background-color: #60a5fa;
    border-radius: 3px;
}

QFrame#TopBar {
    background-color: transparent;
    border: none;
}

QLabel#VersionBadge {
    background-color: #172554;
    color: #93c5fd;
    border: 1px solid #1e40af;
    border-radius: 11px;
    padding: 4px 10px;
    font-size: 11px;
    font-weight: 700;
}

QFrame#ContentSurface {
    background-color: #141821;
    border: 1px solid #232a3b;
    border-radius: 18px;
}
QStackedWidget, QWidget#PageWidget, QLabel, QCheckBox {
    background-color: transparent;
}

QFrame#Card, QFrame#SectionCard {
    background-color: #1a202c;
    border: 1px solid #2a3346;
    border-radius: 14px;
}
QFrame#Card:hover {
    border-color: #3b82f6;
    background-color: #1e2636;
}
QLabel#CardTitle {
    color: #94a3b8;
    font-size: 12px;
    font-weight: 600;
}
QLabel#CardValue {
    color: #f8fafc;
    font-size: 20px;
    font-weight: 700;
}
QLabel#PageTitle {
    font-size: 22px;
    font-weight: 700;
    color: #f8fafc;
}
QLabel#PageSubtitle, QLabel#BreadcrumbLabel {
    font-size: 13px;
    color: #94a3b8;
}
QLabel#SectionTitle {
    font-size: 14px;
    font-weight: 600;
    color: #cbd5e1;
}

QLineEdit, QComboBox, QSpinBox, QPlainTextEdit {
    background-color: #0d1017;
    color: #f1f5f9;
    border: 1px solid #2d3748;
    border-radius: 10px;
    padding: 7px 12px;
    min-height: 20px;
}
QLineEdit:focus, QComboBox:focus, QSpinBox:focus, QPlainTextEdit:focus {
    border: 1px solid #60a5fa;
}

QLineEdit#DriveSearchBar {
    background-color: #1a202c;
    color: #f1f5f9;
    border: 1px solid #2a3346;
    border-radius: 20px;
    padding: 8px 18px;
    font-size: 14px;
    min-height: 22px;
}
QLineEdit#DriveSearchBar:focus {
    background-color: #0d1017;
    border: 1px solid #60a5fa;
}

QPushButton {
    background-color: #3b82f6;
    color: #ffffff;
    border: none;
    border-radius: 18px;
    padding: 8px 18px;
    min-height: 20px;
    font-weight: 600;
}
QPushButton:hover {
    background-color: #2563eb;
}
QPushButton:pressed {
    background-color: #1d4ed8;
}
QPushButton:disabled {
    background-color: #1e2430;
    color: #475569;
}

QPushButton#SecondaryButton {
    background-color: #1b2232;
    color: #e2e8f0;
    border: 1px solid #2d3748;
    border-radius: 18px;
    padding: 7px 16px;
    min-height: 20px;
    font-weight: 500;
}
QPushButton#SecondaryButton:hover {
    background-color: #252f44;
    border-color: #475569;
}

QPushButton#DangerButton {
    background-color: #ef4444;
    color: #ffffff;
    border: none;
    border-radius: 18px;
    padding: 7px 16px;
    min-height: 20px;
    font-weight: 600;
}
QPushButton#DangerButton:hover {
    background-color: #dc2626;
}

QPushButton#ViewToggleBtn {
    background-color: #1b2232;
    color: #94a3b8;
    border: 1px solid #2d3748;
    border-radius: 16px;
    padding: 6px 14px;
    min-height: 18px;
    font-weight: 500;
}
QPushButton#ViewToggleBtn:hover {
    background-color: #252f44;
    color: #f1f5f9;
}
QPushButton#ViewToggleBtn:checked {
    background-color: #1e3a5f;
    color: #93c5fd;
    border-color: #3b82f6;
    font-weight: 600;
}

QTableWidget, QTableView {
    background-color: #141821;
    color: #e2e8f0;
    border: 1px solid #232a3b;
    border-radius: 12px;
    gridline-color: transparent;
    selection-background-color: #1e3a5f;
    selection-color: #bfdbfe;
}
QTableWidget::item, QTableView::item {
    border-bottom: 1px solid #1e2433;
    padding: 6px 10px;
}
QTableWidget::item:hover, QTableView::item:hover {
    background-color: #1b2230;
}
QTableWidget::item:selected, QTableView::item:selected {
    background-color: #1e3a5f;
    color: #bfdbfe;
}
QHeaderView::section {
    background-color: #1a202c;
    color: #94a3b8;
    border: none;
    border-bottom: 1px solid #2a3346;
    padding: 9px 12px;
    font-weight: 600;
    font-size: 12px;
    text-align: left;
}

QListWidget#DriveGrid {
    background-color: transparent;
    border: none;
    outline: none;
}
QListWidget#DriveGrid::item {
    background-color: #1a202c;
    color: #e2e8f0;
    border: 1px solid #2a3346;
    border-radius: 14px;
    padding: 10px;
    margin: 6px;
}
QListWidget#DriveGrid::item:hover {
    background-color: #222a3a;
    border-color: #60a5fa;
}
QListWidget#DriveGrid::item:selected {
    background-color: #1e3a5f;
    color: #bfdbfe;
    border-color: #3b82f6;
}

QMenu {
    background-color: #1a202c;
    color: #f1f5f9;
    border: 1px solid #2d3748;
    border-radius: 12px;
    padding: 6px;
}
QMenu::item {
    padding: 8px 18px;
    border-radius: 8px;
}
QMenu::item:selected {
    background-color: #1e3a5f;
    color: #93c5fd;
}

QScrollBar:vertical {
    background: transparent;
    width: 6px;
}
QScrollBar::handle:vertical {
    background: #2d3748;
    border-radius: 3px;
    min-height: 24px;
}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {
    height: 0px;
}
"""
