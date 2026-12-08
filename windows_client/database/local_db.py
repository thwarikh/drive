"""Thread-safe local SQLite database manager with crash recovery support."""

from __future__ import annotations

import sqlite3
import threading
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator

from .schema import LOCAL_SCHEMA_SQL


class LocalDatabase:
    """Manages local SQLite index, sync cursor, cache metadata, and pending operations."""

    SCHEMA_VERSION = "1"

    def __init__(self, db_path: Path | str) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(
            str(self.db_path),
            check_same_thread=False,
            isolation_level=None,
        )
        self._conn.row_factory = sqlite3.Row
        self._initialize()

    def _initialize(self) -> None:
        with self._lock:
            self._conn.executescript(LOCAL_SCHEMA_SQL)
            self._conn.execute(
                "INSERT OR IGNORE INTO schema_meta (key, value) VALUES ('version', ?)",
                (self.SCHEMA_VERSION,),
            )
            self._conn.execute(
                "INSERT OR IGNORE INTO sync_state (id, last_seq, last_sync_at) VALUES (1, 0, 0)"
            )

    @contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        """Execute a block inside an explicit SQLite IMMEDIATE transaction."""
        with self._lock:
            self._conn.execute("BEGIN IMMEDIATE")
            try:
                yield self._conn
                self._conn.execute("COMMIT")
            except Exception:
                self._conn.execute("ROLLBACK")
                raise

    def close(self) -> None:
        """Close the underlying SQLite connection."""
        with self._lock:
            self._conn.close()

    # --- Sync State ---

    def get_sync_state(self) -> dict[str, Any]:
        with self._lock:
            row = self._conn.execute("SELECT * FROM sync_state WHERE id = 1").fetchone()
            return dict(row) if row else {}

    def update_sync_state(
        self,
        *,
        workspace_id: str | None = None,
        device_id: str | None = None,
        last_seq: int | None = None,
        last_sync_at: int | None = None,
    ) -> None:
        with self.transaction() as conn:
            current = conn.execute("SELECT * FROM sync_state WHERE id = 1").fetchone()
            conn.execute(
                """
                UPDATE sync_state
                SET workspace_id = ?, device_id = ?, last_seq = ?, last_sync_at = ?
                WHERE id = 1
                """,
                (
                    workspace_id if workspace_id is not None else current["workspace_id"],
                    device_id if device_id is not None else current["device_id"],
                    last_seq if last_seq is not None else current["last_seq"],
                    last_sync_at if last_sync_at is not None else current["last_sync_at"],
                ),
            )

    # --- Folders & Files Index ---

    def upsert_folder(self, folder: dict[str, Any]) -> None:
        with self.transaction() as conn:
            conn.execute(
                """
                INSERT INTO folders (id, parent_id, name, version, is_deleted, deleted_at, created_at, updated_at)
                VALUES (:id, :parent_id, :name, :version, :is_deleted, :deleted_at, :created_at, :updated_at)
                ON CONFLICT(id) DO UPDATE SET
                    parent_id = excluded.parent_id,
                    name = excluded.name,
                    version = excluded.version,
                    is_deleted = excluded.is_deleted,
                    deleted_at = excluded.deleted_at,
                    updated_at = excluded.updated_at
                """,
                {
                    "id": folder["id"],
                    "parent_id": folder.get("parent_id"),
                    "name": folder["name"],
                    "version": folder.get("version", 1),
                    "is_deleted": int(bool(folder.get("is_deleted", 0))),
                    "deleted_at": folder.get("deleted_at"),
                    "created_at": folder["created_at"],
                    "updated_at": folder["updated_at"],
                },
            )

    def upsert_file(self, file_rec: dict[str, Any]) -> None:
        with self.transaction() as conn:
            conn.execute(
                """
                INSERT INTO files (
                    id, folder_id, name, size_bytes, sha256, mime_type,
                    telegram_channel_id, telegram_message_id, telegram_file_id,
                    telegram_file_unique_id, version, is_deleted, deleted_at,
                    created_at, updated_at
                ) VALUES (
                    :id, :folder_id, :name, :size_bytes, :sha256, :mime_type,
                    :telegram_channel_id, :telegram_message_id, :telegram_file_id,
                    :telegram_file_unique_id, :version, :is_deleted, :deleted_at,
                    :created_at, :updated_at
                )
                ON CONFLICT(id) DO UPDATE SET
                    folder_id = excluded.folder_id,
                    name = excluded.name,
                    size_bytes = excluded.size_bytes,
                    sha256 = excluded.sha256,
                    mime_type = excluded.mime_type,
                    telegram_channel_id = excluded.telegram_channel_id,
                    telegram_message_id = excluded.telegram_message_id,
                    telegram_file_id = excluded.telegram_file_id,
                    telegram_file_unique_id = excluded.telegram_file_unique_id,
                    version = excluded.version,
                    is_deleted = excluded.is_deleted,
                    deleted_at = excluded.deleted_at,
                    updated_at = excluded.updated_at
                """,
                {
                    "id": file_rec["id"],
                    "folder_id": file_rec.get("folder_id"),
                    "name": file_rec["name"],
                    "size_bytes": file_rec.get("size_bytes", 0),
                    "sha256": file_rec["sha256"],
                    "mime_type": file_rec.get("mime_type", "application/octet-stream"),
                    "telegram_channel_id": file_rec["telegram_channel_id"],
                    "telegram_message_id": file_rec["telegram_message_id"],
                    "telegram_file_id": file_rec["telegram_file_id"],
                    "telegram_file_unique_id": file_rec["telegram_file_unique_id"],
                    "version": file_rec.get("version", 1),
                    "is_deleted": int(bool(file_rec.get("is_deleted", 0))),
                    "deleted_at": file_rec.get("deleted_at"),
                    "created_at": file_rec["created_at"],
                    "updated_at": file_rec["updated_at"],
                },
            )

    def list_directory(self, folder_id: str | None) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
        """Return (folders, files) inside folder_id (None for root), excluding deleted items."""
        with self._lock:
            if folder_id is None:
                f_rows = self._conn.execute(
                    "SELECT * FROM folders WHERE parent_id IS NULL AND is_deleted = 0 ORDER BY LOWER(name)"
                ).fetchall()
                file_rows = self._conn.execute(
                    "SELECT * FROM files WHERE folder_id IS NULL AND is_deleted = 0 ORDER BY LOWER(name)"
                ).fetchall()
            else:
                f_rows = self._conn.execute(
                    "SELECT * FROM folders WHERE parent_id = ? AND is_deleted = 0 ORDER BY LOWER(name)",
                    (folder_id,),
                ).fetchall()
                file_rows = self._conn.execute(
                    "SELECT * FROM files WHERE folder_id = ? AND is_deleted = 0 ORDER BY LOWER(name)",
                    (folder_id,),
                ).fetchall()
            return [dict(r) for r in f_rows], [dict(r) for r in file_rows]

    def get_file(self, file_id: str) -> dict[str, Any] | None:
        with self._lock:
            row = self._conn.execute("SELECT * FROM files WHERE id = ?", (file_id,)).fetchone()
            return dict(row) if row else None

    def get_folder(self, folder_id: str) -> dict[str, Any] | None:
        with self._lock:
            row = self._conn.execute("SELECT * FROM folders WHERE id = ?", (folder_id,)).fetchone()
            return dict(row) if row else None

    def find_file_by_sha256(self, sha256: str) -> dict[str, Any] | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM files WHERE sha256 = ? AND is_deleted = 0 LIMIT 1",
                (sha256,),
            ).fetchone()
            return dict(row) if row else None

    def list_deleted(self) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
        with self._lock:
            f_rows = self._conn.execute(
                "SELECT * FROM folders WHERE is_deleted = 1 ORDER BY deleted_at DESC"
            ).fetchall()
            file_rows = self._conn.execute(
                "SELECT * FROM files WHERE is_deleted = 1 ORDER BY deleted_at DESC"
            ).fetchall()
            return [dict(r) for r in f_rows], [dict(r) for r in file_rows]

    def remove_file_permanently(self, file_id: str) -> None:
        with self.transaction() as conn:
            conn.execute("DELETE FROM files WHERE id = ?", (file_id,))
            conn.execute("DELETE FROM cache_entries WHERE file_id = ?", (file_id,))

    def remove_folder_permanently(self, folder_id: str) -> None:
        with self.transaction() as conn:
            conn.execute("DELETE FROM folders WHERE id = ?", (folder_id,))

    def get_counts(self) -> dict[str, int]:
        with self._lock:
            files_count = self._conn.execute(
                "SELECT COUNT(*) FROM files WHERE is_deleted = 0"
            ).fetchone()[0]
            folders_count = self._conn.execute(
                "SELECT COUNT(*) FROM folders WHERE is_deleted = 0"
            ).fetchone()[0]
            pending_count = self._conn.execute(
                "SELECT COUNT(*) FROM pending_operations WHERE status IN ('pending', 'uploading', 'uploaded_pending_commit')"
            ).fetchone()[0]
            return {
                "files": files_count,
                "folders": folders_count,
                "pending_operations": pending_count,
            }

    # --- Pending Operations (Crash Recovery Outbox) ---

    def enqueue_operation(
        self,
        *,
        operation_id: str,
        entity_type: str,
        entity_id: str,
        action: str,
        payload_json: str,
        status: str = "pending",
        temp_file_path: str | None = None,
    ) -> None:
        now = int(time.time())
        with self.transaction() as conn:
            conn.execute(
                """
                INSERT INTO pending_operations (
                    operation_id, entity_type, entity_id, action, payload_json,
                    status, temp_file_path, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    operation_id,
                    entity_type,
                    entity_id,
                    action,
                    payload_json,
                    status,
                    temp_file_path,
                    now,
                    now,
                ),
            )

    def update_operation_telegram_ref(
        self,
        operation_id: str,
        *,
        telegram_channel_id: str,
        telegram_message_id: int,
        telegram_file_id: str,
        telegram_file_unique_id: str,
    ) -> None:
        """Persist Telegram upload identifiers before committing metadata to Cloudflare D1."""
        now = int(time.time())
        with self.transaction() as conn:
            conn.execute(
                """
                UPDATE pending_operations
                SET status = 'uploaded_pending_commit',
                    telegram_channel_id = ?,
                    telegram_message_id = ?,
                    telegram_file_id = ?,
                    telegram_file_unique_id = ?,
                    updated_at = ?
                WHERE operation_id = ?
                """,
                (
                    telegram_channel_id,
                    telegram_message_id,
                    telegram_file_id,
                    telegram_file_unique_id,
                    now,
                    operation_id,
                ),
            )

    def mark_operation_status(
        self,
        operation_id: str,
        status: str,
        *,
        last_error: str | None = None,
        increment_retry: bool = False,
    ) -> None:
        now = int(time.time())
        with self.transaction() as conn:
            if increment_retry:
                conn.execute(
                    """
                    UPDATE pending_operations
                    SET status = ?, last_error = ?, retry_count = retry_count + 1, updated_at = ?
                    WHERE operation_id = ?
                    """,
                    (status, last_error, now, operation_id),
                )
            else:
                conn.execute(
                    """
                    UPDATE pending_operations
                    SET status = ?, last_error = ?, updated_at = ?
                    WHERE operation_id = ?
                    """,
                    (status, last_error, now, operation_id),
                )

    def get_recoverable_operations(self) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                """
                SELECT * FROM pending_operations
                WHERE status IN ('pending', 'uploading', 'uploaded_pending_commit', 'failed')
                ORDER BY created_at ASC
                """
            ).fetchall()
            return [dict(r) for r in rows]

    # --- Cache Entries ---

    def upsert_cache_entry(
        self,
        *,
        file_id: str,
        local_path: str,
        size_bytes: int,
        sha256: str,
        version: int,
        is_complete: bool,
    ) -> None:
        now = int(time.time())
        with self.transaction() as conn:
            conn.execute(
                """
                INSERT INTO cache_entries (
                    file_id, local_path, size_bytes, sha256, version, is_complete, last_accessed_at, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(file_id) DO UPDATE SET
                    local_path = excluded.local_path,
                    size_bytes = excluded.size_bytes,
                    sha256 = excluded.sha256,
                    version = excluded.version,
                    is_complete = excluded.is_complete,
                    last_accessed_at = excluded.last_accessed_at
                """,
                (file_id, local_path, size_bytes, sha256, version, int(is_complete), now, now),
            )

    def touch_cache_entry(self, file_id: str) -> None:
        now = int(time.time())
        with self.transaction() as conn:
            conn.execute(
                "UPDATE cache_entries SET last_accessed_at = ? WHERE file_id = ?",
                (now, file_id),
            )

    def get_cache_entry(self, file_id: str) -> dict[str, Any] | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM cache_entries WHERE file_id = ?", (file_id,)
            ).fetchone()
            return dict(row) if row else None

    def list_cache_lru(self) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM cache_entries ORDER BY last_accessed_at ASC"
            ).fetchall()
            return [dict(r) for r in rows]

    def delete_cache_entry(self, file_id: str) -> None:
        with self.transaction() as conn:
            conn.execute("DELETE FROM cache_entries WHERE file_id = ?", (file_id,))

    def get_total_cache_bytes(self) -> int:
        with self._lock:
            val = self._conn.execute("SELECT COALESCE(SUM(size_bytes), 0) FROM cache_entries").fetchone()[0]
            return int(val)

    def get_used_bytes(self) -> int:
        """Return total size in bytes of all non-deleted files stored in Telegram Drive."""
        with self._lock:
            val = self._conn.execute(
                "SELECT COALESCE(SUM(size_bytes), 0) FROM files WHERE is_deleted = 0"
            ).fetchone()[0]
            return int(val)
