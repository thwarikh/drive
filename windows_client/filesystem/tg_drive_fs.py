"""WinFsp virtual filesystem implementation for Telegram Drive (T:\\)."""

from __future__ import annotations

import logging
import threading
import time
import uuid
from pathlib import Path, PureWindowsPath
from typing import Any

from winfspy import (
    CREATE_FILE_CREATE_OPTIONS,
    FILE_ATTRIBUTE,
    BaseFileSystemOperations,
    FileSystem,
    NTStatusAccessDenied,
    NTStatusDirectoryNotEmpty,
    NTStatusEndOfFile,
    NTStatusNotADirectory,
    NTStatusObjectNameCollision,
    NTStatusObjectNameNotFound,
)
from winfspy.plumbing.security_descriptor import SecurityDescriptor
from winfspy.plumbing.win32_filetime import filetime_now

from windows_client.cache.manager import CacheManager
from windows_client.database.local_db import LocalDatabase
from windows_client.metadata.client import CloudApiError, CloudMetadataClient
from windows_client.telegram.upload_engine import UploadEngine

logger = logging.getLogger(__name__)

_WIN_EPOCH_OFFSET = 11644473600
_HUNDREDS_OF_NS = 10_000_000
_ALLOCATION_UNIT = 4096


def unix_to_filetime(unix_ts: int | float | None) -> int:
    if not unix_ts:
        return filetime_now()
    return int((float(unix_ts) + _WIN_EPOCH_OFFSET) * _HUNDREDS_OF_NS)


