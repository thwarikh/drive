"""Windows DPAPI credential protection and secret log redaction."""

from __future__ import annotations

import base64
import ctypes
import ctypes.wintypes
import json
import logging
import re
from pathlib import Path
from typing import Any


class _DATA_BLOB(ctypes.Structure):
    _fields_ = [
        ("cbData", ctypes.wintypes.DWORD),
        ("pbData", ctypes.POINTER(ctypes.c_byte)),
    ]


_crypt32 = ctypes.windll.crypt32
_kernel32 = ctypes.windll.kernel32

_CRYPTPROTECT_UI_FORBIDDEN = 0x01


def dpapi_encrypt(plaintext: bytes, entropy: bytes = b"TelegramDrive-v1") -> bytes:
    """Encrypt bytes using Windows DPAPI for the current Windows user."""
    in_buf = ctypes.create_string_buffer(plaintext, len(plaintext))
    in_blob = _DATA_BLOB(len(plaintext), ctypes.cast(in_buf, ctypes.POINTER(ctypes.c_byte)))

    ent_buf = ctypes.create_string_buffer(entropy, len(entropy))
    ent_blob = _DATA_BLOB(len(entropy), ctypes.cast(ent_buf, ctypes.POINTER(ctypes.c_byte)))

    out_blob = _DATA_BLOB()
    ok = _crypt32.CryptProtectData(
        ctypes.byref(in_blob),
        "TelegramDriveSecret",
        ctypes.byref(ent_blob),
        None,
        None,
        _CRYPTPROTECT_UI_FORBIDDEN,
        ctypes.byref(out_blob),
    )
    if not ok:
        raise ctypes.WinError()
    try:
        return ctypes.string_at(out_blob.pbData, out_blob.cbData)
    finally:
        _kernel32.LocalFree(out_blob.pbData)


def dpapi_decrypt(ciphertext: bytes, entropy: bytes = b"TelegramDrive-v1") -> bytes:
    """Decrypt bytes previously encrypted with dpapi_encrypt."""
    in_buf = ctypes.create_string_buffer(ciphertext, len(ciphertext))
    in_blob = _DATA_BLOB(len(ciphertext), ctypes.cast(in_buf, ctypes.POINTER(ctypes.c_byte)))

    ent_buf = ctypes.create_string_buffer(entropy, len(entropy))
    ent_blob = _DATA_BLOB(len(entropy), ctypes.cast(ent_buf, ctypes.POINTER(ctypes.c_byte)))

    out_blob = _DATA_BLOB()
    ok = _crypt32.CryptUnprotectData(
        ctypes.byref(in_blob),
        None,
        ctypes.byref(ent_blob),
        None,
        None,
        _CRYPTPROTECT_UI_FORBIDDEN,
        ctypes.byref(out_blob),
    )
    if not ok:
        raise ctypes.WinError()
    try:
        return ctypes.string_at(out_blob.pbData, out_blob.cbData)
    finally:
        _kernel32.LocalFree(out_blob.pbData)


class CredentialStore:
    """Stores sensitive credentials encrypted with Windows DPAPI."""

    def __init__(self, file_path: Path) -> None:
        self.file_path = file_path
        self.file_path.parent.mkdir(parents=True, exist_ok=True)

    def save(self, secrets: dict[str, Any]) -> None:
        raw = json.dumps(secrets, separators=(",", ":")).encode("utf-8")
        encrypted = dpapi_encrypt(raw)
        encoded = base64.b64encode(encrypted).decode("ascii")
        tmp_path = self.file_path.with_suffix(".tmp")
        tmp_path.write_text(encoded, encoding="utf-8")
        tmp_path.replace(self.file_path)

    def load(self) -> dict[str, Any]:
        if not self.file_path.exists():
            return {}
        encoded = self.file_path.read_text(encoding="utf-8").strip()
        if not encoded:
            return {}
        encrypted = base64.b64decode(encoded)
        raw = dpapi_decrypt(encrypted)
        return json.loads(raw.decode("utf-8"))

    def clear(self) -> None:
        if self.file_path.exists():
            self.file_path.unlink()


class SecretRedactingFilter(logging.Filter):
    """Redacts Telegram Bot Tokens, API hashes, and Bearer tokens from logs."""

    _BOT_TOKEN_RE = re.compile(
        r"(?:(?<=bot)|(?<![A-Za-z0-9_]))\d{6,12}:[A-Za-z0-9_-]{20,60}\b"
    )
    _BEARER_RE = re.compile(r"(Bearer\s+)[A-Za-z0-9._-]{12,}", re.IGNORECASE)
    _HEX_SECRET_RE = re.compile(r"(api[_-]?hash[=:\s\"']+)[a-f0-9]{16,64}", re.IGNORECASE)

    def __init__(self, extra_secrets: list[str] | None = None) -> None:
        super().__init__()
        self._extra_secrets: list[str] = [s for s in (extra_secrets or []) if s]

    def add_secret(self, secret: str) -> None:
        if secret and secret not in self._extra_secrets:
            self._extra_secrets.append(secret)

    def redact(self, text: str) -> str:
        text = self._BOT_TOKEN_RE.sub("[REDACTED_BOT_TOKEN]", text)
        text = self._BEARER_RE.sub(r"\1[REDACTED_TOKEN]", text)
        text = self._HEX_SECRET_RE.sub(r"\1[REDACTED_API_HASH]", text)
        for secret in self._extra_secrets:
            if secret in text:
                text = text.replace(secret, "[REDACTED]")
        return text

    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.msg, str):
            record.msg = self.redact(record.msg)
        if record.args:
            if isinstance(record.args, tuple):
                record.args = tuple(
                    self.redact(a) if isinstance(a, str) else a for a in record.args
                )
            elif isinstance(record.args, dict):
                record.args = {
                    k: (self.redact(v) if isinstance(v, str) else v)
                    for k, v in record.args.items()
                }
        return True
