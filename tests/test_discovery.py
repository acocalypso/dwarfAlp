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


def test_discovery_wildcard_bind_is_preserved_for_broadcast_discovery():
    # A UDP socket bound to a single unicast address does not receive
    # broadcasts on Linux, so the default wildcard bind must be preserved.
    # Clients that scan by broadcast (e.g. NINA) would otherwise never
    # reach the responder.
    settings = Settings(
        discovery_interface="0.0.0.0",
        http_advertise_host="192.168.1.42",
    )

    assert _resolve_discovery_interface(settings) == "0.0.0.0"

    settings_v6 = Settings(
        discovery_interface="::",
        http_advertise_host="192.168.1.42",
    )

    assert _resolve_discovery_interface(settings_v6) == "::"


def test_discovery_explicit_interface_is_preserved():
    settings = Settings(
        discovery_interface="192.168.50.7",
        http_advertise_host="192.168.1.42",
    )

    assert _resolve_discovery_interface(settings) == "192.168.50.7"


def test_discovery_empty_interface_falls_back_to_advertised_host():
    settings = Settings(
        discovery_interface="",
        http_advertise_host="192.168.1.42",
    )

    assert _resolve_discovery_interface(settings) == "192.168.1.42"
