"""Application controller orchestrating Local Bot API, Cloud Sync, Uploader, and WinFsp."""

from __future__ import annotations

import logging
import threading
from pathlib import Path
from typing import Any

from windows_client.cache.manager import CacheManager
from windows_client.core.autostart import enable_autostart, is_autostart_enabled
from windows_client.core.config import AppSettings, ConfigManager
from windows_client.database.local_db import LocalDatabase
from windows_client.filesystem.tg_drive_fs import TelegramDriveOperations, mount_drive
from windows_client.metadata.client import CloudMetadataClient
from windows_client.metadata.sync_engine import SyncEngine
from windows_client.security.dpapi import CredentialStore, SecretRedactingFilter
from windows_client.telegram.client import TelegramLocalClient
from windows_client.telegram.local_bot_api import (
    LocalBotApiProcess,
    resolve_bot_api_executable,
)
from windows_client.telegram.mtproto_client import TelegramMtprotoClient
from windows_client.telegram.upload_engine import UploadEngine

logger = logging.getLogger(__name__)


class AppController:
    """Central runtime coordinator for Telegram Drive."""

    def __init__(self, config_manager: ConfigManager | None = None) -> None:
        self.config = config_manager or ConfigManager()
        self.settings: AppSettings = self.config.load_settings()
        self.cred_store = CredentialStore(self.config.secrets_path)
        self.db = LocalDatabase(self.config.db_path)

        self.redactor = SecretRedactingFilter()
        logging.getLogger().addFilter(self.redactor)

        self.bot_api_proc: LocalBotApiProcess | None = None
        self.tg_client: TelegramLocalClient | TelegramMtprotoClient | None = None
        self.cloud_client: CloudMetadataClient | None = None
        self.cache_manager: CacheManager | None = None
        self.upload_engine: UploadEngine | None = None
        self.sync_engine: SyncEngine | None = None

        self._fs = None
        self._ops: TelegramDriveOperations | None = None
        self._fs_thread: threading.Thread | None = None
        self.is_mounted = False
        self.telegram_connected = False
        self.cloud_connected = False
        self.on_upload_progress = None

    def load_secrets(self) -> dict[str, Any]:
        secrets = self.cred_store.load()
        for key in ("bot_token", "api_hash", "device_token"):
            val = secrets.get(key)
            if isinstance(val, str) and val:
                self.redactor.add_secret(val)
        return secrets

    def save_secrets(self, secrets: dict[str, Any]) -> None:
        for key in ("bot_token", "api_hash", "device_token"):
            val = secrets.get(key)
            if isinstance(val, str) and val:
                self.redactor.add_secret(val)
        self.cred_store.save(secrets)

    def start_services(self) -> None:
        """Initialize Telegram Local Bot API, Cloudflare sync, upload engine, and mount T:."""
        self.settings = self.config.load_settings()
        if self.settings.auto_start and not is_autostart_enabled():
            enable_autostart()
        secrets = self.load_secrets()

        bot_token = str(secrets.get("bot_token", ""))
        api_id = int(secrets.get("api_id", 0) or 0)
        api_hash = str(secrets.get("api_hash", ""))
        device_token = str(secrets.get("device_token", ""))

        # 1. Connect to Telegram: use Local Bot API Server if binary exists,
        # otherwise use built-in Telethon MTProto Bot engine (2,000 MB native).
        exe = resolve_bot_api_executable(self.settings.local_bot_api_exe)
        if exe and api_id and api_hash:
            self.bot_api_proc = LocalBotApiProcess(
                exe_path=exe,
                api_id=api_id,
                api_hash=api_hash,
                data_dir=self.config.bot_api_dir,
                temp_dir=self.config.temp_dir,
                host=self.settings.local_bot_api_host,
                port=self.settings.local_bot_api_port,
            )
            try:
                self.bot_api_proc.start()
            except Exception as exc:
                logger.error("Failed to start Local Bot API Server: %s", exc)

        if bot_token and api_id and api_hash and not self.bot_api_proc:
            self.tg_client = TelegramMtprotoClient(
                bot_token=bot_token,
                api_id=api_id,
                api_hash=api_hash,
            )
        elif bot_token:
            base_tg_url = f"http://{self.settings.local_bot_api_host}:{self.settings.local_bot_api_port}"
            self.tg_client = TelegramLocalClient(bot_token=bot_token, base_url=base_tg_url)

        if self.tg_client:
            try:
                if self.settings.telegram_channel_id:
                    self.tg_client.test_connection(self.settings.telegram_channel_id)
                else:
                    self.tg_client.get_me()
                self.telegram_connected = True
            except Exception as exc:
                logger.warning("Telegram connection check failed: %s", exc)
                self.telegram_connected = False

        # 2. Initialize Cloudflare metadata client
        if self.settings.cloud_api_url and device_token:
            self.cloud_client = CloudMetadataClient(
                base_url=self.settings.cloud_api_url,
                device_token=device_token,
            )
            self.cloud_connected = True

        # 3. Cache & Upload engines
        self.reconfigure_engines()

        # 4. Sync Engine
        if self.cloud_client:
            self.sync_engine = SyncEngine(
                db=self.db,
                cloud_client=self.cloud_client,
                base_interval_seconds=float(self.settings.sync_interval_seconds),
            )
            self.sync_engine.start()

    def reconfigure_engines(self) -> None:
        """Initialize or update CacheManager, UploadEngine, and mounted WinFsp operations."""
        secrets = self.load_secrets()
        bot_token = str(secrets.get("bot_token", ""))
        api_id = int(secrets.get("api_id", 0) or 0)
        api_hash = str(secrets.get("api_hash", ""))

        if not self.tg_client and bot_token and api_id and api_hash:
            self.tg_client = TelegramMtprotoClient(
                bot_token=bot_token,
                api_id=api_id,
                api_hash=api_hash,
            )

        if self.tg_client:
            if not self.cache_manager:
                self.cache_manager = CacheManager(
                    cache_dir=self.config.cache_dir,
                    db=self.db,
                    telegram_client=self.tg_client,
                    max_cache_bytes=self.settings.max_cache_bytes,
                    on_progress=self.on_upload_progress,
                )
                cleared = self.cache_manager.clear_all_on_startup()
                if cleared:
                    logger.info("Cleared %d cached file(s) on startup", cleared)
            else:
                self.cache_manager.telegram_client = self.tg_client
                self.cache_manager.on_progress = self.on_upload_progress

            commit_fn = self.cloud_client.create_file if self.cloud_client else None
            if not self.upload_engine:
                self.upload_engine = UploadEngine(
                    db=self.db,
                    telegram_client=self.tg_client,
                    metadata_commit_fn=commit_fn,
                    on_progress=self.on_upload_progress,
                )
                self.upload_engine.recover_pending_uploads()
                self.upload_engine.start()
            else:
                self.upload_engine.telegram_client = self.tg_client
                self.upload_engine.metadata_commit_fn = commit_fn
                self.upload_engine.on_progress = self.on_upload_progress

        if self._ops:
            self._ops.channel_id = self.settings.telegram_channel_id
            self._ops.cache_manager = self.cache_manager
            self._ops.upload_engine = self.upload_engine
            self._ops.cloud_client = self.cloud_client

    def mount(self) -> None:
        if self.is_mounted:
            return
        self._ops = TelegramDriveOperations(
            db=self.db,
            temp_dir=self.config.temp_dir,
            channel_id=self.settings.telegram_channel_id,
            cache_manager=self.cache_manager,
            upload_engine=self.upload_engine,
            cloud_client=self.cloud_client,
            volume_label=self.settings.volume_label,
        )
        self._fs = mount_drive(self.settings.drive_letter, self._ops, debug=False)
        self._fs_thread = threading.Thread(target=self._fs.start, daemon=True)
        self._fs_thread.start()
        self.is_mounted = True
        logger.info("Mounted virtual drive at %s", self.settings.drive_letter)

    def unmount(self) -> None:
        if not self.is_mounted or not self._fs:
            return
        try:
            self._fs.stop()
        finally:
            self._fs = None
            self.is_mounted = False
            logger.info("Unmounted virtual drive %s", self.settings.drive_letter)

    def shutdown(self) -> None:
        self.unmount()
        if self.sync_engine:
            self.sync_engine.stop()
        if self.upload_engine:
            self.upload_engine.stop()
        if self.bot_api_proc:
            self.bot_api_proc.stop()
        if isinstance(self.tg_client, TelegramMtprotoClient):
            self.tg_client.close()
        self.db.close()
