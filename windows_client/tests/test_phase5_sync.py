"""Phase 5 tests: Multi-device incremental synchronization across 3 independent PCs."""

import json
import time
import uuid
from pathlib import Path

import httpx

from windows_client.database.local_db import LocalDatabase
from windows_client.metadata.client import CloudMetadataClient
from windows_client.metadata.sync_engine import SyncEngine, make_conflict_name


class InMemoryCloudSyncTransport(httpx.BaseTransport):
    """Simulates the Cloudflare Workers + D1 operations log for 3-PC sync tests."""

    def __init__(self) -> None:
        self.seq = 0
        self.operations: list[dict] = []
        self.folders: dict[str, dict] = {}
        self.files: dict[str, dict] = {}
        self.trash: dict[str, dict] = {}
        self.revoked_devices: set[str] = set()

    def _emit(self, device_id: str, entity_type: str, entity_id: str, action: str, payload: dict) -> int:
        self.seq += 1
        self.operations.append(
            {
                "seq": self.seq,
                "operation_id": str(uuid.uuid4()),
                "device_id": device_id,
                "entity_type": entity_type,
                "entity_id": entity_id,
                "action": action,
                "payload_json": json.dumps(payload),
                "created_at": int(time.time()),
            }
        )
        return self.seq

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path
        method = request.method
        token = request.headers.get("Authorization", "").replace("Bearer ", "")
        if token in self.revoked_devices:
            return httpx.Response(403, json={"error": "Device revoked", "code": "DEVICE_REVOKED"})

        body = json.loads(request.content.decode("utf-8")) if request.content else {}
        now = int(time.time())

        if method == "POST" and path == "/api/folders":
            fid = body.get("id") or str(uuid.uuid4())
            rec = {
                "id": fid,
                "parent_id": body.get("parent_id"),
                "name": body["name"],
                "version": 1,
                "is_deleted": 0,
                "deleted_at": None,
                "created_at": now,
                "updated_at": now,
            }
            self.folders[fid] = rec
            seq = self._emit(token, "folder", fid, "create", rec)
            return httpx.Response(201, json={"folder": rec, "seq": seq})

        if method == "POST" and path == "/api/files":
            fid = body.get("id") or str(uuid.uuid4())
            rec = {**body, "id": fid, "version": 1, "is_deleted": 0, "deleted_at": None, "created_at": now, "updated_at": now}
            self.files[fid] = rec
            seq = self._emit(token, "file", fid, "create", rec)
            return httpx.Response(201, json={"file": rec, "seq": seq})

        if method == "PATCH" and path.startswith("/api/files/"):
            fid = path.split("/")[-1]
            rec = dict(self.files[fid])
            if "name" in body:
                rec["name"] = body["name"]
            if "folder_id" in body:
                rec["folder_id"] = body["folder_id"]
            rec["version"] += 1
            rec["updated_at"] = now
            self.files[fid] = rec
            seq = self._emit(token, "file", fid, "rename", rec)
            return httpx.Response(200, json={"file": rec, "seq": seq})

        if method == "DELETE" and path.startswith("/api/files/"):
            fid = path.split("/")[-1]
            rec = dict(self.files[fid])
            rec["is_deleted"] = 1
            rec["deleted_at"] = now
            rec["version"] += 1
            self.files[fid] = rec
            tid = str(uuid.uuid4())
            self.trash[tid] = {"id": tid, "entity_type": "file", "entity_id": fid}
            seq = self._emit(token, "file", fid, "delete", {"file": rec, "trash_id": tid})
            return httpx.Response(200, json={"deleted": True, "trash_id": tid, "seq": seq})

        if method == "POST" and path.startswith("/api/trash/") and path.endswith("/restore"):
            tid = path.split("/")[-2]
            item = self.trash.pop(tid)
            fid = item["entity_id"]
            rec = dict(self.files[fid])
            rec["is_deleted"] = 0
            rec["deleted_at"] = None
            rec["version"] += 1
            self.files[fid] = rec
            seq = self._emit(token, "file", fid, "restore", rec)
            return httpx.Response(200, json={"restored": True, "record": rec, "seq": seq})

        if method == "GET" and path == "/api/sync":
            cursor = int(request.url.params.get("cursor", "0"))
            ops = [op for op in self.operations if op["seq"] > cursor]
            next_cursor = ops[-1]["seq"] if ops else cursor
            return httpx.Response(
                200,
                json={"cursor": cursor, "next_cursor": next_cursor, "has_more": False, "operations": ops},
            )

        if method == "POST" and path == "/api/sync/ack":
            return httpx.Response(200, json={"acked": True, "last_seq": body.get("last_seq", 0)})

        return httpx.Response(404, json={"error": "Not found", "code": "NOT_FOUND"})


