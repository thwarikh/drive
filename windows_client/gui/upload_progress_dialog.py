"""Windows 11 File Explorer-style unified batch transfer dialog with live speed graph."""

from __future__ import annotations

import time

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QLabel,
    QProgressBar,
    QPushButton,
    QVBoxLayout,
    QWidget,
)


def _fmt_size(num_bytes: int) -> str:
    if num_bytes < 1024:
        return f"{num_bytes} B"
    if num_bytes < 1024 * 1024:
        return f"{num_bytes / 1024:.1f} KB"
    if num_bytes < 1024 * 1024 * 1024:
        return f"{num_bytes / (1024 * 1024):.2f} MB"
    return f"{num_bytes / (1024 * 1024 * 1024):.2f} GB"


def _fmt_eta(seconds: float) -> str:
    if seconds <= 0 or seconds > 86400 * 7:
        return "Calculating..."
    sec = int(seconds)
    if sec < 60:
        return f"About {sec} seconds"
    mins, rem = divmod(sec, 60)
    if mins < 60:
        return f"About {mins} min {rem} sec"
    hrs, mins = divmod(mins, 60)
    return f"About {hrs} hr {mins} min"


class SpeedGraphWidget(QWidget):
    """Windows 11 File Explorer-style left-to-right speed & progress graph."""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setFixedHeight(108)
        self._points: list[tuple[float, float]] = []
        self._progress_ratio: float = 0.0
        self._speed_text: str = "Speed: 0.00 MB/s"

    def push_sample(self, speed_mbps: float, progress_ratio: float) -> None:
        ratio = min(max(progress_ratio, 0.0), 1.0)
        spd = max(0.0, speed_mbps)
        if not self._points:
            self._points.append((0.0, spd))
        if ratio >= self._points[-1][0]:
            self._points.append((ratio, spd))
        # Downsample only if extremely long (> 2000 points), preserving full 0..1 span
        if len(self._points) > 2000:
            self._points = self._points[::2]
        self._progress_ratio = ratio
        self._speed_text = f"Speed: {spd:.2f} MB/s"
        self.update()

    def reset(self) -> None:
        self._points = []
        self._progress_ratio = 0.0
        self._speed_text = "Speed: 0.00 MB/s"
        self.update()

    def paintEvent(self, event) -> None:  # type: ignore[override]
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w = self.width()
        h = self.height()

        # Dark Explorer graph background
        p.fillRect(0, 0, w, h, QColor(28, 28, 28))

        # Translucent blue progress wash from 0 to progress_ratio
        prog_x = int(w * self._progress_ratio)
        if prog_x > 0:
            p.fillRect(0, 0, prog_x, h, QColor(96, 205, 255, 42))

        # Subtle grid lines (10 columns, 4 rows)
        p.setPen(QPen(QColor(52, 52, 56), 1))
        for col in range(1, 10):
            x = int(w * col / 10)
            p.drawLine(x, 0, x, h)
        for row in range(1, 4):
            y = int(h * row / 4)
            p.drawLine(0, y, w, y)

        # Baseline near bottom
        base_y = h - 12
        # Filled speed curve up to prog_x
        if len(self._points) >= 2 and prog_x > 1:
            max_spd = max((pt[1] for pt in self._points), default=1.0)
            max_val = max(max_spd, 0.5) * 1.35

            fill_path = QPainterPath()
            fill_path.moveTo(1, base_y)
            last_x = 1.0
            for ratio, spd in self._points:
                x = max(1.0, min(float(w - 1), ratio * (w - 2) + 1))
                y = base_y - ((spd / max_val) * (base_y - 10))
                fill_path.lineTo(x, y)
                last_x = x
            fill_path.lineTo(last_x, base_y)
            fill_path.closeSubpath()

            p.fillPath(fill_path, QColor(96, 205, 255, 215))

        # White horizontal baseline & speed text (matching Windows 11 Explorer)
        p.setPen(QPen(QColor(235, 235, 235), 1))
        p.drawLine(0, base_y, w, base_y)
        p.drawText(
            w - 155,
            base_y - 22,
            147,
            20,
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
            self._speed_text,
        )

        # Outer border
        p.setPen(QPen(QColor(72, 72, 76), 1))
        p.drawRect(0, 0, w - 1, h - 1)


