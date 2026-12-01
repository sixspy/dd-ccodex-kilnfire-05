"""操作审计只读。

封存、检选、入仓等关键写动作应在此可追；页面不提供篡改入口。
"""
from __future__ import annotations

from fastapi import APIRouter, Depends

from backend import auth, db

router = APIRouter(prefix="/api/audit", tags=["audit"])


@router.get("")
def list_audit(limit: int = 100, _user=Depends(auth.current_user)):
    conn = db.connect()
    try:
        lim = max(1, min(limit, 500))
        return {
            "items": db.rows(
                conn,
                f"SELECT * FROM audit_events ORDER BY id DESC LIMIT {lim}",
            )
        }
    finally:
        conn.close()
