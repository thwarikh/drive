"""On-demand download and LRU cache manager for Telegram Drive."""

from __future__ import annotations

from collections import OrderedDict
import hashlib
import inspect
import logging
import shutil
import threading
from pathlib import Path
from typing import Any, Callable

from windows_client.database.local_db import LocalDatabase
from windows_client.telegram.client import TelegramLocalClient

logger = logging.getLogger(__name__)

CHUNK_SIZE = 4 * 1024 * 1024  # 4 MB streaming chunks


class CacheManager:
    """Manages on-demand file downloads, chunked disk I/O, and LRU cache eviction."""

    def __init__(
        self,
        *,
        cache_dir: Path,
        db: LocalDatabase,
        telegram_client: TelegramLocalClient,
        max_cache_bytes: int = 10 * 1024 * 1024 * 1024,
        on_progress: Callable[[str, str, int, int, str], None] | None = None,
    ) -> None:
        self.cache_dir = cache_dir
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self.db = db
        self.telegram_client = telegram_client
        self.max_cache_bytes = max_cache_bytes
        self.on_progress = on_progress
        self._file_locks: dict[str, threading.Lock] = {}
        self._locks_guard = threading.Lock()
        self._pin_counts: dict[str, int] = {}
        self._probe_tracker: dict[str, tuple[int, int]] = {}
        self._probe_cache: OrderedDict[tuple[str, int, int], bytes] = OrderedDict()
        self._cancelled_downloads: set[str] = set()

    def cancel(self, file_id: str) -> None:
        with self._locks_guard:
            self._cancelled_downloads.add(file_id)

    def is_cancelled(self, file_id: str) -> bool:
        with self._locks_guard:
            return file_id in self._cancelled_downloads

    def _get_file_lock(self, file_id: str) -> threading.Lock:
        with self._locks_guard:
            if file_id not in self._file_locks:
                self._file_locks[file_id] = threading.Lock()
            return self._file_locks[file_id]

    def pin(self, file_id: str) -> None:
        with self._locks_guard:
            self._pin_counts[file_id] = self._pin_counts.get(file_id, 0) + 1

    def unpin(self, file_id: str) -> None:
        with self._locks_guard:
            count = self._pin_counts.get(file_id, 0)
            if count <= 1:
                self._pin_counts.pop(file_id, None)
            else:
                self._pin_counts[file_id] = count - 1

    def evict_file(self, file_id: str) -> bool:
        """Delete a single file from local cache immediately if no handle has it pinned."""
        with self._locks_guard:
            self._probe_tracker.pop(file_id, None)
            if self._pin_counts.get(file_id, 0) > 0:
                return False
        entry = self.db.get_cache_entry(file_id)
        if entry:
            Path(entry["local_path"]).unlink(missing_ok=True)
            self.db.delete_cache_entry(file_id)
            return True
        path = self.cache_path_for(file_id)
        if path.exists():
            path.unlink(missing_ok=True)
            return True
        return False

    def cache_path_for(self, file_id: str) -> Path:
        return self.cache_dir / f"{file_id}.bin"

    def is_cached(self, file_id: str, version: int) -> bool:
        entry = self.db.get_cache_entry(file_id)
        if not entry or not entry["is_complete"] or entry["version"] != version:
            return False
        return Path(entry["local_path"]).is_file()

    def ensure_cached(
        self,
        file_rec: dict[str, Any],
        *,
        progress_callback: Callable[[int, int], None] | None = None,
    ) -> Path:
        """Download file on demand from Local Bot API Server if not already cached."""
        file_id = file_rec["id"]
        version = int(file_rec.get("version", 1))
        lock = self._get_file_lock(file_id)

        with lock:
            if self.is_cached(file_id, version):
                self.db.touch_cache_entry(file_id)
                return self.cache_path_for(file_id)

            logger.info("On-demand download starting for file %s (%s)", file_id, file_rec["name"])
            dest_path = self.cache_path_for(file_id)
            part_path = dest_path.with_suffix(".bin.part")
            expected_sha = file_rec.get("sha256", "")
            expected_size = int(file_rec.get("size_bytes", 0) or 0)

            with self._locks_guard:
                self._cancelled_downloads.discard(file_id)

            def _dl_cb(done: int, total: int) -> None:
                if self.is_cancelled(file_id):
                    raise RuntimeError("Download cancelled by user")
                if progress_callback:
                    progress_callback(done, total)
                if self.on_progress:
                    self.on_progress(
                        file_id, file_rec["name"], done, total or expected_size, "downloading"
                    )

            if self.on_progress:
                self.on_progress(file_id, file_rec["name"], 0, expected_size, "downloading")

            try:
                if (
                    not hasattr(self.telegram_client, "get_file")
                    and hasattr(self.telegram_client, "download_to_path")
                    and file_rec.get("telegram_channel_id")
                    and file_rec.get("telegram_message_id")
                ):
                    dl_fn = self.telegram_client.download_to_path
                    dl_kwargs: dict[str, Any] = {
                        "channel_id": str(file_rec["telegram_channel_id"]),
                        "message_id": int(file_rec["telegram_message_id"]),
                        "dest_path": part_path,
                        "progress_callback": _dl_cb,
                    }
                    if "cancel_check" in inspect.signature(dl_fn).parameters:
                        dl_kwargs["cancel_check"] = lambda: self.is_cancelled(file_id)
                    dl_fn(**dl_kwargs)
                    hasher = hashlib.sha256()
                    copied = 0
                    with part_path.open("rb") as fh:
                        while True:
                            chunk = fh.read(CHUNK_SIZE)
                            if not chunk:
                                break
                            hasher.update(chunk)
                            copied += len(chunk)
                else:
                    tg_info = self.telegram_client.get_file(file_rec["telegram_file_id"])
                    src_path = tg_info.local_file_path
                    if not src_path.is_file():
                        raise FileNotFoundError(
                            f"Local Bot API Server returned missing file_path: {src_path}"
                        )
                    total_size = src_path.stat().st_size
                    hasher = hashlib.sha256()
                    copied = 0
                    with src_path.open("rb") as src, part_path.open("wb") as dst:
                        while True:
                            chunk = src.read(CHUNK_SIZE)
                            if not chunk:
                                break
                            dst.write(chunk)
                            hasher.update(chunk)
                            copied += len(chunk)
                            if progress_callback:
                                progress_callback(copied, total_size)

                actual_sha = hasher.hexdigest()
                if expected_sha and actual_sha != expected_sha:
                    raise ValueError(
                        f"SHA-256 mismatch for {file_rec['name']}: expected {expected_sha}, got {actual_sha}"
                    )

                part_path.replace(dest_path)
            except Exception:
                if self.on_progress:
                    self.on_progress(file_id, file_rec["name"], 0, expected_size, "failed")
                if part_path.exists():
                    part_path.unlink(missing_ok=True)
                raise

            if self.on_progress:
                self.on_progress(file_id, file_rec["name"], copied, copied, "completed")

            self.db.upsert_cache_entry(
                file_id=file_id,
                local_path=str(dest_path),
                size_bytes=copied,
                sha256=actual_sha,
                version=version,
                is_complete=True,
            )
            self.evict_if_needed(exclude_file_id=file_id)
            return dest_path

    def _read_probe_range(self, file_rec: dict[str, Any], offset: int, length: int) -> bytes:
        """Serve small Explorer header/icon/metadata reads via MTProto range streaming without full-file download."""
        file_id = file_rec["id"]
        version = int(file_rec.get("version", 1))
        file_size = int(file_rec.get("size_bytes", 0) or 0)
        block_size = 256 * 1024
        end = min(file_size, offset + length)
        if offset >= end:
            return b""

        out = bytearray()
        pos = offset
        while pos < end:
            block_offset = (pos // block_size) * block_size
            key = (file_id, version, block_offset)
            with self._locks_guard:
                block = self._probe_cache.get(key)
                if block is not None:
                    self._probe_cache.move_to_end(key)
            if block is None:
                fetch_len = min(block_size, file_size - block_offset)
                block = self.telegram_client.download_range(
                    channel_id=str(file_rec["telegram_channel_id"]),
                    message_id=int(file_rec["telegram_message_id"]),
                    offset=block_offset,
                    length=fetch_len,
                )
                with self._locks_guard:
                    self._probe_cache[key] = block
                    self._probe_cache.move_to_end(key)
                    while len(self._probe_cache) > 32:
                        self._probe_cache.popitem(last=False)
            in_block_start = pos - block_offset
            in_block_end = min(len(block), end - block_offset)
            if in_block_end <= in_block_start:
                break
            out.extend(block[in_block_start:in_block_end])
            pos += in_block_end - in_block_start
        return bytes(out)

    def read_range(self, file_rec: dict[str, Any], offset: int, length: int) -> bytes:
        """Read a byte range from the cached file using seekable file I/O."""
        if offset < 0 or length < 0:
            raise ValueError("offset and length must be non-negative")
        if length == 0:
            return b""

        file_id = file_rec["id"]
        version = int(file_rec.get("version", 1))
        file_size = int(file_rec.get("size_bytes", 0) or 0)

        if (
            not self.is_cached(file_id, version)
            and file_size > 2 * 1024 * 1024
            and length <= 256 * 1024
            and hasattr(self.telegram_client, "download_range")
            and file_rec.get("telegram_channel_id")
            and file_rec.get("telegram_message_id")
        ):
            with self._locks_guard:
                last_end, seq_bytes = self._probe_tracker.get(file_id, (-1, 0))
                new_seq = (seq_bytes + length) if offset == last_end else length
                is_probe = new_seq < 512 * 1024
                if is_probe:
                    self._probe_tracker[file_id] = (offset + length, new_seq)
                else:
                    self._probe_tracker.pop(file_id, None)
            if is_probe:
                try:
                    return self._read_probe_range(file_rec, offset, length)
                except Exception as exc:
                    logger.warning("Probe range read failed for %s, falling back to full cache: %s", file_id, exc)

        cached_path = self.ensure_cached(file_rec)
        with cached_path.open("rb") as fh:
            fh.seek(offset)
            data = fh.read(length)
        self.db.touch_cache_entry(file_id)
        return data

    def evict_if_needed(self, *, exclude_file_id: str | None = None) -> int:
        """Evict least-recently-used cache entries until total size <= max_cache_bytes."""
        total = self.db.get_total_cache_bytes()
        if total <= self.max_cache_bytes:
            return 0

        evicted_count = 0
        for entry in self.db.list_cache_lru():
            if total <= self.max_cache_bytes:
                break
            fid = entry["file_id"]
            if fid == exclude_file_id:
                continue
            with self._locks_guard:
                if self._pin_counts.get(fid, 0) > 0:
                    continue
            path = Path(entry["local_path"])
            if path.exists():
                path.unlink(missing_ok=True)
            self.db.delete_cache_entry(fid)
            total -= int(entry["size_bytes"])
            evicted_count += 1
        return evicted_count

    def clear_cache(self) -> int:
        """Remove all unpinned cached files."""
        removed = 0
        for entry in self.db.list_cache_lru():
            fid = entry["file_id"]
            with self._locks_guard:
                if self._pin_counts.get(fid, 0) > 0:
                    continue
            path = Path(entry["local_path"])
            if path.exists():
                path.unlink(missing_ok=True)
            self.db.delete_cache_entry(fid)
            removed += 1
        return removed

    def clear_all_on_startup(self) -> int:
        """Delete all cached files and metadata on app startup/restart."""
        removed = 0
        for entry in self.db.list_cache_lru():
            self.db.delete_cache_entry(entry["file_id"])
            removed += 1
        if self.cache_dir.is_dir():
            for p in self.cache_dir.iterdir():
                if p.is_file():
                    p.unlink(missing_ok=True)
        return removed

    def cache_usage_bytes(self) -> int:
        return self.db.get_total_cache_bytes()
