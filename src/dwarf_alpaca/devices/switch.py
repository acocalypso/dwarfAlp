"""ASCOM Alpaca Switch for Draco power accessories.

Switch 0 is the lens defog (dew) heater, switch 1 the automatic sensor cooling
and switch 2 a read-only gauge with the tele sensor (CMOS) temperature. Writes
go to the Draco firmware and are only reported once it has accepted them.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Awaitable, Callable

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


@dataclass(frozen=True)
class _SwitchDef:
    name: str
    description: str
    writable: bool
    minimum: float
    maximum: float
    step: float


SWITCHES: tuple[_SwitchDef, ...] = (
    _SwitchDef(
        "Dew heater",
        "Draco lens defog heater (prevents dew on the front lens)",
        True,
        0.0,
        1.0,
        1.0,
    ),
    _SwitchDef(
        "Sensor cooling",
        "Draco automatic tele sensor cooling",
        True,
        0.0,
        1.0,
        1.0,
    ),
    _SwitchDef(
        "Sensor temperature",
        "Tele camera sensor (CMOS) temperature in degrees Celsius (read-only)",
        False,
        -40.0,
        100.0,
        1.0,
    ),
)

DEW_HEATER, SENSOR_COOLING, SENSOR_TEMPERATURE = 0, 1, 2


@dataclass
class SwitchState:
    connected: bool = False


state = SwitchState()


def _name() -> str:
    return f"{get_active_device_profile().display_name} Power"


def _not_connected():
    return alpaca_response(error_number=_NOT_CONNECTED, error_message="Switch is not connected")


def _invalid_id(switch_id: int):
    return alpaca_response(
        error_number=_INVALID_VALUE,
        error_message=f"Switch Id {switch_id} is outside 0..{len(SWITCHES) - 1}",
    )


async def _controls() -> DracoControls | None:
    session = await get_session()
    return session.draco


async def _resolve_id(request: Request, Id_query: int | None) -> int:
    return await resolve_parameter(request, "Id", int, Id_query)


def _value_of(controls: DracoControls, switch_id: int) -> float | None:
    if switch_id == DEW_HEATER:
        value = controls.state.lens_defog_on
        return None if value is None else (1.0 if value else 0.0)
    if switch_id == SENSOR_COOLING:
        value = controls.state.auto_cooling_on
        return None if value is None else (1.0 if value else 0.0)
    if switch_id == SENSOR_TEMPERATURE:
        session_temp = controls.state.tele_cmos_temperature_c
        return None if session_temp is None else float(session_temp)
    return None


def _setter(controls: DracoControls, switch_id: int) -> Callable[[bool], Awaitable[None]]:
    if switch_id == DEW_HEATER:
        return controls.set_lens_defog
    return controls.set_auto_cooling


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
    return alpaca_response(value=2)


@router.get("/driverinfo")
def get_driver_info():
    return alpaca_response(value="dwarfAlp Draco dew heater and sensor cooling switches")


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
            error_message="This DWARF model has no switchable accessories",
        )
    if value:
        if state.connected:
            return alpaca_response()
        await session.acquire("switch")
        try:
            await controls.refresh()
        except Exception as exc:
            await session.release("switch")
            logger.warning("alpaca.switch.connect_failed", error=str(exc))
            return alpaca_response(error_number=_DRIVER_ERROR, error_message=str(exc))
        state.connected = True
        logger.info(
            "alpaca.switch.connected",
            dew_heater=controls.state.lens_defog_on,
            sensor_cooling=controls.state.auto_cooling_on,
        )
    else:
        if state.connected:
            state.connected = False
            await session.release("switch")
    return alpaca_response()


@router.get("/maxswitch")
def get_max_switch():
    return alpaca_response(value=len(SWITCHES))


@router.get("/canwrite")
async def get_can_write(request: Request, Id_query: int | None = Query(None, alias="Id")):
    switch_id = await _resolve_id(request, Id_query)
    if not 0 <= switch_id < len(SWITCHES):
        return _invalid_id(switch_id)
    return alpaca_response(value=SWITCHES[switch_id].writable)


@router.get("/getswitchname")
async def get_switch_name(request: Request, Id_query: int | None = Query(None, alias="Id")):
    switch_id = await _resolve_id(request, Id_query)
    if not 0 <= switch_id < len(SWITCHES):
        return _invalid_id(switch_id)
    return alpaca_response(value=SWITCHES[switch_id].name)


@router.get("/getswitchdescription")
async def get_switch_description(
    request: Request, Id_query: int | None = Query(None, alias="Id")
):
    switch_id = await _resolve_id(request, Id_query)
    if not 0 <= switch_id < len(SWITCHES):
        return _invalid_id(switch_id)
    return alpaca_response(value=SWITCHES[switch_id].description)


@router.get("/minswitchvalue")
async def get_min_switch_value(request: Request, Id_query: int | None = Query(None, alias="Id")):
    switch_id = await _resolve_id(request, Id_query)
    if not 0 <= switch_id < len(SWITCHES):
        return _invalid_id(switch_id)
    return alpaca_response(value=SWITCHES[switch_id].minimum)


@router.get("/maxswitchvalue")
async def get_max_switch_value(request: Request, Id_query: int | None = Query(None, alias="Id")):
    switch_id = await _resolve_id(request, Id_query)
    if not 0 <= switch_id < len(SWITCHES):
        return _invalid_id(switch_id)
    return alpaca_response(value=SWITCHES[switch_id].maximum)


@router.get("/switchstep")
async def get_switch_step(request: Request, Id_query: int | None = Query(None, alias="Id")):
    switch_id = await _resolve_id(request, Id_query)
    if not 0 <= switch_id < len(SWITCHES):
        return _invalid_id(switch_id)
    return alpaca_response(value=SWITCHES[switch_id].step)


async def _read_value(switch_id: int):
    if not state.connected:
        return None, _not_connected()
    if not 0 <= switch_id < len(SWITCHES):
        return None, _invalid_id(switch_id)
    controls = await _controls()
    if controls is None:
        return None, _not_connected()
    value = _value_of(controls, switch_id)
    if value is None:
        # Not reported yet (e.g. no temperature notification so far): ask the
        # Draco once before answering with an error.
        try:
            await controls.refresh()
        except Exception as exc:  # pragma: no cover - hardware dependent
            logger.debug("alpaca.switch.refresh_failed", error=str(exc))
        value = _value_of(controls, switch_id)
    if value is None:
        return None, alpaca_response(
            error_number=_DRIVER_ERROR,
            error_message=f"{SWITCHES[switch_id].name} has not been reported by the Draco yet",
        )
    return value, None


@router.get("/getswitchvalue")
async def get_switch_value(request: Request, Id_query: int | None = Query(None, alias="Id")):
    switch_id = await _resolve_id(request, Id_query)
    value, error = await _read_value(switch_id)
    if error is not None:
        return error
    return alpaca_response(value=value)


@router.get("/getswitch")
async def get_switch(request: Request, Id_query: int | None = Query(None, alias="Id")):
    switch_id = await _resolve_id(request, Id_query)
    value, error = await _read_value(switch_id)
    if error is not None:
        return error
    if switch_id == SENSOR_TEMPERATURE:
        return alpaca_response(value=bool(value and value > SWITCHES[switch_id].minimum))
    return alpaca_response(value=bool(value))


async def _write(switch_id: int, on: bool):
    if not state.connected:
        return _not_connected()
    if not 0 <= switch_id < len(SWITCHES):
        return _invalid_id(switch_id)
    if not SWITCHES[switch_id].writable:
        return alpaca_response(
            error_number=_NOT_IMPLEMENTED,
            error_message=f"{SWITCHES[switch_id].name} is read-only",
        )
    controls = await _controls()
    if controls is None:
        return _not_connected()
    try:
        await _setter(controls, switch_id)(on)
    except Exception as exc:  # pragma: no cover - hardware dependent
        logger.warning("alpaca.switch.write_failed", id=switch_id, on=on, error=str(exc))
        return alpaca_response(error_number=_DRIVER_ERROR, error_message=str(exc))
    logger.info("alpaca.switch.set", id=switch_id, name=SWITCHES[switch_id].name, on=on)
    return alpaca_response()


@router.put("/setswitch")
async def put_set_switch(
    request: Request,
    Id_query: int | None = Query(None, alias="Id"),
    State_query: bool | None = Query(None, alias="State"),
):
    switch_id = await _resolve_id(request, Id_query)
    value = await resolve_parameter(request, "State", bool, State_query)
    return await _write(switch_id, bool(value))


@router.put("/setswitchvalue")
async def put_set_switch_value(
    request: Request,
    Id_query: int | None = Query(None, alias="Id"),
    Value_query: float | None = Query(None, alias="Value"),
):
    switch_id = await _resolve_id(request, Id_query)
    value = await resolve_parameter(request, "Value", float, Value_query)
    if 0 <= switch_id < len(SWITCHES):
        definition = SWITCHES[switch_id]
        if definition.writable and value not in (definition.minimum, definition.maximum):
            return alpaca_response(
                error_number=_INVALID_VALUE,
                error_message=f"{definition.name} accepts only 0 (off) or 1 (on)",
            )
    return await _write(switch_id, value >= 0.5)


@router.put("/setswitchname")
async def put_set_switch_name(request: Request):
    return alpaca_response(
        error_number=_NOT_IMPLEMENTED, error_message="Switch names are fixed"
    )
