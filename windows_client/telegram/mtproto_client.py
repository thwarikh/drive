"""Built-in Telethon MTProto Bot client with parallel 6-connection 2,000 MB transfers."""

from __future__ import annotations

import asyncio
import logging
import math
import random
import threading
from pathlib import Path
from typing import Any, Callable, Coroutine, TypeVar

from telethon import TelegramClient
from telethon.errors import FloodWaitError
from telethon.network import MTProtoSender
from telethon.sessions import MemorySession
from telethon.tl.alltlobjects import LAYER
from telethon.tl.functions import InvokeWithLayerRequest
from telethon.tl.functions.upload import (
    GetFileRequest,
    SaveBigFilePartRequest,
    SaveFilePartRequest,
)
from telethon.tl.types import (
    InputDocumentFileLocation,
    InputFile,
    InputFileBig,
)

from windows_client.telegram.client import (
    MAX_TELEGRAM_FILE_BYTES,
    TelegramApiError,
    TelegramUploadResult,
)

logger = logging.getLogger(__name__)


class TransferCancelledError(RuntimeError):
    """Raised when an active upload or download is cancelled."""


_T = TypeVar("_T")
_PART_SIZE = 512 * 1024  # 512 KB (Telegram max universal chunk size)
_PARALLEL_WORKERS = 16
_PIPELINE_DEPTH = 2
_CHUNK_TIMEOUT_SECONDS = 25.0
_MAX_PART_RETRIES = 3
_PARALLEL_THRESHOLD = 1024 * 1024  # 1 MB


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

    def _run_loop(self) -> None:
        asyncio.set_event_loop(self._loop)
        self._loop.run_forever()

    def _run(self, coro: Coroutine[Any, Any, _T]) -> _T:
        future = asyncio.run_coroutine_threadsafe(coro, self._loop)
        return future.result()

    async def _ensure_connected(self) -> TelegramClient:
        if self._client is None:
            session = str(self.session_path) if self.session_path else MemorySession()
            self._client = TelegramClient(
                session,
                self.api_id,
                self.api_hash,
                loop=self._loop,
                connection_retries=3,
                retry_delay=1,
                timeout=15,
            )
        if not self._client.is_connected():
            await self._client.connect()
        if not await self._client.is_user_authorized():
            await self._client.sign_in(bot_token=self.bot_token)
        return self._client

    async def _open_parallel_senders(
        self, client: TelegramClient, dc_id: int, count: int
    ) -> list[MTProtoSender]:
        """Open `count` parallel MTProtoSender connections to `dc_id`."""
        senders: list[MTProtoSender] = []
        home_dc = client.session.dc_id
        dc = await client._get_dc(dc_id)
        try:
            for _ in range(count):
                if dc_id == home_dc:
                    sender = MTProtoSender(client.session.auth_key, loggers=client._log)
                    await sender.connect(
                        client._connection(
                            dc.ip_address,
                            dc.port,
                            dc.id,
                            loggers=client._log,
                            proxy=client._proxy,
                            local_addr=client._local_addr,
                        )
                    )
                    await sender.send(InvokeWithLayerRequest(LAYER, client._init_request))
                else:
                    sender = await client._create_exported_sender(dc_id)
                senders.append(sender)
            return senders
        except Exception:
            for s in senders:
                try:
                    await s.disconnect()
                except Exception:
                    pass
            raise

    async def _close_senders(self, senders: list[MTProtoSender]) -> None:
        for s in senders:
            try:
                await s.disconnect()
            except Exception:
                pass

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

    async def _send_with_retry(
        self,
        sender: MTProtoSender,
        req: Any,
        cancel_check: Callable[[], bool] | None = None,
    ) -> Any:
        """Send an MTProto chunk request with timeout and transient error / FloodWait retries."""
        for attempt in range(_MAX_PART_RETRIES):
            if cancel_check and cancel_check():
                raise TransferCancelledError("Transfer cancelled by user")
            try:
                return await asyncio.wait_for(sender.send(req), timeout=_CHUNK_TIMEOUT_SECONDS)
            except FloodWaitError as exc:
                if attempt + 1 >= _MAX_PART_RETRIES:
                    raise
                await asyncio.sleep(min(float(exc.seconds) + 0.5, 30.0))
            except (asyncio.TimeoutError, ConnectionError, OSError):
                if attempt + 1 >= _MAX_PART_RETRIES:
                    raise
                await asyncio.sleep(0.5 * (attempt + 1))

    async def _parallel_upload(
        self,
        client: TelegramClient,
        file_path: Path,
        size_bytes: int,
        progress_callback: Callable[[int, int], None] | None,
        cancel_check: Callable[[], bool] | None = None,
    ) -> InputFile | InputFileBig:
        total_parts = math.ceil(size_bytes / _PART_SIZE)
        is_big = size_bytes > 10 * 1024 * 1024
        tg_file_id = random.getrandbits(63)

        work_q: asyncio.Queue[int] = asyncio.Queue()
        for part_idx in range(total_parts):
            work_q.put_nowait(part_idx)

        senders = await self._open_parallel_senders(
            client, client.session.dc_id, min(_PARALLEL_WORKERS, total_parts)
        )
        uploaded_lock = asyncio.Lock()
        uploaded_bytes = 0

        async def _worker(sender: MTProtoSender) -> None:
            nonlocal uploaded_bytes
            with file_path.open("rb") as fh:
                async def _send_part(part_idx: int) -> None:
                    nonlocal uploaded_bytes
                    fh.seek(part_idx * _PART_SIZE)
                    chunk = fh.read(_PART_SIZE)
                    req = (
                        SaveBigFilePartRequest(tg_file_id, part_idx, total_parts, chunk)
                        if is_big
                        else SaveFilePartRequest(tg_file_id, part_idx, chunk)
                    )
                    await self._send_with_retry(sender, req, cancel_check)
                    if cancel_check and cancel_check():
                        raise TransferCancelledError("Upload cancelled by user")
                    async with uploaded_lock:
                        uploaded_bytes += len(chunk)
                        if progress_callback:
                            progress_callback(uploaded_bytes, size_bytes)
                    work_q.task_done()

                while True:
                    if cancel_check and cancel_check():
                        raise TransferCancelledError("Upload cancelled by user")
                    batch: list[int] = []
                    for _ in range(_PIPELINE_DEPTH):
                        try:
                            batch.append(work_q.get_nowait())
                        except asyncio.QueueEmpty:
                            break
                    if not batch:
                        break
                    await asyncio.gather(*(_send_part(idx) for idx in batch))

        try:
            await asyncio.gather(*(_worker(s) for s in senders))
        finally:
            try:
                await asyncio.wait_for(self._close_senders(senders), timeout=5.0)
            except Exception:
                pass

        if is_big:
            return InputFileBig(id=tg_file_id, parts=total_parts, name=file_path.name)
        return InputFile(id=tg_file_id, parts=total_parts, name=file_path.name, md5_checksum="")

    def send_document(
        self,
        *,
        chat_id: str,
        file_path: Path,
        caption: str | None = None,
        progress_callback: Callable[[int, int], None] | None = None,
        cancel_check: Callable[[], bool] | None = None,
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

            if size_bytes >= _PARALLEL_THRESHOLD:
                try:
                    input_file = await self._parallel_upload(
                        client, abs_path, size_bytes, progress_callback, cancel_check
                    )
                    msg = await client.send_file(
                        entity,
                        input_file,
                        caption=caption[:1024] if caption else None,
                        force_document=True,
                    )
                except TransferCancelledError:
                    raise
                except Exception as exc:
                    logger.warning("Parallel upload fallback to sequential: %s", exc)
                    msg = await client.send_file(
                        entity,
                        str(abs_path),
                        caption=caption[:1024] if caption else None,
                        force_document=True,
                        part_size_kb=512,
                        progress_callback=progress_callback,
                    )
            else:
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
        cancel_check: Callable[[], bool] | None = None,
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

            doc = getattr(msg, "document", None)
            total_size = getattr(doc, "size", 0) or 0

            if doc and total_size >= _PARALLEL_THRESHOLD:
                try:
                    location = InputDocumentFileLocation(
                        id=doc.id,
                        access_hash=doc.access_hash,
                        file_reference=doc.file_reference,
                        thumb_size="",
                    )
                    total_parts = math.ceil(total_size / _PART_SIZE)
                    work_q: asyncio.Queue[int] = asyncio.Queue()
                    for idx in range(total_parts):
                        work_q.put_nowait(idx)

                    # Pre-allocate target file
                    with dest_path.open("wb") as fh:
                        fh.truncate(total_size)

                    senders = await self._open_parallel_senders(
                        client, doc.dc_id, min(_PARALLEL_WORKERS, total_parts)
                    )
                    dl_lock = asyncio.Lock()
                    downloaded = 0

                    async def _dl_worker(sender: MTProtoSender) -> None:
                        nonlocal downloaded
                        with dest_path.open("r+b") as fh:
                            async def _fetch_part(idx: int) -> None:
                                nonlocal downloaded
                                offset = idx * _PART_SIZE
                                res = await self._send_with_retry(
                                    sender,
                                    GetFileRequest(
                                        location=location,
                                        offset=offset,
                                        limit=_PART_SIZE,
                                    ),
                                    cancel_check,
                                )
                                if cancel_check and cancel_check():
                                    raise TransferCancelledError("Download cancelled by user")
                                chunk = res.bytes
                                fh.seek(offset)
                                fh.write(chunk)
                                async with dl_lock:
                                    downloaded += len(chunk)
                                    if progress_callback:
                                        progress_callback(downloaded, total_size)
                                work_q.task_done()

                            while True:
                                if cancel_check and cancel_check():
                                    raise TransferCancelledError("Download cancelled by user")
                                batch: list[int] = []
                                for _ in range(_PIPELINE_DEPTH):
                                    try:
                                        batch.append(work_q.get_nowait())
                                    except asyncio.QueueEmpty:
                                        break
                                if not batch:
                                    break
                                await asyncio.gather(*(_fetch_part(idx) for idx in batch))

                    try:
                        await asyncio.gather(*(_dl_worker(s) for s in senders))
                    finally:
                        try:
                            await asyncio.wait_for(self._close_senders(senders), timeout=5.0)
                        except Exception:
                            pass
                    return dest_path
                except TransferCancelledError:
                    raise
                except Exception as exc:
                    logger.warning("Parallel download fallback to sequential: %s", exc)

            downloaded = 0
            with dest_path.open("wb") as fh:
                async for chunk in client.iter_download(msg.media, request_size=_PART_SIZE):
                    if cancel_check and cancel_check():
                        raise TransferCancelledError("Download cancelled by user")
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
            async for chunk in client.iter_download(
                msg.media, offset=offset, request_size=min(_PART_SIZE, max(4096, length))
            ):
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