class UploadProgressDialog(QDialog):
    """Single unified batch progress window matching Windows 11 File Explorer."""

    progress_signal = Signal(str, str, int, int, str)

    def __init__(self, parent=None, on_cancel=None) -> None:
        super().__init__(parent)
        self._on_cancel = on_cancel
        self._batch: dict[str, dict] = {}
        self._active_id: str | None = None
        self._batch_start: float = time.monotonic()
        self._last_sample_time: float = 0.0
        self._last_sample_bytes: int = 0
        self._smoothed_mbps: float = 0.0
        self._is_download: bool = False
        self._details_open: bool = True
        self._hide_timer = QTimer(self)
        self._hide_timer.setSingleShot(True)
        self._hide_timer.timeout.connect(self._finish_batch)

        self.setWindowTitle("0% complete")
        self.setFixedWidth(480)
        self.setWindowFlags(
            Qt.WindowType.Window
            | Qt.WindowType.WindowTitleHint
            | Qt.WindowType.WindowMinimizeButtonHint
            | Qt.WindowType.WindowStaysOnTopHint
        )
        self.setStyleSheet(
            "QDialog { background-color: #202020; color: #f3f3f3; font-family: 'Segoe UI'; }"
            "QLabel { color: #e6e6e6; background: transparent; }"
        )

        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 14, 20, 14)
        layout.setSpacing(8)

        self.header_lbl = QLabel("Uploading 1 item to <span style='color:#60cdff;'>Telegram Drive (T:)</span>")
        self.header_lbl.setTextFormat(Qt.TextFormat.RichText)
        self.header_lbl.setStyleSheet("font-size: 13px;")
        layout.addWidget(self.header_lbl)

        top_row = QHBoxLayout()
        self.pct_lbl = QLabel("0% complete")
        self.pct_lbl.setStyleSheet("font-size: 20px; font-weight: 400; color: #ffffff;")
        self.cancel_btn = QPushButton("✕")
        self.cancel_btn.setToolTip("Cancel transfer")
        self.cancel_btn.setFixedSize(28, 28)
        self.cancel_btn.setStyleSheet(
            "QPushButton { background: transparent; color: #cccccc; border: none; font-size: 14px; border-radius: 4px; }"
            "QPushButton:hover { background: #383838; color: #ffffff; }"
        )
        self.cancel_btn.clicked.connect(self._handle_cancel)
        top_row.addWidget(self.pct_lbl, 1)
        top_row.addWidget(self.cancel_btn)
        layout.addLayout(top_row)

        # Compact bar shown only when details are collapsed
        self.bar = QProgressBar()
        self.bar.setRange(0, 100)
        self.bar.setValue(0)
        self.bar.setTextVisible(False)
        self.bar.setStyleSheet(
            "QProgressBar { border: 1px solid #3c3c3c; border-radius: 3px; height: 10px; background: #1c1c1c; }"
            "QProgressBar::chunk { background-color: #60cdff; border-radius: 2px; }"
        )
        self.bar.setVisible(False)
        layout.addWidget(self.bar)

        self.graph = SpeedGraphWidget(self)
        layout.addWidget(self.graph)

        self.file_lbl = QLabel("Name: —")
        self.eta_lbl = QLabel("Time remaining: Calculating...")
        self.items_lbl = QLabel("Items remaining: 0")
        for lbl in (self.file_lbl, self.eta_lbl, self.items_lbl):
            lbl.setStyleSheet("font-size: 12px; color: #d8d8d8;")
            layout.addWidget(lbl)

        self.toggle_btn = QPushButton("⌃  Fewer details")
        self.toggle_btn.setStyleSheet(
            "QPushButton { background: transparent; color: #e0e0e0; border: none; text-align: left; padding: 4px 2px; font-size: 12px; }"
            "QPushButton:hover { color: #ffffff; }"
        )
        self.toggle_btn.setFixedWidth(130)
        self.toggle_btn.clicked.connect(self._toggle_details)
        layout.addWidget(self.toggle_btn, alignment=Qt.AlignmentFlag.AlignLeft)

        self.progress_signal.connect(self._apply_progress)
        self.adjustSize()

    def notify_progress(
        self, op_id: str, file_name: str, sent: int, total: int, status: str
    ) -> None:
        """Safe to call from any background worker thread."""
        self.progress_signal.emit(op_id, file_name, int(sent), int(total), status)

    def _toggle_details(self) -> None:
        self._details_open = not self._details_open
        self.graph.setVisible(self._details_open)
        self.bar.setVisible(not self._details_open)
        self.file_lbl.setVisible(self._details_open)
        self.eta_lbl.setVisible(self._details_open)
        self.items_lbl.setVisible(self._details_open)
        self.toggle_btn.setText("⌃  Fewer details" if self._details_open else "⌄  More details")
        self.adjustSize()

    def _handle_cancel(self) -> None:
        if self._on_cancel:
            for op_id, info in list(self._batch.items()):
                if info["status"] in ("queued", "uploading", "downloading", "committing"):
                    self._on_cancel(op_id)
        self._batch.clear()
        self.hide()

    def _finish_batch(self) -> None:
        self._batch.clear()
        self._active_id = None
        self.graph.reset()
        self.hide()

    def _apply_progress(
        self, op_id: str, file_name: str, sent: int, total: int, status: str
    ) -> None:
        self._hide_timer.stop()

        if not self._batch:
            self._batch_start = time.monotonic()
            self._last_sample_time = self._batch_start
            self._last_sample_bytes = 0
            self._smoothed_mbps = 0.0
            self._is_download = status == "downloading"
            self.graph.reset()

        if status == "downloading":
            self._is_download = True

        prev = self._batch.get(op_id, {"name": file_name, "done": 0, "total": total, "status": status})
        effective_total = max(total, prev.get("total", 0), sent)
        if status == "completed":
            done_bytes = effective_total
        elif status in ("cancelled", "failed"):
            done_bytes = prev.get("done", 0)
        else:
            done_bytes = max(sent, prev.get("done", 0))

        self._batch[op_id] = {
            "name": file_name,
            "done": done_bytes,
            "total": effective_total,
            "status": status,
        }
        if status in ("uploading", "downloading", "committing"):
            self._active_id = op_id

        active_statuses = ("queued", "uploading", "downloading", "committing")
        remaining_items = [v for v in self._batch.values() if v["status"] in active_statuses]
        total_items = len(self._batch)
        batch_total_bytes = sum(v["total"] for v in self._batch.values())
        batch_done_bytes = sum(v["done"] for v in self._batch.values())
        remaining_bytes = max(0, batch_total_bytes - batch_done_bytes)

        ratio = (batch_done_bytes / batch_total_bytes) if batch_total_bytes > 0 else 0.0
        pct = min(max(int(ratio * 100), 0), 100)

        now = time.monotonic()
        dt = now - self._last_sample_time
        if dt >= 0.2:
            delta_bytes = max(0, batch_done_bytes - self._last_sample_bytes)
            inst_mbps = (delta_bytes / (1024 * 1024)) / dt
            self._smoothed_mbps = (
                inst_mbps if self._smoothed_mbps == 0 else (0.65 * self._smoothed_mbps + 0.35 * inst_mbps)
            )
            self._last_sample_time = now
            self._last_sample_bytes = batch_done_bytes
            self.graph.push_sample(self._smoothed_mbps, ratio)

        if not remaining_items:
            verb = "Downloaded" if self._is_download else "Uploaded"
            item_word = "item" if total_items == 1 else "items"
            self.setWindowTitle("100% complete")
            self.header_lbl.setText(f"{verb} {total_items} {item_word} — <span style='color:#60cdff;'>Telegram Drive (T:)</span>")
            self.pct_lbl.setText("100% complete")
            self.bar.setValue(100)
            self.graph.push_sample(self._smoothed_mbps, 1.0)
            self.eta_lbl.setText("Time remaining: Done")
            self.items_lbl.setText(f"Items remaining: 0 ({_fmt_size(batch_total_bytes)})")
            self._hide_timer.start(900)
            return

        shown_pct = min(pct, 99)
        verb = "Downloading" if self._is_download else "Uploading"
        prep = "from" if self._is_download else "to"
        item_word = "item" if total_items == 1 else "items"
        self.setWindowTitle(f"{shown_pct}% complete")
        self.header_lbl.setText(
            f"{verb} {total_items} {item_word} {prep} <span style='color:#60cdff;'>Telegram Drive (T:)</span>"
        )
        self.pct_lbl.setText(f"{shown_pct}% complete")
        self.bar.setValue(shown_pct)

        cur = self._batch.get(self._active_id or op_id, self._batch[op_id])
        self.file_lbl.setText(f"Name: {cur['name']}")

        eta_sec = (
            (remaining_bytes / (1024 * 1024)) / self._smoothed_mbps
            if self._smoothed_mbps > 0.01
            else -1
        )
        self.eta_lbl.setText(f"Time remaining: {_fmt_eta(eta_sec)}")
        self.items_lbl.setText(
            f"Items remaining: {len(remaining_items)} ({_fmt_size(remaining_bytes)})"
        )

        if not self.isVisible():
            self.show()
            self.raise_()
