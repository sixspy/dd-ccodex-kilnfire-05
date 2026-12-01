"""出窑检选：必须对齐已封存窑次。"""
from __future__ import annotations

import json
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from backend import auth, db
from backend import locks_svc

router = APIRouter(prefix="/api/inspect", tags=["inspect"])


class InspectIn(BaseModel):
    firing_id: int
    grade: str
    qty: int = Field(gt=0, le=100000)
    note: str = ""
    lock_key: str = "inspect-write"
    mode: str = "formal"  # formal | shadow


@router.get("")
def list_lots(_user=Depends(auth.current_user)):
    conn = db.connect()
    try:
        return {
            "items": db.rows(
                conn,
                """
                SELECT i.*, f.run_no, f.sealed
                FROM inspect_lots i JOIN firings f ON f.id=i.firing_id
                ORDER BY i.id DESC
                """,
            ),
            "shadow": db.rows(conn, "SELECT * FROM shadow_inspect ORDER BY id DESC LIMIT 50"),
        }
    finally:
        conn.close()


@router.post("")
def create_lot(body: InspectIn, user=Depends(auth.current_user)):
    if body.grade not in {"优等", "合格", "次品", "废品"}:
        raise HTTPException(status_code=400, detail="非法等级")
    conn = db.connect()
    try:
        firing = db.one(conn, "SELECT * FROM firings WHERE id=?", (body.firing_id,))
        if not firing:
            raise HTTPException(status_code=404, detail="窑次不存在")
        now = datetime.now(timezone.utc).isoformat()
        if body.mode == "shadow":
            cur = conn.execute(
                "INSERT INTO shadow_inspect(firing_id, payload, created_at, status) VALUES (?,?,?,?)",
                (body.firing_id, json.dumps(body.model_dump(), ensure_ascii=False), now, "pending"),
            )
            db.audit(conn, user["username"], "inspect.shadow", f"firing:{body.firing_id}", body.model_dump())
            conn.commit()
            return {"shadow_id": cur.lastrowid, "status": "pending"}

        # formal path: must align sealed curve in same logical write
        locks_svc.require_holder(conn, body.lock_key, user["username"])
        if not firing["sealed"]:
            raise HTTPException(status_code=409, detail="窑次曲线未封存，正式检选禁止落库")
        seal = db.one(conn, "SELECT * FROM curve_seals WHERE firing_id=?", (body.firing_id,))
        if not seal:
            raise HTTPException(status_code=409, detail="缺少封存戳，账实不齐")
        cur = conn.execute(
            """
            INSERT INTO inspect_lots(firing_id, grade, qty, aligned_seal, created_at, operator, note)
            VALUES (?,?,?,1,?,?,?)
            """,
            (body.firing_id, body.grade, body.qty, now, user["username"], body.note),
        )
        lid = cur.lastrowid
        db.audit(conn, user["username"], "inspect.formal", f"lot:{lid}", body.model_dump())
        conn.commit()
        return db.one(conn, "SELECT * FROM inspect_lots WHERE id=?", (lid,))
    finally:
        conn.close()
