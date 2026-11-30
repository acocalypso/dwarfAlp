"""Draco hardware controls: lens defog heater, sensor cooling and camera roll.

Verified on Draco SHO firmware 1.1.0.134 (2026-11-29):

* ``CMD_DEVICE_LENS_DEFOG`` (17000) and ``CMD_DEVICE_AUTO_COOLING`` (17001) on
  module 18 take ``ReqLensDefog`` / ``ReqAutoCooling`` with ``state`` 0/1 and
  answer ``ComResponse``. The device then broadcasts the new state as
  notification 15301 / 15302 (``LensDefog`` / ``AutoCooling``) and reports it in
  the task-center snapshot (16405, ``device_state_info.lens_defog`` /
  ``auto_cooling``).
* The camera roll (field rotator) is step motor id 0. ``CMD_STEP_MOTOR_GET_POSITION``
  (14011) returns its absolute angle in degrees (identical to the ``ROLLPOS``
  FITS keyword) and ``CMD_STEP_MOTOR_RUN_TO`` (14001) moves it, answering once
  the move has finished. The firmware does not reject targets outside the
  mechanical range (a 400 degree target was accepted), so this module clamps
  every target to a configured envelope.
"""

from __future__ import annotations

import asyncio
import contextlib
import time
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

import structlog

from ..proto import protocol_pb2
from ..proto.base_pb2 import ComResponse
from ..proto.device_pb2 import ReqAutoCooling, ReqLensDefog
from ..proto.motor_control_pb2 import (
    ReqMotorGetPosition,
    ReqMotorRunTo,
    ReqMotorStop,
    ResMotor,
    ResMotorPosition,
)
from ..proto.notify_pb2 import AstroGuideState, AutoCooling, LensDefog
from . import draco_guiding
from .ws_client import DwarfCommandError

if TYPE_CHECKING:  # pragma: no cover
    from .session import DwarfSession

logger = structlog.get_logger(__name__)

MODULE_DEVICE = int(protocol_pb2.ModuleId.MODULE_DEVICE)
MODULE_MOTOR = int(protocol_pb2.ModuleId.MODULE_MOTOR)
MODULE_NOTIFY = int(protocol_pb2.ModuleId.MODULE_NOTIFY)
CMD_DEVICE_LENS_DEFOG = int(protocol_pb2.DwarfCMD.CMD_DEVICE_LENS_DEFOG)
CMD_DEVICE_AUTO_COOLING = int(protocol_pb2.DwarfCMD.CMD_DEVICE_AUTO_COOLING)
CMD_NOTIFY_LENS_DEFOG_STATE = int(protocol_pb2.DwarfCMD.CMD_NOTIFY_LENS_DEFOG_STATE)
CMD_NOTIFY_AUTO_COOLING_STATE = int(protocol_pb2.DwarfCMD.CMD_NOTIFY_AUTO_COOLING_STATE)
CMD_NOTIFY_STATE_ASTRO_GUIDE = int(protocol_pb2.DwarfCMD.CMD_NOTIFY_STATE_ASTRO_GUIDE)
CMD_STEP_MOTOR_RUN_TO = int(protocol_pb2.DwarfCMD.CMD_STEP_MOTOR_RUN_TO)
CMD_STEP_MOTOR_STOP = int(protocol_pb2.DwarfCMD.CMD_STEP_MOTOR_STOP)
CMD_STEP_MOTOR_GET_POSITION = int(protocol_pb2.DwarfCMD.CMD_STEP_MOTOR_GET_POSITION)

ROLL_MOTOR_ID = 0
# The DWARFLAB app limits frame rotation to -90..+90 degrees. On the test unit
# the roll motor rests near 92.5 degrees, so 0..180 covers that range.
DEFAULT_ROLL_MIN_DEG = 0.0
DEFAULT_ROLL_MAX_DEG = 180.0
# RUN_TO speed parameter; 5 moved the roll axis at about 1.5 deg/s.
DEFAULT_ROLL_SPEED = 10.0
# The move answer arrives when the motor stops; allow for a full 180 degree
# sweep at the slowest observed rate.
_ROLL_MOVE_TIMEOUT_S = 180.0


@dataclass
class DracoState:
    lens_defog_on: bool | None = None
    auto_cooling_on: bool | None = None
    tele_cmos_temperature_c: float | None = None
    tele_cmos_temperature_time: float | None = None
    roll_position_deg: float | None = None
    roll_target_deg: float | None = None
    roll_moving: bool = False
    roll_last_error: str | None = None


