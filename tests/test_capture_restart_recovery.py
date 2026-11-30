"""Recovery when a new exposure follows the end of a continuous capture session.

Hardware (Draco SHO, 2026-11-30): after a session ended, the post-session GoLive
went unanswered and held the command lock for 5 s; the next exposure's
shooting-mode switch then got code -8 and the exposure failed silently until
NINA's own timeout.
"""

import asyncio

import pytest
from fastapi.testclient import TestClient

from dwarf_alpaca.config.settings import Settings
from dwarf_alpaca.dwarf import session as session_module
from dwarf_alpaca.dwarf.session import (
    CaptureConfigurationError,
    CapturePhase,
    DwarfSession,
    _ContinuousAstroSession,
    _OperationState,
    get_session,
)
from dwarf_alpaca.proto import protocol_pb2
from dwarf_alpaca.proto.task_center_pb2 import (
    ResEnterCamera,
    ResSwitchShootingMode,
    ResSwitchShootingTech,
)
from dwarf_alpaca.server import build_app

FOLDER = "/Astronomy/Draco_RAW_TELE_EXP_0.001_GAIN_0_2026-11-30-07-01-38-286"


def _ending_session(model: str) -> tuple[DwarfSession, list[str]]:
    session = DwarfSession(Settings(force_simulation=True, dwarf_device_model=model))
    session.simulation = False
    session._continuous = _ContinuousAstroSession(
        key=session._continuous_key(0.001, True),
        started_at=0.0,
        first_capture_id="c0",
        folder=FOLDER,
    )
    session._astro_capture_operation_state = _OperationState.RUNNING
    calls: list[str] = []

    async def fake_stop(*, strict: bool = False) -> None:
        calls.append("stop")

    async def fake_wait(*, timeout=None) -> None:
        calls.append("wait")

    async def fake_go_live() -> None:
        calls.append("go_live")

    async def fake_report(cont, *, wait_for_stop, after=None) -> None:
        if after is not None:
            await asyncio.wait({after})

    session._stop_astro_capture = fake_stop  # type: ignore[method-assign]
    session._wait_for_astro_capture_ready = fake_wait  # type: ignore[method-assign]
    session._astro_go_live = fake_go_live  # type: ignore[method-assign]
    session._report_frames_left_on_device = fake_report  # type: ignore[method-assign]
    session._schedule_astro_folder_cleanup = (  # type: ignore[method-assign]
        lambda folder, capture_id=None: None
    )
    return session, calls


@pytest.mark.asyncio
async def test_draco_skips_post_session_go_live() -> None:
    session, calls = _ending_session("dracosho")
    assert session.draco is not None

    await session._end_continuous_session(reason="settings_changed_or_not_running")
    await session._frames_left_task

    assert calls == ["stop"]
    assert session._background_go_live_task is None


@pytest.mark.asyncio
async def test_post_session_go_live_skipped_while_next_exposure_is_starting() -> None:
    session, calls = _ending_session("dwarf3")
    release = asyncio.Event()

    async def pending_start() -> None:
        await release.wait()

    session.camera_state.capture_task = asyncio.create_task(pending_start())
    try:
        await session._end_continuous_session(reason="settings_changed_or_not_running")
        await session._background_go_live_task
    finally:
        release.set()
        await session.camera_state.capture_task

    assert calls == ["stop", "wait"]


def _mode_switch_session(monkeypatch, codes: list[int]) -> tuple[DwarfSession, list[int]]:
    session = DwarfSession(Settings(force_simulation=True, dwarf_device_model="dracosho"))
    session.simulation = False
    remaining = list(codes)
    sent: list[int] = []

    async def fake_send_request(_module_id, command_id, _request, _response_cls, **_kwargs):
        sent.append(command_id)
        if command_id == 16402:
            code = remaining.pop(0) if remaining else protocol_pb2.OK
            mode = 2 if code == protocol_pb2.OK else 0
            return ResSwitchShootingMode(code=code, shooting_mode_id=mode)
        if command_id == 16404:
            return ResEnterCamera(code=protocol_pb2.OK, shooting_mode_id=8)
        return ResSwitchShootingTech(code=protocol_pb2.OK, shooting_tech_id=2)

    async def fake_send_and_check(*_args, **_kwargs):
        return None

    async def no_sleep(_delay):
        return None

    monkeypatch.setattr(session, "_send_request", fake_send_request)
    monkeypatch.setattr(session, "_send_and_check", fake_send_and_check)
    monkeypatch.setattr(session_module.asyncio, "sleep", no_sleep)
    return session, sent


@pytest.mark.asyncio
async def test_astro_mode_switch_retries_busy_code(monkeypatch) -> None:
    session, sent = _mode_switch_session(monkeypatch, [-8, -8])

    await session._enter_v3_astro_mode()

    assert sent.count(16402) == 3


@pytest.mark.asyncio
async def test_astro_mode_switch_gives_up_after_busy_attempts(monkeypatch) -> None:
    session, sent = _mode_switch_session(monkeypatch, [-8] * 10)

    with pytest.raises(CaptureConfigurationError, match=r"code -8"):
        await session._enter_v3_astro_mode()

    assert sent.count(16402) == session_module._V3_MODE_SWITCH_BUSY_ATTEMPTS


@pytest.mark.asyncio
async def test_astro_mode_switch_does_not_retry_other_errors(monkeypatch) -> None:
    session, sent = _mode_switch_session(monkeypatch, [-3])

    with pytest.raises(CaptureConfigurationError, match=r"code -3"):
        await session._enter_v3_astro_mode()

    assert sent.count(16402) == 1


def test_failed_exposure_reports_error_state_and_image_ready_error() -> None:
    client = TestClient(build_app(Settings(force_simulation=True, dwarf_device_model="dracosho")))
    assert client.put("/api/v1/camera/0/connected", data={"Connected": True}).json()["ErrorNumber"] == 0
    session = asyncio.run(get_session())
    state = session.camera_state
    state.capture_phase = CapturePhase.FAILED
    state.last_error = "deferred_start_failed: did not select astronomy mode (code -8, mode 0)"
    state.image = None

    assert client.get("/api/v1/camera/0/camerastate").json()["Value"] == 5
    body = client.get("/api/v1/camera/0/imageready").json()
    assert body["ErrorNumber"] == 0x500
    assert "code -8" in body["ErrorMessage"]

    assert client.put("/api/v1/camera/0/connected", data={"Connected": False}).json()["ErrorNumber"] == 0
    assert state.capture_phase == CapturePhase.IDLE
    assert client.put("/api/v1/camera/0/connected", data={"Connected": True}).json()["ErrorNumber"] == 0
    assert client.get("/api/v1/camera/0/camerastate").json()["Value"] == 0
    assert client.get("/api/v1/camera/0/imageready").json()["ErrorNumber"] == 0
