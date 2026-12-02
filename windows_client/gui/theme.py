"""Windows 11 inspired Light and Dark stylesheets for Telegram Drive."""

from __future__ import annotations


def detect_system_dark_mode() -> bool:
    """Detect whether Windows 10/11 AppsUseLightTheme is disabled (dark mode)."""
    try:
        import winreg

        with winreg.OpenKey(
            winreg.HKEY_CURRENT_USER,
            r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize",
        ) as key:
            value, _ = winreg.QueryValueEx(key, "AppsUseLightTheme")
            return int(value) == 0
    except Exception:
        return False


LIGHT_QSS = """
QMainWindow, QWidget, QWidget#Central {
    background-color: #f3f5f8;
    color: #181a1f;
    font-family: "Segoe UI", sans-serif;
    font-size: 13px;
}
QLabel {
    background-color: transparent;
    color: #181a1f;
}
QLabel#PageTitle {
    font-size: 22px;
    font-weight: 700;
    color: #111317;
}
QLabel#CardTitle {
    font-size: 12px;
    font-weight: 600;
    color: #5c6470;
}
QLabel#CardValue {
    font-size: 17px;
    font-weight: 700;
    color: #111317;
}
QLabel#MutedHint {
    color: #4a5260;
    font-size: 12px;
}
QListWidget#Sidebar {
    background-color: #e9ecf1;
    border: none;
    border-right: 1px solid #d5dae2;
    padding: 10px 8px;
    outline: none;
}
QListWidget#Sidebar::item {
    padding: 10px 14px;
    border-radius: 7px;
    margin-bottom: 3px;
    color: #1f2328;
    font-weight: 500;
}
QListWidget#Sidebar::item:hover {
    background-color: #dce1ea;
}
QListWidget#Sidebar::item:selected {
    background-color: #0067c0;
    color: #ffffff;
    font-weight: 600;
}
QFrame#Card {
    background-color: #ffffff;
    border: 1px solid #dce1e8;
    border-radius: 10px;
}
QPushButton {
    background-color: #0067c0;
    color: #ffffff;
    border: none;
    border-radius: 6px;
    padding: 8px 16px;
    font-weight: 600;
}
QPushButton:hover { background-color: #0057a3; }
QPushButton:pressed { background-color: #00498a; }
QPushButton[class="Secondary"] {
    background-color: #e3e7ee;
    color: #181a1f;
    border: 1px solid #cfd5df;
}
QPushButton[class="Secondary"]:hover { background-color: #d6dce6; }
QPushButton[class="Danger"] {
    background-color: #c42b1c;
    color: #ffffff;
}
QPushButton[class="Danger"]:hover { background-color: #a82316; }
QCheckBox {
    color: #181a1f;
    spacing: 8px;
}
QLineEdit, QSpinBox, QComboBox, QPlainTextEdit {
    background-color: #ffffff;
    border: 1px solid #c7cdd6;
    border-radius: 6px;
    padding: 6px 10px;
    color: #181a1f;
}
QLineEdit:focus, QSpinBox:focus, QComboBox:focus, QPlainTextEdit:focus {
    border: 1px solid #0067c0;
}
QTableWidget {
    background-color: #ffffff;
    alternate-background-color: #f8f9fb;
    border: 1px solid #dce1e8;
    border-radius: 8px;
    gridline-color: #e6eaf0;
    color: #181a1f;
    selection-background-color: #d8ebff;
    selection-color: #111317;
}
QHeaderView::section {
    background-color: #eef1f6;
    color: #2b303a;
    padding: 7px 10px;
    border: none;
    border-bottom: 1px solid #d5dae2;
    font-weight: 600;
}
"""

DARK_QSS = """
QMainWindow, QWidget, QWidget#Central {
    background-color: #1b1d21;
    color: #eef1f5;
    font-family: "Segoe UI", sans-serif;
    font-size: 13px;
}
QLabel {
    background-color: transparent;
    color: #eef1f5;
}
QLabel#PageTitle {
    font-size: 22px;
    font-weight: 700;
    color: #ffffff;
}
QLabel#CardTitle {
    font-size: 12px;
    font-weight: 600;
    color: #9aa4b2;
}
QLabel#CardValue {
    font-size: 17px;
    font-weight: 700;
    color: #ffffff;
}
QLabel#MutedHint {
    color: #a8b2c0;
    font-size: 12px;
}
QListWidget#Sidebar {
    background-color: #15171a;
    border: none;
    border-right: 1px solid #2b2f36;
    padding: 10px 8px;
    outline: none;
}
QListWidget#Sidebar::item {
    padding: 10px 14px;
    border-radius: 7px;
    margin-bottom: 3px;
    color: #d7dde6;
    font-weight: 500;
}
QListWidget#Sidebar::item:hover {
    background-color: #242830;
}
QListWidget#Sidebar::item:selected {
    background-color: #4cc2ff;
    color: #0b0e12;
    font-weight: 700;
}
QFrame#Card {
    background-color: #25282e;
    border: 1px solid #343942;
    border-radius: 10px;
}
QPushButton {
    background-color: #4cc2ff;
    color: #0b0e12;
    border: none;
    border-radius: 6px;
    padding: 8px 16px;
    font-weight: 700;
}
QPushButton:hover { background-color: #66cbff; }
QPushButton:pressed { background-color: #34b2f5; }
QPushButton[class="Secondary"] {
    background-color: #2f343d;
    color: #eef1f5;
    border: 1px solid #404754;
    font-weight: 600;
}
QPushButton[class="Secondary"]:hover { background-color: #3a404b; }
QPushButton[class="Danger"] {
    background-color: #e04f44;
    color: #ffffff;
}
QPushButton[class="Danger"]:hover { background-color: #c93f35; }
QCheckBox {
    color: #eef1f5;
    spacing: 8px;
}
QLineEdit, QSpinBox, QComboBox, QPlainTextEdit {
    background-color: #25282e;
    border: 1px solid #3b414c;
    border-radius: 6px;
    padding: 6px 10px;
    color: #eef1f5;
}
QLineEdit:focus, QSpinBox:focus, QComboBox:focus, QPlainTextEdit:focus {
    border: 1px solid #4cc2ff;
}
QTableWidget {
    background-color: #25282e;
    alternate-background-color: #202328;
    border: 1px solid #343942;
    border-radius: 8px;
    gridline-color: #30353e;
    color: #eef1f5;
    selection-background-color: #1f4b6e;
    selection-color: #ffffff;
}
QHeaderView::section {
    background-color: #1e2126;
    color: #c9d1dc;
    padding: 7px 10px;
    border: none;
    border-bottom: 1px solid #343942;
    font-weight: 600;
}
"""
