"""Telegram Local Bot API HTTP client for up to 2,000 MB file transfers."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable
from urllib.parse import quote

import httpx

logger = logging.getLogger(__name__)

MAX_TELEGRAM_FILE_BYTES = 2_000 * 1024 * 1024  # 2,000 MB


class TelegramApiError(RuntimeError):
    """Raised when the Local Bot API Server returns an error response."""

    def __init__(self, description: str, error_code: int | None = None) -> None:
        super().__init__(description)
        self.error_code = error_code


@dataclass
class TelegramUploadResult:
    channel_id: str
    message_id: int
    file_id: str
    file_unique_id: str
    file_size: int


@dataclass
class TelegramFileInfo:
    file_id: str
    file_unique_id: str
    file_size: int
    local_file_path: Path


class TelegramLocalClient:
    """Client for the official Telegram Local Bot API Server (--local mode)."""

    def __init__(
        self,
        *,
        bot_token: str,
        base_url: str = "http://127.0.0.1:8081",
        timeout_seconds: float = 3600.0,
    ) -> None:
        self.bot_token = bot_token
        self.base_url = base_url.rstrip("/")
        self._timeout = timeout_seconds

    def _endpoint(self, method: str) -> str:
        return f"{self.base_url}/bot{self.bot_token}/{method}"

    def _call(
        self,
        method: str,
        *,
        json_body: dict[str, Any] | None = None,
        timeout: float | None = None,
    ) -> Any:
        with httpx.Client(timeout=timeout or 30.0) as client:
            resp = client.post(self._endpoint(method), json=json_body or {})
        data = resp.json()
        if not data.get("ok"):
            raise TelegramApiError(
                data.get("description", "Unknown Telegram Bot API error"),
                data.get("error_code"),
            )
        return data["result"]

    def get_me(self) -> dict[str, Any]:
        return self._call("getMe")

    def get_chat(self, chat_id: str) -> dict[str, Any]:
        return self._call("getChat", json_body={"chat_id": chat_id})

    def get_chat_member(self, chat_id: str, user_id: int) -> dict[str, Any]:
        return self._call(
            "getChatMember", json_body={"chat_id": chat_id, "user_id": user_id}
        )

    def test_connection(self, channel_id: str) -> dict[str, Any]:
        """Verify bot token, local server connectivity, and channel admin permissions."""
        me = self.get_me()
        chat = self.get_chat(channel_id)
        member = self.get_chat_member(channel_id, me["id"])
        status = member.get("status", "")
        if status not in ("administrator", "creator"):
            raise TelegramApiError(
                f"Bot @{me.get('username')} is '{status}' in channel; administrator permission is required."
            )
        return {"bot": me, "chat": chat, "member": member}

    def send_document(
        self,
        *,
        chat_id: str,
        file_path: Path,
        caption: str | None = None,
        progress_callback: Callable[[int, int], None] | None = None,
        cancel_check: Callable[[], bool] | None = None,
    ) -> TelegramUploadResult:
        """Upload a local file up to 2,000 MB via Local Bot API Server file:// URI."""
        abs_path = file_path.resolve()
        if not abs_path.is_file():
            raise FileNotFoundError(f"Upload file not found: {abs_path}")

        size_bytes = abs_path.stat().st_size
        if size_bytes > MAX_TELEGRAM_FILE_BYTES:
            raise ValueError(
                f"File size ({size_bytes} bytes) exceeds 2,000 MB Telegram limit."
            )

        # Local Bot API Server (--local) accepts file:// URIs directly from disk,
        # avoiding loading up to 2 GB into Python HTTP multipart buffers.
        posix_path = abs_path.as_posix()
        if not posix_path.startswith("/"):
            file_uri = f"file:///{quote(posix_path, safe='/:')}"
        else:
            file_uri = f"file://{quote(posix_path, safe='/:')}"

        payload: dict[str, Any] = {
            "chat_id": chat_id,
            "document": file_uri,
            "disable_notification": True,
        }
        if caption:
            payload["caption"] = caption[:1024]

        if cancel_check and cancel_check():
            raise RuntimeError("Upload cancelled by user")

        result = self._call("sendDocument", json_body=payload, timeout=self._timeout)
        if progress_callback:
            progress_callback(size_bytes, size_bytes)
        doc = result.get("document") or result.get("video") or result.get("audio")
        if not doc:
            raise TelegramApiError("sendDocument response did not contain document metadata")

        return TelegramUploadResult(
            channel_id=str(chat_id),
            message_id=int(result["message_id"]),
            file_id=str(doc["file_id"]),
            file_unique_id=str(doc["file_unique_id"]),
            file_size=int(doc.get("file_size", size_bytes)),
        )

    def get_file(self, file_id: str) -> TelegramFileInfo:
        """Trigger Local Bot API Server to download file to local disk and return its path."""
        result = self._call("getFile", json_body={"file_id": file_id}, timeout=self._timeout)
        raw_path = result.get("file_path")
        if not raw_path:
            raise TelegramApiError("getFile did not return a file_path")
        return TelegramFileInfo(
            file_id=str(result["file_id"]),
            file_unique_id=str(result["file_unique_id"]),
            file_size=int(result.get("file_size", 0)),
            local_file_path=Path(raw_path),
        )

    def delete_message(self, chat_id: str, message_id: int) -> bool:
        """Permanently delete a message from the Telegram Channel (explicit purge only)."""
        return bool(
            self._call(
                "deleteMessage",
                json_body={"chat_id": chat_id, "message_id": message_id},
            )
        )
