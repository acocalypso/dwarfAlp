import logging
import types
from datetime import datetime

import pytest

from dwarf_alpaca import __version__
from dwarf_alpaca.cli import _preflight_session, _VersionedLogHandler, start_command
from dwarf_alpaca.config.settings import Settings


def test_version_header_is_written_to_initial_and_rotated_log(tmp_path):
    log_path = tmp_path / "start.log"
    handler = _VersionedLogHandler(log_path, maxBytes=300, backupCount=1, encoding="utf-8")
    try:
        for _ in range(2):
            handler.handle(logging.LogRecord("test", logging.INFO, "", 0, "x" * 100, (), None))
    finally:
        handler.close()

    for path in (log_path, tmp_path / "start.log.1"):
        lines = path.read_text(encoding="utf-8").splitlines()
        assert len(lines) == 5
        assert lines[0] == f"dwarfAlp version {__version__}"
        assert lines[1].startswith("Session date: ")
        session_date = datetime.fromisoformat(lines[1].removeprefix("Session date: "))
        assert session_date.utcoffset() is not None
        assert lines[2].split() == ["TIME", "LEVEL", "COMPONENT", "MESSAGE"]
        assert lines[3] == "-" * 78
        assert lines[4] == "x" * 100


class DummyStateStore:
    def __init__(self, sta_ip: str | None = None, mode: str = "unknown") -> None:
        self._sta_ip = sta_ip
        self._mode = mode

    def load(self) -> types.SimpleNamespace:
        return types.SimpleNamespace(sta_ip=self._sta_ip, mode=self._mode)


@pytest.mark.asyncio
async def test_start_command_uses_guide_when_no_ssid(monkeypatch):
    called = {
        "guide": False,
        "server": False,
    }

    async def fake_provision_guide_command(**kwargs):
        called["guide"] = True

    async def fake_run_server(settings):
        called["server"] = True

    def fake_state_store(_):
        return DummyStateStore(sta_ip="10.0.0.5", mode="sta")

    # make sure direct provisioning isn't invoked accidentally
    async def fail_provision_command(**kwargs):  # pragma: no cover - defensive
        raise AssertionError("provision_command should not be called without an SSID")

    monkeypatch.setattr("dwarf_alpaca.cli.provision_guide_command", fake_provision_guide_command)
    monkeypatch.setattr("dwarf_alpaca.cli.provision_command", fail_provision_command)
    monkeypatch.setattr("dwarf_alpaca.cli.create_state_store", fake_state_store)
    monkeypatch.setattr("dwarf_alpaca.cli.run_server", fake_run_server)

    settings = Settings(force_simulation=True)

    await start_command(
        settings=settings,
        ssid=None,
        password=None,
        adapter=None,
        ble_password=None,
        device_address=None,
        skip_provision=False,
        timeout=1.0,
        interval=0.1,
        ws_client_id=None,
    )

    assert called["guide"] is True
    assert called["server"] is True
    assert settings.dwarf_ap_ip == "10.0.0.5"


@pytest.mark.asyncio
async def test_start_command_skips_guide_when_provision_disabled(monkeypatch):
    called = {
        "guide": False,
        "server": False,
    }

    async def fake_provision_guide_command(**kwargs):  # pragma: no cover - defensive
        called["guide"] = True

    async def fake_run_server(settings):
        called["server"] = True

    def fake_state_store(_):
        return DummyStateStore(sta_ip="10.0.0.8", mode="sta")

    monkeypatch.setattr("dwarf_alpaca.cli.provision_guide_command", fake_provision_guide_command)
    monkeypatch.setattr("dwarf_alpaca.cli.create_state_store", fake_state_store)
    monkeypatch.setattr("dwarf_alpaca.cli.run_server", fake_run_server)

    settings = Settings(force_simulation=True)

    await start_command(
        settings=settings,
        ssid=None,
        password=None,
        adapter=None,
        ble_password=None,
        device_address=None,
        skip_provision=True,
        timeout=1.0,
        interval=0.1,
        ws_client_id=None,
    )

    assert called["guide"] is False
    assert called["server"] is True
    assert settings.dwarf_ap_ip == "10.0.0.8"


@pytest.mark.asyncio
async def test_preflight_connects_without_calibration(monkeypatch):
    class DummySession:
        def __init__(self) -> None:
            self.acquire_calls = 0
            self.release_calls = 0
            self.calibration_calls = 0
            self.wait_calls = 0
            self.has_master_lock = True

        async def acquire(self, device: str) -> None:  # pragma: no cover - simple stub
            self.acquire_calls += 1

        async def release(self, device: str) -> None:  # pragma: no cover - simple stub
            self.release_calls += 1

        async def ensure_calibration(self) -> None:
            self.calibration_calls += 1

        async def _wait_for_calibration_ready(self) -> None:
            self.wait_calls += 1

    dummy_session = DummySession()

    async def fake_get_session():  # pragma: no cover - simple stub
        return dummy_session

    def fake_configure_session(settings):  # pragma: no cover - simple stub
        return None

    shutdown_calls = 0

    async def fake_shutdown_session():
        nonlocal shutdown_calls
        shutdown_calls += 1

    monkeypatch.setattr("dwarf_alpaca.cli.get_session", fake_get_session)
    monkeypatch.setattr("dwarf_alpaca.cli.configure_session", fake_configure_session)
    monkeypatch.setattr("dwarf_alpaca.cli.shutdown_session", fake_shutdown_session)

    settings = Settings(force_simulation=False)

    await _preflight_session(settings, timeout=0.1, interval=0.01)

    assert dummy_session.acquire_calls == 1
    assert dummy_session.release_calls == 1
    assert dummy_session.calibration_calls == 0
    assert dummy_session.wait_calls == 0
    assert shutdown_calls == 1