def test_three_pc_incremental_sync_lifecycle(tmp_path: Path) -> None:
    transport = InMemoryCloudSyncTransport()

    pcs = []
    for idx in (1, 2, 3):
        db = LocalDatabase(tmp_path / f"pc{idx}.db")
        db.update_sync_state(workspace_id="ws-1", device_id=f"pc-{idx}", last_seq=0)
        client = CloudMetadataClient(
            base_url="https://api.telegramdrive.test",
            device_token=f"pc-{idx}",
            transport=transport,
        )
        sync = SyncEngine(db=db, cloud_client=client)
        pcs.append((db, client, sync))

    try:
        (db1, c1, s1), (db2, c2, s2), (db3, c3, s3) = pcs

        # PC 1 creates folder "Projects"
        folder_res = c1.create_folder(name="Projects")
        folder_id = folder_res["folder"]["id"]

        assert s2.sync_once() == 1
        assert s3.sync_once() == 1
        assert db2.list_directory(None)[0][0]["name"] == "Projects"
        assert db3.list_directory(None)[0][0]["name"] == "Projects"

        # PC 2 uploads "Project.pdf" into "Projects"
        file_res = c2.create_file(
            {
                "folder_id": folder_id,
                "name": "Project.pdf",
                "size_bytes": 4096,
                "sha256": "c" * 64,
                "telegram_channel_id": "-100123",
                "telegram_message_id": 55,
                "telegram_file_id": "tg_55",
                "telegram_file_unique_id": "u_55",
            }
        )
        file_id = file_res["file"]["id"]

        assert s1.sync_once() == 2  # folder create + file create
        assert s3.sync_once() == 1  # file create
        assert db1.list_directory(folder_id)[1][0]["name"] == "Project.pdf"
        assert db3.list_directory(folder_id)[1][0]["name"] == "Project.pdf"

        # PC 3 renames Project.pdf -> Project_Final.pdf
        c3.update_file(file_id, name="Project_Final.pdf", expected_version=1)
        assert s1.sync_once() == 1
        assert s2.sync_once() == 2  # own file create + PC 3 rename
        assert db1.list_directory(folder_id)[1][0]["name"] == "Project_Final.pdf"
        assert db2.list_directory(folder_id)[1][0]["name"] == "Project_Final.pdf"

        # PC 1 deletes -> PC 2 & PC 3 see it removed -> PC 2 restores -> PC 1 & PC 3 see it back
        del_res = c1.delete_file(file_id)
        assert s2.sync_once() == 1
        assert s3.sync_once() == 2  # own rename + PC 1 delete
        assert db2.list_directory(folder_id)[1] == []
        assert db3.list_directory(folder_id)[1] == []

        c2.restore_trash(del_res["trash_id"])
        assert s1.sync_once() == 2  # delete + restore
        assert s3.sync_once() == 1  # restore
        assert db1.list_directory(folder_id)[1][0]["name"] == "Project_Final.pdf"
        assert db3.list_directory(folder_id)[1][0]["name"] == "Project_Final.pdf"
    finally:
        for db, _, _ in pcs:
            db.close()


def test_conflict_copy_naming() -> None:
    name = make_conflict_name("Budget.xlsx", "Office-PC")
    assert name.startswith("Budget (Conflict - Office-PC ")
    assert name.endswith(").xlsx")
