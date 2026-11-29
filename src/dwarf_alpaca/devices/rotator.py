"""ASCOM Alpaca Rotator for the Draco camera roll axis.

``MechanicalPosition`` is the roll motor angle read back from the Draco (the
same value the firmware writes to the ``ROLLPOS`` FITS keyword). ``Position``
is the sky-referenced angle: mechanical position plus the offset established
by ``Sync`` (NINA syncs the rotator after a plate solve). The roll motor only
covers a limited mechanical range, so a target outside it is answered with an
ASCOM InvalidValue error rather than being driven.
"""

from __future__ import annotations

from dataclasses import dataclass

import structlog
from fastapi import APIRouter, Depends, Query, Request

from .. import __version__
from ..device_profile import get_active_device_profile
from ..dwarf.draco import DracoControls
from ..dwarf.session import get_session
from .utils import alpaca_response, bind_request_context, resolve_parameter

logger = structlog.get_logger(__name__)

router = APIRouter(dependencies=[Depends(bind_request_context)])

_NOT_IMPLEMENTED = 0x400
_INVALID_VALUE = 0x401
_NOT_CONNECTED = 0x407
_DRIVER_ERROR = 0x500


@dataclass
class RotatorState:
    connected: bool = False
    # Position = (mechanical + sync_offset) mod 360
    sync_offset_deg: float = 0.0
    target_position_deg: float | None = None


state = RotatorState()


def _norm360(value: float) -> float:
    result = float(value) % 360.0
    return 0.0 if abs(result - 360.0) < 1e-9 else result


def _name() -> str:
    return f"{get_active_device_profile().display_name} Rotator"


async def _controls() -> DracoControls | None:
    session = await get_session()
    return session.draco


def _not_connected():
    return alpaca_response(error_number=_NOT_CONNECTED, error_message="Rotator is not connected")


def _mechanical_target_for(position_deg: float, controls: DracoControls) -> float | None:
    """Map a requested sky angle onto the reachable mechanical roll range.

    A sky angle and the same angle +/-360 are identical, so that representation
    is preferred. The roll axis only covers about 180 degrees; when the exact
    angle is out of reach the 180 degree equivalent is used, which frames the
    same field upside down. Position then reports the true angle, so a client
    with a half-range rotator setting (NINA "Half") accepts it after solving.
    """

    base = float(position_deg) - state.sync_offset_deg
    for offset in (0.0, -360.0, 360.0, -720.0, 720.0, -180.0, 180.0, -540.0, 540.0):
        candidate = base + offset
        if controls.roll_in_range(candidate):
            return candidate
    return None


@router.get("/description")
def get_description():
    return alpaca_response(value=_name())


@router.get("/name")
def get_name():
    return alpaca_response(value=_name())


@router.get("/driverversion")
def get_driver_version():
    return alpaca_response(value=__version__)


@router.get("/interfaceversion")
def get_interface_version():
    return alpaca_response(value=3)


@router.get("/driverinfo")
def get_driver_info():
    return alpaca_response(value="dwarfAlp Draco camera roll (field rotator) driver")


@router.get("/supportedactions")
def get_supported_actions():
    return alpaca_response(value=[])


@router.get("/connected")
def get_connected():
    return alpaca_response(value=state.connected)


@router.put("/connected")
async def put_connected(
    request: Request,
    Connected_query: bool | None = Query(None, alias="Connected"),
):
    value = await resolve_parameter(request, "Connected", bool, Connected_query)
    session = await get_session()
    controls = session.draco
    if controls is None:
        return alpaca_response(
            error_number=_NOT_IMPLEMENTED,
            error_message="This DWARF model has no camera rotator",
        )
    if value:
        if state.connected:
            return alpaca_response()
        await session.acquire("rotator")
        try:
            await controls.read_roll_position()
        except Exception as exc:
            await session.release("rotator")
            logger.warning("alpaca.rotator.connect_failed", error=str(exc))
            return alpaca_response(error_number=_DRIVER_ERROR, error_message=str(exc))
        state.connected = True
        logger.info(
            "alpaca.rotator.connected",
            mechanical=controls.state.roll_position_deg,
            range=[controls.roll_min_deg, controls.roll_max_deg],
        )
    else:
        if state.connected:
            state.connected = False
            await session.release("rotator")
    return alpaca_response()


@router.get("/canreverse")
def get_can_reverse():
    return alpaca_response(value=False)


@router.get("/reverse")
def get_reverse():
    return alpaca_response(value=False)


@router.put("/reverse")
async def put_reverse(
    request: Request, Reverse_query: bool | None = Query(None, alias="Reverse")
):
    await resolve_parameter(request, "Reverse", bool, Reverse_query)
    return alpaca_response(
        error_number=_NOT_IMPLEMENTED, error_message="Reverse is not supported"
    )


@router.get("/stepsize")
def get_step_size():
    return alpaca_response(
        error_number=_NOT_IMPLEMENTED, error_message="StepSize is not reported by the Draco"
    )


@router.get("/ismoving")
async def get_is_moving():
    if not state.connected:
        return _not_connected()
    controls = await _controls()
    return alpaca_response(value=bool(controls and controls.state.roll_moving))


async def _current_mechanical(controls: DracoControls) -> float | None:
    if not controls.state.roll_moving:
        try:
            return await controls.read_roll_position()
        except Exception as exc:  # pragma: no cover - hardware dependent
            logger.debug("alpaca.rotator.position_read_failed", error=str(exc))
    return controls.state.roll_position_deg


@router.get("/mechanicalposition")
async def get_mechanical_position():
    if not state.connected:
        return _not_connected()
    controls = await _controls()
    if controls is None:
        return _not_connected()
    value = await _current_mechanical(controls)
    if value is None:
        return alpaca_response(error_number=_DRIVER_ERROR, error_message="Roll position unknown")
    return alpaca_response(value=_norm360(value))


