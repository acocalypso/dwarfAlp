import asyncio
import types

import numpy as np
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from httpx import ASGITransport, AsyncClient

from dwarf_alpaca.config.settings import Settings
from dwarf_alpaca.devices import camera
from dwarf_alpaca.devices.camera import state as camera_state
from dwarf_alpaca.dwarf.session import CapturePhase, DwarfSession, get_session
from dwarf_alpaca.server import build_app

client = TestClient(build_app(Settings(force_simulation=True)))


def _value(response):
    payload = response.json()
    return payload.get("Value")


def _connect_camera():
    resp = client.put("/api/v1/camera/0/connected", json={"Connected": True})
    assert resp.status_code == 200


def test_exposure_progress_ignores_firmware_preparation_progress(monkeypatch):
    session = DwarfSession(Settings(force_simulation=True, dwarf_device_model="dracosho"))
    runtime = session.camera_state
    session._v3_exposure_progress = (60, 60)
    runtime.capture_phase = CapturePhase.TRANSFERRING
    runtime.start_time = 100.0
    runtime.duration = 500.0

    async def get_test_session():
        return session

    monkeypatch.setattr(camera, "get_session", get_test_session)
    monkeypatch.setattr(camera.time, "time", lambda: 225.0)
    app = FastAPI()
    app.include_router(camera.router, prefix="/api/v1/camera/0")
    with TestClient(app) as api:
        assert _value(api.get("/api/v1/camera/0/percentcompleted")) == 25
        runtime.capture_phase = CapturePhase.READY
        assert _value(api.get("/api/v1/camera/0/percentcompleted")) == 100


@pytest.mark.asyncio
async def test_dwarf3_alpaca_acknowledges_start_while_camera_configures(monkeypatch):
    session = DwarfSession(Settings(dwarf_device_model="dwarf3"))
    configure = asyncio.Event()

    async def get_test_session():
        return session

    async def ensure_ws():
        pass

    async def start_on_device(*args, **kwargs):
        await configure.wait()
        raise RuntimeError("preset rejected")

    monkeypatch.setattr(camera, "get_session", get_test_session)
    monkeypatch.setattr(camera_state, "connected", True)
    monkeypatch.setattr(session, "_ensure_ws", ensure_ws)
    monkeypatch.setattr(session, "_camera_start_exposure_ready", start_on_device)
    app = FastAPI()
    app.include_router(camera.router, prefix="/api/v1/camera/0")

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as api:
        response = await asyncio.wait_for(
            api.put("/api/v1/camera/0/startexposure", data={"Duration": 10, "Light": True}),
            timeout=1.0,
        )
        assert response.status_code == 200
        assert response.json()["ErrorNumber"] == 0
        assert session.camera_state.capture_phase == CapturePhase.CONFIGURING

        configure.set()
        await session.camera_state.capture_task
        response = await api.get("/api/v1/camera/0/imageready")
        assert response.json()["ErrorNumber"] != 0
        assert "preset rejected" in response.json()["ErrorMessage"]


