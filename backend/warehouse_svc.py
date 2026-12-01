"""成品货位入仓：检选批次驱动。"""
from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from backend import auth, db

router = APIRouter(prefix="/api/warehouse", tags=["warehouse"])


class BayIn(BaseModel):
    bay_code: str
    capacity: int = Field(gt=0, le=100000)


class PutIn(BaseModel):
    inspect_lot_id: int
    bay_code: str
    qty: int = Field(gt=0)


@router.get("")
def overview(_user=Depends(auth.current_user)):
    conn = db.connect()
    try:
        return {
            "bays": db.rows(conn, "SELECT * FROM warehouse_slots ORDER BY bay_code"),
            "puts": db.rows(conn, "SELECT * FROM warehouse_puts ORDER BY id DESC LIMIT 100"),
        }
    finally:
        conn.close()


@router.post("/bays")
def create_bay(body: BayIn, user=Depends(auth.current_user)):
    conn = db.connect()
    try:
        cur = conn.execute(
            "INSERT INTO warehouse_slots(bay_code, capacity, used) VALUES (?,?,0)",
            (body.bay_code, body.capacity),
        )
        db.audit(conn, user["username"], "warehouse.bay", f"bay:{body.bay_code}", body.model_dump())
        conn.commit()
        return db.one(conn, "SELECT * FROM warehouse_slots WHERE id=?", (cur.lastrowid,))
    finally:
        conn.close()


@router.post("/puts")
def put_stock(body: PutIn, user=Depends(auth.current_user)):
    conn = db.connect()
    try:
        lot = db.one(conn, "SELECT * FROM inspect_lots WHERE id=?", (body.inspect_lot_id,))
        if not lot:
            raise HTTPException(status_code=404, detail="检选批次不存在")
        if not lot["aligned_seal"]:
            raise HTTPException(status_code=409, detail="未对齐封存的检选禁止入仓")
        bay = db.one(conn, "SELECT * FROM warehouse_slots WHERE bay_code=?", (body.bay_code,))
        if not bay:
            raise HTTPException(status_code=404, detail="货位不存在")
        if bay["used"] + body.qty > bay["capacity"]:
            raise HTTPException(status_code=409, detail="货位容量不足")
        now = datetime.now(timezone.utc).isoformat()
        conn.execute(
            "INSERT INTO warehouse_puts(inspect_lot_id, bay_code, qty, created_at) VALUES (?,?,?,?)",
            (body.inspect_lot_id, body.bay_code, body.qty, now),
        )
        conn.execute(
            "UPDATE warehouse_slots SET used=used+? WHERE bay_code=?",
            (body.qty, body.bay_code),
        )
        db.audit(conn, user["username"], "warehouse.put", f"bay:{body.bay_code}", body.model_dump())
        conn.commit()
        return {"ok": True}
    finally:
        conn.close()
