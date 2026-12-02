"""Application entry point for Telegram Drive Windows Desktop."""

from __future__ import annotations

import argparse
import logging
from logging.handlers import RotatingFileHandler
import sys
from pathlib import Path

from PySide6.QtWidgets import QApplication

from windows_client.core.app_controller import AppController
from windows_client.core.autostart import SingleInstanceLock
from windows_client.core.config import ConfigManager
from windows_client.gui.main_window import MainWindow
from windows_client.security.dpapi import SecretRedactingFilter


def _configure_logging(logs_dir: Path) -> Path:
    logs_dir.mkdir(parents=True, exist_ok=True)
    log_file = logs_dir / "app.log"
    handler = RotatingFileHandler(
        log_file, maxBytes=5 * 1024 * 1024, backupCount=3, encoding="utf-8"
    )
    formatter = logging.Formatter(
        "%(asctime)s [%(levelname)s] %(name)s: %(message)s"
    )
    handler.setFormatter(formatter)

    root = logging.getLogger()
    root.setLevel(logging.INFO)
    root.addHandler(handler)
    root.addFilter(SecretRedactingFilter())
    return log_file


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Telegram Drive Windows Client")
    parser.add_argument("--tray", action="store_true", help="Start minimized to system tray")
    parser.add_argument("--no-mount", action="store_true", help="Do not mount drive on startup")
    args = parser.parse_args(argv)

    lock = SingleInstanceLock()
    if not lock.acquire():
        return 0

    config = ConfigManager()
    log_file = _configure_logging(config.logs_dir)

    app = QApplication(sys.argv)
    app.setApplicationName("Telegram Drive")
    app.setQuitOnLastWindowClosed(False)

    controller = AppController(config_manager=config)
    window = MainWindow(controller, log_file=log_file)
    if not args.tray:
        window.show()

    def _startup_worker() -> None:
        try:
            controller.start_services()
        except Exception as exc:
            logging.getLogger(__name__).warning("Background service startup failed: %s", exc)
        if not args.no_mount:
            try:
                controller.mount()
            except Exception as exc:
                logging.getLogger(__name__).warning("Initial mount skipped/failed: %s", exc)

    import threading
    threading.Thread(target=_startup_worker, daemon=True).start()

    try:
        return app.exec()
    finally:
        controller.shutdown()
        lock.release()


if __name__ == "__main__":
    raise SystemExit(main())
