"""窑次写口争用锁。"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from backend import auth, db

router = APIRouter(prefix="/api/locks", tags=["locks"])


class AcquireIn(BaseModel):
    lock_key: str
    ttl_seconds: int = 120


@router.get("")
def list_locks(_user=Depends(auth.current_user)):
    conn = db.connect()
    try:
        return {
            "holders": db.rows(conn, "SELECT * FROM lock_holders"),
            "traces": db.rows(conn, "SELECT * FROM contention_traces ORDER BY id DESC LIMIT 50"),
        }
    finally:
        conn.close()


@router.post("/acquire")
def acquire(body: AcquireIn, user=Depends(auth.current_user)):
    conn = db.connect()
    try:
        now = datetime.now(timezone.utc)
        holder = db.one(conn, "SELECT * FROM lock_holders WHERE lock_key=?", (body.lock_key,))
        if holder and holder["holder"] != user["username"]:
            exp = holder.get("expires_at")
            if exp and datetime.fromisoformat(exp) > now:
                conn.execute(
                    "INSERT INTO contention_traces(lock_key, actor, result, created_at) VALUES (?,?,?,?)",
                    (body.lock_key, user["username"], "lost", now.isoformat()),
                )
                conn.commit()
                raise HTTPException(status_code=409, detail="锁被占用")
        gen = (holder["generation"] + 1) if holder else 1
        expires = (now + timedelta(seconds=body.ttl_seconds)).isoformat()
        conn.execute(
            """
            INSERT INTO lock_holders(lock_key, holder, generation, expires_at)
            VALUES (?,?,?,?)
            ON CONFLICT(lock_key) DO UPDATE SET holder=excluded.holder,
              generation=excluded.generation, expires_at=excluded.expires_at
            """,
            (body.lock_key, user["username"], gen, expires),
        )
        conn.execute(
            "INSERT INTO contention_traces(lock_key, actor, result, created_at) VALUES (?,?,?,?)",
            (body.lock_key, user["username"], "won", now.isoformat()),
        )
        conn.commit()
        return {"lock_key": body.lock_key, "holder": user["username"], "generation": gen, "expires_at": expires}
    finally:
        conn.close()


@router.post("/release")
def release(lock_key: str, user=Depends(auth.current_user)):
    conn = db.connect()
    try:
        holder = db.one(conn, "SELECT * FROM lock_holders WHERE lock_key=?", (lock_key,))
        if not holder:
            return {"ok": True}
        if holder["holder"] != user["username"]:
            raise HTTPException(status_code=403, detail="非持锁人")
        conn.execute("DELETE FROM lock_holders WHERE lock_key=?", (lock_key,))
        conn.commit()
        return {"ok": True}
    finally:
        conn.close()


def require_holder(conn, lock_key: str, username: str) -> dict:
    holder = db.one(conn, "SELECT * FROM lock_holders WHERE lock_key=?", (lock_key,))
    if not holder or holder["holder"] != username:
        raise HTTPException(status_code=409, detail="未持锁不得写正式")
    return holder
