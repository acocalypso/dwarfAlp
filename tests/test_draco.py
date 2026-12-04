"""Draco Standard / SHO support: profiles, BLE identity, rotator, switch, cooler."""

import time

import pytest
from fastapi.testclient import TestClient

from dwarf_alpaca.config.settings import Settings, normalize_dwarf_device_model
from dwarf_alpaca.device_profile import bayer_offsets, build_device_list, get_device_profile
from dwarf_alpaca.devices import filterwheel, rotator, switch
from dwarf_alpaca.dwarf.ble_packets import model_from_service_uuids
from dwarf_alpaca.dwarf.ftp_client import ASTRO_RAW_DIR_PREFIXES, DwarfFtpClient
from dwarf_alpaca.dwarf.session import DwarfSession
from dwarf_alpaca.proto import notify_pb2, protocol_pb2
from dwarf_alpaca.server import build_app


def _value(response):
    return response.json().get("Value")


@pytest.fixture(autouse=True)
def _reset_device_state():
    rotator.state = rotator.RotatorState()
    switch.state = switch.SwitchState()
    yield
    rotator.state = rotator.RotatorState()
    switch.state = switch.SwitchState()


def _client(model: str = "dracosho") -> TestClient:
    return TestClient(build_app(Settings(force_simulation=True, dwarf_device_model=model)))


@pytest.mark.parametrize(
    ("label", "expected"),
    [
        ("Draco", "draco"),
        ("DWARF Draco", "draco"),
        ("draco_sho", "dracosho"),
        ("Draco SHO", "dracosho"),
        ("DWARF Draco SHO", "dracosho"),
    ],
)
def test_draco_model_names_normalize(label, expected):
    assert normalize_dwarf_device_model(label) == expected


def test_draco_editions_differ_only_in_filters():
    standard = get_device_profile("draco")
    sho = get_device_profile("dracosho")
    assert standard.filters.labels == ("Astro", "HO", "Dark")
    assert standard.filters.firmware_indices == (1, 2, 3)
    assert sho.filters.labels == ("Astro", "HO", "SO", "Dark")
    assert sho.filters.firmware_indices == (1, 2, 4, 3)
    for profile in (standard, sho):
        assert profile.is_draco
        assert profile.focal_length_mm == 340.0
        assert profile.aperture_mm == 90.0
        # Measured from a Draco 1.1.0.134 raw FITS.
        assert (profile.camera.resolution_x, profile.camera.resolution_y) == (4096, 3072)
        assert profile.camera.pixel_size_um == pytest.approx(2.394)
        assert profile.camera.bayer_pattern == "BGGR"
        assert bayer_offsets(profile) == (1, 1)
    assert standard.ws_client_id.upper().startswith("0000DAF6")
    assert sho.ws_client_id.upper().startswith("000DAF07")


def test_non_draco_profiles_keep_rggb_and_no_extra_devices():
    profile = get_device_profile("dwarf3")
    assert bayer_offsets(profile) == (0, 0)
    types = [device["DeviceType"] for device in build_device_list(profile)]
    assert "Rotator" not in types and "Switch" not in types


def test_draco_device_list_adds_rotator_and_switch():
    types = [device["DeviceType"] for device in build_device_list(get_device_profile("draco"))]
    assert types == ["Telescope", "Camera", "Focuser", "FilterWheel", "Rotator", "Switch"]


def test_draco_advertises_firmware_exposure_limits():
    with _client() as client:
        assert _value(client.get("/api/v1/camera/0/exposuremin")) == 0.0001
        assert _value(client.get("/api/v1/camera/0/exposuremax")) == 500.0


@pytest.mark.parametrize(
    ("uuid", "model"),
    [
        ("0000DAF3-0000-1000-8000-00805F9B34FB", "dwarf3"),
        ("0000DAF4-0000-1000-8000-00805F9B34FB", "dwarfmini"),
        ("0000DAF6-0000-1000-8000-00805F9B34FB", "draco"),
        ("000daf07-0000-1000-8000-00805f9b34fb", "dracosho"),
    ],
)
def test_ble_service_uuid_identifies_model(uuid, model):
    assert model_from_service_uuids(["0000180a-0000-1000-8000-00805f9b34fb", uuid]) == model


def test_ble_service_uuid_unknown_returns_none():
    assert model_from_service_uuids(["0000180a-0000-1000-8000-00805f9b34fb"]) is None


def test_draco_raw_folder_prefix_and_capture_timestamp():
    assert "Draco_RAW" in ASTRO_RAW_DIR_PREFIXES
    path = (
        "/Astronomy/Draco_RAW_TELE_EXP_0.001_GAIN_0_2026-11-29-14-33-03-084/"
        "0.001s0_Astro_20261129-143310852_21C.fits"
    )
    assert DwarfFtpClient._embedded_capture_timestamp(path) is not None


