"""PySide6 Windows 11 desktop interface and System Tray for Telegram Drive."""

from __future__ import annotations

import os
import socket
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from typing import Any

from PySide6.QtCore import QSize, Qt, QTimer
from PySide6.QtGui import QAction, QIcon, QPixmap
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QFileDialog,
    QFormLayout,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QListView,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMenu,
    QMessageBox,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QSpinBox,
    QStackedWidget,
    QStyle,
    QSystemTrayIcon,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from windows_client import __version__
from windows_client.core.app_controller import AppController
from windows_client.core.autostart import (
    disable_autostart,
    enable_autostart,
    is_autostart_enabled,
)
from windows_client.gui.theme import DARK_QSS, LIGHT_QSS, detect_system_dark_mode
from windows_client.gui.upload_progress_dialog import UploadProgressDialog
from windows_client.telegram.client import TelegramLocalClient
from windows_client.telegram.mtproto_client import TelegramMtprotoClient


def _resolve_asset(filename: str) -> Path | None:
    candidates: list[Path] = []
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        candidates.append(Path(sys._MEIPASS) / "windows_client" / "gui" / "assets" / filename)  # type: ignore[attr-defined]
    candidates.append(Path(__file__).resolve().parent / "assets" / filename)
    for p in candidates:
        if p.is_file():
            return p
    return None


def _format_bytes(num: int) -> str:
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if num < 1024:
            return f"{num:.1f} {unit}" if unit != "B" else f"{num} B"
        num /= 1024  # type: ignore[assignment]
    return f"{num:.1f} PB"


