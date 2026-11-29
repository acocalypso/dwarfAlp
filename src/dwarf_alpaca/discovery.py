from __future__ import annotations

import asyncio
import json
import socket
import sys
from dataclasses import dataclass
from typing import Any

import structlog

from . import __version__
from .config.settings import Settings
from .device_profile import build_device_list, get_device_profile

DEVICE_LIST = build_device_list(get_device_profile("dwarf3"))

logger = structlog.get_logger(__name__)


@dataclass
class DiscoveryService:
    """Implements the Alpaca UDP discovery responder."""

    settings: Settings
    _task: asyncio.Task[None] | None = None

    async def __aenter__(self) -> "DiscoveryService":
        self._task = asyncio.create_task(self._serve())
        return self

    async def __aexit__(self, exc_type, exc, tb) -> None:
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass

    async def _serve(self) -> None:
        loop = asyncio.get_running_loop()
        interface = _resolve_discovery_interface(self.settings)
        transport, protocol = await loop.create_datagram_endpoint(
            lambda: _DiscoveryProtocol(self.settings),
            local_addr=(interface, self.settings.discovery_port),
            allow_broadcast=True,
        )
        logger.info(
            "discovery.started",
            interface=interface,
            port=self.settings.discovery_port,
        )
        try:
            await asyncio.Future()
        except asyncio.CancelledError:
            logger.info("discovery.stopping")
        finally:
            transport.close()


class _DiscoveryProtocol(asyncio.DatagramProtocol):
    def __init__(self, settings: Settings) -> None:
        super().__init__()
        self.settings = settings
        self.transport: asyncio.transports.DatagramTransport | None = None
        self._advertised_host = _resolve_advertised_host(settings)
        logger.info(
            "discovery.advertising",
            advertised_host=self._advertised_host,
            port=self.settings.http_port,
        )

    def datagram_received(self, data: bytes, addr):
        message = data.decode(errors="ignore").strip()
        if "alpaca" not in message.lower():
            return

        response = build_discovery_payload(self.settings, self._advertised_host)
        payload = json.dumps(response).encode()

        if self.transport is None:
            return
        self.transport.sendto(payload, addr)
        logger.debug("discovery.responded", address=addr)

    def connection_made(self, transport: asyncio.BaseTransport) -> None:
        self.transport = transport  # type: ignore[assignment]

    def error_received(self, exc: Exception) -> None:
        logger.warning("discovery.error", error=str(exc))


def _resolve_advertised_host(settings: Settings) -> str:
    host = settings.http_advertise_host or settings.http_host
    if host in {"0.0.0.0", "::", "127.0.0.1", "::1"}:
        try:
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
                sock.connect(("8.8.8.8", 80))
                resolved = sock.getsockname()[0]
                if resolved and not resolved.startswith("127."):
                    host = resolved
        except OSError:
            try:
                resolved = socket.gethostbyname(socket.gethostname())
                if resolved and not resolved.startswith("127."):
                    host = resolved
            except OSError:
                pass
    return host


def _resolve_discovery_interface(settings: Settings, platform: str | None = None) -> str:
    """Return the local address the UDP discovery responder binds to.

    Windows delivers broadcast datagrams to a socket bound to one adapter's
    address, which keeps discovery on the advertised LAN adapter. macOS and
    Linux only deliver broadcasts (255.255.255.255 or the subnet broadcast
    address) to a socket bound to the wildcard address, so binding to the LAN
    address there would make the server invisible to Alpaca discovery.
    """

    configured = settings.discovery_interface.strip()
    if configured not in {"", "0.0.0.0", "::"}:
        return configured
    if (platform or sys.platform) != "win32":
        return "0.0.0.0"
    return _resolve_advertised_host(settings)


def build_discovery_payload(settings: Settings, advertised_host: str) -> dict[str, Any]:
    profile = get_device_profile(settings.dwarf_device_model)
    devices = build_device_list(profile)
    server_prefix = profile.display_name.replace(" ", "")
    return {
        "AlpacaVersion": 1,
        "AlpacaPort": settings.http_port,
        "ServerName": f"{profile.display_name} Alpaca Server",
        "Manufacturer": "Astro Tools",
        "ManufacturerVersion": __version__,
        "Location": "Observatory",
        "ServerID": f"{server_prefix}-0001",
        "ServerUrl": f"{settings.http_scheme}://{advertised_host}:{settings.http_port}",
        "DeviceCount": len(devices),
        "Devices": devices,
        "DeviceList": devices,
    }
