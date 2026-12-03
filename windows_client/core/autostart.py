"""Windows single-instance lock and per-user auto-startup management."""

from __future__ import annotations

import ctypes
import logging
import subprocess
import sys
from pathlib import Path

logger = logging.getLogger(__name__)

_ERROR_ALREADY_EXISTS = 183
_TASK_NAME = "TelegramDriveAutoStart"


class SingleInstanceLock:
    """Prevents multiple Telegram Drive instances for the same Windows user."""

    def __init__(self, name: str = "Local\\TelegramDriveSingleInstance") -> None:
        self.name = name
        self._handle: int | None = None

    def acquire(self) -> bool:
        kernel32 = ctypes.windll.kernel32
        handle = kernel32.CreateMutexW(None, False, self.name)
        if not handle:
            return False
        if kernel32.GetLastError() == _ERROR_ALREADY_EXISTS:
            kernel32.CloseHandle(handle)
            return False
        self._handle = handle
        return True

    def release(self) -> None:
        if self._handle:
            ctypes.windll.kernel32.CloseHandle(self._handle)
            self._handle = None


def get_launch_command() -> str:
    if getattr(sys, "frozen", False):
        return f'"{Path(sys.executable).resolve()}" --tray'
    python_exe = Path(sys.executable).resolve()
    run_py = Path(__file__).resolve().parents[1] / "run.py"
    return f'"{python_exe}" "{run_py}" --tray'


def enable_autostart() -> bool:
    """Register per-user logon startup in Registry Run and Task Scheduler."""
    cmd = get_launch_command()
    reg_ok = False
    task_ok = False
    try:
        import winreg

        with winreg.OpenKey(
            winreg.HKEY_CURRENT_USER,
            r"Software\Microsoft\Windows\CurrentVersion\Run",
            0,
            winreg.KEY_SET_VALUE,
        ) as key:
            winreg.SetValueEx(key, "TelegramDrive", 0, winreg.REG_SZ, cmd)
            reg_ok = True
    except Exception as exc:
        logger.warning("Failed to set HKCU Run autostart: %s", exc)

    try:
        res = subprocess.run(
            [
                "schtasks",
                "/Create",
                "/TN",
                _TASK_NAME,
                "/TR",
                cmd,
                "/SC",
                "ONLOGON",
                "/RL",
                "LIMITED",
                "/F",
            ],
            capture_output=True,
            text=True,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
        task_ok = res.returncode == 0
    except Exception as exc:
        logger.warning("Failed to configure Task Scheduler autostart: %s", exc)
    return reg_ok or task_ok


def disable_autostart() -> bool:
    """Remove per-user logon startup from Registry Run and Task Scheduler."""
    ok = False
    try:
        import winreg

        with winreg.OpenKey(
            winreg.HKEY_CURRENT_USER,
            r"Software\Microsoft\Windows\CurrentVersion\Run",
            0,
            winreg.KEY_SET_VALUE,
        ) as key:
            winreg.DeleteValue(key, "TelegramDrive")
            ok = True
    except FileNotFoundError:
        pass
    except Exception:
        pass
    try:
        res = subprocess.run(
            ["schtasks", "/Delete", "/TN", _TASK_NAME, "/F"],
            capture_output=True,
            text=True,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
        ok = ok or (res.returncode == 0)
    except Exception:
        pass
    return ok


def is_autostart_enabled() -> bool:
    try:
        import winreg

        with winreg.OpenKey(
            winreg.HKEY_CURRENT_USER,
            r"Software\Microsoft\Windows\CurrentVersion\Run",
        ) as key:
            val, _ = winreg.QueryValueEx(key, "TelegramDrive")
            if val:
                return True
    except Exception:
        pass
    try:
        res = subprocess.run(
            ["schtasks", "/Query", "/TN", _TASK_NAME],
            capture_output=True,
            text=True,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
        return res.returncode == 0
    except Exception:
        return False
