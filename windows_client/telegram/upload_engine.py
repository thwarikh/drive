"""Streaming upload engine with SHA-256 verification and crash recovery."""

from __future__ import annotations

import hashlib
import json
import logging
import mimetypes
import queue
import threading
import time
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

from windows_client.database.local_db import LocalDatabase
from windows_client.telegram.client import TelegramLocalClient, TelegramUploadResult

logger = logging.getLogger(__name__)

HASH_CHUNK_SIZE = 4 * 1024 * 1024  # 4 MB


def compute_sha256_streaming(
    file_path: Path,
    *,
    progress_callback: Callable[[int, int], None] | None = None,
) -> str:
    """Compute SHA-256 of a file without loading it into RAM."""
    total = file_path.stat().st_size
    processed = 0
    hasher = hashlib.sha256()
    with file_path.open("rb") as fh:
        while True:
            chunk = fh.read(HASH_CHUNK_SIZE)
            if not chunk:
                break
            hasher.update(chunk)
            processed += len(chunk)
            if progress_callback:
                progress_callback(processed, total)
    return hasher.hexdigest()


@dataclass
class UploadTask:
    operation_id: str
    file_id: str
    folder_id: str | None
    file_name: str
    temp_file_path: Path
    channel_id: str
    mime_type: str = "application/octet-stream"


MetadataCommitFn = Callable[[dict[str, Any]], dict[str, Any]]
UploadProgressFn = Callable[[str, str, int, int, str], None]


