"""Draco on-device guiding status: tracker, protocol parsing, endpoint and GUI tab."""

import json

import pytest
from fastapi.testclient import TestClient
from PySide6.QtWidgets import QApplication

from dwarf_alpaca.config.settings import Settings
from dwarf_alpaca.dwarf import draco_guiding as dg
from dwarf_alpaca.dwarf.draco import CMD_NOTIFY_STATE_ASTRO_GUIDE, MODULE_NOTIFY
from dwarf_alpaca.dwarf.session import DwarfSession
from dwarf_alpaca.gui.activity import OK, WARN, ActivityTranslator
from dwarf_alpaca.gui.guiding import DracoGuidingWidget, format_duration, timeline_segments
from dwarf_alpaca.proto import notify_pb2, protocol_pb2, task_center_pb2
from dwarf_alpaca.server import build_app


def test_protocol_ids_match_app_3_4_5():
    assert protocol_pb2.DwarfCMD.CMD_NOTIFY_STATE_ASTRO_GUIDE == 15312
    assert notify_pb2.AstroGuideStatus.ASTRO_GUIDE_STATUS_STAR_LOST == 3
    response = task_center_pb2.ResGetDeviceStateInfo()
    response.astro_state_info.astro_guide_state.state = 1
    # Field 12 (astro_state_info) > field 1 (astro_guide_state) > field 1 (state).
    assert response.SerializeToString().hex() == "62040a020801"


def test_tracker_records_changes_durations_and_counts():
    tracker = dg.GuideTracker()
    assert tracker.update(dg.SELECTING, source="t", now=100.0)
    assert tracker.update(dg.GUIDING, source="t", now=110.0)
    assert not tracker.update(dg.GUIDING, source="t", now=150.0)  # repeat ignored
    tracker.update(dg.STAR_LOST, source="t", now=200.0)
    tracker.update(dg.GUIDING, source="t", now=230.0)
    tracker.update(dg.DITHERING, source="t", now=300.0)
    tracker.update(dg.GUIDING, source="t", now=310.0)
    snap = tracker.snapshot(now=400.0)
    assert snap["status"] == dg.GUIDING and snap["status_name"] == "Guiding"
    assert snap["since"] == 310.0
    assert snap["star_lost_count"] == 1 and snap["dither_count"] == 1
    assert snap["guiding_seconds"] == pytest.approx(90 + 70 + 90)
    assert snap["tracked_seconds"] == pytest.approx(300)
    assert snap["guiding_fraction"] == pytest.approx(250 / 300)
    assert [e["status"] for e in snap["events"]] == [0, 1, 3, 1, 4, 1]
    assert snap["error_data_available"] is False
    json.dumps(snap)


def test_tracker_reset_keeps_current_status():
    tracker = dg.GuideTracker()
    tracker.update(dg.STAR_LOST, source="t", now=1.0)
    tracker.update(dg.GUIDING, source="t", now=2.0)
    tracker.reset()
    snap = tracker.snapshot()
    assert snap["status"] == dg.GUIDING
    assert snap["star_lost_count"] == 0
    assert len(snap["events"]) == 1


def test_unknown_status_is_named():
    assert dg.status_name(None) == "Not reported"
    assert dg.status_name(42) == "Unknown (42)"


def _draco_session() -> DwarfSession:
    return DwarfSession(Settings(force_simulation=True, dwarf_device_model="dracosho"))


def test_notification_15312_updates_guide_status():
    session = _draco_session()
    raw = notify_pb2.AstroGuideState(state=dg.STAR_LOST).SerializeToString()
    assert session.draco.handle_notification(MODULE_NOTIFY, CMD_NOTIFY_STATE_ASTRO_GUIDE, raw)
    assert session.draco.guide.current == dg.STAR_LOST
    # proto3 drops state 0, an empty payload therefore means "selecting".
    session.draco.handle_notification(MODULE_NOTIFY, CMD_NOTIFY_STATE_ASTRO_GUIDE, b"")
    assert session.draco.guide.current == dg.SELECTING


def test_snapshot_16405_field_12_updates_guide_status():
    session = _draco_session()
    response = task_center_pb2.ResGetDeviceStateInfo(shooting_mode=2)
    parsed = session._apply_v3_device_state_info(response)
    assert session.draco.guide.current is None and "guide_status" not in parsed
    response.astro_state_info.astro_guide_state.state = dg.GUIDING
    parsed = session._apply_v3_device_state_info(response)
    assert session.draco.guide.current == dg.GUIDING
    assert parsed["guide_status"] == dg.GUIDING


def test_guiding_endpoint_only_on_draco():
    client = TestClient(build_app(Settings(force_simulation=True, dwarf_device_model="dracosho")))
    body = client.get("/dwarf/v1/draco/guiding").json()
    assert body["status"] is None and body["status_name"] == "Not reported"
    assert client.post("/dwarf/v1/draco/guiding/reset").status_code == 200
    other = TestClient(build_app(Settings(force_simulation=True, dwarf_device_model="dwarf3")))
    assert other.get("/dwarf/v1/draco/guiding").status_code == 404


def test_timeline_segments_are_clipped_to_window():
    events = [{"time": 0.0, "status": 0}, {"time": 50.0, "status": 1}, {"time": 80.0, "status": 3}]
    assert timeline_segments(events, 40.0, 100.0) == [(0, 40.0, 50.0), (1, 50.0, 80.0), (3, 80.0, 100.0)]
    assert timeline_segments(events, 60.0, 70.0) == [(1, 60.0, 70.0)]
    assert format_duration(3725) == "1 h 02 min" and format_duration(65) == "1 min 05 s"


def test_activity_reports_lost_and_recovered_star():
    translator = ActivityTranslator()

    def feed(**fields):
        return translator.feed(json.dumps({"event": "draco.guide.state", **fields}), 0.0)

    lost = feed(name="Star lost", previous="Guiding")
    assert [(e.kind, e.text) for e in lost] == [(WARN, "Draco guiding: guide star lost")]
    found = feed(name="Guiding", previous="Star lost")
    assert [(e.kind, e.text) for e in found] == [(OK, "Draco guiding: guide star found again")]
    assert feed(name="Dithering", previous="Guiding") == []


@pytest.fixture(scope="module")
def qapp():
    app = QApplication.instance() or QApplication([])
    yield app


def test_guiding_tab_renders_snapshot(qapp):
    tracker = dg.GuideTracker()
    tracker.update(dg.GUIDING, source="t", now=1000.0)
    tracker.update(dg.STAR_LOST, source="t", now=1600.0)
    widget = DracoGuidingWidget()
    widget.apply_snapshot(tracker.snapshot(now=1700.0))
    assert widget.status_label.text() == "Star lost"
    assert widget.star_lost_label.text() == "1"
    assert widget.guiding_label.text() == "10 min 00 s (86 %)"
    widget.resize(800, 400)
    widget.grab()  # paints the timeline
    widget.apply_snapshot({"unavailable": "Server not reachable"})
    assert widget.status_label.text() == "Not available"
