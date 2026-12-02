"""Lifecycle manager for the official Telegram Local Bot API Server."""

from __future__ import annotations

import logging
import os
import subprocess
import sys
import time
from pathlib import Path

import httpx

logger = logging.getLogger(__name__)


def resolve_bot_api_executable(configured_path: str = "") -> Path | None:
    """Locate telegram-bot-api.exe in configured path, bundled bin/, or PATH."""
    candidates: list[Path] = []
    if configured_path:
        candidates.append(Path(configured_path))

    if getattr(sys, "frozen", False):
        exe_dir = Path(sys.executable).resolve().parent
        candidates.append(exe_dir / "bin" / "telegram-bot-api.exe")
        candidates.append(exe_dir / "telegram-bot-api.exe")

    repo_root = Path(__file__).resolve().parents[2]
    candidates.append(repo_root / "deployment" / "bin" / "telegram-bot-api.exe")
    candidates.append(repo_root / "telegram-bot-api.exe")

    for path in candidates:
        if path.is_file():
            return path
    return None


class LocalBotApiProcess:
    """Manages the local telegram-bot-api.exe process in --local mode."""

    def __init__(
        self,
        *,
        exe_path: Path,
        api_id: int,
        api_hash: str,
        data_dir: Path,
        temp_dir: Path,
        host: str = "127.0.0.1",
        port: int = 8081,
    ) -> None:
        self.exe_path = exe_path
        self.api_id = api_id
        self.api_hash = api_hash
        self.data_dir = data_dir
        self.temp_dir = temp_dir
        self.host = host
        self.port = port
        self._proc: subprocess.Popen[bytes] | None = None

    @property
    def base_url(self) -> str:
        return f"http://{self.host}:{self.port}"

    def is_running(self) -> bool:
        return self._proc is not None and self._proc.poll() is None

    def start(self, wait_timeout: float = 15.0) -> None:
        if self.is_running():
            return
        if not self.exe_path.is_file():
            raise FileNotFoundError(
                f"Local Bot API Server binary not found at: {self.exe_path}"
            )

        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.temp_dir.mkdir(parents=True, exist_ok=True)

        cmd = [
            str(self.exe_path),
            "--local",
            f"--api-id={self.api_id}",
            f"--api-hash={self.api_hash}",
            f"--http-port={self.port}",
            f"--http-ip-address={self.host}",
            f"--dir={self.data_dir}",
            f"--temp-dir={self.temp_dir}",
            "--verbosity=1",
        ]

        creation_flags = 0
        if os.name == "nt":
            creation_flags = subprocess.CREATE_NO_WINDOW

        logger.info(
            "Starting Local Bot API Server on %s:%s (dir=%s)",
            self.host,
            self.port,
            self.data_dir,
        )
        self._proc = subprocess.Popen(
            cmd,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
            creationflags=creation_flags,
        )

        deadline = time.monotonic() + wait_timeout
        while time.monotonic() < deadline:
            if self._proc.poll() is not None:
                stderr_out = ""
                if self._proc.stderr:
                    stderr_out = self._proc.stderr.read().decode("utf-8", errors="replace")
                raise RuntimeError(
                    f"Local Bot API Server exited prematurely ({self._proc.returncode}): {stderr_out}"
                )
            if self.health_check():
                logger.info("Local Bot API Server is ready at %s", self.base_url)
                return
            time.sleep(0.3)

        self.stop()
        raise TimeoutError(
            f"Local Bot API Server did not become ready within {wait_timeout}s"
        )

    def health_check(self) -> bool:
        """Check whether the local HTTP server is accepting connections."""
        try:
            with httpx.Client(timeout=1.5) as client:
                resp = client.get(f"{self.base_url}/")
                # telegram-bot-api returns 404 on '/' when alive
                return resp.status_code in (200, 404)
        except httpx.HTTPError:
            return False

    def stop(self, timeout: float = 5.0) -> None:
        if not self._proc:
            return
        if self._proc.poll() is None:
            logger.info("Stopping Local Bot API Server...")
            self._proc.terminate()
            try:
                self._proc.wait(timeout=timeout)
            except subprocess.TimeoutExpired:
                self._proc.kill()
                self._proc.wait(timeout=2.0)
        self._proc = None
