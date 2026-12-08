"""Phase 2 tests: Validate Cloudflare D1 SQL migration and LocalDatabase CRUD/recovery."""

import sqlite3
import time
import uuid
from pathlib import Path

from windows_client.database.local_db import LocalDatabase


MIGRATION_PATH = (
    Path(__file__).resolve().parents[2]
    / "cloud_backend"
    / "migrations"
    / "0001_initial_schema.sql"
)


def test_d1_migration_sql_executes_cleanly(tmp_path: Path) -> None:
    sql = MIGRATION_PATH.read_text(encoding="utf-8")
    db_file = tmp_path / "d1_sim.db"
    conn = sqlite3.connect(str(db_file))
    try:
        conn.executescript(sql)
        tables = {
            row[0]
            for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            ).fetchall()
        }
        expected = {
            "workspaces",
            "devices",
            "folders",
            "files",
            "file_versions",
            "operations",
            "sync_cursors",
            "trash",
            "locks",
            "audit_logs",
        }
        assert expected.issubset(tables)
    finally:
        conn.close()


def test_local_database_crud_and_crash_recovery(tmp_path: Path) -> None:
    db = LocalDatabase(tmp_path / "local.db")
    try:
        now = int(time.time())
        folder_id = str(uuid.uuid4())
        db.upsert_folder(
            {
                "id": folder_id,
                "parent_id": None,
                "name": "Projects",
                "version": 1,
                "is_deleted": 0,
                "created_at": now,
                "updated_at": now,
            }
        )

        file_id = str(uuid.uuid4())
        db.upsert_file(
            {
                "id": file_id,
                "folder_id": folder_id,
                "name": "Project.pdf",
                "size_bytes": 1024,
                "sha256": "a" * 64,
                "mime_type": "application/pdf",
                "telegram_channel_id": "-1001234567890",
                "telegram_message_id": 42,
                "telegram_file_id": "BQACAgIAAxkBAAI",
                "telegram_file_unique_id": "AgADBQAD",
                "version": 1,
                "is_deleted": 0,
                "created_at": now,
                "updated_at": now,
            }
        )

        root_folders, root_files = db.list_directory(None)
        assert len(root_folders) == 1
        assert root_folders[0]["name"] == "Projects"
        assert root_files == []

        sub_folders, sub_files = db.list_directory(folder_id)
        assert sub_folders == []
        assert len(sub_files) == 1
        assert sub_files[0]["name"] == "Project.pdf"
        assert db.find_file_by_sha256("a" * 64)["id"] == file_id

        # Crash recovery outbox test
        op_id = str(uuid.uuid4())
        db.enqueue_operation(
            operation_id=op_id,
            entity_type="file",
            entity_id=file_id,
            action="create",
            payload_json='{"name":"Project.pdf"}',
            temp_file_path="C:\\Temp\\Project.pdf",
        )
        db.update_operation_telegram_ref(
            op_id,
            telegram_channel_id="-1001234567890",
            telegram_message_id=42,
            telegram_file_id="BQACAgIAAxkBAAI",
            telegram_file_unique_id="AgADBQAD",
        )
        recoverable = db.get_recoverable_operations()
        assert len(recoverable) == 1
        assert recoverable[0]["status"] == "uploaded_pending_commit"
        assert recoverable[0]["telegram_message_id"] == 42

        db.mark_operation_status(op_id, "completed")
        assert db.get_recoverable_operations() == []

        counts = db.get_counts()
        assert counts == {"files": 1, "folders": 1, "pending_operations": 0}
        assert db.get_used_bytes() == 1024
    finally:
        db.close()
