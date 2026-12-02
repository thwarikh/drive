"""Built-in Telethon MTProto Bot client for up to 2,000 MB transfers without external binaries."""

from __future__ import annotations

import asyncio
import logging
import threading
from pathlib import Path
from typing import Any, Callable, Coroutine, TypeVar

from telethon import TelegramClient
from telethon.sessions import MemorySession

from windows_client.telegram.client import (
    MAX_TELEGRAM_FILE_BYTES,
    TelegramApiError,
    TelegramFileInfo,
    TelegramUploadResult,
)

logger = logging.getLogger(__name__)

_T = TypeVar("_T")


class TelegramMtprotoClient:
    """Thread-safe Telethon Bot client (Bot Token + API ID + API Hash, no phone login)."""

    def __init__(
        self,
        *,
        bot_token: str,
        api_id: int,
        api_hash: str,
        session_path: Path | None = None,
    ) -> None:
        self.bot_token = bot_token
        self.api_id = int(api_id)
        self.api_hash = api_hash
        self.session_path = session_path

        self._loop = asyncio.new_event_loop()
        self._thread = threading.Thread(target=self._run_loop, daemon=True)
        self._thread.start()
        self._client: TelegramClient | None = None
        self._init_lock = threading.Lock()

    def _run_loop(self) -> None:
        asyncio.set_event_loop(self._loop)
        self._loop.run_forever()

    def _run(self, coro: Coroutine[Any, Any, _T]) -> _T:
        future = asyncio.run_coroutine_threadsafe(coro, self._loop)
        return future.result()

    async def _ensure_connected(self) -> TelegramClient:
        if self._client is None:
            session = str(self.session_path) if self.session_path else MemorySession()
            self._client = TelegramClient(session, self.api_id, self.api_hash, loop=self._loop)
        if not self._client.is_connected():
            await self._client.connect()
        if not await self._client.is_user_authorized():
            await self._client.sign_in(bot_token=self.bot_token)
        return self._client

    def close(self) -> None:
        if self._client is not None and self._loop.is_running():
            try:
                self._run(self._client.disconnect())
            except Exception:
                pass
        if self._loop.is_running():
            self._loop.call_soon_threadsafe(self._loop.stop)
            self._thread.join(timeout=3.0)

    def _parse_channel_id(self, chat_id: str) -> int | str:
        s = str(chat_id).strip()
        try:
            return int(s)
        except ValueError:
            return s

    def get_me(self) -> dict[str, Any]:
        async def _op() -> dict[str, Any]:
            client = await self._ensure_connected()
            me = await client.get_me()
            return {"id": me.id, "username": me.username, "first_name": me.first_name}

        return self._run(_op())

    def test_connection(self, channel_id: str) -> dict[str, Any]:
        async def _op() -> dict[str, Any]:
            client = await self._ensure_connected()
            me = await client.get_me()
            entity = await client.get_entity(self._parse_channel_id(channel_id))
            perms = await client.get_permissions(entity, me)
            if not (perms.is_admin or perms.is_creator):
                raise TelegramApiError(
                    f"Bot @{me.username} is not an administrator in channel '{getattr(entity, 'title', channel_id)}'."
                )
            return {
                "bot": {"id": me.id, "username": me.username},
                "chat": {"id": entity.id, "title": getattr(entity, "title", str(channel_id))},
                "member": {"status": "creator" if perms.is_creator else "administrator"},
            }

        return self._run(_op())

    def send_document(
        self,
        *,
        chat_id: str,
        file_path: Path,
        caption: str | None = None,
        progress_callback: Callable[[int, int], None] | None = None,
    ) -> TelegramUploadResult:
        abs_path = file_path.resolve()
        if not abs_path.is_file():
            raise FileNotFoundError(f"Upload file not found: {abs_path}")
        size_bytes = abs_path.stat().st_size
        if size_bytes > MAX_TELEGRAM_FILE_BYTES:
            raise ValueError(f"File size ({size_bytes} bytes) exceeds 2,000 MB Telegram limit.")

        async def _op() -> TelegramUploadResult:
            client = await self._ensure_connected()
            entity = await client.get_entity(self._parse_channel_id(chat_id))
            msg = await client.send_file(
                entity,
                str(abs_path),
                caption=caption[:1024] if caption else None,
                force_document=True,
                part_size_kb=512,
                progress_callback=progress_callback,
            )
            doc_id = str(msg.document.id) if getattr(msg, "document", None) else str(msg.id)
            return TelegramUploadResult(
                channel_id=str(chat_id),
                message_id=int(msg.id),
                file_id=f"mtproto:{chat_id}:{msg.id}",
                file_unique_id=doc_id,
                file_size=size_bytes,
            )

        return self._run(_op())

    def download_to_path(
        self,
        *,
        channel_id: str,
        message_id: int,
        dest_path: Path,
        progress_callback: Callable[[int, int], None] | None = None,
    ) -> Path:
        dest_path.parent.mkdir(parents=True, exist_ok=True)

        async def _op() -> Path:
            client = await self._ensure_connected()
            entity = await client.get_entity(self._parse_channel_id(channel_id))
            msg = await client.get_messages(entity, ids=int(message_id))
            if not msg or not msg.media:
                raise TelegramApiError(
                    f"Message {message_id} in channel {channel_id} has no downloadable media."
                )
            total_size = getattr(getattr(msg, "document", None), "size", 0) or 0
            downloaded = 0
            with dest_path.open("wb") as fh:
                async for chunk in client.iter_download(msg.media, request_size=512 * 1024):
                    fh.write(chunk)
                    downloaded += len(chunk)
                    if progress_callback:
                        progress_callback(downloaded, total_size or downloaded)
            return dest_path

        return self._run(_op())

    def download_range(
        self,
        *,
        channel_id: str,
        message_id: int,
        offset: int,
        length: int,
    ) -> bytes:
        """Stream a specific byte range directly from Telegram MTProto."""
        async def _op() -> bytes:
            client = await self._ensure_connected()
            entity = await client.get_entity(self._parse_channel_id(channel_id))
            msg = await client.get_messages(entity, ids=int(message_id))
            if not msg or not msg.media:
                raise TelegramApiError(f"Message {message_id} has no media.")
            chunks: list[bytes] = []
            remaining = length
            async for chunk in client.iter_download(msg.media, offset=offset, request_size=min(512 * 1024, max(4096, length))):
                if remaining <= 0:
                    break
                take = chunk[:remaining]
                chunks.append(take)
                remaining -= len(take)
                if remaining <= 0:
                    break
            return b"".join(chunks)

        return self._run(_op())

    def delete_message(self, chat_id: str, message_id: int) -> bool:
        async def _op() -> bool:
            client = await self._ensure_connected()
            entity = await client.get_entity(self._parse_channel_id(chat_id))
            res = await client.delete_messages(entity, [int(message_id)])
            return bool(res)

        return self._run(_op())