def _align_alloc(size: int) -> int:
    if size <= 0:
        return 0
    return ((size + _ALLOCATION_UNIT - 1) // _ALLOCATION_UNIT) * _ALLOCATION_UNIT


class _OpenedContext:
    """Represents an open file or directory handle in WinFsp."""

    def __init__(
        self,
        *,
        path: PureWindowsPath,
        is_dir: bool,
        entity_id: str | None,
        record: dict[str, Any] | None,
        staging_path: Path | None = None,
        is_new_or_modified: bool = False,
    ) -> None:
        self.path = path
        self.is_dir = is_dir
        self.entity_id = entity_id
        self.record = record
        self.staging_path = staging_path
        self.staging_fh = None
        self.is_new_or_modified = is_new_or_modified
        self.marked_for_delete = False
        self.file_size = int(record.get("size_bytes", 0)) if record else 0
        now = filetime_now()
        self.creation_time = unix_to_filetime(record.get("created_at")) if record else now
        self.last_write_time = unix_to_filetime(record.get("updated_at")) if record else now
        self.last_access_time = self.last_write_time
        self.change_time = self.last_write_time

    def get_file_info(self) -> dict[str, Any]:
        attrs = (
            FILE_ATTRIBUTE.FILE_ATTRIBUTE_DIRECTORY
            if self.is_dir
            else FILE_ATTRIBUTE.FILE_ATTRIBUTE_ARCHIVE
        )
        return {
            "file_attributes": attrs,
            "allocation_size": 0 if self.is_dir else _align_alloc(self.file_size),
            "file_size": 0 if self.is_dir else self.file_size,
            "creation_time": self.creation_time,
            "last_access_time": self.last_access_time,
            "last_write_time": self.last_write_time,
            "change_time": self.change_time,
            "index_number": 0,
        }


class TelegramDriveOperations(BaseFileSystemOperations):
    """WinFsp filesystem callbacks backed by LocalDatabase, CacheManager, and UploadEngine."""

    def __init__(
        self,
        *,
        db: LocalDatabase,
        temp_dir: Path,
        channel_id: str,
        cache_manager: CacheManager | None = None,
        upload_engine: UploadEngine | None = None,
        cloud_client: CloudMetadataClient | None = None,
        volume_label: str = "Telegram Drive",
    ) -> None:
        super().__init__()
        self.db = db
        self.temp_dir = temp_dir
        self.temp_dir.mkdir(parents=True, exist_ok=True)
        self.channel_id = channel_id
        self.cache_manager = cache_manager
        self.upload_engine = upload_engine
        self.cloud_client = cloud_client
        self.volume_label = volume_label
        self._lock = threading.RLock()
        self._root_sd = SecurityDescriptor.from_string("O:BAG:BAD:P(A;;FA;;;SY)(A;;FA;;;BA)(A;;FA;;;WD)")
        self._file_sd = self._root_sd

    # --- Path Resolution ---

    def _resolve_path(self, raw_path: str) -> tuple[str, dict[str, Any] | None, str | None]:
        """Resolve a Windows path to ('root'|'folder'|'file', record, parent_folder_id)."""
        p = PureWindowsPath(raw_path)
        parts = [part for part in p.parts if part not in ("\\", "/")]
        if not parts:
            return "root", None, None

        current_parent: str | None = None
        for idx, part in enumerate(parts):
            is_last = idx == len(parts) - 1
            folders, files = self.db.list_directory(current_parent)
            matched_folder = next(
                (f for f in folders if f["name"].lower() == part.lower()), None
            )
            if matched_folder:
                if is_last:
                    return "folder", matched_folder, current_parent
                current_parent = matched_folder["id"]
                continue

            if is_last:
                matched_file = next(
                    (f for f in files if f["name"].lower() == part.lower()), None
                )
                if matched_file:
                    return "file", matched_file, current_parent

            raise NTStatusObjectNameNotFound()
        raise NTStatusObjectNameNotFound()

    def _resolve_parent(self, raw_path: str) -> tuple[str | None, str]:
        p = PureWindowsPath(raw_path)
        parts = [part for part in p.parts if part not in ("\\", "/")]
        if not parts:
            raise NTStatusAccessDenied()
        if len(parts) == 1:
            return None, parts[0]
        parent_kind, parent_rec, _ = self._resolve_path(str(p.parent))
        if parent_kind != "folder" or not parent_rec:
            raise NTStatusNotADirectory()
        return parent_rec["id"], parts[-1]

    # --- Volume & Security ---

    def get_volume_info(self) -> dict[str, Any]:
        used = self.db.get_used_bytes()
        min_capacity = 1024 * 1024 * 1024 * 1024  # 1 TB base virtual capacity
        total = max(min_capacity, used + min_capacity)
        return {
            "total_size": total,
            "free_size": max(0, total - used),
            "volume_label": self.volume_label[:32],
        }

    def set_volume_label(self, volume_label: str) -> None:
        self.volume_label = volume_label

    def get_security_by_name(self, file_name: str):
        with self._lock:
            kind, rec, _ = self._resolve_path(file_name)
            if kind in ("root", "folder"):
                return (
                    FILE_ATTRIBUTE.FILE_ATTRIBUTE_DIRECTORY,
                    self._root_sd.handle,
                    self._root_sd.size,
                )
            return (
                FILE_ATTRIBUTE.FILE_ATTRIBUTE_ARCHIVE,
                self._file_sd.handle,
                self._file_sd.size,
            )

    def get_security(self, file_context: _OpenedContext):
        sd = self._root_sd if file_context.is_dir else self._file_sd
        return sd.handle, sd.size

    # --- Open / Create / Info ---

    def open(self, file_name: str, create_options: int, granted_access: int) -> _OpenedContext:
        with self._lock:
            kind, rec, _ = self._resolve_path(file_name)
            is_dir = kind in ("root", "folder")
            if is_dir and (create_options & CREATE_FILE_CREATE_OPTIONS.FILE_NON_DIRECTORY_FILE):
                raise NTStatusAccessDenied()
            if not is_dir and (create_options & CREATE_FILE_CREATE_OPTIONS.FILE_DIRECTORY_FILE):
                raise NTStatusNotADirectory()

            entity_id = rec["id"] if rec else None
            if not is_dir and entity_id and self.cache_manager:
                self.cache_manager.pin(entity_id)

            return _OpenedContext(
                path=PureWindowsPath(file_name),
                is_dir=is_dir,
                entity_id=entity_id,
                record=rec,
            )

    def create(
        self,
        file_name: str,
        create_options: int,
        granted_access: int,
        file_attributes: int,
        security_descriptor,
        allocation_size: int,
    ) -> _OpenedContext:
        with self._lock:
            try:
                self._resolve_path(file_name)
                raise NTStatusObjectNameCollision()
            except NTStatusObjectNameNotFound:
                pass

            parent_id, item_name = self._resolve_parent(file_name)
            is_dir = bool(create_options & CREATE_FILE_CREATE_OPTIONS.FILE_DIRECTORY_FILE)
            now = int(time.time())

            if is_dir:
                folder_id = str(uuid.uuid4())
                if self.cloud_client:
                    res = self.cloud_client.create_folder(
                        name=item_name, parent_id=parent_id, folder_id=folder_id
                    )
                    folder_rec = res["folder"]
                else:
                    folder_rec = {
                        "id": folder_id,
                        "parent_id": parent_id,
                        "name": item_name,
                        "version": 1,
                        "is_deleted": 0,
                        "created_at": now,
                        "updated_at": now,
                    }
                self.db.upsert_folder(folder_rec)
                return _OpenedContext(
                    path=PureWindowsPath(file_name),
                    is_dir=True,
                    entity_id=folder_rec["id"],
                    record=folder_rec,
                )

            # New file: stage writes to a temporary local file
            file_id = str(uuid.uuid4())
            staging_path = self.temp_dir / f"{file_id}.upload.tmp"
            staging_path.write_bytes(b"")
            ctx = _OpenedContext(
                path=PureWindowsPath(file_name),
                is_dir=False,
                entity_id=file_id,
                record={
                    "id": file_id,
                    "folder_id": parent_id,
                    "name": item_name,
                    "size_bytes": 0,
                    "created_at": now,
                    "updated_at": now,
                },
                staging_path=staging_path,
                is_new_or_modified=True,
            )
            ctx.staging_fh = staging_path.open("r+b")
            return ctx

    def get_file_info(self, file_context: _OpenedContext) -> dict[str, Any]:
        return file_context.get_file_info()

    def set_basic_info(
        self,
        file_context: _OpenedContext,
        file_attributes: int,
        creation_time: int,
        last_access_time: int,
        last_write_time: int,
        change_time: int,
        file_info: dict | None = None,
    ) -> dict[str, Any]:
        if creation_time:
            file_context.creation_time = creation_time
        if last_access_time:
            file_context.last_access_time = last_access_time
        if last_write_time:
            file_context.last_write_time = last_write_time
        if change_time:
            file_context.change_time = change_time
        return file_context.get_file_info()

    # --- Directory Enumeration ---

    def read_directory(self, file_context: _OpenedContext, marker: str | None) -> list[dict[str, Any]]:
        if not file_context.is_dir:
            raise NTStatusNotADirectory()

        with self._lock:
            folders, files = self.db.list_directory(file_context.entity_id)
            entries: list[dict[str, Any]] = []

            if str(file_context.path) != "\\":
                now_ft = filetime_now()
                base_info = {
                    "file_attributes": FILE_ATTRIBUTE.FILE_ATTRIBUTE_DIRECTORY,
                    "allocation_size": 0,
                    "file_size": 0,
                    "creation_time": now_ft,
                    "last_access_time": now_ft,
                    "last_write_time": now_ft,
                    "change_time": now_ft,
                    "index_number": 0,
                }
                entries.append({"file_name": ".", **base_info})
                entries.append({"file_name": "..", **base_info})

            for fld in folders:
                ft = unix_to_filetime(fld.get("updated_at"))
                entries.append(
                    {
                        "file_name": fld["name"],
                        "file_attributes": FILE_ATTRIBUTE.FILE_ATTRIBUTE_DIRECTORY,
                        "allocation_size": 0,
                        "file_size": 0,
                        "creation_time": unix_to_filetime(fld.get("created_at")),
                        "last_access_time": ft,
                        "last_write_time": ft,
                        "change_time": ft,
                        "index_number": 0,
                    }
                )

            for fil in files:
                size = int(fil.get("size_bytes", 0))
                ft = unix_to_filetime(fil.get("updated_at"))
                entries.append(
                    {
                        "file_name": fil["name"],
                        "file_attributes": FILE_ATTRIBUTE.FILE_ATTRIBUTE_ARCHIVE,
                        "allocation_size": _align_alloc(size),
                        "file_size": size,
                        "creation_time": unix_to_filetime(fil.get("created_at")),
                        "last_access_time": ft,
                        "last_write_time": ft,
                        "change_time": ft,
                        "index_number": 0,
                    }
                )

            if marker is not None:
                names = [e["file_name"] for e in entries]
                if marker in names:
                    entries = entries[names.index(marker) + 1 :]
                else:
                    entries = [e for e in entries if e["file_name"] > marker]
            return entries

    # --- Read / Write / Flush ---

    def read(self, file_context: _OpenedContext, offset: int, length: int) -> bytes:
        if file_context.is_dir:
            raise NTStatusAccessDenied()
        if offset >= file_context.file_size:
            raise NTStatusEndOfFile()

        if file_context.staging_fh is not None:
            file_context.staging_fh.seek(offset)
            return file_context.staging_fh.read(length)

        if file_context.record and str(file_context.record.get("telegram_file_id", "")).startswith("pending:"):
            pending_tmp = self.temp_dir / f"{file_context.entity_id}.upload.tmp"
            if pending_tmp.is_file():
                with pending_tmp.open("rb") as fh:
                    fh.seek(offset)
                    return fh.read(length)

        if not self.cache_manager or not file_context.record:
            raise NTStatusAccessDenied()

        return self.cache_manager.read_range(file_context.record, offset, length)

    def write(
        self,
        file_context: _OpenedContext,
        buffer: bytes,
        offset: int,
        write_to_end_of_file: bool,
        constrained_io: bool,
    ) -> int:
        if file_context.is_dir:
            raise NTStatusAccessDenied()

        if file_context.staging_fh is None:
            # Writing to an existing file: stage a copy or new temp file
            staging_path = self.temp_dir / f"{file_context.entity_id}.upload.tmp"
            if file_context.record and self.cache_manager:
                cached = self.cache_manager.ensure_cached(file_context.record)
                staging_path.write_bytes(cached.read_bytes())
            else:
                staging_path.write_bytes(b"")
            file_context.staging_path = staging_path
            file_context.staging_fh = staging_path.open("r+b")
            file_context.is_new_or_modified = True

        if write_to_end_of_file:
            offset = file_context.file_size
        if constrained_io and offset >= file_context.file_size:
            return 0

        file_context.staging_fh.seek(offset)
        written = file_context.staging_fh.write(buffer)
        end_pos = offset + written
        if end_pos > file_context.file_size:
            file_context.file_size = end_pos
        file_context.last_write_time = filetime_now()
        return written

    def set_file_size(
        self, file_context: _OpenedContext, new_size: int, set_allocation_size: bool
    ) -> None:
        if file_context.staging_fh is not None and not set_allocation_size:
            file_context.staging_fh.truncate(new_size)
            file_context.file_size = new_size

    def flush(self, file_context: _OpenedContext) -> None:
        if file_context.staging_fh is not None:
            file_context.staging_fh.flush()

    # --- Rename / Move / Delete ---

    def rename(
        self,
        file_context: _OpenedContext,
        file_name: str,
        new_file_name: str,
        replace_if_exists: bool,
    ) -> None:
        with self._lock:
            new_parent_id, new_name = self._resolve_parent(new_file_name)
            if file_context.is_dir and file_context.entity_id:
                if self.cloud_client:
                    res = self.cloud_client.update_folder(
                        file_context.entity_id,
                        name=new_name,
                        parent_id=new_parent_id,
                        expected_version=file_context.record.get("version") if file_context.record else None,
                    )
                    updated = res["folder"]
                else:
                    updated = dict(file_context.record or {})
                    updated["name"] = new_name
                    updated["parent_id"] = new_parent_id
                    updated["version"] = int(updated.get("version", 1)) + 1
                    updated["updated_at"] = int(time.time())
                self.db.upsert_folder(updated)
                file_context.record = updated
                file_context.path = PureWindowsPath(new_file_name)
            elif file_context.entity_id:
                if self.cloud_client:
                    res = self.cloud_client.update_file(
                        file_context.entity_id,
                        name=new_name,
                        folder_id=new_parent_id,
                        expected_version=file_context.record.get("version") if file_context.record else None,
                    )
                    updated = res["file"]
                else:
                    updated = dict(file_context.record or {})
                    updated["name"] = new_name
                    updated["folder_id"] = new_parent_id
                    updated["version"] = int(updated.get("version", 1)) + 1
                    updated["updated_at"] = int(time.time())
                self.db.upsert_file(updated)
                file_context.record = updated
                file_context.path = PureWindowsPath(new_file_name)

    def can_delete(self, file_context: _OpenedContext, file_name: str) -> None:
        if file_context.is_dir and file_context.entity_id:
            folders, files = self.db.list_directory(file_context.entity_id)
            if folders or files:
                raise NTStatusDirectoryNotEmpty()

    def set_delete(self, file_context: _OpenedContext, file_name: str, delete_file: bool) -> None:
        file_context.marked_for_delete = bool(delete_file)

    # --- Cleanup & Close ---

    def cleanup(self, file_context: _OpenedContext, file_name: str, flags: int) -> None:
        # WinFsp FspCleanupDelete = 0x01
        if (flags & 0x01) or file_context.marked_for_delete:
            with self._lock:
                now = int(time.time())
                if file_context.is_dir and file_context.entity_id:
                    if self.cloud_client:
                        try:
                            self.cloud_client.delete_folder(file_context.entity_id)
                        except CloudApiError as exc:
                            if exc.status_code != 404:
                                raise
                    if file_context.record:
                        rec = dict(file_context.record)
                        rec["is_deleted"] = 1
                        rec["deleted_at"] = now
                        self.db.upsert_folder(rec)
                elif file_context.entity_id:
                    if self.cloud_client:
                        try:
                            self.cloud_client.delete_file(file_context.entity_id)
                        except CloudApiError as exc:
                            if exc.status_code != 404:
                                raise
                    if file_context.record:
                        rec = dict(file_context.record)
                        rec["is_deleted"] = 1
                        rec["deleted_at"] = now
                        self.db.upsert_file(rec)

    def close(self, file_context: _OpenedContext) -> None:
        if file_context.staging_fh is not None:
            file_context.staging_fh.flush()
            file_context.staging_fh.close()
            file_context.staging_fh = None

        if (
            file_context.is_new_or_modified
            and not file_context.marked_for_delete
            and file_context.staging_path
            and file_context.staging_path.is_file()
            and self.upload_engine
            and file_context.record
        ):
            now = int(time.time())
            self.db.upsert_file(
                {
                    "id": file_context.entity_id,
                    "folder_id": file_context.record.get("folder_id"),
                    "name": file_context.record["name"],
                    "size_bytes": file_context.file_size,
                    "sha256": "",
                    "mime_type": "application/octet-stream",
                    "telegram_channel_id": self.channel_id or "",
                    "telegram_message_id": 0,
                    "telegram_file_id": f"pending:{file_context.entity_id}",
                    "telegram_file_unique_id": f"pending:{file_context.entity_id}",
                    "version": 1,
                    "is_deleted": 0,
                    "created_at": now,
                    "updated_at": now,
                }
            )
            self.upload_engine.enqueue_file(
                folder_id=file_context.record.get("folder_id"),
                file_name=file_context.record["name"],
                temp_file_path=file_context.staging_path,
                channel_id=self.channel_id,
                file_id=file_context.entity_id,
            )

        if not file_context.is_dir and file_context.entity_id and self.cache_manager:
            self.cache_manager.unpin(file_context.entity_id)
            self.cache_manager.evict_file(file_context.entity_id)


def mount_drive(
    drive_letter: str,
    operations: TelegramDriveOperations,
    *,
    debug: bool = False,
) -> FileSystem:
    """Create and return a WinFsp FileSystem instance ready to start()."""
    return FileSystem(
        drive_letter,
        operations,
        sector_size=4096,
        sectors_per_allocation_unit=1,
        volume_creation_time=filetime_now(),
        volume_serial_number=0x54474452,  # 'TGDR'
        file_info_timeout=1000,
        case_sensitive_search=False,
        case_preserved_names=True,
        unicode_on_disk=True,
        persistent_acls=True,
        post_cleanup_when_modified_only=True,
        um_file_context_is_user_context2=True,
        debug=debug,
    )
