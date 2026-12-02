"""Phase 6 tests: Live WinFsp T: drive mounting and Windows Explorer-compatible operations."""

import hashlib
import os
import threading
import time
from pathlib import Path
from unittest.mock import MagicMock

from windows_client.cache.manager import CacheManager
from windows_client.database.local_db import LocalDatabase
from windows_client.filesystem.tg_drive_fs import TelegramDriveOperations, mount_drive
from windows_client.telegram.client import TelegramFileInfo, TelegramUploadResult
from windows_client.telegram.upload_engine import UploadEngine


def test_live_t_drive_mount_and_operations(tmp_path: Path) -> None:
    db = LocalDatabase(tmp_path / "local.db")
    bot_dir = tmp_path / "bot_data"
    bot_dir.mkdir()
    stored_blobs: dict[str, Path] = {}
    msg_counter = {"n": 100}

    mock_tg = MagicMock()

    def fake_send_document(*, chat_id: str, file_path: Path, caption: str | None = None):
        msg_counter["n"] += 1
        fid = f"tg_file_{msg_counter['n']}"
        dest = bot_dir / f"{fid}.bin"
        dest.write_bytes(file_path.read_bytes())
        stored_blobs[fid] = dest
        return TelegramUploadResult(
            channel_id=chat_id,
            message_id=msg_counter["n"],
            file_id=fid,
            file_unique_id=f"uniq_{msg_counter['n']}",
            file_size=dest.stat().st_size,
        )

    def fake_get_file(file_id: str):
        p = stored_blobs[file_id]
        return TelegramFileInfo(file_id, "uniq", p.stat().st_size, p)

    mock_tg.send_document.side_effect = fake_send_document
    mock_tg.get_file.side_effect = fake_get_file

    cache = CacheManager(cache_dir=tmp_path / "cache", db=db, telegram_client=mock_tg)
    uploader = UploadEngine(db=db, telegram_client=mock_tg)
    uploader.start()

    ops = TelegramDriveOperations(
        db=db,
        temp_dir=tmp_path / "temp",
        channel_id="-100123456",
        cache_manager=cache,
        upload_engine=uploader,
        cloud_client=None,
    )

    fs = mount_drive("T:", ops, debug=False)
    thread = threading.Thread(target=fs.start, daemon=True)
    thread.start()
    time.sleep(1.0)

    try:
        assert os.path.exists("T:\\"), "T:\\ drive did not mount"

        # 1. Create nested folders
        os.makedirs("T:\\Projects\\Sub", exist_ok=True)
        assert os.path.isdir("T:\\Projects\\Sub")

        # 2. Write file -> triggers UploadEngine -> Telegram -> LocalDatabase
        payload = b"0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ" * 10
        with open("T:\\Projects\\Sub\\hello.txt", "wb") as f:
            f.write(payload)

        # Wait briefly for background upload worker to commit into LocalDatabase
        deadline = time.time() + 5.0
        while time.time() < deadline:
            if "hello.txt" in os.listdir("T:\\Projects\\Sub"):
                sub_files = db.list_directory(db.list_directory(db.list_directory(None)[0][0]["id"])[0][0]["id"])[1]
                if sub_files and sub_files[0].get("telegram_file_id") and not str(sub_files[0]["telegram_file_id"]).startswith("pending:"):
                    break
            time.sleep(0.1)

        assert "hello.txt" in os.listdir("T:\\Projects\\Sub")

        # 3. On-demand seekable read
        with open("T:\\Projects\\Sub\\hello.txt", "rb") as f:
            f.seek(10)
            assert f.read(6) == b"ABCDEF"

        # 4. Rename & Move
        os.rename("T:\\Projects\\Sub\\hello.txt", "T:\\Projects\\Sub\\renamed.txt")
        assert "renamed.txt" in os.listdir("T:\\Projects\\Sub")

        os.rename("T:\\Projects\\Sub\\renamed.txt", "T:\\moved.txt")
        assert "moved.txt" in os.listdir("T:\\")
        assert "renamed.txt" not in os.listdir("T:\\Projects\\Sub")

        # 5. Soft Delete -> Recycle Bin (is_deleted = 1 in LocalDatabase)
        os.remove("T:\\moved.txt")
        assert "moved.txt" not in os.listdir("T:\\")
        _, deleted_files = db.list_deleted()
        assert any(f["name"] == "moved.txt" for f in deleted_files)
    finally:
        fs.stop()
        uploader.stop()
        db.close()