def test_camera_capture_and_metadata():
    _connect_camera()
    session = asyncio.run(get_session())
    session.camera_state.reported_preview_width = 1920
    session.camera_state.reported_preview_height = 1080

    resp = client.get("/api/v1/camera/0/canabortexposure")
    assert resp.status_code == 200 and _value(resp) is True

    resp = client.put(
        "/api/v1/camera/0/startexposure",
        params={"Duration": 0.05, "Light": True},
    )
    assert resp.status_code == 200

    resp = client.get("/api/v1/camera/0/imageready")
    assert resp.status_code == 200 and _value(resp) is True

    resp = client.get("/api/v1/camera/0/camerastate")
    assert resp.status_code == 200 and _value(resp) == 4

    resp = client.get("/api/v1/camera/0/lastexposureduration")
    assert resp.status_code == 200 and _value(resp) > 0

    resp = client.get("/api/v1/camera/0/lastexposurestarttime")
    assert resp.status_code == 200 and _value(resp)

    resp = client.get("/api/v1/camera/0/imagetimestamp")
    assert resp.status_code == 200 and _value(resp)

    resp = client.get("/api/v1/camera/0/cameraxsize")
    assert resp.status_code == 200 and _value(resp) == 3856

    resp = client.get("/api/v1/camera/0/cameraysize")
    assert resp.status_code == 200 and _value(resp) == 2180

    resp = client.get("/api/v1/camera/0/pixelsizex")
    assert resp.status_code == 200 and _value(resp) > 0

    resp = client.get("/api/v1/camera/0/imagebytes")
    assert resp.status_code == 200
    image_payload = _value(resp)
    assert "ImageBytes" in image_payload
    assert image_payload["Dim1"] >= 1 and image_payload["Dim2"] >= 1
    assert image_payload["ImageElementType"] == 2
    assert image_payload["ImageElementTypeName"] == "Int32"
    assert image_payload["TransmissionElementType"] == 2
    assert image_payload["TransmissionElementTypeName"] == "Int32"

    # A simulated/preview-sized readout must not rewrite the sensor geometry
    # that NINA reads through CameraXSize and CameraYSize.
    assert _value(client.get("/api/v1/camera/0/cameraxsize")) == 3856
    assert _value(client.get("/api/v1/camera/0/cameraysize")) == 2180

    resp = client.get("/api/v1/camera/0/imagearray")
    assert resp.status_code == 200
    array_response = resp.json()
    array_payload = array_response["Value"]
    assert isinstance(array_payload, list) and len(array_payload) > 0
    assert array_response["Type"] == 2
    assert array_response["TypeName"] == "Int32"
    assert array_response["Rank"] == 2
    assert isinstance(array_response["Dimensions"], list)
    assert array_response["Dimensions"][0] == len(array_payload)
    assert array_response["Dimensions"][1] == len(array_payload[0])

    resp = client.get("/api/v1/camera/0/imagearrayvariant")
    assert resp.status_code == 200
    variant_response = resp.json()
    variant_payload = variant_response["Value"]
    assert isinstance(variant_payload, list) and len(variant_payload) > 0
    assert variant_response["Type"] == 2
    assert variant_response["TypeName"] == "Int32"
    assert variant_response["Rank"] == 2
    assert isinstance(variant_response["Dimensions"], list)


def test_camera_does_not_publish_image_until_capture_cleanup_is_complete():
    _connect_camera()
    session = asyncio.run(get_session())
    session.camera_state.image = np.zeros((2, 2), dtype=np.uint16)
    session.camera_state.capture_phase = CapturePhase.TRANSFERRING

    ready = client.get("/api/v1/camera/0/imageready")
    image = client.get("/api/v1/camera/0/imagearray")

    assert ready.status_code == 200 and _value(ready) is False
    assert image.status_code == 400
    assert image.json()["detail"] == "Image not ready"
    session.camera_state.image = None
    session.camera_state.capture_phase = CapturePhase.IDLE


def test_camera_startexposure_frame_count_and_bin():
    _connect_camera()

    assert _value(client.get("/api/v1/camera/0/maxbinx")) == 1
    assert _value(client.get("/api/v1/camera/0/maxbiny")) == 1
    assert _value(client.get("/api/v1/camera/0/exposuremin")) == 0.0001
    resp = client.put("/api/v1/camera/0/binx", params={"BinX": 2})
    assert resp.status_code == 400
    resp = client.put("/api/v1/camera/0/biny", params={"BinY": 2})
    assert resp.status_code == 400

    resp = client.put(
        "/api/v1/camera/0/startexposure",
        params={"Duration": 0.05, "Light": True, "FrameCount": 3},
    )
    assert resp.status_code == 200

    session = asyncio.run(get_session())
    assert session.camera_state.requested_frame_count == 3
    assert session.camera_state.requested_bin == (1, 1)

    camera_state.frame_count = 1


