"""釉料批次。"""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from backend import auth, db

router = APIRouter(prefix="/api/glazes", tags=["glazes"])


class GlazeIn(BaseModel):
    batch_no: str
    formula: str
    note: str = ""


@router.get("")
def list_glazes(_user=Depends(auth.current_user)):
    conn = db.connect()
    try:
        return {"items": db.rows(conn, "SELECT * FROM glaze_batches ORDER BY id DESC")}
    finally:
        conn.close()


@router.post("")
def create_glaze(body: GlazeIn, user=Depends(auth.current_user)):
    conn = db.connect()
    try:
        cur = conn.execute(
            "INSERT INTO glaze_batches(batch_no, formula, status, note) VALUES (?,?,?,?)",
            (body.batch_no, body.formula, "open", body.note),
        )
        gid = cur.lastrowid
        db.audit(conn, user["username"], "glaze.create", f"glaze:{gid}", body.model_dump())
        conn.commit()
        return db.one(conn, "SELECT * FROM glaze_batches WHERE id=?", (gid,))
    finally:
        conn.close()


@router.post("/{glaze_id}/close")
def close_glaze(glaze_id: int, user=Depends(auth.current_user)):
    conn = db.connect()
    try:
        row = db.one(conn, "SELECT * FROM glaze_batches WHERE id=?", (glaze_id,))
        if not row:
            raise HTTPException(status_code=404, detail="釉料批次不存在")
        conn.execute("UPDATE glaze_batches SET status='closed' WHERE id=?", (glaze_id,))
        db.audit(conn, user["username"], "glaze.close", f"glaze:{glaze_id}", {})
        conn.commit()
        return db.one(conn, "SELECT * FROM glaze_batches WHERE id=?", (glaze_id,))
    finally:
        conn.close()
