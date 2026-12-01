"""窑次排程辅助：冲突检测与窗口建议。"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from backend import auth, db
from backend import catalog_svc

router = APIRouter(prefix="/api/schedule", tags=["schedule"])


class SuggestIn(BaseModel):
    kiln_id: int
    profile_code: str = "P-氧化慢升"
    start_at: str | None = None


@router.get("/calendar")
def calendar(_user=Depends(auth.current_user)):
    conn = db.connect()
    try:
        items = db.rows(
            conn,
            """
            SELECT id, run_no, kiln_id, state, sealed, created_at, target_peak_c
            FROM firings ORDER BY created_at DESC LIMIT 100
            """,
        )
        return {"items": items}
    finally:
        conn.close()


@router.post("/suggest")
def suggest(body: SuggestIn, _user=Depends(auth.current_user)):
    conn = db.connect()
    try:
        kiln = db.one(conn, "SELECT * FROM kilns WHERE id=?", (body.kiln_id,))
        if not kiln:
            raise HTTPException(status_code=404, detail="窑炉不存在")
        duration = catalog_svc.estimate_duration_minutes(body.profile_code)
        if duration <= 0:
            raise HTTPException(status_code=400, detail="未知曲线模板")
        start = (
            datetime.fromisoformat(body.start_at)
            if body.start_at
            else datetime.now(timezone.utc) + timedelta(hours=2)
        )
        end = start + timedelta(minutes=duration)
        busy = db.rows(
            conn,
            "SELECT id, run_no, state FROM firings WHERE kiln_id=? AND state IN ('firing','sealed','draft')",
            (body.kiln_id,),
        )
        return {
            "kiln": kiln,
            "profile_code": body.profile_code,
            "duration_min": duration,
            "window_start": start.isoformat(),
            "window_end": end.isoformat(),
            "active_on_kiln": busy,
            "conflict_risk": len(busy) > 0,
        }
    finally:
        conn.close()


def format_window(start: datetime, minutes: int) -> dict[str, Any]:
    end = start + timedelta(minutes=minutes)
    return {"start": start.isoformat(), "end": end.isoformat(), "hours": round(minutes / 60.0, 2)}
