"""REST client for the Telegram Drive Cloudflare Workers + D1 metadata backend."""

from __future__ import annotations

import logging
from typing import Any

import httpx

logger = logging.getLogger(__name__)


class CloudApiError(RuntimeError):
    """Raised when the Cloudflare metadata API returns an HTTP error."""

    def __init__(self, status_code: int, code: str, message: str, details: Any = None) -> None:
        super().__init__(f"[{status_code} {code}] {message}")
        self.status_code = status_code
        self.code = code
        self.message = message
        self.details = details


class CloudMetadataClient:
    """HTTP client for Cloudflare Workers + D1 shared metadata API."""

    def __init__(
        self,
        *,
        base_url: str,
        device_token: str = "",
        timeout_seconds: float = 20.0,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.device_token = device_token
        self._timeout = timeout_seconds
        self._transport = transport

    def _headers(self) -> dict[str, str]:
        headers = {"Content-Type": "application/json"}
        if self.device_token:
            headers["Authorization"] = f"Bearer {self.device_token}"
        return headers

    def _request(
        self,
        method: str,
        path: str,
        *,
        json_body: dict[str, Any] | None = None,
        params: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        url = f"{self.base_url}{path}"
        with httpx.Client(timeout=self._timeout, transport=self._transport) as client:
            resp = client.request(
                method,
                url,
                headers=self._headers(),
                json=json_body,
                params=params,
            )
        try:
            data = resp.json()
        except Exception:
            data = {"error": resp.text, "code": "INVALID_RESPONSE"}

        if resp.status_code >= 400:
            raise CloudApiError(
                resp.status_code,
                str(data.get("code", "HTTP_ERROR")),
                str(data.get("error", resp.reason_phrase)),
                data.get("details"),
            )
        return data

    # --- Auth ---

    def register(
        self,
        *,
        email: str,
        password: str,
        device_name: str,
        workspace_name: str = "Telegram Drive",
        telegram_channel_id: str | None = None,
    ) -> dict[str, Any]:
        return self._request(
            "POST",
            "/api/auth/register",
            json_body={
                "email": email,
                "password": password,
                "device_name": device_name,
                "workspace_name": workspace_name,
                "telegram_channel_id": telegram_channel_id,
            },
        )

    def login(self, *, email: str, password: str, device_name: str) -> dict[str, Any]:
        return self._request(
            "POST",
            "/api/auth/login",
            json_body={"email": email, "password": password, "device_name": device_name},
        )

    # --- Devices ---

    def list_devices(self) -> list[dict[str, Any]]:
        return self._request("GET", "/api/devices").get("devices", [])

    def revoke_device(self, device_id: str) -> dict[str, Any]:
        return self._request("DELETE", f"/api/devices/{device_id}")

    # --- Folders ---

    def list_folders(self, parent_id: str | None = None) -> list[dict[str, Any]]:
        params = {"parent_id": parent_id} if parent_id else None
        return self._request("GET", "/api/folders", params=params).get("folders", [])

    def create_folder(
        self, *, name: str, parent_id: str | None = None, folder_id: str | None = None, operation_id: str | None = None
    ) -> dict[str, Any]:
        return self._request(
            "POST",
            "/api/folders",
            json_body={
                "id": folder_id,
                "parent_id": parent_id,
                "name": name,
                "operation_id": operation_id,
            },
        )

    def update_folder(
        self,
        folder_id: str,
        *,
        name: str | None = None,
        parent_id: str | None = None,
        expected_version: int | None = None,
        operation_id: str | None = None,
    ) -> dict[str, Any]:
        body: dict[str, Any] = {"operation_id": operation_id}
        if name is not None:
            body["name"] = name
        if parent_id is not None:
            body["parent_id"] = parent_id
        if expected_version is not None:
            body["expected_version"] = expected_version
        return self._request("PATCH", f"/api/folders/{folder_id}", json_body=body)

    def delete_folder(self, folder_id: str, *, operation_id: str | None = None) -> dict[str, Any]:
        params = {"operation_id": operation_id} if operation_id else None
        return self._request("DELETE", f"/api/folders/{folder_id}", params=params)

    # --- Files ---

    def list_files(self, folder_id: str | None = None) -> list[dict[str, Any]]:
        params = {"folder_id": folder_id} if folder_id else None
        return self._request("GET", "/api/files", params=params).get("files", [])

    def create_file(self, payload: dict[str, Any]) -> dict[str, Any]:
        return self._request("POST", "/api/files", json_body=payload)

    def update_file(
        self,
        file_id: str,
        *,
        name: str | None = None,
        folder_id: str | None = None,
        expected_version: int | None = None,
        operation_id: str | None = None,
    ) -> dict[str, Any]:
        body: dict[str, Any] = {"operation_id": operation_id}
        if name is not None:
            body["name"] = name
        if folder_id is not None:
            body["folder_id"] = folder_id
        if expected_version is not None:
            body["expected_version"] = expected_version
        return self._request("PATCH", f"/api/files/{file_id}", json_body=body)

    def delete_file(self, file_id: str, *, operation_id: str | None = None) -> dict[str, Any]:
        params = {"operation_id": operation_id} if operation_id else None
        return self._request("DELETE", f"/api/files/{file_id}", params=params)

    # --- Sync ---

    def sync_pull(self, cursor: int, limit: int = 200) -> dict[str, Any]:
        return self._request("GET", "/api/sync", params={"cursor": cursor, "limit": limit})

    def sync_ack(self, last_seq: int) -> dict[str, Any]:
        return self._request("POST", "/api/sync/ack", json_body={"last_seq": last_seq})

    # --- Trash ---

    def list_trash(self) -> list[dict[str, Any]]:
        return self._request("GET", "/api/trash").get("trash", [])

    def restore_trash(self, trash_id: str) -> dict[str, Any]:
        return self._request("POST", f"/api/trash/{trash_id}/restore", json_body={})

    def purge_trash(self, trash_id: str) -> dict[str, Any]:
        return self._request("DELETE", f"/api/trash/{trash_id}")
