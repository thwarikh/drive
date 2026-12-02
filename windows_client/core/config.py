"""Application configuration and directory layout for Telegram Drive."""

from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass
from pathlib import Path


def get_default_data_dir() -> Path:
    local_app_data = os.environ.get("LOCALAPPDATA")
    if local_app_data:
        return Path(local_app_data) / "TelegramDrive"
    return Path.home() / "AppData" / "Local" / "TelegramDrive"


@dataclass
class AppSettings:
    drive_letter: str = "T:"
    volume_label: str = "Telegram Drive"
    cloud_api_url: str = ""
    telegram_channel_id: str = ""
    local_bot_api_host: str = "127.0.0.1"
    local_bot_api_port: int = 8081
    local_bot_api_exe: str = ""
    sync_interval_seconds: int = 5
    max_cache_bytes: int = 10 * 1024 * 1024 * 1024  # 10 GB default
    auto_start: bool = True
    theme: str = "system"


class ConfigManager:
    """Manages non-secret application settings and standard directory paths."""

    def __init__(self, base_dir: Path | None = None) -> None:
        self.base_dir = base_dir or get_default_data_dir()
        self.cache_dir = self.base_dir / "Cache"
        self.logs_dir = self.base_dir / "Logs"
        self.temp_dir = self.base_dir / "Temp"
        self.bot_api_dir = self.base_dir / "BotApiData"
        self.db_path = self.base_dir / "local.db"
        self.secrets_path = self.base_dir / "credentials.dpapi"
        self.settings_path = self.base_dir / "settings.json"
        self.ensure_directories()

    def ensure_directories(self) -> None:
        for path in (self.base_dir, self.cache_dir, self.logs_dir, self.temp_dir, self.bot_api_dir):
            path.mkdir(parents=True, exist_ok=True)

    def load_settings(self) -> AppSettings:
        if not self.settings_path.exists():
            return AppSettings()
        data = json.loads(self.settings_path.read_text(encoding="utf-8"))
        valid_fields = {f.name for f in AppSettings.__dataclass_fields__.values()}
        filtered = {k: v for k, v in data.items() if k in valid_fields}
        return AppSettings(**filtered)

    def save_settings(self, settings: AppSettings) -> None:
        tmp = self.settings_path.with_suffix(".tmp")
        tmp.write_text(json.dumps(asdict(settings), indent=2), encoding="utf-8")
        tmp.replace(self.settings_path)