class MainWindow(QMainWindow):
    """Main Telegram Drive desktop window with 10 navigation pages and tray integration."""

    PAGES = [
        "Dashboard",
        "My Drive",
        "Transfers",
        "Recycle Bin",
        "Devices",
        "Telegram Connection",
        "Synchronization",
        "Cache Management",
        "Settings",
        "Logs and Diagnostics",
    ]

    def __init__(self, controller: AppController, *, log_file: Path | None = None) -> None:
        super().__init__()
        self.controller = controller
        self.log_file = log_file or (controller.config.logs_dir / "app.log")
        self.current_folder_id: str | None = None

        self.setWindowTitle(f"Telegram Drive v{__version__}")
        self.resize(1200, 780)
        self.setMinimumSize(1040, 720)
        self._apply_theme(self.controller.settings.theme)

        central = QWidget()
        central.setObjectName("Central")
        self.setCentralWidget(central)
        root_layout = QHBoxLayout(central)
        root_layout.setContentsMargins(0, 0, 0, 0)
        root_layout.setSpacing(0)

        sidebar_container = QFrame()
        sidebar_container.setObjectName("SidebarContainer")
        sidebar_container.setFixedWidth(238)
        sidebar_layout = QVBoxLayout(sidebar_container)
        sidebar_layout.setContentsMargins(10, 14, 10, 14)
        sidebar_layout.setSpacing(10)

        brand_bar = QHBoxLayout()
        brand_bar.setContentsMargins(8, 2, 8, 6)
        brand_bar.setSpacing(10)
        logo_lbl = QLabel()
        logo_path = _resolve_asset("logo_transparent.png")
        if logo_path:
            logo_lbl.setPixmap(
                QPixmap(str(logo_path)).scaled(
                    30, 30, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation
                )
            )
        brand_title = QLabel("Telegram Drive")
        brand_title.setObjectName("BrandTitle")
        brand_bar.addWidget(logo_lbl)
        brand_bar.addWidget(brand_title)
        brand_bar.addStretch()
        sidebar_layout.addLayout(brand_bar)

        new_fab = QPushButton("＋  New")
        new_fab.setObjectName("NewFabButton")
        new_menu = QMenu(new_fab)
        act_new_folder = new_menu.addAction("New Folder")
        act_new_folder.triggered.connect(self._create_folder_prompt)
        act_upload = new_menu.addAction("File Upload")
        act_upload.triggered.connect(self._upload_file_prompt)
        new_menu.addSeparator()
        act_sync = new_menu.addAction("Sync Now")
        act_sync.triggered.connect(self._sync_now)
        new_fab.setMenu(new_menu)
        sidebar_layout.addWidget(new_fab)

        self.sidebar = QListWidget()
        self.sidebar.setObjectName("Sidebar")
        self.sidebar.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.sidebar.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.sidebar.setIconSize(QSize(16, 16))
        page_icons = [
            QStyle.StandardPixmap.SP_DesktopIcon,
            QStyle.StandardPixmap.SP_DirIcon,
            QStyle.StandardPixmap.SP_ArrowUp,
            QStyle.StandardPixmap.SP_TrashIcon,
            QStyle.StandardPixmap.SP_ComputerIcon,
            QStyle.StandardPixmap.SP_DriveNetIcon,
            QStyle.StandardPixmap.SP_BrowserReload,
            QStyle.StandardPixmap.SP_DriveHDIcon,
            QStyle.StandardPixmap.SP_FileDialogDetailedView,
            QStyle.StandardPixmap.SP_FileIcon,
        ]
        for idx, title in enumerate(self.PAGES):
            icon = self.style().standardIcon(page_icons[idx])
            item = QListWidgetItem(icon, title)
            item.setSizeHint(QSize(0, 36))
            self.sidebar.addItem(item)
        sidebar_layout.addWidget(self.sidebar, 1)

        storage_card = QFrame()
        storage_card.setObjectName("StorageCard")
        storage_layout = QVBoxLayout(storage_card)
        storage_layout.setContentsMargins(12, 10, 12, 10)
        storage_layout.setSpacing(6)
        storage_title = QLabel("Storage")
        storage_title.setObjectName("StorageTitle")
        self.storage_bar = QProgressBar()
        self.storage_bar.setObjectName("StorageBar")
        self.storage_bar.setTextVisible(False)
        self.storage_bar.setRange(0, 1000)
        self.storage_bar.setValue(0)
        self.storage_detail_lbl = QLabel("0 B of 1 TB used")
        self.storage_detail_lbl.setObjectName("StorageDetail")
        storage_layout.addWidget(storage_title)
        storage_layout.addWidget(self.storage_bar)
        storage_layout.addWidget(self.storage_detail_lbl)
        sidebar_layout.addWidget(storage_card)

        ver_footer = QLabel(f"Version {__version__}")
        ver_footer.setObjectName("SidebarVersionFooter")
        sidebar_layout.addWidget(ver_footer)

        root_layout.addWidget(sidebar_container)

        right_area = QWidget()
        right_layout = QVBoxLayout(right_area)
        right_layout.setContentsMargins(0, 10, 14, 14)
        right_layout.setSpacing(10)

        top_bar = QFrame()
        top_bar.setObjectName("TopBar")
        top_layout = QHBoxLayout(top_bar)
        top_layout.setContentsMargins(4, 2, 4, 2)
        top_layout.setSpacing(10)

        self.drive_search_edit = QLineEdit()
        self.drive_search_edit.setObjectName("DriveSearchBar")
        self.drive_search_edit.setPlaceholderText("Search in Drive")
        self.drive_search_edit.textChanged.connect(self._on_search_changed)
        top_layout.addWidget(self.drive_search_edit, 1)

        self.top_mount_btn = QPushButton(f"Mount {self.controller.settings.drive_letter}")
        self.top_mount_btn.setObjectName("SecondaryButton")
        self.top_mount_btn.clicked.connect(self._toggle_mount)
        top_layout.addWidget(self.top_mount_btn)

        version_badge = QLabel(f"v{__version__}")
        version_badge.setObjectName("VersionBadge")
        top_layout.addWidget(version_badge)
        right_layout.addWidget(top_bar)

        content_surface = QFrame()
        content_surface.setObjectName("ContentSurface")
        content_layout = QVBoxLayout(content_surface)
        content_layout.setContentsMargins(0, 0, 0, 0)
        self.stack = QStackedWidget()
        content_layout.addWidget(self.stack)
        right_layout.addWidget(content_surface, 1)

        root_layout.addWidget(right_area, 1)

        self._build_dashboard_page()
        self._build_drive_page()
        self._build_transfers_page()
        self._build_trash_page()
        self._build_devices_page()
        self._build_telegram_page()
        self._build_sync_page()
        self._build_cache_page()
        self._build_settings_page()
        self._build_logs_page()

        self.sidebar.currentRowChanged.connect(self.stack.setCurrentIndex)
        self.sidebar.setCurrentRow(0)

        self._setup_tray()
        self.upload_dialog = UploadProgressDialog(
            self,
            on_cancel=self._cancel_transfer,
        )
        self.controller.on_upload_progress = self.upload_dialog.notify_progress
        if self.controller.upload_engine:
            self.controller.upload_engine.on_progress = self.upload_dialog.notify_progress
        if self.controller.cache_manager:
            self.controller.cache_manager.on_progress = self.upload_dialog.notify_progress

        self._refresh_timer = QTimer(self)
        self._refresh_timer.timeout.connect(self.refresh_live_views)
        self._refresh_timer.start(2500)
        self.refresh_live_views()

    def _apply_theme(self, theme: str) -> None:
        if theme == "dark" or (theme == "system" and detect_system_dark_mode()):
            self.setStyleSheet(DARK_QSS)
        else:
            self.setStyleSheet(LIGHT_QSS)

    def _setup_tray(self) -> None:
        ico_path = _resolve_asset("telegram_drive.ico") or _resolve_asset("logo_transparent.png")
        icon = QIcon(str(ico_path)) if ico_path else self.style().standardIcon(QStyle.StandardPixmap.SP_DriveHDIcon)
        self.setWindowIcon(icon)
        QApplication.setWindowIcon(icon)
        self.tray = QSystemTrayIcon(icon, self)
        menu = QMenu()

        open_act = QAction("Open Telegram Drive", self)
        open_act.triggered.connect(self._show_window)
        menu.addAction(open_act)

        mount_act = QAction("Mount / Remount Drive", self)
        mount_act.triggered.connect(self._toggle_mount)
        menu.addAction(mount_act)

        sync_act = QAction("Sync Now", self)
        sync_act.triggered.connect(self._sync_now)
        menu.addAction(sync_act)

        menu.addSeparator()
        exit_act = QAction("Exit", self)
        exit_act.triggered.connect(self._exit_app)
        menu.addAction(exit_act)

        self.tray.setContextMenu(menu)
        self.tray.setToolTip("Telegram Drive")
        self.tray.activated.connect(
            lambda reason: self._show_window()
            if reason == QSystemTrayIcon.ActivationReason.DoubleClick
            else None
        )
        self.tray.show()

    def _show_window(self) -> None:
        self.showNormal()
        self.activateWindow()

    def _exit_app(self) -> None:
        self.controller.shutdown()
        QApplication.quit()

    def closeEvent(self, event) -> None:  # type: ignore[override]
        event.ignore()
        self.hide()
        self.tray.showMessage(
            "Telegram Drive",
            "Running in the system tray. Right-click the tray icon to exit.",
            QSystemTrayIcon.MessageIcon.Information,
            2500,
        )

    # --- 1. Dashboard ---

    def _build_dashboard_page(self) -> None:
        page = QWidget()
        page.setObjectName("PageWidget")
        layout = QVBoxLayout(page)
        layout.setContentsMargins(28, 24, 28, 24)
        layout.setSpacing(18)

        header_box = QVBoxLayout()
        header_box.setSpacing(4)
        header = QLabel("Dashboard")
        header.setObjectName("PageTitle")
        sub = QLabel("Live overview of your virtual drive, Telegram engine, and cloud sync.")
        sub.setObjectName("PageSubtitle")
        header_box.addWidget(header)
        header_box.addWidget(sub)
        layout.addLayout(header_box)

        grid = QGridLayout()
        grid.setSpacing(14)
        self.dash_labels: dict[str, QLabel] = {}
        cards = [
            ("drive_status", "Mounted Drive"),
            ("tg_status", "Telegram Status"),
            ("cloud_status", "Cloud Metadata"),
            ("file_count", "Stored Files"),
            ("folder_count", "Stored Folders"),
            ("pending_ops", "Pending Operations"),
            ("cache_usage", "Cache Usage"),
            ("last_sync", "Last Sync"),
        ]
        for idx, (key, title) in enumerate(cards):
            card = QFrame()
            card.setObjectName("Card")
            card.setMinimumHeight(88)
            cl = QVBoxLayout(card)
            cl.setContentsMargins(18, 14, 18, 14)
            cl.setSpacing(8)
            t_lbl = QLabel(title)
            t_lbl.setObjectName("CardTitle")
            v_lbl = QLabel("—")
            v_lbl.setObjectName("CardValue")
            cl.addWidget(t_lbl)
            cl.addWidget(v_lbl)
            grid.addWidget(card, idx // 4, idx % 4)
            self.dash_labels[key] = v_lbl

        layout.addLayout(grid)

        actions_card = QFrame()
        actions_card.setObjectName("SectionCard")
        ac_layout = QVBoxLayout(actions_card)
        ac_layout.setContentsMargins(18, 16, 18, 16)
        ac_layout.setSpacing(12)
        ac_title = QLabel("Quick Actions")
        ac_title.setObjectName("SectionTitle")
        ac_layout.addWidget(ac_title)

        actions = QHBoxLayout()
        actions.setSpacing(10)
        self.mount_btn = QPushButton("Mount T: Drive")
        self.mount_btn.clicked.connect(self._toggle_mount)
        open_exp = QPushButton("Open in File Explorer")
        open_exp.setObjectName("SecondaryButton")
        open_exp.clicked.connect(self._open_explorer)
        sync_btn = QPushButton("Sync Now")
        sync_btn.setObjectName("SecondaryButton")
        sync_btn.clicked.connect(self._sync_now)

        actions.addWidget(self.mount_btn)
        actions.addWidget(open_exp)
        actions.addWidget(sync_btn)
        actions.addStretch()
        ac_layout.addLayout(actions)
        layout.addWidget(actions_card)
        layout.addStretch()
        self.stack.addWidget(page)

    # --- 2. My Drive ---

    def _build_drive_page(self) -> None:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(24, 24, 24, 24)

        top = QHBoxLayout()
        title_box = QVBoxLayout()
        title_box.setSpacing(2)
        title = QLabel("My Drive")
        title.setObjectName("PageTitle")
        self.drive_breadcrumb_lbl = QLabel("My Drive")
        self.drive_breadcrumb_lbl.setObjectName("BreadcrumbLabel")
        title_box.addWidget(title)
        title_box.addWidget(self.drive_breadcrumb_lbl)

        up_btn = QPushButton("Root")
        up_btn.setObjectName("SecondaryButton")
        up_btn.clicked.connect(lambda: self._load_drive_folder(None))

        self.details_view_btn = QPushButton("Details")
        self.details_view_btn.setObjectName("ViewToggleBtn")
        self.details_view_btn.setCheckable(True)
        self.details_view_btn.setChecked(True)
        self.details_view_btn.clicked.connect(lambda: self._set_drive_view("details"))

        self.grid_view_btn = QPushButton("Grid")
        self.grid_view_btn.setObjectName("ViewToggleBtn")
        self.grid_view_btn.setCheckable(True)
        self.grid_view_btn.clicked.connect(lambda: self._set_drive_view("grid"))

        new_folder_btn = QPushButton("New Folder")
        new_folder_btn.setObjectName("SecondaryButton")
        new_folder_btn.clicked.connect(self._create_folder_prompt)
        upload_btn = QPushButton("Upload File")
        upload_btn.clicked.connect(self._upload_file_prompt)

        top.addLayout(title_box)
        top.addStretch()
        top.addWidget(self.details_view_btn)
        top.addWidget(self.grid_view_btn)
        top.addWidget(up_btn)
        top.addWidget(new_folder_btn)
        top.addWidget(upload_btn)
        layout.addLayout(top)

        self.drive_view_stack = QStackedWidget()

        self.drive_table = QTableWidget(0, 4)
        self.drive_table.setHorizontalHeaderLabels(["Name", "Type", "Size", "Modified"])
        self.drive_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.drive_table.verticalHeader().setVisible(False)
        self.drive_table.setShowGrid(False)
        self.drive_table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.drive_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.drive_table.doubleClicked.connect(self._on_drive_double_click)
        self.drive_view_stack.addWidget(self.drive_table)

        self.drive_grid = QListWidget()
        self.drive_grid.setObjectName("DriveGrid")
        self.drive_grid.setViewMode(QListView.ViewMode.IconMode)
        self.drive_grid.setResizeMode(QListView.ResizeMode.Adjust)
        self.drive_grid.setMovement(QListView.Movement.Static)
        self.drive_grid.setWordWrap(True)
        self.drive_grid.setSpacing(10)
        self.drive_grid.setIconSize(QSize(56, 56))
        self.drive_grid.setGridSize(QSize(136, 118))
        self.drive_grid.itemDoubleClicked.connect(self._on_drive_grid_double_click)
        self.drive_view_stack.addWidget(self.drive_grid)

        layout.addWidget(self.drive_view_stack)
        self.stack.addWidget(page)

    # --- 3. Transfers ---

    def _build_transfers_page(self) -> None:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(24, 24, 24, 24)
        layout.addWidget(QLabel("Transfers", styleSheet="font-size: 20px; font-weight: 700;"))
        self.transfers_table = QTableWidget(0, 5)
        self.transfers_table.setHorizontalHeaderLabels(["Operation", "Entity", "Action", "Status", "Retries"])
        self.transfers_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        layout.addWidget(self.transfers_table)
        self.stack.addWidget(page)

    # --- 4. Recycle Bin ---

    def _build_trash_page(self) -> None:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(24, 24, 24, 24)
        top = QHBoxLayout()
        top.addWidget(QLabel("Recycle Bin", styleSheet="font-size: 20px; font-weight: 700;"))
        top.addStretch()
        refresh_btn = QPushButton("Refresh")
        refresh_btn.setObjectName("SecondaryButton")
        refresh_btn.clicked.connect(self._refresh_trash)
        top.addWidget(refresh_btn)
        layout.addLayout(top)

        self.trash_table = QTableWidget(0, 4)
        self.trash_table.setHorizontalHeaderLabels(["Name", "Type", "Size", "Deleted At"])
        self.trash_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        layout.addWidget(self.trash_table)
        self.stack.addWidget(page)

    # --- 5. Devices ---

    def _build_devices_page(self) -> None:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(24, 24, 24, 24)
        top = QHBoxLayout()
        top.addWidget(QLabel("Connected Devices", styleSheet="font-size: 20px; font-weight: 700;"))
        top.addStretch()
        revoke_btn = QPushButton("Revoke Selected")
        revoke_btn.setObjectName("DangerButton")
        revoke_btn.clicked.connect(self._revoke_selected_device)
        ref = QPushButton("Refresh Devices")
        ref.setObjectName("SecondaryButton")
        ref.clicked.connect(self._refresh_devices)
        top.addWidget(revoke_btn)
        top.addWidget(ref)
        layout.addLayout(top)

        self.devices_table = QTableWidget(0, 4)
        self.devices_table.setHorizontalHeaderLabels(["Device Name", "OS", "Status", "Last Seen"])
        self.devices_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.devices_table.verticalHeader().setVisible(False)
        self.devices_table.setShowGrid(False)
        self.devices_table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.devices_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        layout.addWidget(self.devices_table)
        self.stack.addWidget(page)

    # --- 6. Telegram Connection ---

    def _build_telegram_page(self) -> None:
        page = QWidget()
        page.setObjectName("PageWidget")
        layout = QVBoxLayout(page)
        layout.setContentsMargins(28, 24, 28, 24)
        layout.setSpacing(16)
        title = QLabel("Telegram Connection")
        title.setObjectName("PageTitle")
        layout.addWidget(title)

        guide_card = QFrame()
        guide_card.setObjectName("SectionCard")
        gc_layout = QVBoxLayout(guide_card)
        gc_layout.setContentsMargins(18, 14, 18, 14)
        guide = QLabel(
            "1. Create a bot via @BotFather and paste the Bot Token.\n"
            "2. Enter API ID & API Hash from https://my.telegram.org (developer credentials, no phone login).\n"
            "3. Add the bot as an Administrator to your Private Channel and enter the Channel ID (e.g., -100...)."
        )
        guide.setObjectName("PageSubtitle")
        guide.setWordWrap(True)
        gc_layout.addWidget(guide)
        layout.addWidget(guide_card)

        form_card = QFrame()
        form_card.setObjectName("SectionCard")
        fc_layout = QVBoxLayout(form_card)
        fc_layout.setContentsMargins(20, 18, 20, 18)
        fc_layout.setSpacing(14)

        form = QFormLayout()
        form.setSpacing(10)
        secrets = self.controller.load_secrets()
        self.tg_token_edit = QLineEdit(str(secrets.get("bot_token", "")))
        self.tg_token_edit.setEchoMode(QLineEdit.EchoMode.Password)
        self.tg_api_id_edit = QLineEdit(str(secrets.get("api_id", "")))
        self.tg_api_hash_edit = QLineEdit(str(secrets.get("api_hash", "")))
        self.tg_api_hash_edit.setEchoMode(QLineEdit.EchoMode.Password)
        self.tg_channel_edit = QLineEdit(self.controller.settings.telegram_channel_id)
        self.tg_exe_edit = QLineEdit(self.controller.settings.local_bot_api_exe)

        form.addRow("Bot Token:", self.tg_token_edit)
        form.addRow("API ID:", self.tg_api_id_edit)
        form.addRow("API Hash:", self.tg_api_hash_edit)
        form.addRow("Private Channel ID:", self.tg_channel_edit)
        form.addRow("Local Bot API Binary:", self.tg_exe_edit)
        fc_layout.addLayout(form)

        btns = QHBoxLayout()
        btns.setSpacing(10)
        save_btn = QPushButton("Save Credentials (DPAPI)")
        save_btn.clicked.connect(self._save_telegram_settings)
        test_btn = QPushButton("Test Telegram Connection")
        test_btn.setObjectName("SecondaryButton")
        test_btn.clicked.connect(self._test_telegram_connection)
        btns.addWidget(save_btn)
        btns.addWidget(test_btn)
        btns.addStretch()
        fc_layout.addLayout(btns)
        layout.addWidget(form_card)
        layout.addStretch()
        self.stack.addWidget(page)

    # --- 7. Synchronization ---

    def _build_sync_page(self) -> None:
        page = QWidget()
        page.setObjectName("PageWidget")
        layout = QVBoxLayout(page)
        layout.setContentsMargins(28, 24, 28, 24)
        layout.setSpacing(16)
        title = QLabel("Cloudflare Metadata Synchronization")
        title.setObjectName("PageTitle")
        layout.addWidget(title)

        form_card = QFrame()
        form_card.setObjectName("SectionCard")
        fc_layout = QVBoxLayout(form_card)
        fc_layout.setContentsMargins(20, 18, 20, 18)
        fc_layout.setSpacing(14)

        form = QFormLayout()
        form.setSpacing(10)
        self.cloud_url_edit = QLineEdit(self.controller.settings.cloud_api_url)
        self.cloud_url_edit.setPlaceholderText("https://telegram-drive-metadata.<subdomain>.workers.dev")
        self.sync_email_edit = QLineEdit()
        self.sync_email_edit.setPlaceholderText("admin@example.com")
        self.sync_password_edit = QLineEdit()
        self.sync_password_edit.setEchoMode(QLineEdit.EchoMode.Password)
        self.sync_device_edit = QLineEdit(socket.gethostname())
        self.sync_interval_spin = QSpinBox()
        self.sync_interval_spin.setRange(5, 300)
        self.sync_interval_spin.setValue(self.controller.settings.sync_interval_seconds)
        self.sync_cursor_lbl = QLabel("0")
        form.addRow("Cloudflare Worker URL:", self.cloud_url_edit)
        form.addRow("Workspace Email:", self.sync_email_edit)
        form.addRow("Password:", self.sync_password_edit)
        form.addRow("This PC Name:", self.sync_device_edit)
        form.addRow("Sync Interval (seconds):", self.sync_interval_spin)
        form.addRow("Current Sequence Cursor:", self.sync_cursor_lbl)
        fc_layout.addLayout(form)

        btns = QHBoxLayout()
        btns.setSpacing(10)
        reg_btn = QPushButton("Register Workspace (First PC)")
        reg_btn.clicked.connect(lambda: self._cloud_auth(register=True))
        login_btn = QPushButton("Login This PC")
        login_btn.clicked.connect(lambda: self._cloud_auth(register=False))
        save_sync = QPushButton("Save Sync Settings")
        save_sync.setObjectName("SecondaryButton")
        save_sync.clicked.connect(self._save_sync_settings)
        now_btn = QPushButton("Sync Now")
        now_btn.setObjectName("SecondaryButton")
        now_btn.clicked.connect(self._sync_now)
        btns.addWidget(reg_btn)
        btns.addWidget(login_btn)
        btns.addWidget(save_sync)
        btns.addWidget(now_btn)
        btns.addStretch()
        fc_layout.addLayout(btns)
        layout.addWidget(form_card)
        layout.addStretch()
        self.stack.addWidget(page)

    # --- 8. Cache Management ---

    def _build_cache_page(self) -> None:
        page = QWidget()
        page.setObjectName("PageWidget")
        layout = QVBoxLayout(page)
        layout.setContentsMargins(28, 24, 28, 24)
        layout.setSpacing(16)
        title = QLabel("Cache Management")
        title.setObjectName("PageTitle")
        layout.addWidget(title)

        form_card = QFrame()
        form_card.setObjectName("SectionCard")
        fc_layout = QVBoxLayout(form_card)
        fc_layout.setContentsMargins(20, 18, 20, 18)
        fc_layout.setSpacing(14)

        form = QFormLayout()
        form.setSpacing(10)
        self.cache_dir_lbl = QLabel(str(self.controller.config.cache_dir))
        self.cache_used_lbl = QLabel("0 B")
        self.cache_limit_gb = QSpinBox()
        self.cache_limit_gb.setRange(1, 500)
        self.cache_limit_gb.setValue(max(1, self.controller.settings.max_cache_bytes // (1024**3)))
        form.addRow("Cache Directory:", self.cache_dir_lbl)
        form.addRow("Current Usage:", self.cache_used_lbl)
        form.addRow("Max Cache Size (GB):", self.cache_limit_gb)
        fc_layout.addLayout(form)

        btns = QHBoxLayout()
        btns.setSpacing(10)
        save_cache = QPushButton("Save Limit")
        save_cache.clicked.connect(self._save_cache_limit)
        clear_btn = QPushButton("Clear Unpinned Cache")
        clear_btn.setObjectName("DangerButton")
        clear_btn.clicked.connect(self._clear_cache)
        btns.addWidget(save_cache)
        btns.addWidget(clear_btn)
        btns.addStretch()
        fc_layout.addLayout(btns)
        layout.addWidget(form_card)
        layout.addStretch()
        self.stack.addWidget(page)

    # --- 9. Settings ---

    def _build_settings_page(self) -> None:
        page = QWidget()
        page.setObjectName("PageWidget")
        layout = QVBoxLayout(page)
        layout.setContentsMargins(28, 24, 28, 24)
        layout.setSpacing(16)
        title = QLabel("Application Settings")
        title.setObjectName("PageTitle")
        layout.addWidget(title)

        form_card = QFrame()
        form_card.setObjectName("SectionCard")
        fc_layout = QVBoxLayout(form_card)
        fc_layout.setContentsMargins(20, 18, 20, 18)
        fc_layout.setSpacing(14)

        form = QFormLayout()
        form.setSpacing(10)
        self.drive_letter_edit = QLineEdit(self.controller.settings.drive_letter)
        self.autostart_chk = QCheckBox("Start automatically after Windows login")
        self.autostart_chk.setChecked(is_autostart_enabled() or self.controller.settings.auto_start)
        self.theme_combo = QComboBox()
        self.theme_combo.addItems(["system", "light", "dark"])
        cur_theme = self.controller.settings.theme
        self.theme_combo.setCurrentText(
            cur_theme if cur_theme in ("system", "light", "dark") else "system"
        )
        form.addRow("Virtual Drive Letter:", self.drive_letter_edit)
        form.addRow("Startup:", self.autostart_chk)
        form.addRow("Theme:", self.theme_combo)
        form.addRow("App Version:", QLabel(f"v{__version__}"))
        fc_layout.addLayout(form)

        save_btn = QPushButton("Save Settings")
        save_btn.clicked.connect(self._save_general_settings)
        fc_layout.addWidget(save_btn, alignment=Qt.AlignmentFlag.AlignLeft)
        layout.addWidget(form_card)
        layout.addStretch()
        self.stack.addWidget(page)

    # --- 10. Logs and Diagnostics ---

    def _build_logs_page(self) -> None:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(24, 24, 24, 24)
        top = QHBoxLayout()
        top.addWidget(QLabel("Logs and Diagnostics", styleSheet="font-size: 20px; font-weight: 700;"))
        top.addStretch()
        ref = QPushButton("Refresh Logs")
        ref.setObjectName("SecondaryButton")
        ref.clicked.connect(self._refresh_logs)
        top.addWidget(ref)
        layout.addLayout(top)

        self.logs_view = QPlainTextEdit()
        self.logs_view.setReadOnly(True)
        layout.addWidget(self.logs_view)
        self.stack.addWidget(page)

    # --- Live Refresh & Actions ---

    def refresh_live_views(self) -> None:
        counts = self.controller.db.get_counts()
        state = self.controller.db.get_sync_state()
        cache_bytes = self.controller.db.get_total_cache_bytes()

        self.dash_labels["drive_status"].setText(
            f"Mounted ({self.controller.settings.drive_letter})"
            if self.controller.is_mounted
            else "Unmounted"
        )
        self.mount_btn.setText(
            f"Unmount {self.controller.settings.drive_letter}"
            if self.controller.is_mounted
            else f"Mount {self.controller.settings.drive_letter}"
        )
        self.top_mount_btn.setText(
            f"Unmount {self.controller.settings.drive_letter}"
            if self.controller.is_mounted
            else f"Mount {self.controller.settings.drive_letter}"
        )
        used_bytes = self.controller.db.get_used_bytes()
        quota_bytes = 1024**4
        self.storage_bar.setValue(min(1000, int((used_bytes * 1000) / quota_bytes)))
        self.storage_detail_lbl.setText(f"{_format_bytes(used_bytes)} of 1 TB used")
        self.dash_labels["tg_status"].setText(
            "Connected" if self.controller.telegram_connected else "Disconnected"
        )
        self.dash_labels["cloud_status"].setText(
            "Connected" if self.controller.cloud_connected else "Not Configured"
        )
        self.dash_labels["file_count"].setText(str(counts["files"]))
        self.dash_labels["folder_count"].setText(str(counts["folders"]))
        self.dash_labels["pending_ops"].setText(str(counts["pending_operations"]))
        self.dash_labels["cache_usage"].setText(_format_bytes(cache_bytes))
        last_sync = int(state.get("last_sync_at") or 0)
        self.dash_labels["last_sync"].setText(
            datetime.fromtimestamp(last_sync).strftime("%H:%M:%S") if last_sync else "Never"
        )

        self.sync_cursor_lbl.setText(str(state.get("last_seq", 0)))
        self.cache_used_lbl.setText(_format_bytes(cache_bytes))
        self._load_drive_folder(self.current_folder_id)
        self._refresh_transfers()

    def _set_drive_view(self, mode: str) -> None:
        is_grid = mode == "grid"
        self.details_view_btn.setChecked(not is_grid)
        self.grid_view_btn.setChecked(is_grid)
        self.drive_view_stack.setCurrentIndex(1 if is_grid else 0)

    def _on_search_changed(self, text: str) -> None:
        if text.strip() and self.stack.currentIndex() != 1:
            self.sidebar.setCurrentRow(1)
        self._load_drive_folder(self.current_folder_id)

    def _load_drive_folder(self, folder_id: str | None) -> None:
        self.current_folder_id = folder_id
        self.drive_breadcrumb_lbl.setText("My Drive" if folder_id is None else f"My Drive  ›  Folder ({folder_id[:8]})")
        folders, files = self.controller.db.list_directory(folder_id)
        query = self.drive_search_edit.text().strip().lower() if hasattr(self, "drive_search_edit") else ""
        if query:
            folders = [fld for fld in folders if query in fld["name"].lower()]
            files = [fil for fil in files if query in fil["name"].lower()]

        dir_icon = self.style().standardIcon(QStyle.StandardPixmap.SP_DirIcon)
        file_icon = self.style().standardIcon(QStyle.StandardPixmap.SP_FileIcon)

        self.drive_table.setRowCount(len(folders) + len(files))
        self.drive_grid.clear()
        row = 0
        for fld in folders:
            item = QTableWidgetItem(dir_icon, fld["name"])
            item.setData(Qt.ItemDataRole.UserRole, ("folder", fld["id"]))
            self.drive_table.setItem(row, 0, item)
            self.drive_table.setItem(row, 1, QTableWidgetItem("Folder"))
            self.drive_table.setItem(row, 2, QTableWidgetItem("—"))
            self.drive_table.setItem(
                row, 3, QTableWidgetItem(datetime.fromtimestamp(fld["updated_at"]).strftime("%Y-%m-%d %H:%M"))
            )
            self.drive_table.setRowHeight(row, 38)

            gitem = QListWidgetItem(dir_icon, fld["name"])
            gitem.setData(Qt.ItemDataRole.UserRole, ("folder", fld["id"]))
            gitem.setTextAlignment(Qt.AlignmentFlag.AlignHCenter)
            self.drive_grid.addItem(gitem)
            row += 1
        for fil in files:
            item = QTableWidgetItem(file_icon, fil["name"])
            item.setData(Qt.ItemDataRole.UserRole, ("file", fil["id"]))
            self.drive_table.setItem(row, 0, item)
            self.drive_table.setItem(row, 1, QTableWidgetItem("File"))
            self.drive_table.setItem(row, 2, QTableWidgetItem(_format_bytes(int(fil["size_bytes"]))))
            self.drive_table.setItem(
                row, 3, QTableWidgetItem(datetime.fromtimestamp(fil["updated_at"]).strftime("%Y-%m-%d %H:%M"))
            )
            self.drive_table.setRowHeight(row, 38)

            gitem = QListWidgetItem(file_icon, fil["name"])
            gitem.setData(Qt.ItemDataRole.UserRole, ("file", fil["id"]))
            gitem.setToolTip(f"{fil['name']} ({_format_bytes(int(fil['size_bytes']))})")
            gitem.setTextAlignment(Qt.AlignmentFlag.AlignHCenter)
            self.drive_grid.addItem(gitem)
            row += 1

    def _on_drive_double_click(self, index) -> None:
        item = self.drive_table.item(index.row(), 0)
        if not item:
            return
        kind, entity_id = item.data(Qt.ItemDataRole.UserRole)
        if kind == "folder":
            self._load_drive_folder(entity_id)

    def _on_drive_grid_double_click(self, item: QListWidgetItem) -> None:
        data = item.data(Qt.ItemDataRole.UserRole)
        if not data:
            return
        kind, entity_id = data
        if kind == "folder":
            self._load_drive_folder(entity_id)

    def _create_folder_prompt(self) -> None:
        if not self.controller.cloud_client:
            QMessageBox.information(self, "Cloud Required", "Configure Cloudflare sync first.")
            return
        from PySide6.QtWidgets import QInputDialog
        name, ok = QInputDialog.getText(self, "New Folder", "Folder name:")
        if ok and name.strip():
            res = self.controller.cloud_client.create_folder(
                name=name.strip(), parent_id=self.current_folder_id
            )
            self.controller.db.upsert_folder(res["folder"])
            self._load_drive_folder(self.current_folder_id)

    def _upload_file_prompt(self) -> None:
        if not self.controller.upload_engine or not self.controller.settings.telegram_channel_id:
            QMessageBox.information(self, "Setup Required", "Configure Telegram connection first.")
            return
        path, _ = QFileDialog.getOpenFileName(self, "Select File to Upload")
        if path:
            src = Path(path)
            staging = self.controller.config.temp_dir / f"gui_{src.name}"
            staging.write_bytes(src.read_bytes())
            self.controller.upload_engine.enqueue_file(
                folder_id=self.current_folder_id,
                file_name=src.name,
                temp_file_path=staging,
                channel_id=self.controller.settings.telegram_channel_id,
            )

    def _refresh_transfers(self) -> None:
        ops = self.controller.db.get_recoverable_operations()
        self.transfers_table.setRowCount(len(ops))
        for r, op in enumerate(ops):
            self.transfers_table.setItem(r, 0, QTableWidgetItem(op["operation_id"][:8]))
            self.transfers_table.setItem(r, 1, QTableWidgetItem(op["entity_id"][:8]))
            self.transfers_table.setItem(r, 2, QTableWidgetItem(op["action"]))
            self.transfers_table.setItem(r, 3, QTableWidgetItem(op["status"]))
            self.transfers_table.setItem(r, 4, QTableWidgetItem(str(op["retry_count"])))

    def _refresh_trash(self) -> None:
        folders, files = self.controller.db.list_deleted()
        self.trash_table.setRowCount(len(folders) + len(files))
        r = 0
        for item in folders + files:
            self.trash_table.setItem(r, 0, QTableWidgetItem(item["name"]))
            self.trash_table.setItem(r, 1, QTableWidgetItem("Folder" if "parent_id" in item else "File"))
            self.trash_table.setItem(r, 2, QTableWidgetItem(_format_bytes(int(item.get("size_bytes", 0)))))
            dt = item.get("deleted_at") or item.get("updated_at")
            self.trash_table.setItem(r, 3, QTableWidgetItem(datetime.fromtimestamp(dt).strftime("%Y-%m-%d %H:%M")))
            r += 1

    def _refresh_devices(self) -> None:
        if not self.controller.cloud_client:
            return
        try:
            devices = self.controller.cloud_client.list_devices()
            self.devices_table.setRowCount(len(devices))
            for r, dev in enumerate(devices):
                name_item = QTableWidgetItem(dev["device_name"])
                name_item.setData(Qt.ItemDataRole.UserRole, dev["id"])
                self.devices_table.setItem(r, 0, name_item)
                self.devices_table.setItem(r, 1, QTableWidgetItem(dev["os_version"]))
                self.devices_table.setItem(r, 2, QTableWidgetItem("Revoked" if dev["is_revoked"] else "Active"))
                self.devices_table.setItem(
                    r, 3, QTableWidgetItem(datetime.fromtimestamp(dev["last_seen_at"]).strftime("%Y-%m-%d %H:%M"))
                )
        except Exception as exc:
            QMessageBox.warning(self, "Error", str(exc))

    def _revoke_selected_device(self) -> None:
        if not self.controller.cloud_client:
            return
        row = self.devices_table.currentRow()
        if row < 0:
            QMessageBox.information(self, "Select Device", "Select a device row to revoke.")
            return
        item = self.devices_table.item(row, 0)
        if not item:
            return
        device_id = item.data(Qt.ItemDataRole.UserRole)
        try:
            self.controller.cloud_client.revoke_device(device_id)
            self._refresh_devices()
        except Exception as exc:
            QMessageBox.warning(self, "Error", str(exc))

    def _toggle_mount(self) -> None:
        try:
            if self.controller.is_mounted:
                self.controller.unmount()
            else:
                self.controller.mount()
            self.refresh_live_views()
        except Exception as exc:
            QMessageBox.critical(self, "Mount Error", str(exc))

    def _open_explorer(self) -> None:
        drive = self.controller.settings.drive_letter.rstrip("\\") + "\\"
        if os.path.exists(drive):
            subprocess.Popen(["explorer.exe", drive])
        else:
            QMessageBox.information(self, "Drive Not Mounted", f"{drive} is not currently mounted.")

    def _cancel_transfer(self, transfer_id: str) -> None:
        if self.controller.upload_engine:
            self.controller.upload_engine.cancel(transfer_id)
        if self.controller.cache_manager:
            self.controller.cache_manager.cancel(transfer_id)

    def _sync_now(self) -> None:
        if self.controller.sync_engine:
            self.controller.sync_engine.trigger_now()

    def _save_telegram_settings(self) -> None:
        secrets = self.controller.load_secrets()
        secrets["bot_token"] = self.tg_token_edit.text().strip()
        secrets["api_id"] = int(self.tg_api_id_edit.text().strip() or 0)
        secrets["api_hash"] = self.tg_api_hash_edit.text().strip()
        self.controller.save_secrets(secrets)

        self.controller.settings.telegram_channel_id = self.tg_channel_edit.text().strip()
        self.controller.settings.local_bot_api_exe = self.tg_exe_edit.text().strip()
        self.controller.config.save_settings(self.controller.settings)

        if secrets["bot_token"] and secrets["api_id"] and secrets["api_hash"] and not self.controller.settings.local_bot_api_exe:
            if isinstance(self.controller.tg_client, TelegramMtprotoClient):
                self.controller.tg_client.close()
            self.controller.tg_client = TelegramMtprotoClient(
                bot_token=secrets["bot_token"],
                api_id=secrets["api_id"],
                api_hash=secrets["api_hash"],
            )
        self.controller.reconfigure_engines()

        QMessageBox.information(self, "Saved", "Credentials encrypted with Windows DPAPI and saved.")

    def _test_telegram_connection(self) -> None:
        token = self.tg_token_edit.text().strip()
        api_id = int(self.tg_api_id_edit.text().strip() or 0)
        api_hash = self.tg_api_hash_edit.text().strip()
        channel = self.tg_channel_edit.text().strip()
        exe_path = self.tg_exe_edit.text().strip()
        if not token or not channel:
            QMessageBox.warning(self, "Missing Fields", "Enter Bot Token and Private Channel ID.")
            return
        try:
            if exe_path:
                url = f"http://{self.controller.settings.local_bot_api_host}:{self.controller.settings.local_bot_api_port}"
                client = TelegramLocalClient(bot_token=token, base_url=url)
                res = client.test_connection(channel)
            else:
                if not api_id or not api_hash:
                    QMessageBox.warning(self, "Missing Fields", "Enter API ID and API Hash from my.telegram.org.")
                    return
                mt_client = TelegramMtprotoClient(bot_token=token, api_id=api_id, api_hash=api_hash)
                try:
                    res = mt_client.test_connection(channel)
                finally:
                    mt_client.close()
            self.controller.telegram_connected = True
            self.refresh_live_views()
            QMessageBox.information(
                self,
                "Connection Successful",
                f"Connected as @{res['bot'].get('username')} to channel '{res['chat'].get('title')}'.",
            )
        except Exception as exc:
            self.controller.telegram_connected = False
            self.refresh_live_views()
            QMessageBox.critical(self, "Connection Failed", str(exc))

    def _save_sync_settings(self) -> None:
        self.controller.settings.cloud_api_url = self.cloud_url_edit.text().strip()
        self.controller.settings.sync_interval_seconds = self.sync_interval_spin.value()
        self.controller.config.save_settings(self.controller.settings)
        QMessageBox.information(self, "Saved", "Sync settings saved.")

    def _cloud_auth(self, *, register: bool) -> None:
        from windows_client.metadata.client import CloudMetadataClient
        from windows_client.metadata.sync_engine import SyncEngine

        url = self.cloud_url_edit.text().strip()
        email = self.sync_email_edit.text().strip()
        password = self.sync_password_edit.text()
        device_name = self.sync_device_edit.text().strip() or socket.gethostname()
        if not url or not email or not password:
            QMessageBox.warning(self, "Missing Fields", "Enter Worker URL, Email, and Password.")
            return
        try:
            client = CloudMetadataClient(base_url=url)
            if register:
                res = client.register(
                    email=email,
                    password=password,
                    device_name=device_name,
                    telegram_channel_id=self.controller.settings.telegram_channel_id or None,
                )
            else:
                res = client.login(email=email, password=password, device_name=device_name)

            secrets = self.controller.load_secrets()
            secrets["device_token"] = res["device_token"]
            self.controller.save_secrets(secrets)

            self.controller.settings.cloud_api_url = url
            if res.get("telegram_channel_id") and not self.controller.settings.telegram_channel_id:
                self.controller.settings.telegram_channel_id = str(res["telegram_channel_id"])
            self.controller.config.save_settings(self.controller.settings)
            self.controller.db.update_sync_state(
                workspace_id=res["workspace_id"],
                device_id=res["device_id"],
            )

            self.controller.cloud_client = CloudMetadataClient(
                base_url=url, device_token=res["device_token"]
            )
            self.controller.cloud_connected = True
            self.controller.reconfigure_engines()
            if self.controller.sync_engine:
                self.controller.sync_engine.stop()
            self.controller.sync_engine = SyncEngine(
                db=self.controller.db,
                cloud_client=self.controller.cloud_client,
                base_interval_seconds=float(self.controller.settings.sync_interval_seconds),
            )
            self.controller.sync_engine.start()
            self.refresh_live_views()
            QMessageBox.information(
                self,
                "Connected",
                f"Device '{device_name}' connected to Cloudflare workspace.",
            )
        except Exception as exc:
            QMessageBox.critical(self, "Authentication Failed", str(exc))

    def _save_cache_limit(self) -> None:
        self.controller.settings.max_cache_bytes = self.cache_limit_gb.value() * (1024**3)
        self.controller.config.save_settings(self.controller.settings)
        if self.controller.cache_manager:
            self.controller.cache_manager.max_cache_bytes = self.controller.settings.max_cache_bytes
            self.controller.cache_manager.evict_if_needed()
        QMessageBox.information(self, "Saved", "Cache limit updated.")

    def _clear_cache(self) -> None:
        if self.controller.cache_manager:
            removed = self.controller.cache_manager.clear_cache()
            QMessageBox.information(self, "Cache Cleared", f"Removed {removed} cached file(s).")
            self.refresh_live_views()

    def _save_general_settings(self) -> None:
        self.controller.settings.drive_letter = self.drive_letter_edit.text().strip() or "T:"
        self.controller.settings.auto_start = self.autostart_chk.isChecked()
        self.controller.settings.theme = self.theme_combo.currentText()
        self.controller.config.save_settings(self.controller.settings)
        if self.controller.settings.auto_start:
            enable_autostart()
        else:
            disable_autostart()
        self._apply_theme(self.controller.settings.theme)
        QMessageBox.information(self, "Saved", "Settings saved.")

    def _refresh_logs(self) -> None:
        if self.log_file.is_file():
            text = self.log_file.read_text(encoding="utf-8", errors="replace")
            self.logs_view.setPlainText(text[-25000:])
        else:
            self.logs_view.setPlainText("No log file created yet.")