def test_camera_static_metadata_properties():
    _connect_camera()

    resp = client.get("/api/v1/camera/0/driverinfo")
    assert resp.status_code == 200 and "DWARF" in _value(resp)

    resp = client.get("/api/v1/camera/0/sensortype")
    assert resp.status_code == 200 and _value(resp) == 2

    resp = client.get("/api/v1/camera/0/sensorname")
    assert resp.status_code == 200 and "IMX678" in _value(resp)

    resp = client.get("/api/v1/camera/0/electronsperadu")
    assert resp.status_code == 200
    assert _value(resp) == pytest.approx(2.75, rel=1e-3)

    resp = client.get("/api/v1/camera/0/fullwellcapacity")
    assert resp.status_code == 200 and _value(resp) > 0

    resp = client.get("/api/v1/camera/0/maxadu")
    assert resp.status_code == 200 and _value(resp) == 4095

    resp = client.get("/api/v1/camera/0/bayeroffsetx")
    assert resp.status_code == 200 and _value(resp) == 0

    resp = client.get("/api/v1/camera/0/bayeroffsety")
    assert resp.status_code == 200 and _value(resp) == 0

    resp = client.get("/api/v1/camera/0/supportedactions")
    assert resp.status_code == 200 and _value(resp) == []


def test_camera_gain_and_offset_controls():
    _connect_camera()

    resp = client.get("/api/v1/camera/0/gainmin")
    assert resp.status_code == 200
    gain_min = _value(resp)
    assert isinstance(gain_min, int)

    resp = client.get("/api/v1/camera/0/gainmax")
    assert resp.status_code == 200
    gain_max = _value(resp)
    assert isinstance(gain_max, int)
    assert gain_max == 240
    assert gain_max >= gain_min

    resp = client.get("/api/v1/camera/0/gains")
    assert resp.status_code == 200
    assert resp.json()["ErrorNumber"] == 0x400  # value mode only (ASCOM)

    resp = client.get("/api/v1/camera/0/gain")
    assert resp.status_code == 200
    initial_gain = _value(resp)
    assert isinstance(initial_gain, int)

    new_gain = min(gain_min + 10, gain_max)
    resp = client.put("/api/v1/camera/0/gain", json={"Gain": new_gain})
    assert resp.status_code == 200

    resp = client.get("/api/v1/camera/0/gain")
    assert resp.status_code == 200 and _value(resp) == new_gain

    resp = client.get("/api/v1/camera/0/offset")
    assert resp.status_code == 200
    initial_offset = _value(resp)
    assert isinstance(initial_offset, int)

    resp = client.put("/api/v1/camera/0/offset", json={"Offset": 128})
    assert resp.status_code == 200

    resp = client.get("/api/v1/camera/0/offset")
    assert resp.status_code == 200 and _value(resp) == 128

    resp = client.get("/api/v1/camera/0/offsetmin")
    assert resp.status_code == 200
    offset_min = _value(resp)
    assert isinstance(offset_min, int)

    resp = client.get("/api/v1/camera/0/offsetmax")
    assert resp.status_code == 200
    offset_max = _value(resp)
    assert isinstance(offset_max, int)
    assert offset_max >= offset_min

    resp = client.put("/api/v1/camera/0/gain", json={"Gain": gain_max + 1})
    assert resp.status_code == 200 and resp.json()["ErrorNumber"] == 0x401

    resp = client.put("/api/v1/camera/0/offset", json={"Offset": -1})
    assert resp.status_code == 400


def test_camera_subframe_and_cooling_controls():
    _connect_camera()

    resp = client.put("/api/v1/camera/0/startx", params={"StartX": 10})
    assert resp.status_code == 200

    resp = client.put("/api/v1/camera/0/starty", params={"StartY": 5})
    assert resp.status_code == 200

    resp = client.put("/api/v1/camera/0/numx", params={"NumX": 100})
    assert resp.status_code == 200

    resp = client.put("/api/v1/camera/0/numy", params={"NumY": 80})
    assert resp.status_code == 200

    resp = client.put("/api/v1/camera/0/binx", params={"BinX": 1})
    assert resp.status_code == 200

    resp = client.put("/api/v1/camera/0/cooleron", params={"CoolerOn": False})
    assert resp.status_code == 200

    resp = client.get("/api/v1/camera/0/coolerpower")
    assert resp.status_code == 200 and _value(resp) == 0.0

    resp = client.get("/api/v1/camera/0/ccdtemperature")
    assert resp.status_code == 200 and _value(resp) == pytest.approx(25.0)