class DracoControls:
    """Device-level controls that only exist on the Draco."""

    def __init__(
        self,
        session: "DwarfSession",
        *,
        roll_min_deg: float = DEFAULT_ROLL_MIN_DEG,
        roll_max_deg: float = DEFAULT_ROLL_MAX_DEG,
        roll_speed: float = DEFAULT_ROLL_SPEED,
    ) -> None:
        if roll_min_deg >= roll_max_deg:
            raise ValueError("roll_min_deg must be below roll_max_deg")
        self._session = session
        self.state = DracoState()
        self.roll_min_deg = float(roll_min_deg)
        self.roll_max_deg = float(roll_max_deg)
        self.roll_speed = float(roll_speed)
        self._roll_task: asyncio.Task[None] | None = None
        self.guide = draco_guiding.GuideTracker()

    # ------------------------------------------------------------------ state
    @property
    def simulated(self) -> bool:
        return self._session.is_simulated

    def apply_device_state(self, device_state_info: Any) -> None:
        """Read defog/cooling from the 16405 ``DeviceStateInfo`` snapshot.

        proto3 omits a zero ``state``, so an empty sub-message means "off".
        """

        has_field = getattr(device_state_info, "HasField", None)
        if not callable(has_field):
            return
        if has_field("lens_defog"):
            self.state.lens_defog_on = int(device_state_info.lens_defog.state) == 1
        if has_field("auto_cooling"):
            self.state.auto_cooling_on = int(device_state_info.auto_cooling.state) == 1

    def handle_notification(self, module_id: int, command_id: int, raw: bytes) -> bool:
        """Consume Draco-specific notifications. Returns True when handled."""

        if module_id != MODULE_NOTIFY:
            return False
        if command_id == CMD_NOTIFY_LENS_DEFOG_STATE:
            message = LensDefog()
            with contextlib.suppress(Exception):
                message.ParseFromString(raw)
                self.state.lens_defog_on = int(message.state) == 1
                logger.info("draco.lens_defog.state", on=self.state.lens_defog_on)
            return True
        if command_id == CMD_NOTIFY_AUTO_COOLING_STATE:
            message = AutoCooling()
            with contextlib.suppress(Exception):
                message.ParseFromString(raw)
                self.state.auto_cooling_on = int(message.state) == 1
                logger.info("draco.auto_cooling.state", on=self.state.auto_cooling_on)
            return True
        if command_id == CMD_NOTIFY_STATE_ASTRO_GUIDE:
            message = AstroGuideState()
            with contextlib.suppress(Exception):
                message.ParseFromString(raw)
                self.record_guide_status(int(message.state), source="notify_15312")
            return True
        return False

    def apply_astro_state(self, astro_state_info: Any) -> None:
        """Read the guiding status from the 16405 ``AstroStateInfo`` snapshot."""

        has_field = getattr(astro_state_info, "HasField", None)
        if callable(has_field) and has_field("astro_guide_state"):
            self.record_guide_status(
                int(astro_state_info.astro_guide_state.state), source="snapshot_16405"
            )

    def record_guide_status(self, status: int, *, source: str) -> None:
        previous = self.guide.current
        if self.guide.update(status, source=source):
            logger.info(
                "draco.guide.state",
                status=status,
                name=draco_guiding.status_name(status),
                previous=draco_guiding.status_name(previous) if previous is not None else None,
                source=source,
            )

    def record_tele_cmos_temperature(self, temperature_c: float) -> None:
        self.state.tele_cmos_temperature_c = float(temperature_c)
        self.state.tele_cmos_temperature_time = time.time()

    # --------------------------------------------------------- defog/cooling
    async def _send_switch(self, command_id: int, request: Any) -> None:
        session = self._session
        await session._ensure_ws()
        response = await session._send_request(
            MODULE_DEVICE, command_id, request, ComResponse, timeout=8.0
        )
        code = int(getattr(response, "code", protocol_pb2.OK))
        if code != protocol_pb2.OK:
            raise DwarfCommandError(MODULE_DEVICE, command_id, code)

    async def set_lens_defog(self, on: bool) -> None:
        if not self.simulated:
            await self._send_switch(CMD_DEVICE_LENS_DEFOG, ReqLensDefog(state=1 if on else 0))
        self.state.lens_defog_on = bool(on)
        logger.info("draco.lens_defog.set", on=bool(on), simulated=self.simulated)

    async def set_auto_cooling(self, on: bool) -> None:
        if not self.simulated:
            await self._send_switch(
                CMD_DEVICE_AUTO_COOLING, ReqAutoCooling(state=1 if on else 0)
            )
        self.state.auto_cooling_on = bool(on)
        logger.info("draco.auto_cooling.set", on=bool(on), simulated=self.simulated)

    async def refresh(self) -> None:
        """Re-read defog/cooling and the roll position from the device."""

        if self.simulated:
            # Simulated Draco: everything off at a plausible sensor temperature,
            # so clients can read every switch right after connecting.
            if self.state.roll_position_deg is None:
                self.state.roll_position_deg = (self.roll_min_deg + self.roll_max_deg) / 2.0
            if self.state.lens_defog_on is None:
                self.state.lens_defog_on = False
            if self.state.auto_cooling_on is None:
                self.state.auto_cooling_on = False
            if self.state.tele_cmos_temperature_c is None:
                self.record_tele_cmos_temperature(20.0)
            return
        await self._session._refresh_v3_device_state()
        await self.read_roll_position()

    # ------------------------------------------------------------------ roll
    def clamp_roll(self, degrees: float) -> float:
        return min(self.roll_max_deg, max(self.roll_min_deg, float(degrees)))

    def roll_in_range(self, degrees: float) -> bool:
        return self.roll_min_deg <= float(degrees) <= self.roll_max_deg

    async def read_roll_position(self) -> float | None:
        if self.simulated:
            if self.state.roll_position_deg is None:
                self.state.roll_position_deg = (self.roll_min_deg + self.roll_max_deg) / 2.0
            return self.state.roll_position_deg
        session = self._session
        await session._ensure_ws()
        response = await session._send_request(
            MODULE_MOTOR,
            CMD_STEP_MOTOR_GET_POSITION,
            ReqMotorGetPosition(id=ROLL_MOTOR_ID),
            ResMotorPosition,
            timeout=5.0,
            close_ws_on_timeout=False,
        )
        code = int(getattr(response, "code", protocol_pb2.OK))
        if code != protocol_pb2.OK:
            raise DwarfCommandError(MODULE_MOTOR, CMD_STEP_MOTOR_GET_POSITION, code)
        self.state.roll_position_deg = float(response.position)
        return self.state.roll_position_deg

    async def move_roll_to(self, degrees: float) -> float:
        """Start an absolute roll move; returns the (validated) target."""

        target = float(degrees)
        if not self.roll_in_range(target):
            raise ValueError(
                f"Rotator target {target:.2f} deg is outside the safe roll range "
                f"{self.roll_min_deg:.1f}..{self.roll_max_deg:.1f} deg"
            )
        await self.halt_roll(wait=True)
        self.state.roll_target_deg = target
        self.state.roll_moving = True
        self.state.roll_last_error = None
        if self.simulated:
            # Simulation completes immediately; there is no motor to wait for.
            self.state.roll_position_deg = target
            self.state.roll_moving = False
            return target
        session = self._session
        await session._ensure_ws()
        request = ReqMotorRunTo(
            id=ROLL_MOTOR_ID,
            end_position=target,
            speed=self.roll_speed,
            speed_ramping=1000,
            resolution_level=0,
        )
        try:
            future = await session._begin_request(
                MODULE_MOTOR, CMD_STEP_MOTOR_RUN_TO, request, ResMotor
            )
        except Exception:
            self.state.roll_moving = False
            raise
        self._roll_task = asyncio.create_task(self._watch_roll_move(future, target))
        logger.info("draco.roll.move_started", target=target, speed=self.roll_speed)
        return target

    async def _watch_roll_move(self, future: "asyncio.Future[Any]", target: float) -> None:
        try:
            response = await asyncio.wait_for(future, timeout=_ROLL_MOVE_TIMEOUT_S)
            code = int(getattr(response, "code", protocol_pb2.OK))
            if code != protocol_pb2.OK:
                self.state.roll_last_error = f"roll move rejected (code {code})"
                logger.warning("draco.roll.move_rejected", target=target, code=code)
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # pragma: no cover - hardware dependent
            self.state.roll_last_error = str(exc) or type(exc).__name__
            logger.warning("draco.roll.move_failed", target=target, error=self.state.roll_last_error)
        finally:
            self.state.roll_moving = False
        with contextlib.suppress(Exception):
            position = await self.read_roll_position()
            logger.info("draco.roll.move_finished", target=target, position=position)

    async def halt_roll(self, *, wait: bool = False) -> None:
        task = self._roll_task
        moving = self.state.roll_moving
        if not self.simulated and moving:
            session = self._session
            with contextlib.suppress(Exception):
                await session._send_request(
                    MODULE_MOTOR,
                    CMD_STEP_MOTOR_STOP,
                    ReqMotorStop(id=ROLL_MOTOR_ID),
                    ResMotor,
                    timeout=5.0,
                    close_ws_on_timeout=False,
                )
        if task is not None and not task.done():
            if self.simulated or not wait:
                task.cancel()
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await asyncio.wait_for(task, timeout=10.0)
        self.state.roll_moving = False
        if not self.simulated:
            with contextlib.suppress(Exception):
                await self.read_roll_position()

    async def shutdown(self) -> None:
        task = self._roll_task
        if task is not None and not task.done():
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await task
