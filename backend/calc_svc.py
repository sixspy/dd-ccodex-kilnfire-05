"""热工估算 API。"""
from __future__ import annotations

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from backend import auth, kiln_calc

router = APIRouter(prefix="/api/calc", tags=["calc"])


class DurationIn(BaseModel):
    segments: list[dict]
    start_c: float = 25.0


class FuelIn(BaseModel):
    peak_c: float = Field(gt=200, lt=1600)
    duration_h: float = Field(gt=0.1, lt=72)
    mode: str = "gas"


@router.post("/duration")
def duration(body: DurationIn, _user=Depends(auth.current_user)):
    segs = [
        kiln_calc.Segment(
            to_c=float(s["to_c"]),
            rate_c_per_hour=float(s.get("rate", s.get("rate_c_per_hour", 100))),
            hold_min=float(s.get("hold_min", 0)),
        )
        for s in body.segments
    ]
    mins = kiln_calc.minutes_for_segments(segs, body.start_c)
    return {"minutes": round(mins, 1), "hours": round(mins / 60.0, 2)}


@router.post("/fuel")
def fuel(body: FuelIn, _user=Depends(auth.current_user)):
    if body.mode == "electric":
        return {"kwh": kiln_calc.electric_kwh_rough(body.peak_c, body.duration_h)}
    return {"gas_m3": kiln_calc.gas_m3_rough(body.peak_c, body.duration_h)}


@router.get("/shelves")
def shelves(peak_c: float, _user=Depends(auth.current_user)):
    return {"items": kiln_calc.recommend_shelf(peak_c)}


@router.get("/checklist")
def checklist(atmosphere: str = "oxidation", _user=Depends(auth.current_user)):
    return {"items": kiln_calc.atmosphere_checklist(atmosphere)}