def test_camera_mutators_accept_json_payloads():
    _connect_camera()

    resp = client.put("/api/v1/camera/0/startx", json={"StartX": 12})
    assert resp.status_code == 200

    resp = client.put("/api/v1/camera/0/starty", json={"StartY": 8})
    assert resp.status_code == 200

    resp = client.put("/api/v1/camera/0/numx", json={"NumX": 64})
    assert resp.status_code == 200

    resp = client.put("/api/v1/camera/0/numy", json={"NumY": 48})
    assert resp.status_code == 200

    resp = client.put("/api/v1/camera/0/binx", json={"BinX": 1})
    assert resp.status_code == 200

    resp = client.put("/api/v1/camera/0/biny", json={"BinY": 1})
    assert resp.status_code == 200

    resp = client.put(
        "/api/v1/camera/0/startexposure",
        json={"Duration": 0.05, "Light": True},
    )
    assert resp.status_code == 200


def test_camera_start_exposure_returns_502_when_photo_start_fails():
    _connect_camera()

    session = asyncio.run(get_session())

    async def fake_start_exposure(self, *_args, **_kwargs):
        raise RuntimeError("photo_start_failed")

    original = session.camera_start_exposure
    session.camera_start_exposure = types.MethodType(fake_start_exposure, session)
    try:
        resp = client.put(
            "/api/v1/camera/0/startexposure",
            params={"Duration": 0.05, "Light": True},
        )
    finally:
        session.camera_start_exposure = original

    assert resp.status_code == 502
    assert "did not accept capture trigger commands" in resp.json().get("detail", "")


def test_camera_metadata_uses_mini_sensor_profile():
    local_mini_client = TestClient(
        build_app(Settings(force_simulation=True, dwarf_device_model="dwarfmini"))
    )

    resp = local_mini_client.get("/api/v1/camera/0/name")
    assert resp.status_code == 200
    assert _value(resp) == "DWARF mini Camera"

    resp = local_mini_client.get("/api/v1/camera/0/sensorname")
    assert resp.status_code == 200
    assert "IMX662" in _value(resp)

    resp = local_mini_client.get("/api/v1/camera/0/cameraxsize")
    assert resp.status_code == 200
    assert _value(resp) == 1920

    resp = local_mini_client.get("/api/v1/camera/0/cameraysize")
    assert resp.status_code == 200
    assert _value(resp) == 1080

    resp = local_mini_client.get("/api/v1/camera/0/pixelsizex")
    assert resp.status_code == 200
    assert _value(resp) == pytest.approx(2.9, rel=1e-3)

    # Reset shared profile state for remaining tests in this module.
    build_app(Settings(force_simulation=True))


def test_camera_temperature_reflects_session_state():
    _connect_camera()

    session = asyncio.run(get_session())
    session.camera_state.temperature_c = 11.0

    resp = client.get("/api/v1/camera/0/ccdtemperature")
    assert resp.status_code == 200 and _value(resp) == pytest.approx(11.0)

    resp = client.get("/api/v1/camera/0/heatsinktemperature")
    assert resp.status_code == 200 and _value(resp) == pytest.approx(11.0)

    session.camera_state.temperature_c = None
    camera_state.ccd_temperature = 25.0
    camera_state.heatsink_temperature = 25.0


def test_imagearray_supports_alpaca_imagebytes():
    import struct

    _connect_camera()
    session = asyncio.run(get_session())
    image = np.arange(12, dtype=np.uint16).reshape(3, 4)
    session.camera_state.image = image
    session.camera_state.capture_phase = CapturePhase.READY

    resp = client.get(
        "/api/v1/camera/0/imagearray?ClientTransactionID=5",
        headers={"Accept": "application/imagebytes"},
    )

    assert resp.status_code == 200
    assert resp.headers["content-type"].startswith("application/imagebytes")
    header = struct.unpack("<iiIIiiiiiii", resp.content[:44])
    assert header[0] == 1 and header[1] == 0 and header[2] == 5
    assert header[4] == 44 and header[5] == 2 and header[6] == 2
    # ASCOM [x, y]: Dim1 is the width (4 columns), Dim2 the height (3 rows).
    assert header[7:] == (2, 4, 3, 0)
    data = np.frombuffer(resp.content[44:], dtype="<i4").reshape(4, 3)
    assert np.array_equal(data, image.T)

    json_resp = client.get("/api/v1/camera/0/imagearray")
    assert json_resp.json()["Dimensions"] == [4, 3]
    assert json_resp.json()["Value"] == image.T.tolist()
    session.camera_state.image = None
