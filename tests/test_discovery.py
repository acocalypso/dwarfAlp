from dwarf_alpaca.config.settings import Settings
from dwarf_alpaca.discovery import (
    DEVICE_LIST,
    _resolve_discovery_interface,
    build_discovery_payload,
)


def test_discovery_payload_lists_all_devices():
    settings = Settings()
    payload = build_discovery_payload(settings, "192.168.1.100")

    assert payload["DeviceCount"] == len(DEVICE_LIST)
    assert payload["Devices"] == DEVICE_LIST
    assert payload["DeviceList"] == DEVICE_LIST
    assert payload["AlpacaPort"] == settings.http_port

    device_types = {device["DeviceType"] for device in payload["Devices"]}
    assert device_types == {"Telescope", "Camera", "Focuser", "FilterWheel"}

    assert payload["ServerUrl"] == "http://192.168.1.100:11111"


def test_discovery_payload_uses_mini_model_labels():
    settings = Settings(dwarf_device_model="dwarfmini")
    payload = build_discovery_payload(settings, "192.168.1.100")

    assert payload["ServerName"] == "DWARF mini Alpaca Server"
    assert payload["ServerID"].startswith("DWARFmini")
    assert all("DWARF mini" in device["DeviceName"] for device in payload["Devices"])


def test_discovery_binds_to_advertised_lan_interface_on_windows():
    settings = Settings(
        discovery_interface="0.0.0.0",
        http_advertise_host="192.168.1.42",
    )

    assert _resolve_discovery_interface(settings, platform="win32") == "192.168.1.42"


def test_discovery_binds_to_wildcard_on_macos_and_linux():
    # A socket bound to one adapter address receives no broadcasts on macOS/Linux.
    settings = Settings(
        discovery_interface="0.0.0.0",
        http_advertise_host="192.168.1.42",
    )

    assert _resolve_discovery_interface(settings, platform="darwin") == "0.0.0.0"
    assert _resolve_discovery_interface(settings, platform="linux") == "0.0.0.0"


def test_discovery_respects_explicit_interface_on_every_platform():
    settings = Settings(discovery_interface="10.0.0.5")

    for platform in ("win32", "darwin", "linux"):
        assert _resolve_discovery_interface(settings, platform=platform) == "10.0.0.5"
