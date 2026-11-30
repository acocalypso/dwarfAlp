"""Draco on-device guiding status history.

The Draco guides with its own guide camera inside the astro workflow; NINA never
sees guide frames. The firmware reports only a guiding *status*, no RA/Dec
error or RMS (DWARFLAB app 3.4.5, analysed 2026-11-30):

* notification 15312 ``CMD_NOTIFY_STATE_ASTRO_GUIDE`` with ``AstroGuideState``,
* the 16405 snapshot field 12 ``astro_state_info.astro_guide_state``.

This module keeps a bounded timeline of those status changes plus totals, so
the Control Center can draw a guiding timeline and count lost stars and
dithers. It has no I/O and no Qt dependency.
"""

from __future__ import annotations

import time
from collections import deque
from dataclasses import dataclass
from typing import Any

SELECTING, GUIDING, PROTECTING, STAR_LOST, DITHERING, CAPTURING_DARK, IDLE, PAUSED = range(8)

STATUS_NAMES: dict[int, str] = {
    SELECTING: "Selecting guide star",
    GUIDING: "Guiding",
    PROTECTING: "Protecting",
    STAR_LOST: "Star lost",
    DITHERING: "Dithering",
    CAPTURING_DARK: "Capturing guide dark",
    IDLE: "Idle",
    PAUSED: "Paused",
}

STATUS_KEYS: dict[int, str] = {
    SELECTING: "selecting",
    GUIDING: "guiding",
    PROTECTING: "protecting",
    STAR_LOST: "star_lost",
    DITHERING: "dithering",
    CAPTURING_DARK: "capturing_dark",
    IDLE: "idle",
    PAUSED: "paused",
}

DEFAULT_MAX_EVENTS = 5000


def status_name(status: int | None) -> str:
    if status is None:
        return "Not reported"
    return STATUS_NAMES.get(int(status), f"Unknown ({int(status)})")


@dataclass(frozen=True)
class GuideEvent:
    time: float
    status: int
    source: str


class GuideTracker:
    """Timeline of guiding status changes with per-status totals."""

    def __init__(self, *, max_events: int = DEFAULT_MAX_EVENTS) -> None:
        self._events: deque[GuideEvent] = deque(maxlen=max_events)
        self._started: float | None = None
        self._durations: dict[int, float] = {}
        self._entries: dict[int, int] = {}
        self._last_update: float | None = None

    @property
    def current(self) -> int | None:
        return self._events[-1].status if self._events else None

    def update(self, status: int, *, source: str, now: float | None = None) -> bool:
        """Record a reported status. Returns True when it changed."""

        now = time.time() if now is None else float(now)
        status = int(status)
        self._last_update = now
        if self._events and self._events[-1].status == status:
            return False
        if self._events:
            previous = self._events[-1]
            self._durations[previous.status] = self._durations.get(previous.status, 0.0) + max(
                0.0, now - previous.time
            )
        else:
            self._started = now
        self._entries[status] = self._entries.get(status, 0) + 1
        self._events.append(GuideEvent(now, status, source))
        return True

    def reset(self) -> None:
        current = self._events[-1] if self._events else None
        self._events.clear()
        self._durations.clear()
        self._entries.clear()
        self._started = None
        if current is not None:
            # Keep the present status so the timeline continues from now.
            self.update(current.status, source=current.source)

    def durations(self, now: float | None = None) -> dict[int, float]:
        now = time.time() if now is None else float(now)
        totals = dict(self._durations)
        if self._events:
            last = self._events[-1]
            totals[last.status] = totals.get(last.status, 0.0) + max(0.0, now - last.time)
        return totals

    def snapshot(self, now: float | None = None) -> dict[str, Any]:
        """JSON-ready view for the Control Center and other HTTP clients."""

        now = time.time() if now is None else float(now)
        current = self.current
        durations = self.durations(now)
        tracked = sum(durations.values())
        guiding = durations.get(GUIDING, 0.0)
        return {
            "now": now,
            "status": current,
            "status_key": STATUS_KEYS.get(current) if current is not None else None,
            "status_name": status_name(current),
            "since": self._events[-1].time if self._events else None,
            "started": self._started,
            "last_update": self._last_update,
            "star_lost_count": self._entries.get(STAR_LOST, 0),
            "dither_count": self._entries.get(DITHERING, 0),
            "guiding_seconds": guiding,
            "tracked_seconds": tracked,
            "guiding_fraction": (guiding / tracked) if tracked > 0 else None,
            "durations": {STATUS_KEYS.get(k, str(k)): v for k, v in sorted(durations.items())},
            "events": [
                {"time": e.time, "status": e.status, "source": e.source} for e in self._events
            ],
            "statuses": {str(k): STATUS_NAMES[k] for k in STATUS_NAMES},
            "error_data_available": False,
        }