def test_draco_unfused_dcg_frames_are_skipped(monkeypatch):
    class _Ftp:
        def cwd(self, _):
            pass

        def nlst(self):
            return [
                "0.001s0_Astro_20261129-141800003_16C.fits",
                "0.001s0_Astro_20261129-141800003_16C_HCG.fits",
                "0.001s0_Astro_20261129-141800003_16C_LCG.fits",
                "stacked.fits",
            ]

    monkeypatch.setattr(DwarfFtpClient, "_with_connection", lambda self, operation: operation(_Ftp()))
    client = DwarfFtpClient("127.0.0.1")
    entries = client._list_astro_raw_fits_sync("/Astronomy/Draco_RAW_TELE_x")
    assert [entry.name for entry in entries] == ["0.001s0_Astro_20261129-141800003_16C.fits"]


def test_draco_filterwheel_names_follow_edition():
    for model, names in (
        ("draco", ["Astro", "HO", "Dark"]),
        ("dracosho", ["Astro", "HO", "SO", "Dark"]),
    ):
        filterwheel.state = type(filterwheel.state)()
        client = _client(model)
        assert client.put("/api/v1/filterwheel/0/connected", json={"Connected": True}).status_code == 200
        assert _value(client.get("/api/v1/filterwheel/0/names")) == names
        dark = names.index("Dark")
        try:
            response = client.put("/api/v1/filterwheel/0/position", data={"Position": dark})
            assert response.status_code == 200 and response.json()["ErrorNumber"] == 0
            assert _value(client.get("/api/v1/filterwheel/0/position")) == dark
        finally:
            client.put("/api/v1/filterwheel/0/position", data={"Position": 0})


def test_draco_switch_reports_and_sets_dew_heater_and_cooling():
    client = _client()
    assert client.get("/api/v1/switch/0/maxswitch").json()["Value"] == 3
    assert client.put("/api/v1/switch/0/connected", json={"Connected": True}).json()["ErrorNumber"] == 0
    names = [_value(client.get("/api/v1/switch/0/getswitchname", params={"Id": i})) for i in range(3)]
    assert names == ["Dew heater", "Sensor cooling", "Sensor temperature"]
    assert _value(client.get("/api/v1/switch/0/canwrite", params={"Id": 2})) is False

    resp = client.put("/api/v1/switch/0/setswitch", data={"Id": 0, "State": "true"})
    assert resp.json()["ErrorNumber"] == 0
    assert _value(client.get("/api/v1/switch/0/getswitch", params={"Id": 0})) is True
    resp = client.put("/api/v1/switch/0/setswitchvalue", data={"Id": 1, "Value": 1})
    assert resp.json()["ErrorNumber"] == 0
    assert _value(client.get("/api/v1/switch/0/getswitchvalue", params={"Id": 1})) == 1.0
    # CoolerOn on the camera mirrors the same firmware switch.
    assert _value(client.get("/api/v1/camera/0/cooleron")) is True
    client.put("/api/v1/camera/0/cooleron", data={"CoolerOn": "false"})
    assert _value(client.get("/api/v1/switch/0/getswitch", params={"Id": 1})) is False

    resp = client.put("/api/v1/switch/0/setswitch", data={"Id": 2, "State": "true"})
    assert resp.json()["ErrorNumber"] == 0x400
    resp = client.put("/api/v1/switch/0/setswitchvalue", data={"Id": 0, "Value": 0.5})
    assert resp.json()["ErrorNumber"] == 0x401


def test_draco_cooler_power_is_not_implemented():
    client = _client()
    assert client.get("/api/v1/camera/0/coolerpower").json()["ErrorNumber"] == 0x400


def _wait_until_stopped(client: TestClient) -> None:
    deadline = time.monotonic() + 5.0
    while time.monotonic() < deadline:
        if not _value(client.get("/api/v1/rotator/0/ismoving")):
            return
        time.sleep(0.05)
    raise AssertionError("rotator kept moving")


