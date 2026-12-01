"""窑炉主档。"""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from backend import auth, db

router = APIRouter(prefix="/api/kilns", tags=["kilns"])


class KilnIn(BaseModel):
    code: str = Field(min_length=2, max_length=32)
    name: str
    max_temp_c: float = Field(gt=200, lt=1600)


@router.get("")
def list_kilns(_user=Depends(auth.current_user)):
    conn = db.connect()
    try:
        return {"items": db.rows(conn, "SELECT * FROM kilns ORDER BY code")}
    finally:
        conn.close()


@router.post("")
def create_kiln(body: KilnIn, user=Depends(auth.current_user)):
    conn = db.connect()
    try:
        try:
            cur = conn.execute(
                "INSERT INTO kilns(code, name, max_temp_c, status) VALUES (?,?,?,?)",
                (body.code, body.name, body.max_temp_c, "idle"),
            )
        except Exception as exc:  # noqa: BLE001
            raise HTTPException(status_code=400, detail=f"窑炉编号冲突: {exc}") from exc
        kid = cur.lastrowid
        db.audit(conn, user["username"], "kiln.create", f"kiln:{kid}", body.model_dump())
        conn.commit()
        return db.one(conn, "SELECT * FROM kilns WHERE id=?", (kid,))
    finally:
        conn.close()


@router.post("/{kiln_id}/status")
def set_status(kiln_id: int, status: str, user=Depends(auth.current_user)):
    if status not in {"idle", "firing", "cooling", "maintenance"}:
        raise HTTPException(status_code=400, detail="非法状态")
    conn = db.connect()
    try:
        row = db.one(conn, "SELECT * FROM kilns WHERE id=?", (kiln_id,))
        if not row:
            raise HTTPException(status_code=404, detail="窑炉不存在")
        conn.execute("UPDATE kilns SET status=? WHERE id=?", (status, kiln_id))
        db.audit(conn, user["username"], "kiln.status", f"kiln:{kiln_id}", {"status": status})
        conn.commit()
        return db.one(conn, "SELECT * FROM kilns WHERE id=?", (kiln_id,))
    finally:
        conn.close()


def require_kiln(conn, kiln_id: int) -> dict:
    row = db.one(conn, "SELECT * FROM kilns WHERE id=?", (kiln_id,))
    if not row:
        raise HTTPException(status_code=404, detail="窑炉不存在")
    return row