@router.get("/position")
async def get_position():
    if not state.connected:
        return _not_connected()
    controls = await _controls()
    if controls is None:
        return _not_connected()
    value = await _current_mechanical(controls)
    if value is None:
        return alpaca_response(error_number=_DRIVER_ERROR, error_message="Roll position unknown")
    return alpaca_response(value=_norm360(value + state.sync_offset_deg))


@router.get("/targetposition")
async def get_target_position():
    if not state.connected:
        return _not_connected()
    controls = await _controls()
    if state.target_position_deg is not None:
        return alpaca_response(value=_norm360(state.target_position_deg))
    if controls is not None and controls.state.roll_position_deg is not None:
        return alpaca_response(
            value=_norm360(controls.state.roll_position_deg + state.sync_offset_deg)
        )
    return alpaca_response(value=0.0)


async def _start_mechanical_move(controls: DracoControls, mechanical: float, sky: float):
    try:
        await controls.move_roll_to(mechanical)
    except ValueError as exc:
        return alpaca_response(error_number=_INVALID_VALUE, error_message=str(exc))
    except Exception as exc:  # pragma: no cover - hardware dependent
        logger.warning("alpaca.rotator.move_failed", error=str(exc))
        return alpaca_response(error_number=_DRIVER_ERROR, error_message=str(exc))
    state.target_position_deg = _norm360(sky)
    logger.info(
        "alpaca.rotator.move",
        sky_target=state.target_position_deg,
        mechanical_target=mechanical,
        sync_offset=state.sync_offset_deg,
    )
    return alpaca_response()


async def _move_sky(position: float):
    if not state.connected:
        return _not_connected()
    controls = await _controls()
    if controls is None:
        return _not_connected()
    mechanical = _mechanical_target_for(position, controls)
    if mechanical is None:
        return alpaca_response(
            error_number=_INVALID_VALUE,
            error_message=(
                f"Rotator angle {_norm360(position):.2f} deg is outside the Draco roll range "
                f"({_norm360(controls.roll_min_deg + state.sync_offset_deg):.1f}.."
                f"{_norm360(controls.roll_max_deg + state.sync_offset_deg):.1f} deg); set the "
                "NINA rotator range type to Half so it can use the 180 deg equivalent"
            ),
        )
    # Report the angle actually reached (may be the 180 degree equivalent).
    return await _start_mechanical_move(controls, mechanical, mechanical + state.sync_offset_deg)


@router.put("/moveabsolute")
async def put_move_absolute(
    request: Request, Position_query: float | None = Query(None, alias="Position")
):
    position = await resolve_parameter(request, "Position", float, Position_query)
    if not 0.0 <= position < 360.0:
        return alpaca_response(
            error_number=_INVALID_VALUE, error_message="Position must be in 0..360 degrees"
        )
    return await _move_sky(position)


@router.put("/move")
async def put_move(
    request: Request, Position_query: float | None = Query(None, alias="Position")
):
    delta = await resolve_parameter(request, "Position", float, Position_query)
    if not state.connected:
        return _not_connected()
    controls = await _controls()
    if controls is None:
        return _not_connected()
    current = await _current_mechanical(controls)
    if current is None:
        return alpaca_response(error_number=_DRIVER_ERROR, error_message="Roll position unknown")
    mechanical = current + delta
    if not controls.roll_in_range(mechanical):
        return alpaca_response(
            error_number=_INVALID_VALUE,
            error_message=(
                f"Relative move of {delta:.2f} deg would leave the Draco roll range "
                f"{controls.roll_min_deg:.1f}..{controls.roll_max_deg:.1f} deg"
            ),
        )
    return await _start_mechanical_move(
        controls, mechanical, mechanical + state.sync_offset_deg
    )


@router.put("/movemechanical")
async def put_move_mechanical(
    request: Request, Position_query: float | None = Query(None, alias="Position")
):
    position = await resolve_parameter(request, "Position", float, Position_query)
    if not state.connected:
        return _not_connected()
    controls = await _controls()
    if controls is None:
        return _not_connected()
    if not 0.0 <= position < 360.0:
        return alpaca_response(
            error_number=_INVALID_VALUE, error_message="Position must be in 0..360 degrees"
        )
    if not controls.roll_in_range(position):
        return alpaca_response(
            error_number=_INVALID_VALUE,
            error_message=(
                f"Mechanical angle {position:.2f} deg is outside the Draco roll range "
                f"{controls.roll_min_deg:.1f}..{controls.roll_max_deg:.1f} deg"
            ),
        )
    return await _start_mechanical_move(controls, position, position + state.sync_offset_deg)


@router.put("/sync")
async def put_sync(
    request: Request, Position_query: float | None = Query(None, alias="Position")
):
    position = await resolve_parameter(request, "Position", float, Position_query)
    if not state.connected:
        return _not_connected()
    controls = await _controls()
    if controls is None:
        return _not_connected()
    current = await _current_mechanical(controls)
    if current is None:
        return alpaca_response(error_number=_DRIVER_ERROR, error_message="Roll position unknown")
    state.sync_offset_deg = float(position) - float(current)
    state.target_position_deg = _norm360(position)
    logger.info(
        "alpaca.rotator.synced",
        sky=_norm360(position),
        mechanical=current,
        sync_offset=state.sync_offset_deg,
    )
    return alpaca_response()


@router.put("/halt")
async def put_halt():
    if not state.connected:
        return _not_connected()
    controls = await _controls()
    if controls is not None:
        await controls.halt_roll()
    return alpaca_response()
