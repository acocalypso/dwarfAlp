"""Human-readable session logging and lossless JSON-lines diagnostics."""
from __future__ import annotations

import json
import logging
from datetime import datetime


def _event(record):
    message = record.getMessage()
    try:
        data = json.loads(message)
    except (ValueError, TypeError):
        data = None
    if isinstance(data, dict) and isinstance(data.get("event"), str):
        return data
    return {"event": message}


class SessionFilter(logging.Filter):
    """Hide routine protocol traffic, but never hide warnings or errors."""

    def filter(self, record):
        event = _event(record)["event"]
        return record.levelno >= logging.WARNING or not (
            event.startswith("dwarf.ws.command.")
            or event == "dwarf.camera.capture.trace.packet"
        )


class DiagnosticFormatter(logging.Formatter):
    def format(self, record):
        data = _event(record).copy()
        data["timestamp"] = datetime.fromtimestamp(record.created).astimezone().isoformat()
        data["level"] = record.levelname
        data["logger"] = record.name
        if record.exc_info:
            data["exception"] = self.formatException(record.exc_info)
        if record.stack_info:
            data["stack"] = record.stack_info
        return json.dumps(data, ensure_ascii=True, default=str)


class SessionFormatter(logging.Formatter):
    """Aligned columns with compact fields and optional terminal colors."""

    def __init__(self, color=False):
        super().__init__()
        self.color = color

    def format(self, record):
        data = _event(record)
        event = data["event"]
        parts = event.split(".")
        component = record.name.rsplit(".", 1)[-1].upper()
        if parts[0] == "cli":
            component = "SYSTEM"
        elif parts[0] in ("dwarf", "alpaca", "draco") and len(parts) > 2:
            component = {"system": "SYSTEM", "ws": "WS", "filterwheel": "FILTER"}.get(parts[1], parts[1].upper())
        elif component == "FILTERWHEEL":
            component = "FILTER"
        labels = {
            "server.starting": "Starting HTTP server",
            "discovery.advertising": "Advertising server",
            "discovery.started": "Discovery listening",
            "dwarf.camera.astro_capture_state": "Capture state",
            "alpaca.camera.start_exposure_request": "Exposure requested",
            "filterwheel.position_set": "Filter changed",
            "dwarf.system.v3_device_state_info": "Device state received",
        }
        message = labels.get(event, parts[-1].replace("_", " ").capitalize() if " " not in event else event)
        if event == "alpaca.camera.start_exposure_request":
            fields = {k: data[k] for k in ("resolved_duration", "resolved_light", "frame_count", "continue_without_dark", "client_host") if k in data}
        else:
            fields = {k: v for k, v in data.items() if k not in ("event", "timestamp", "level") and v is not None}
        def render(value):
            if isinstance(value, bool):
                return "yes" if value else "no"
            if isinstance(value, float):
                return f"{value:.3f}".rstrip("0").rstrip(".")
            if isinstance(value, (dict, list)):
                return json.dumps(value, ensure_ascii=True, default=str)
            return str(value)
        def clean(value):
            return value.replace("\\", "\\\\").replace("\n", "\\n").replace("\r", "\\r").replace("\x1b", "\\x1b")
        stamp = datetime.fromtimestamp(record.created).strftime("%H:%M:%S.%f")[:-3]
        level = record.levelname
        if self.color:
            color = {logging.DEBUG: 36, logging.INFO: 32, logging.WARNING: 33, logging.ERROR: 31, logging.CRITICAL: 35}.get(record.levelno, 37)
            level = f"\x1b[{color}m{level:<8}\x1b[0m"
        else:
            level = f"{level:<8}"
        prefix = f"{stamp}  {level}  {component:<12}  "
        indent = " " * 38
        lines = [prefix + clean(message)]
        if fields:
            entries = [f"{k}={clean(render(v))}" for k, v in fields.items()]
            if len(" | ".join(entries)) <= 78:
                lines[0] += " | " + " | ".join(entries)
            else:
                lines.extend(indent + "- " + entry for entry in entries)
        if record.exc_info:
            lines.append(self.formatException(record.exc_info))
        return "\n".join(lines)
