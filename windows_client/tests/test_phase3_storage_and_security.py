"""Phase 3 tests: DPAPI security, log redaction, LRU cache, range reads, and upload crash recovery."""

import hashlib
import logging
import time
import uuid
from pathlib import Path
from unittest.mock import MagicMock

from windows_client.cache.manager import CacheManager
from windows_client.database.local_db import LocalDatabase
from windows_client.security.dpapi import (
    CredentialStore,
    SecretRedactingFilter,
    dpapi_decrypt,
    dpapi_encrypt,
)
from windows_client.telegram.client import TelegramFileInfo, TelegramUploadResult
from windows_client.telegram.upload_engine import UploadEngine, UploadTask, compute_sha256_streaming


def test_dpapi_roundtrip_and_credential_store(tmp_path: Path) -> None:
    secret = b"123456789:ABCDEFGHIJKLMNOPQRSTUVWXYZ123456"
    encrypted = dpapi_encrypt(secret)
    assert encrypted != secret
    assert dpapi_decrypt(encrypted) == secret

    store = CredentialStore(tmp_path / "creds.dpapi")
    store.save({"bot_token": "123456:ABC", "api_id": 99999, "api_hash": "deadbeef"})
    loaded = store.load()
    assert loaded == {"bot_token": "123456:ABC", "api_id": 99999, "api_hash": "deadbeef"}


def test_secret_redacting_filter() -> None:
    f = SecretRedactingFilter(extra_secrets=["my-super-secret-hash"])
    record = logging.LogRecord(
        name="test",
        level=logging.INFO,
        pathname=__file__,
        lineno=1,
        msg="Calling http://127.0.0.1:8081/bot1234567:AABBCCDD_eeffgghh1122334455/getMe with Bearer abcdef1234567890 and my-super-secret-hash",
        args=(),
        exc_info=None,
    )
    assert f.filter(record) is True
    assert "1234567:AABBCCDD_eeffgghh1122334455" not in record.msg
    assert "abcdef1234567890" not in record.msg
    assert "my-super-secret-hash" not in record.msg
    assert "[REDACTED_BOT_TOKEN]" in record.msg
    assert "[REDACTED_TOKEN]" in record.msg


def test_cache_manager_on_demand_range_reads_and_lru_eviction(tmp_path: Path) -> None:
    db = LocalDatabase(tmp_path / "local.db")
    try:
        bot_dir = tmp_path / "bot_data"
        bot_dir.mkdir()
        payload1 = b"0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ" * 100  # 3600 bytes
        payload2 = b"ZYXWVUTSRQPONMLKJIHGFEDCBA9876543210" * 100  # 3600 bytes

        f1_src = bot_dir / "file1.bin"
        f2_src = bot_dir / "file2.bin"
        f1_src.write_bytes(payload1)
        f2_src.write_bytes(payload2)

        sha1 = hashlib.sha256(payload1).hexdigest()
        sha2 = hashlib.sha256(payload2).hexdigest()

        mock_tg = MagicMock()
        mock_tg.get_file.side_effect = [
            TelegramFileInfo("tg1", "u1", len(payload1), f1_src),
            TelegramFileInfo("tg2", "u2", len(payload2), f2_src),
        ]

        # Max cache 5000 bytes -> holding 2 files (7200 bytes) triggers LRU eviction of file1
        cache = CacheManager(
            cache_dir=tmp_path / "cache",
            db=db,
            telegram_client=mock_tg,
            max_cache_bytes=5000,
        )

        rec1 = {"id": "id1", "name": "f1.bin", "sha256": sha1, "telegram_file_id": "tg1", "version": 1}
        rec2 = {"id": "id2", "name": "f2.bin", "sha256": sha2, "telegram_file_id": "tg2", "version": 1}

        # Seekable range read on file1 triggers download once
        assert cache.read_range(rec1, 10, 6) == b"ABCDEF"
        assert cache.read_range(rec1, 36, 4) == b"0123"
        assert mock_tg.get_file.call_count == 1

        # Ensure file2 has a later timestamp so file1 is evicted as LRU
        time.sleep(1.1)
        assert cache.read_range(rec2, 0, 5) == b"ZYXWV"
        assert not cache.is_cached("id1", 1)
        assert cache.is_cached("id2", 1)
        assert cache.cache_usage_bytes() == len(payload2)
    finally:
        db.close()


def test_upload_engine_dedup_and_crash_recovery(tmp_path: Path) -> None:
    db = LocalDatabase(tmp_path / "local.db")
    try:
        staging = tmp_path / "sample.bin"
        staging.write_bytes(b"hello telegram drive" * 50)
        expected_sha = compute_sha256_streaming(staging)

        mock_tg = MagicMock()
        mock_tg.send_document.return_value = TelegramUploadResult(
            channel_id="-100111",
            message_id=77,
            file_id="tg_file_77",
            file_unique_id="tg_uniq_77",
            file_size=staging.stat().st_size,
        )

        # Simulate metadata commit failure on first attempt
        def failing_commit(rec: dict) -> dict:
            raise ConnectionError("Cloudflare D1 temporarily unreachable")

        engine = UploadEngine(db=db, telegram_client=mock_tg, metadata_commit_fn=failing_commit)
        op_id = engine.enqueue_file(
            folder_id=None,
            file_name="sample.bin",
            temp_file_path=staging,
            channel_id="-100111",
        )
        task = UploadTask(
            operation_id=op_id,
            file_id=str(uuid.uuid4()),
            folder_id=None,
            file_name="sample.bin",
            temp_file_path=staging,
            channel_id="-100111",
        )
        try:
            engine.process_task(task)
            assert False, "Expected ConnectionError"
        except ConnectionError:
            pass

        # Telegram upload succeeded once and is persisted in pending_operations
        assert mock_tg.send_document.call_count == 1
        recoverable = db.get_recoverable_operations()
        assert len(recoverable) == 1
        assert recoverable[0]["status"] == "uploaded_pending_commit"
        assert recoverable[0]["telegram_message_id"] == 77

        # Now Cloudflare comes back; recovery commits WITHOUT re-uploading to Telegram
        committed: list[dict] = []
        engine.metadata_commit_fn = lambda rec: (committed.append(rec) or rec)
        recovered_count = engine.recover_pending_uploads()
        assert recovered_count == 1
        assert mock_tg.send_document.call_count == 1  # Still 1! No duplicate upload
        assert len(committed) == 1
        assert committed[0]["sha256"] == expected_sha
        assert db.get_recoverable_operations() == []
    finally:
        db.close()
