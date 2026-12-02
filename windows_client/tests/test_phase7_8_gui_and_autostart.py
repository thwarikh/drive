"""Phase 7 & 8 tests: Single-instance lock, AppController, and PySide6 MainWindow."""

import os
from pathlib import Path

from PySide6.QtWidgets import QApplication

from windows_client.core.app_controller import AppController
from windows_client.core.autostart import SingleInstanceLock
from windows_client.core.config import ConfigManager
from windows_client.gui.main_window import MainWindow


def test_single_instance_lock_prevents_duplicates() -> None:
    name = f"Local\\TelegramDriveTest_{os.getpid()}"
    lock1 = SingleInstanceLock(name)
    lock2 = SingleInstanceLock(name)
    assert lock1.acquire() is True
    assert lock2.acquire() is False
    lock1.release()
    assert lock2.acquire() is True
    lock2.release()


def test_main_window_renders_all_ten_pages(tmp_path: Path) -> None:
    app = QApplication.instance() or QApplication([])
    cfg = ConfigManager(base_dir=tmp_path / "app_data")
    controller = AppController(config_manager=cfg)
    win = MainWindow(controller)
    try:
        assert win.stack.count() == 10
        assert win.sidebar.count() == 10
        win.refresh_live_views()
        assert win.dash_labels["file_count"].text() == "0"
    finally:
        win.tray.hide()
        win._refresh_timer.stop()
        controller.shutdown()
        app.processEvents()
