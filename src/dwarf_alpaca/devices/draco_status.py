"""Draco status endpoints outside the ASCOM Alpaca API.

``GET /dwarf/v1/draco/guiding`` returns the on-device guiding status timeline
(see :mod:`dwarf_alpaca.dwarf.draco_guiding`); the Control Center's guiding tab
polls it. ``POST /dwarf/v1/draco/guiding/reset`` clears the history.
"""

from __future__ import annotations

from fastapi import APIRouter
from fastapi.responses import JSONResponse

from ..dwarf.session import get_session

router = APIRouter()


@router.get("/guiding")
async def get_guiding() -> JSONResponse:
    session = await get_session()
    controls = session.draco
    if controls is None:
        return JSONResponse({"error": "This DWARF model has no on-device guiding"}, 404)
    return JSONResponse(controls.guide.snapshot())


@router.post("/guiding/reset")
async def reset_guiding() -> JSONResponse:
    session = await get_session()
    controls = session.draco
    if controls is None:
        return JSONResponse({"error": "This DWARF model has no on-device guiding"}, 404)
    controls.guide.reset()
    return JSONResponse(controls.guide.snapshot())
