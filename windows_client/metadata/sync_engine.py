"""Incremental 5-second synchronization engine with adaptive backoff and conflict safety."""

from __future__ import annotations

import json
import logging
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from windows_client.database.local_db import LocalDatabase
from windows_client.metadata.client import CloudApiError, CloudMetadataClient

logger = logging.getLogger(__name__)


def make_conflict_name(filename: str, device_name: str = "Local") -> str:
    """Create a non-destructive conflict copy filename."""
    p = Path(filename)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    safe_dev = "".join(c if c.isalnum() or c in "-_" else "_" for c in device_name)[:24] or "Device"
    return f"{p.stem} (Conflict - {safe_dev} {stamp}){p.suffix}"


class SyncEngine:
    """Polls Cloudflare Workers /api/sync incrementally and updates LocalDatabase."""

    def __init__(
        self,
        *,
        db: LocalDatabase,
        cloud_client: CloudMetadataClient,
        base_interval_seconds: float = 5.0,
        max_backoff_seconds: float = 60.0,
        on_sync_completed: Callable[[int], None] | None = None,
        on_device_revoked: Callable[[], None] | None = None,
    ) -> None:
        self.db = db
        self.cloud_client = cloud_client
        self.base_interval_seconds = base_interval_seconds
        self.max_backoff_seconds = max_backoff_seconds
        self.on_sync_completed = on_sync_completed
        self.on_device_revoked = on_device_revoked

        self._stop_event = threading.Event()
        self._wake_event = threading.Event()
        self._thread: threading.Thread | None = None
        self._sync_lock = threading.Lock()
        self.last_error: str | None = None
        self.consecutive_failures = 0

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop_event.clear()
        self._thread = threading.Thread(target=self._loop, daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop_event.set()
        self._wake_event.set()
        if self._thread:
            self._thread.join(timeout=5.0)
            self._thread = None

    def trigger_now(self) -> None:
        """Wake the background sync loop immediately."""
        self._wake_event.set()

    def sync_once(self) -> int:
        """Pull all incremental operations since last_seq and apply locally."""
        with self._sync_lock:
            state = self.db.get_sync_state()
            cursor = int(state.get("last_seq", 0))
            local_device_id = state.get("device_id")
            applied = 0

            while True:
                batch = self.cloud_client.sync_pull(cursor=cursor, limit=200)
                ops = batch.get("operations", [])
                if not ops:
                    break

                for op in ops:
                    self._apply_operation(op, local_device_id)
                    applied += 1

                next_cursor = int(batch.get("next_cursor", cursor))
                if next_cursor > cursor:
                    cursor = next_cursor
                    self.db.update_sync_state(last_seq=cursor, last_sync_at=int(time.time()))
                    self.cloud_client.sync_ack(cursor)

                if not batch.get("has_more"):
                    break

            if applied == 0:
                self.db.update_sync_state(last_sync_at=int(time.time()))

            self.last_error = None
            self.consecutive_failures = 0
            if self.on_sync_completed:
                self.on_sync_completed(applied)
            return applied

    def _apply_operation(self, op: dict[str, Any], local_device_id: str | None) -> None:
        entity_type = op["entity_type"]
        action = op["action"]
        payload = json.loads(op["payload_json"]) if isinstance(op["payload_json"], str) else op["payload_json"]

        if entity_type == "device" and action == "revoke":
            if local_device_id and op["entity_id"] == local_device_id:
                logger.warning("This device was revoked remotely!")
                if self.on_device_revoked:
                    self.on_device_revoked()
            return

        if entity_type == "folder":
            if action == "purge":
                self.db.remove_folder_permanently(op["entity_id"])
                return
            folder_rec = payload.get("folder") if action == "delete" else payload
            if folder_rec:
                self.db.upsert_folder(folder_rec)
            return

        if entity_type == "file":
            if action == "purge":
                self.db.remove_file_permanently(op["entity_id"])
                return
            file_rec = payload.get("file") if action == "delete" else payload
            if file_rec:
                self.db.upsert_file(file_rec)

    def _loop(self) -> None:
        while not self._stop_event.is_set():
            try:
                self.sync_once()
                delay = self.base_interval_seconds
            except CloudApiError as exc:
                self.last_error = str(exc)
                if exc.status_code == 403 and exc.code == "DEVICE_REVOKED":
                    logger.error("Device revoked by server; stopping sync loop.")
                    if self.on_device_revoked:
                        self.on_device_revoked()
                    break
                self.consecutive_failures += 1
                delay = min(
                    self.base_interval_seconds * (2 ** min(self.consecutive_failures, 4)),
                    self.max_backoff_seconds,
                )
            except Exception as exc:
                self.last_error = str(exc)
                self.consecutive_failures += 1
                delay = min(
                    self.base_interval_seconds * (2 ** min(self.consecutive_failures, 4)),
                    self.max_backoff_seconds,
                )
                logger.warning("Sync error (retry in %.1fs): %s", delay, exc)

            self._wake_event.wait(timeout=delay)
            self._wake_event.clear()
