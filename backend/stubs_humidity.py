"""窑内湿度空桩。"""
from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from backend import auth, db

router = APIRouter(prefix="/api/stubs/humidity", tags=["stubs"])


class HumidityPatch(BaseModel):
    connected: bool
    rh_pct: float | None = None


def ensure_row(conn) -> None:
    if not db.one(conn, "SELECT id FROM stub_humidity WHERE id=1"):
        conn.execute(
            "INSERT INTO stub_humidity(id, connected, rh_pct, updated_at) VALUES (1,0,NULL,NULL)"
        )


@router.get("")
def get_humidity(_user=Depends(auth.current_user)):
    conn = db.connect()
    try:
        ensure_row(conn)
        conn.commit()
        return db.one(conn, "SELECT * FROM stub_humidity WHERE id=1")
    finally:
        conn.close()


@router.post("")
def patch_humidity(body: HumidityPatch, user=Depends(auth.current_user)):
    conn = db.connect()
    try:
        ensure_row(conn)
        conn.execute(
            "UPDATE stub_humidity SET connected=?, rh_pct=?, updated_at=? WHERE id=1",
            (1 if body.connected else 0, body.rh_pct, datetime.now(timezone.utc).isoformat()),
        )
        db.audit(conn, user["username"], "stub.humidity", "stub_humidity", body.model_dump())
        conn.commit()
        return db.one(conn, "SELECT * FROM stub_humidity WHERE id=1")
    finally:
        conn.close()


def is_connected(conn) -> bool:
    ensure_row(conn)
    row = db.one(conn, "SELECT * FROM stub_humidity WHERE id=1")
    return bool(row and row["connected"])
