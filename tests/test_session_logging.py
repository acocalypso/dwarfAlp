import json
import logging

from dwarf_alpaca.session_logging import DiagnosticFormatter, SessionFilter, SessionFormatter


def record(event, level=logging.INFO, **fields):
    return logging.LogRecord("dwarf_alpaca.dwarf.session", level, __file__, 1,
                             json.dumps({"event": event, **fields}), (), None)


def test_readable_exposure():
    item = record("alpaca.camera.start_exposure_request", resolved_duration=30.0,
                  resolved_light=True, frame_count=1, headers=[["host", "example"]])
    output = SessionFormatter().format(item)
    assert "CAMERA" in output and "Exposure requested" in output
    assert "resolved_duration=30" in output
    assert "headers" not in output
    assert "\x1b" not in output
    assert json.loads(DiagnosticFormatter().format(item))["headers"] == [["host", "example"]]


def test_protocol_filter_preserves_warnings():
    assert not SessionFilter().filter(record("dwarf.ws.command.send"))
    assert not SessionFilter().filter(record("dwarf.camera.capture.trace.packet"))
    assert SessionFilter().filter(record("dwarf.ws.command.response", logging.WARNING))


def test_diagnostics_plain_logging():
    item = logging.LogRecord("example", logging.INFO, __file__, 1, "attempt=%s", (1,), None)
    assert json.loads(DiagnosticFormatter().format(item))["event"] == "attempt=1"


def test_multiline_fields_are_escaped():
    output = SessionFormatter().format(record("server.starting", host="a\nb"))
    assert "a\\nb" in output
