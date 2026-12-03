"""Windows File Explorer-style floating upload progress dialog."""

from __future__ import annotations

import time

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QLabel,
    QProgressBar,
    QPushButton,
    QVBoxLayout,
)


def _fmt_mb(num_bytes: int) -> str:
    if num_bytes < 1024 * 1024:
        return f"{num_bytes / 1024:.1f} KB"
    return f"{num_bytes / (1024 * 1024):.2f} MB"


class UploadProgressDialog(QDialog):
    """Thread-safe floating progress window shown when files are pasted into T:\\."""

    progress_signal = Signal(str, str, int, int, str)

    def __init__(self, parent=None, on_cancel=None) -> None:
        super().__init__(parent)
        self._on_cancel = on_cancel
        self._current_op_id: str | None = None
        self._start_time: float = time.monotonic()

        self._is_download = False

        self.setWindowTitle("Telegram Drive — Transferring")
        self.setFixedSize(440, 165)
        self.setWindowFlags(
            Qt.WindowType.Window
            | Qt.WindowType.WindowTitleHint
            | Qt.WindowType.WindowMinimizeButtonHint
            | Qt.WindowType.WindowStaysOnTopHint
        )

        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 16, 18, 16)
        layout.setSpacing(10)

        self.header_lbl = QLabel("Uploading to Telegram Drive...")
        self.header_lbl.setStyleSheet("font-size: 14px; font-weight: 700;")
        layout.addWidget(self.header_lbl)

        self.file_lbl = QLabel("Preparing...")
        self.file_lbl.setWordWrap(False)
        layout.addWidget(self.file_lbl)

        self.bar = QProgressBar()
        self.bar.setRange(0, 100)
        self.bar.setValue(0)
        self.bar.setTextVisible(True)
        self.bar.setStyleSheet(
            "QProgressBar { border: 1px solid #3c4149; border-radius: 4px; text-align: center; height: 18px; }"
            "QProgressBar::chunk { background-color: #16a34a; border-radius: 3px; }"
        )
        layout.addWidget(self.bar)

        bottom = QHBoxLayout()
        self.stats_lbl = QLabel("0 KB / 0 KB")
        self.cancel_btn = QPushButton("Cancel")
        self.cancel_btn.setProperty("class", "Secondary")
        self.cancel_btn.clicked.connect(self._handle_cancel)
        bottom.addWidget(self.stats_lbl, 1)
        bottom.addWidget(self.cancel_btn)
        layout.addLayout(bottom)

        self.progress_signal.connect(self._apply_progress)

    def notify_progress(
        self, op_id: str, file_name: str, sent: int, total: int, status: str
    ) -> None:
        """Safe to call from any background worker thread."""
        self.progress_signal.emit(op_id, file_name, int(sent), int(total), status)

    def _handle_cancel(self) -> None:
        if self._current_op_id and self._on_cancel:
            self._on_cancel(self._current_op_id)
        self.hide()

    def _apply_progress(
        self, op_id: str, file_name: str, sent: int, total: int, status: str
    ) -> None:
        if self._current_op_id != op_id:
            self._current_op_id = op_id
            self._start_time = time.monotonic()
            self._is_download = status == "downloading"

        if status == "downloading":
            self._is_download = True

        if status == "completed":
            self.header_lbl.setText(
                "Download Complete" if self._is_download else "Upload Complete"
            )
            self.file_lbl.setText(file_name)
            self.bar.setValue(100)
            self.stats_lbl.setText(f"{_fmt_mb(total)} / {_fmt_mb(total)} — Done")
            QTimer.singleShot(900, self.hide)
            return

        if status == "cancelled":
            self.header_lbl.setText("Cancelled")
            self.file_lbl.setText(file_name)
            QTimer.singleShot(600, self.hide)
            return

        if status == "failed":
            self.header_lbl.setText(
                "Download Failed" if self._is_download else "Upload Failed"
            )
            self.file_lbl.setText(file_name)
            QTimer.singleShot(2500, self.hide)
            return

        if status == "committing":
            self.header_lbl.setText("Syncing metadata to Cloudflare...")
            self.file_lbl.setText(file_name)
            self.bar.setValue(99)
            self.stats_lbl.setText(f"{_fmt_mb(total)} / {_fmt_mb(total)}")
            self.show()
            return

        # uploading or downloading
        self.header_lbl.setText(
            "Downloading from Telegram Drive..."
            if self._is_download
            else "Uploading to Telegram Drive..."
        )
        self.file_lbl.setText(file_name)
        pct = int((sent / total) * 100) if total > 0 else 0
        self.bar.setValue(min(pct, 99))

        elapsed = max(0.1, time.monotonic() - self._start_time)
        speed_mb = (sent / (1024 * 1024)) / elapsed
        self.stats_lbl.setText(
            f"{_fmt_mb(sent)} / {_fmt_mb(total)} ({speed_mb:.2f} MB/s)"
        )
        if not self.isVisible():
            self.show()
            self.raise_()
