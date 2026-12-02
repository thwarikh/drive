"""Unit tests for Telethon MTProto client and CacheManager download_to_path integration."""

import hashlib
from pathlib import Path
from unittest.mock import MagicMock

from windows_client.cache.manager import CacheManager
from windows_client.database.local_db import LocalDatabase
from windows_client.telegram.mtproto_client import TelegramMtprotoClient


def test_mtproto_client_instantiation_and_close() -> None:
    client = TelegramMtprotoClient(
        bot_token="123456:ABC_DEF",
        api_id=12345,
        api_hash="0123456789abcdef0123456789abcdef",
    )
    assert client.api_id == 12345
    assert client._parse_channel_id("-1001234567890") == -1001234567890
    client.close()


def test_cache_manager_uses_download_to_path_for_mtproto(tmp_path: Path) -> None:
    db = LocalDatabase(tmp_path / "local.db")
    try:
        payload = b"MTProto 2GB streaming capable payload" * 20
        sha = hashlib.sha256(payload).hexdigest()

        mock_tg = MagicMock()
        del mock_tg.get_file

        def fake_download_to_path(*, channel_id: str, message_id: int, dest_path: Path, progress_callback=None):
            dest_path.parent.mkdir(parents=True, exist_ok=True)
            dest_path.write_bytes(payload)
            if progress_callback:
                progress_callback(len(payload), len(payload))
            return dest_path

        mock_tg.download_to_path.side_effect = fake_download_to_path

        events: list[tuple[str, str, int, int, str]] = []
        cache = CacheManager(
            cache_dir=tmp_path / "cache",
            db=db,
            telegram_client=mock_tg,
            on_progress=lambda fid, name, done, total, st: events.append((fid, name, done, total, st)),
        )
        rec = {
            "id": "file-mt-1",
            "name": "video.mp4",
            "size_bytes": len(payload),
            "sha256": sha,
            "telegram_channel_id": "-100999",
            "telegram_message_id": 88,
            "telegram_file_id": "mtproto:-100999:88",
            "version": 1,
        }
        assert cache.read_range(rec, 8, 13) == b"2GB streaming"
        assert mock_tg.download_to_path.call_count == 1
        assert cache.is_cached("file-mt-1", 1)
        assert any(e[4] == "downloading" for e in events)
        assert events[-1][4] == "completed"

        # Auto-delete cache on startup/restart
        removed = cache.clear_all_on_startup()
        assert removed == 1
        assert not cache.is_cached("file-mt-1", 1)
        assert cache.cache_usage_bytes() == 0
    finally:
        db.close()