class UploadEngine:
    """Manages queued uploads to Telegram Local Bot API Server and metadata commits."""

    def __init__(
        self,
        *,
        db: LocalDatabase,
        telegram_client: TelegramLocalClient,
        metadata_commit_fn: MetadataCommitFn | None = None,
        on_progress: UploadProgressFn | None = None,
        max_retries: int = 3,
    ) -> None:
        self.db = db
        self.telegram_client = telegram_client
        self.metadata_commit_fn = metadata_commit_fn
        self.on_progress = on_progress
        self.max_retries = max_retries
        self._queue: queue.Queue[UploadTask | None] = queue.Queue()
        self._cancelled: set[str] = set()
        self._lock = threading.Lock()
        self._worker: threading.Thread | None = None
        self._running = False

    def start(self) -> None:
        if self._running:
            return
        self._running = True
        self._worker = threading.Thread(target=self._run_loop, daemon=True)
        self._worker.start()

    def stop(self) -> None:
        self._running = False
        self._queue.put(None)
        if self._worker:
            self._worker.join(timeout=5.0)
            self._worker = None

    def is_cancelled(self, operation_id: str) -> bool:
        with self._lock:
            return operation_id in self._cancelled

    def cancel(self, operation_id: str) -> None:
        with self._lock:
            self._cancelled.add(operation_id)
        self.db.mark_operation_status(operation_id, "cancelled")

    def enqueue_file(
        self,
        *,
        folder_id: str | None,
        file_name: str,
        temp_file_path: Path,
        channel_id: str,
        file_id: str | None = None,
    ) -> str:
        """Persist operation in SQLite outbox and queue it for upload."""
        op_id = str(uuid.uuid4())
        fid = file_id or str(uuid.uuid4())
        mime_type, _ = mimetypes.guess_type(file_name)
        mime = mime_type or "application/octet-stream"

        payload = {
            "id": fid,
            "folder_id": folder_id,
            "name": file_name,
            "mime_type": mime,
            "channel_id": channel_id,
        }
        self.db.enqueue_operation(
            operation_id=op_id,
            entity_type="file",
            entity_id=fid,
            action="create",
            payload_json=json.dumps(payload),
            status="pending",
            temp_file_path=str(temp_file_path),
        )
        self._queue.put(
            UploadTask(
                operation_id=op_id,
                file_id=fid,
                folder_id=folder_id,
                file_name=file_name,
                temp_file_path=temp_file_path,
                channel_id=channel_id,
                mime_type=mime,
            )
        )
        if self.on_progress:
            sz = temp_file_path.stat().st_size if temp_file_path.is_file() else 0
            self.on_progress(op_id, file_name, 0, sz, "queued")
        return op_id

    def process_task(self, task: UploadTask) -> dict[str, Any]:
        """Execute upload + metadata commit synchronously for a single task."""
        with self._lock:
            if task.operation_id in self._cancelled:
                self.db.mark_operation_status(task.operation_id, "cancelled")
                return {"status": "cancelled"}

        if not task.temp_file_path.is_file():
            self.db.mark_operation_status(
                task.operation_id, "failed", last_error="Staging file missing"
            )
            raise FileNotFoundError(f"Staging file missing: {task.temp_file_path}")

        size_bytes = task.temp_file_path.stat().st_size
        sha256 = compute_sha256_streaming(task.temp_file_path)

        # Duplicate detection via local index
        existing = self.db.find_file_by_sha256(sha256)
        if existing:
            logger.info(
                "Duplicate content detected (sha256=%s); reusing Telegram ref msg=%s",
                sha256[:12],
                existing["telegram_message_id"],
            )
            tg_result = TelegramUploadResult(
                channel_id=existing["telegram_channel_id"],
                message_id=int(existing["telegram_message_id"]),
                file_id=existing["telegram_file_id"],
                file_unique_id=existing["telegram_file_unique_id"],
                file_size=size_bytes,
            )
        else:
            self.db.mark_operation_status(task.operation_id, "uploading")
            if self.on_progress:
                self.on_progress(task.operation_id, task.file_name, 0, size_bytes, "uploading")

            def _cb(sent: int, total: int) -> None:
                if self.is_cancelled(task.operation_id):
                    raise RuntimeError("Upload cancelled by user")
                if self.on_progress:
                    self.on_progress(task.operation_id, task.file_name, sent, total or size_bytes, "uploading")

            try:
                tg_result = self.telegram_client.send_document(
                    chat_id=task.channel_id,
                    file_path=task.temp_file_path,
                    caption=task.file_name,
                    progress_callback=_cb,
                    cancel_check=lambda: self.is_cancelled(task.operation_id),
                )
            except TypeError:
                tg_result = self.telegram_client.send_document(
                    chat_id=task.channel_id,
                    file_path=task.temp_file_path,
                    caption=task.file_name,
                )

        # Persist Telegram reference BEFORE committing metadata so crash recovery
        # never uploads a duplicate copy if metadata commit fails.
        self.db.update_operation_telegram_ref(
            task.operation_id,
            telegram_channel_id=tg_result.channel_id,
            telegram_message_id=tg_result.message_id,
            telegram_file_id=tg_result.file_id,
            telegram_file_unique_id=tg_result.file_unique_id,
        )

        now = int(time.time())
        file_record: dict[str, Any] = {
            "id": task.file_id,
            "folder_id": task.folder_id,
            "name": task.file_name,
            "size_bytes": size_bytes,
            "sha256": sha256,
            "mime_type": task.mime_type,
            "telegram_channel_id": tg_result.channel_id,
            "telegram_message_id": tg_result.message_id,
            "telegram_file_id": tg_result.file_id,
            "telegram_file_unique_id": tg_result.file_unique_id,
            "version": 1,
            "is_deleted": 0,
            "created_at": now,
            "updated_at": now,
            "operation_id": task.operation_id,
        }

        if self.metadata_commit_fn is not None:
            if self.on_progress:
                self.on_progress(task.operation_id, task.file_name, size_bytes, size_bytes, "committing")
            committed = self.metadata_commit_fn(file_record)
            if isinstance(committed, dict) and "file" in committed:
                file_record = committed["file"]
            elif isinstance(committed, dict):
                file_record = committed

        self.db.upsert_file(file_record)
        self.db.mark_operation_status(task.operation_id, "completed")
        if self.on_progress:
            self.on_progress(task.operation_id, task.file_name, size_bytes, size_bytes, "completed")
        task.temp_file_path.unlink(missing_ok=True)
        return file_record

    def recover_pending_uploads(self) -> int:
        """Recover operations interrupted before completion or metadata commit."""
        recovered = 0
        for op in self.db.get_recoverable_operations():
            if op["entity_type"] != "file" or op["action"] != "create":
                continue
            if op["status"] not in ("pending", "uploading", "uploaded_pending_commit"):
                continue
            payload = json.loads(op["payload_json"])
            if op["status"] == "uploaded_pending_commit" and op["telegram_message_id"]:
                now = int(time.time())
                temp_path = Path(op["temp_file_path"]) if op["temp_file_path"] else None
                size_bytes = temp_path.stat().st_size if temp_path and temp_path.is_file() else 0
                sha256 = compute_sha256_streaming(temp_path) if temp_path and temp_path.is_file() else ""
                file_record = {
                    "id": op["entity_id"],
                    "folder_id": payload.get("folder_id"),
                    "name": payload["name"],
                    "size_bytes": size_bytes,
                    "sha256": sha256,
                    "mime_type": payload.get("mime_type", "application/octet-stream"),
                    "telegram_channel_id": op["telegram_channel_id"],
                    "telegram_message_id": int(op["telegram_message_id"]),
                    "telegram_file_id": op["telegram_file_id"],
                    "telegram_file_unique_id": op["telegram_file_unique_id"],
                    "version": 1,
                    "is_deleted": 0,
                    "created_at": now,
                    "updated_at": now,
                    "operation_id": op["operation_id"],
                }
                if self.metadata_commit_fn is not None:
                    committed = self.metadata_commit_fn(file_record)
                    if isinstance(committed, dict) and "file" in committed:
                        file_record = committed["file"]
                    elif isinstance(committed, dict):
                        file_record = committed
                self.db.upsert_file(file_record)
                self.db.mark_operation_status(op["operation_id"], "completed")
                if temp_path and temp_path.is_file():
                    temp_path.unlink(missing_ok=True)
                recovered += 1
            elif op["temp_file_path"] and Path(op["temp_file_path"]).is_file():
                self._queue.put(
                    UploadTask(
                        operation_id=op["operation_id"],
                        file_id=op["entity_id"],
                        folder_id=payload.get("folder_id"),
                        file_name=payload["name"],
                        temp_file_path=Path(op["temp_file_path"]),
                        channel_id=payload["channel_id"],
                        mime_type=payload.get("mime_type", "application/octet-stream"),
                    )
                )
                recovered += 1
        return recovered

    def _run_loop(self) -> None:
        while self._running:
            try:
                task = self._queue.get(timeout=0.5)
            except queue.Empty:
                continue
            if task is None:
                break
            try:
                self.process_task(task)
            except Exception as exc:
                if self.is_cancelled(task.operation_id):
                    logger.info("Upload cancelled for operation %s", task.operation_id)
                    self.db.mark_operation_status(task.operation_id, "cancelled")
                    self.db.remove_file_permanently(task.file_id)
                    task.temp_file_path.unlink(missing_ok=True)
                    if self.on_progress:
                        self.on_progress(task.operation_id, task.file_name, 0, 0, "cancelled")
                else:
                    logger.exception("Upload failed for operation %s", task.operation_id)
                    if self.on_progress:
                        self.on_progress(task.operation_id, task.file_name, 0, 0, "failed")
                    self.db.mark_operation_status(
                        task.operation_id,
                        "failed",
                        last_error=str(exc),
                        increment_retry=True,
                    )
            finally:
                self._queue.task_done()
