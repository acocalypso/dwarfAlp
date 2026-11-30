"""Control Center tab: Draco on-device guiding status timeline.

The Draco guides by itself; its firmware reports only a guiding *status*
(guiding, star lost, dithering, ...), not RA/Dec errors. This tab polls
``GET /dwarf/v1/draco/guiding`` on the running server and draws the status
history as one lane per state, with totals for guiding time, lost stars and
dithers.
"""

from __future__ import annotations

import threading
import time
from typing import Any, Optional

import httpx
from PySide6.QtCore import QObject, QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import (
    QComboBox,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

POLL_INTERVAL_MS = 2000

# Lane order (top to bottom) and colours per status code.
LANES: tuple[tuple[int, str, str], ...] = (
    (1, "Guiding", "#2e7d32"),
    (4, "Dithering", "#1565c0"),
    (0, "Selecting star", "#00838f"),
    (2, "Protecting", "#b26a00"),
    (3, "Star lost", "#b00020"),
    (5, "Guide dark", "#6a1b9a"),
    (7, "Paused", "#757575"),
    (6, "Idle", "#9e9e9e"),
)
_LANE_INDEX = {status: index for index, (status, _, _) in enumerate(LANES)}
_COLORS = {status: color for status, _, color in LANES}

WINDOWS: tuple[tuple[str, Optional[float]], ...] = (
    ("Last 15 minutes", 15 * 60.0),
    ("Last hour", 3600.0),
    ("Last 4 hours", 4 * 3600.0),
    ("Whole session", None),
)


def format_duration(seconds: Optional[float]) -> str:
    if seconds is None:
        return "–"
    seconds = max(0, int(round(seconds)))
    hours, rest = divmod(seconds, 3600)
    minutes, secs = divmod(rest, 60)
    if hours:
        return f"{hours} h {minutes:02d} min"
    if minutes:
        return f"{minutes} min {secs:02d} s"
    return f"{secs} s"


def timeline_segments(
    events: list[dict[str, Any]], start: float, end: float
) -> list[tuple[int, float, float]]:
    """Status segments ``(status, t0, t1)`` clipped to ``start..end``."""

    segments: list[tuple[int, float, float]] = []
    for index, event in enumerate(events):
        t0 = float(event["time"])
        t1 = float(events[index + 1]["time"]) if index + 1 < len(events) else end
        t0, t1 = max(t0, start), min(t1, end)
        if t1 > t0:
            segments.append((int(event["status"]), t0, t1))
    return segments


class GuideTimelineWidget(QWidget):
    """One horizontal lane per guiding status; time runs left to right."""

    LANE_HEIGHT = 20
    LABEL_WIDTH = 118
    AXIS_HEIGHT = 22

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._events: list[dict[str, Any]] = []
        self._now = time.time()
        self._window: Optional[float] = 15 * 60.0
        self.setMinimumHeight(self.LANE_HEIGHT * len(LANES) + self.AXIS_HEIGHT + 8)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)

    def set_window(self, seconds: Optional[float]) -> None:
        self._window = seconds
        self.update()

    def set_events(self, events: list[dict[str, Any]], now: float) -> None:
        self._events = list(events)
        self._now = float(now)
        self.update()

    def _range(self) -> tuple[float, float]:
        end = self._now
        if self._window is not None:
            return end - self._window, end
        start = float(self._events[0]["time"]) if self._events else end - 60.0
        return start, max(end, start + 60.0)

    def paintEvent(self, event) -> None:  # noqa: N802 - Qt API
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing, False)
        palette = self.palette()
        text_color = palette.color(palette.ColorRole.WindowText)
        grid = QColor(text_color)
        grid.setAlpha(40)
        left = self.LABEL_WIDTH
        right = self.width() - 8
        top = 4
        width = max(1, right - left)
        start, end = self._range()
        span = max(1.0, end - start)

        def x_of(t: float) -> float:
            return left + (t - start) / span * width

        small = QFont(self.font())
        small.setPointSizeF(max(7.0, small.pointSizeF() * 0.9))
        painter.setFont(small)
        for index, (_, label, color) in enumerate(LANES):
            y = top + index * self.LANE_HEIGHT
            painter.setPen(QPen(grid))
            painter.drawLine(QPointF(left, y + self.LANE_HEIGHT), QPointF(right, y + self.LANE_HEIGHT))
            painter.setPen(QColor(color))
            painter.drawText(
                QRectF(0, y, left - 6, self.LANE_HEIGHT),
                Qt.AlignRight | Qt.AlignVCenter,
                label,
            )

        for status, t0, t1 in timeline_segments(self._events, start, end):
            lane = _LANE_INDEX.get(status)
            if lane is None:
                continue
            y = top + lane * self.LANE_HEIGHT + 3
            x0, x1 = x_of(t0), x_of(t1)
            painter.fillRect(
                QRectF(x0, y, max(2.0, x1 - x0), self.LANE_HEIGHT - 6), QColor(_COLORS[status])
            )

        axis_y = top + len(LANES) * self.LANE_HEIGHT
        painter.setPen(QPen(text_color))
        painter.drawLine(QPointF(left, axis_y), QPointF(right, axis_y))
        step = _tick_step(span)
        first = (int(start // step) + 1) * step
        tick = float(first)
        while tick <= end:
            x = x_of(tick)
            painter.setPen(QPen(grid))
            painter.drawLine(QPointF(x, top), QPointF(x, axis_y))
            painter.setPen(QPen(text_color))
            painter.drawText(
                QRectF(x - 40, axis_y + 2, 80, self.AXIS_HEIGHT - 4),
                Qt.AlignHCenter | Qt.AlignTop,
                time.strftime("%H:%M", time.localtime(tick)),
            )
            tick += step
        if not self._events:
            painter.setPen(QPen(text_color))
            painter.drawText(
                QRectF(left, top, width, len(LANES) * self.LANE_HEIGHT),
                Qt.AlignCenter,
                "No guiding status reported yet",
            )
        painter.end()


def _tick_step(span: float) -> float:
    for step in (60, 120, 300, 600, 900, 1800, 3600, 7200, 14400):
        if span / step <= 8:
            return float(step)
    return 28800.0


class _Poller(QObject):
    """Fetches the guiding snapshot off the GUI thread."""

    result = Signal(object)

    def __init__(self) -> None:
        super().__init__()
        self._busy = threading.Lock()

    def fetch(self, url: str, *, reset: bool = False) -> None:
        if not self._busy.acquire(blocking=False):
            return
        threading.Thread(target=self._run, args=(url, reset), daemon=True).start()

    def _run(self, url: str, reset: bool) -> None:
        try:
            with httpx.Client(timeout=3.0) as client:
                response = client.post(f"{url}/reset") if reset else client.get(url)
            if response.status_code == 404:
                payload: Any = {"unavailable": "The running server is not set up for a Draco."}
            else:
                response.raise_for_status()
                payload = response.json()
        except Exception as exc:  # pragma: no cover - network dependent
            payload = {"unavailable": f"Server not reachable ({type(exc).__name__})"}
        finally:
            self._busy.release()
        self.result.emit(payload)


class DracoGuidingWidget(QWidget):
    """Guiding status, totals and timeline for a Draco."""

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._url: Optional[str] = None
        self._poller = _Poller()
        self._poller.result.connect(self.apply_snapshot)
        self._timer = QTimer(self)
        self._timer.setInterval(POLL_INTERVAL_MS)
        self._timer.timeout.connect(self._poll)

        self.status_label = QLabel()
        status_font = QFont(self.status_label.font())
        status_font.setPointSizeF(status_font.pointSizeF() * 1.4)
        status_font.setBold(True)
        self.status_label.setFont(status_font)
        self.since_label = QLabel()

        self.guiding_label = QLabel("–")
        self.star_lost_label = QLabel("–")
        self.dither_label = QLabel("–")
        self.tracked_label = QLabel("–")
        totals = QGroupBox("Since the history started")
        form = QFormLayout(totals)
        form.addRow("Guiding", self.guiding_label)
        form.addRow("Star lost", self.star_lost_label)
        form.addRow("Dithers", self.dither_label)
        form.addRow("Status reported for", self.tracked_label)

        self.window_combo = QComboBox()
        for label, seconds in WINDOWS:
            self.window_combo.addItem(label, seconds)
        self.window_combo.currentIndexChanged.connect(self._window_changed)
        self.clear_button = QPushButton("Clear history")
        self.clear_button.clicked.connect(self._clear)
        controls = QHBoxLayout()
        controls.addWidget(QLabel("Show"))
        controls.addWidget(self.window_combo)
        controls.addStretch(1)
        controls.addWidget(self.clear_button)

        self.timeline = GuideTimelineWidget()
        self.note_label = QLabel(
            "The Draco guides by itself with its guide camera. Its firmware reports the"
            " guiding status only, no RA/Dec error, so there is no PHD2-style error graph."
            " In NINA choose “No Guider”."
        )
        self.note_label.setWordWrap(True)
        note_font = QFont(self.note_label.font())
        note_font.setItalic(True)
        self.note_label.setFont(note_font)

        header = QVBoxLayout()
        header.addWidget(QLabel("Current guiding status"))
        header.addWidget(self.status_label)
        header.addWidget(self.since_label)
        header.addStretch(1)
        top = QHBoxLayout()
        top.addLayout(header, 1)
        top.addWidget(totals)

        layout = QVBoxLayout(self)
        layout.addLayout(top)
        layout.addLayout(controls)
        layout.addWidget(self.timeline)
        layout.addWidget(self.note_label)
        layout.addStretch(1)
        self.set_endpoint(None)

    # ----------------------------------------------------------- endpoint
    def set_endpoint(self, base_url: Optional[str]) -> None:
        """Start polling ``base_url`` (server root) or stop when None."""

        self._url = f"{base_url.rstrip('/')}/dwarf/v1/draco/guiding" if base_url else None
        self.clear_button.setEnabled(self._url is not None)
        if self._url is None:
            self._timer.stop()
            self._show_unavailable("Start the server with a Draco model to see guiding.")
            return
        self._timer.start()
        self._poll()

    def _poll(self) -> None:
        if self._url is not None:
            self._poller.fetch(self._url)

    def _clear(self) -> None:
        if self._url is not None:
            self._poller.fetch(self._url, reset=True)

    def _window_changed(self) -> None:
        self.timeline.set_window(self.window_combo.currentData())

    # ------------------------------------------------------------ display
    def _show_unavailable(self, message: str) -> None:
        self.status_label.setText("Not available")
        self.status_label.setStyleSheet("")
        self.since_label.setText(message)
        for label in (self.guiding_label, self.star_lost_label, self.dither_label, self.tracked_label):
            label.setText("–")
        self.timeline.set_events([], time.time())

    def apply_snapshot(self, snapshot: dict[str, Any]) -> None:
        if not isinstance(snapshot, dict) or "unavailable" in snapshot:
            message = snapshot.get("unavailable") if isinstance(snapshot, dict) else None
            self._show_unavailable(str(message or "No data"))
            return
        now = float(snapshot.get("now") or time.time())
        status = snapshot.get("status")
        name = snapshot.get("status_name") or "Not reported"
        color = _COLORS.get(status) if status is not None else None
        self.status_label.setText(str(name))
        self.status_label.setStyleSheet(f"QLabel {{ color: {color}; }}" if color else "")
        since = snapshot.get("since")
        if since:
            self.since_label.setText(
                f"since {time.strftime('%H:%M:%S', time.localtime(float(since)))}"
                f" ({format_duration(now - float(since))})"
            )
        else:
            self.since_label.setText(
                "The Draco reports guiding while it captures in its astro workflow."
            )
        fraction = snapshot.get("guiding_fraction")
        guiding_text = format_duration(snapshot.get("guiding_seconds"))
        if fraction is not None:
            guiding_text += f" ({fraction * 100:.0f} %)"
        self.guiding_label.setText(guiding_text)
        self.star_lost_label.setText(str(snapshot.get("star_lost_count", 0)))
        self.dither_label.setText(str(snapshot.get("dither_count", 0)))
        self.tracked_label.setText(format_duration(snapshot.get("tracked_seconds")))
        self.timeline.set_events(list(snapshot.get("events") or []), now)
