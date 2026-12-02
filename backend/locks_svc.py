"""窑次写口争用锁。

kilnfire-05 并发段：占位键「检选入仓互斥」的抢键必须原子。

实现口径：抢键事务一开始就 ``BEGIN IMMEDIATE`` 取得 SQLite 写锁，把
「判活 -> 认领/刷新 -> 记 won 痕 -> 提交」整个临界区串行化。并发抢键者的
``BEGIN IMMEDIATE`` 会在 busy_timeout 内排队，前一个事务提交后它才看到最新
持锁人，因此不可能出现 check-then-act 双成，也不存在 UPSERT 条件 WHERE 在
并发重放时被绕过的窗口：
- 无主 / 持锁人就是自己（同路刷新代次与 TTL，兼容页面每次提交前重取）/ 锁已过期
  -> 认领成功，记 won 争用痕；
- 被其他存活持锁人占据 -> 本路只记 lost 争用痕并抛 409（正式货位写口另有
  require_holder 兜底，败路零写）。
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from backend import auth, db

router = APIRouter(prefix="/api/locks", tags=["locks"])


class AcquireIn(BaseModel):
    lock_key: str
    ttl_seconds: int = 120


def _holder_live(holder: dict | None, now: datetime) -> bool:
    if not holder:
        return False
    exp = holder.get("expires_at")
    if not exp:
        return True
    try:
        return datetime.fromisoformat(exp) > now
    except ValueError:
        return True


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
        # 立即取写锁：所有抢同一键的事务在此串行，杜绝并发双认领
        conn.execute("BEGIN IMMEDIATE")
        now = datetime.now(timezone.utc)
        now_iso = now.isoformat()
        expires = (now + timedelta(seconds=body.ttl_seconds)).isoformat()

        holder = db.one(conn, "SELECT * FROM lock_holders WHERE lock_key=?", (body.lock_key,))
        if holder and holder["holder"] != user["username"] and _holder_live(holder, now):
            # 败路：仅记争用痕，不触碰任何正式业务表
            conn.execute(
                "INSERT INTO contention_traces(lock_key, actor, result, created_at) VALUES (?,?,?,?)",
                (body.lock_key, user["username"], "lost", now_iso),
            )
            conn.commit()
            raise HTTPException(status_code=409, detail="锁被占用")

        if holder:
            # 同持锁人重取（刷新 TTL/代次）或接管已过期锁
            conn.execute(
                "UPDATE lock_holders SET holder=?, generation=generation+1, expires_at=? WHERE lock_key=?",
                (user["username"], expires, body.lock_key),
            )
            generation = int(holder["generation"]) + 1
        else:
            conn.execute(
                "INSERT INTO lock_holders(lock_key, holder, generation, expires_at) VALUES (?,?,1,?)",
                (body.lock_key, user["username"], expires),
            )
            generation = 1

        conn.execute(
            "INSERT INTO contention_traces(lock_key, actor, result, created_at) VALUES (?,?,?,?)",
            (body.lock_key, user["username"], "won", now_iso),
        )
        conn.commit()
        return {
            "lock_key": body.lock_key,
            "holder": user["username"],
            "generation": generation,
            "expires_at": expires,
        }
    except HTTPException:
        conn.rollback()
        raise
    except Exception:
        conn.rollback()
        raise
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
