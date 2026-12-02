"""出窑检选：必须对齐已封存窑次。

kilnfire-05（甲路径）：正式检选落库时，对齐校验与检选版本写入同事务，
并把检选版本钉到当时的封存代次 ``inspect_lots.aligned_seal_id``
（-> curve_seals.id）。该外键是货位入仓双外键核对的第一环；
未对齐/缺封存戳的窑次不得落正式检选行。影子模式仍只写 shadow_inspect 旁路表，
不产生正式检选版本，也不是入仓写路径。
"""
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
                SELECT i.*, f.run_no, f.sealed,
                       s.id AS seal_id, s.seal_token, s.sealed_at AS seal_generation_at
                FROM inspect_lots i
                JOIN firings f ON f.id=i.firing_id
                LEFT JOIN curve_seals s ON s.id=i.aligned_seal_id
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

        # formal path（唯一正式检选写口）：持锁 + 对齐已封存代次 + 同事务落版本外键
        locks_svc.require_holder(conn, body.lock_key, user["username"])
        if not firing["sealed"]:
            raise HTTPException(status_code=409, detail="窑次曲线未封存，正式检选禁止落库")
        seal = db.one(conn, "SELECT * FROM curve_seals WHERE firing_id=?", (body.firing_id,))
        if not seal:
            raise HTTPException(status_code=409, detail="缺少封存戳，账实不齐")
        cur = conn.execute(
            """
            INSERT INTO inspect_lots(firing_id, grade, qty, aligned_seal, aligned_seal_id,
                                     created_at, operator, note)
            VALUES (?,?,?,1,?,?,?,?)
            """,
            (body.firing_id, body.grade, body.qty, seal["id"], now, user["username"], body.note),
        )
        lid = cur.lastrowid
        db.audit(
            conn,
            user["username"],
            "inspect.formal",
            f"lot:{lid}",
            {
                **body.model_dump(),
                "aligned_seal": 1,
                "aligned_seal_id": seal["id"],
                "seal_token": seal["seal_token"],
            },
        )
        conn.commit()
        return db.one(conn, "SELECT * FROM inspect_lots WHERE id=?", (lid,))
    except HTTPException:
        conn.rollback()
        raise
    finally:
        conn.close()
