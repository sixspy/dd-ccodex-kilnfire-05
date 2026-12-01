"""测温曲线采集与封存。封存后禁改点（正式路径）；影子路径另表。"""
from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from backend import auth, db
from backend import locks_svc, stubs_thermo
from backend import rules

router = APIRouter(prefix="/api/curves", tags=["curves"])


class PointIn(BaseModel):
    minute_offset: int = Field(ge=0, le=72 * 60)
    temp_c: float = Field(gt=0, lt=1600)
    use_stub: bool = False


class SealIn(BaseModel):
    lock_key: str = "curve-seal"


class ShadowEditIn(BaseModel):
    minute_offset: int
    temp_c: float


@router.get("/{firing_id}")
def get_curve(firing_id: int, _user=Depends(auth.current_user)):
    conn = db.connect()
    try:
        firing = db.one(conn, "SELECT * FROM firings WHERE id=?", (firing_id,))
        if not firing:
            raise HTTPException(status_code=404, detail="窑次不存在")
        points = db.rows(
            conn,
            "SELECT * FROM curve_points WHERE firing_id=? ORDER BY minute_offset",
            (firing_id,),
        )
        seal = db.one(conn, "SELECT * FROM curve_seals WHERE firing_id=?", (firing_id,))
        shadows = db.rows(
            conn,
            "SELECT * FROM shadow_curve_edits WHERE firing_id=? ORDER BY id DESC",
            (firing_id,),
        )
        return {"firing": firing, "points": points, "seal": seal, "shadow_edits": shadows}
    finally:
        conn.close()


@router.post("/{firing_id}/points")
def add_point(firing_id: int, body: PointIn, user=Depends(auth.current_user)):
    conn = db.connect()
    try:
        firing = db.one(conn, "SELECT * FROM firings WHERE id=?", (firing_id,))
        if not firing:
            raise HTTPException(status_code=404, detail="窑次不存在")
        if firing["sealed"]:
            raise HTTPException(status_code=409, detail="曲线已封存，正式点禁止改写")
        temp = body.temp_c
        source = "manual"
        if body.use_stub:
            if not stubs_thermo.is_connected(conn):
                raise HTTPException(status_code=409, detail="测温仪空桩未接通，禁止用缓存顶替")
            thermo = db.one(conn, "SELECT * FROM stub_thermo WHERE id=1")
            if thermo and thermo["last_temp_c"] is not None:
                temp = float(thermo["last_temp_c"])
                source = "thermo_stub"
        conn.execute(
            """
            INSERT INTO curve_points(firing_id, minute_offset, temp_c, source)
            VALUES (?,?,?,?)
            ON CONFLICT(firing_id, minute_offset) DO UPDATE SET temp_c=excluded.temp_c, source=excluded.source
            """,
            (firing_id, body.minute_offset, temp, source),
        )
        db.audit(
            conn,
            user["username"],
            "curve.point",
            f"firing:{firing_id}",
            {"minute": body.minute_offset, "temp": temp, "source": source},
        )
        conn.commit()
        return {"ok": True, "temp_c": temp, "source": source}
    finally:
        conn.close()


@router.post("/{firing_id}/seal")
def seal_curve(firing_id: int, body: SealIn, user=Depends(auth.current_user)):
    """甲路径：持锁 + 同事务写入封存戳并钉死 firings.sealed。"""
    conn = db.connect()
    try:
        firing = db.one(conn, "SELECT * FROM firings WHERE id=?", (firing_id,))
        if not firing:
            raise HTTPException(status_code=404, detail="窑次不存在")
        if firing["sealed"]:
            raise HTTPException(status_code=409, detail="已封存")
        locks_svc.require_holder(conn, body.lock_key, user["username"])
        points = db.rows(
            conn,
            "SELECT * FROM curve_points WHERE firing_id=? ORDER BY minute_offset",
            (firing_id,),
        )
        try:
            rules.assert_enough_points(points, 3)
            rules.assert_points_monotonic_time(points)
        except rules.RuleError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        peak = max(p["temp_c"] for p in points)
        blob = json.dumps([(p["minute_offset"], p["temp_c"]) for p in points], ensure_ascii=False)
        token = hashlib.sha256(blob.encode("utf-8")).hexdigest()[:24]
        now = datetime.now(timezone.utc).isoformat()
        conn.execute(
            """
            INSERT INTO curve_seals(firing_id, seal_token, point_count, peak_c, sealed_by, sealed_at)
            VALUES (?,?,?,?,?,?)
            """,
            (firing_id, token, len(points), peak, user["username"], now),
        )
        conn.execute(
            "UPDATE firings SET sealed=1, sealed_at=?, state='sealed' WHERE id=?",
            (now, firing_id),
        )
        db.audit(conn, user["username"], "curve.seal", f"firing:{firing_id}", {"token": token, "peak": peak})
        conn.commit()
        return db.one(conn, "SELECT * FROM curve_seals WHERE firing_id=?", (firing_id,))
    finally:
        conn.close()


@router.post("/{firing_id}/shadow-edit")
def shadow_edit(firing_id: int, body: ShadowEditIn, user=Depends(auth.current_user)):
    """乙路径：封存后改点只进影子表，正式曲线不动。"""
    conn = db.connect()
    try:
        firing = db.one(conn, "SELECT * FROM firings WHERE id=?", (firing_id,))
        if not firing:
            raise HTTPException(status_code=404, detail="窑次不存在")
        if not firing["sealed"]:
            raise HTTPException(status_code=400, detail="未封存请走正式加点")
        payload = body.model_dump()
        now = datetime.now(timezone.utc).isoformat()
        cur = conn.execute(
            "INSERT INTO shadow_curve_edits(firing_id, payload, created_at, status) VALUES (?,?,?,?)",
            (firing_id, json.dumps(payload, ensure_ascii=False), now, "pending"),
        )
        db.audit(conn, user["username"], "curve.shadow", f"firing:{firing_id}", payload)
        conn.commit()
        return {"shadow_id": cur.lastrowid, "status": "pending"}
    finally:
        conn.close()