def test_draco_rotator_moves_syncs_and_rejects_unsafe_targets():
    client = _client()
    assert client.put("/api/v1/rotator/0/connected", json={"Connected": True}).json()["ErrorNumber"] == 0
    assert _value(client.get("/api/v1/rotator/0/mechanicalposition")) == pytest.approx(90.0)

    assert client.put("/api/v1/rotator/0/moveabsolute", data={"Position": 120}).json()["ErrorNumber"] == 0
    _wait_until_stopped(client)
    assert _value(client.get("/api/v1/rotator/0/position")) == pytest.approx(120.0)

    assert client.put("/api/v1/rotator/0/move", data={"Position": -20}).json()["ErrorNumber"] == 0
    _wait_until_stopped(client)
    assert _value(client.get("/api/v1/rotator/0/mechanicalposition")) == pytest.approx(100.0)

    # Sync: sky angle 10 at mechanical 100 -> offset -90.
    assert client.put("/api/v1/rotator/0/sync", data={"Position": 10}).json()["ErrorNumber"] == 0
    assert _value(client.get("/api/v1/rotator/0/position")) == pytest.approx(10.0)
    # Sky 350 = mechanical 80 (via the -360 wrap), inside the 0..180 envelope.
    assert client.put("/api/v1/rotator/0/moveabsolute", data={"Position": 350}).json()["ErrorNumber"] == 0
    _wait_until_stopped(client)
    assert _value(client.get("/api/v1/rotator/0/mechanicalposition")) == pytest.approx(80.0)

    # Sky 200 would need mechanical 290: the 180 degree equivalent (mechanical
    # 110, sky 20) frames the same field and is reported truthfully.
    assert client.put("/api/v1/rotator/0/moveabsolute", data={"Position": 200}).json()["ErrorNumber"] == 0
    _wait_until_stopped(client)
    assert _value(client.get("/api/v1/rotator/0/mechanicalposition")) == pytest.approx(110.0)
    assert _value(client.get("/api/v1/rotator/0/position")) == pytest.approx(20.0)
    # Explicit mechanical/relative targets outside the envelope are refused.
    assert client.put("/api/v1/rotator/0/move", data={"Position": 100}).json()["ErrorNumber"] == 0x401
    resp = client.put("/api/v1/rotator/0/movemechanical", data={"Position": 270})
    assert resp.json()["ErrorNumber"] == 0x401
    assert _value(client.get("/api/v1/rotator/0/mechanicalposition")) == pytest.approx(110.0)


def test_rotator_absent_on_dwarf3():
    client = _client("dwarf3")
    assert client.get("/api/v1/rotator/0/connected").status_code == 404


def test_draco_notifications_update_defog_cooling_and_tele_temperature():
    session = DwarfSession(Settings(force_simulation=True, dwarf_device_model="draco"))
    assert session.draco is not None

    class _Packet:
        def __init__(self, cmd, data):
            self.module_id = int(protocol_pb2.ModuleId.MODULE_NOTIFY)
            self.cmd = int(cmd)
            self.data = data
            self.type = 2

    import asyncio

    async def run():
        await session._handle_notification(
            _Packet(15301, notify_pb2.LensDefog(state=1).SerializeToString())
        )
        await session._handle_notification(_Packet(15302, b""))
        # Wide camera (type 1) must not overwrite the tele sensor temperature.
        await session._handle_notification(
            _Packet(15292, notify_pb2.CmosTemperature(temperature=17, camera_type=0).SerializeToString())
        )
        await session._handle_notification(
            _Packet(15292, notify_pb2.CmosTemperature(temperature=14, camera_type=1).SerializeToString())
        )

    asyncio.run(run())
    assert session.draco.state.lens_defog_on is True
    assert session.draco.state.auto_cooling_on is False
    assert session.draco.state.tele_cmos_temperature_c == 17.0
    assert session.camera_state.temperature_c == 17.0


def test_draco_ccd_temperature_reports_value_not_set_until_read():
    import asyncio

    from dwarf_alpaca.dwarf.session import get_session

    client = _client()
    session = asyncio.run(get_session())
    assert session.draco is not None
    session.draco.state.tele_cmos_temperature_c = None

    body = client.get("/api/v1/camera/0/ccdtemperature").json()
    assert body["ErrorNumber"] == 0x402
    assert "Value" not in body

    session.draco.record_tele_cmos_temperature(18.0)
    body = client.get("/api/v1/camera/0/ccdtemperature").json()
    assert body["ErrorNumber"] == 0
    assert body["Value"] == pytest.approx(18.0)


def test_draco_stale_temperature_rereads_device_state_snapshot(monkeypatch):
    import asyncio

    session = DwarfSession(Settings(force_simulation=True, dwarf_device_model="draco"))
    assert session.draco is not None
    calls = []

    async def fake_refresh():
        calls.append(True)
        session.draco.record_tele_cmos_temperature(19.0)
        return {"cmos_temperature": 19}

    monkeypatch.setattr(session, "_uses_v3_protocol", lambda: True)
    monkeypatch.setattr(session, "_refresh_v3_device_state", fake_refresh)

    asyncio.run(session._request_temperature_update())
    assert calls == [True]
    assert session.draco.state.tele_cmos_temperature_c == 19.0


def test_simulated_draco_switches_are_readable_right_after_connect():
    """NINA reads every switch value immediately; simulation must answer all."""

    client = _client()
    assert client.put("/api/v1/switch/0/connected", json={"Connected": True}).json()["ErrorNumber"] == 0
    for switch_id in range(3):
        name = client.get("/api/v1/switch/0/getswitchname", params={"Id": switch_id}).json()
        value = client.get("/api/v1/switch/0/getswitchvalue", params={"Id": switch_id}).json()
        state = client.get("/api/v1/switch/0/getswitch", params={"Id": switch_id}).json()
        assert name["ErrorNumber"] == value["ErrorNumber"] == state["ErrorNumber"] == 0
        assert name["Value"]
    assert _value(client.get("/api/v1/switch/0/getswitchvalue", params={"Id": 2})) == 20.0
