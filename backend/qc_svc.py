"""检选质量指标计算。"""
from __future__ import annotations

from fastapi import APIRouter, Depends

from backend import auth, db
from backend import rules

router = APIRouter(prefix="/api/qc", tags=["qc"])


@router.get("/grade-mix")
def grade_mix(_user=Depends(auth.current_user)):
    conn = db.connect()
    try:
        rows = db.rows(
            conn,
            "SELECT grade, COUNT(*) AS lots, COALESCE(SUM(qty),0) AS qty FROM inspect_lots GROUP BY grade",
        )
        scored = []
        for r in rows:
            scored.append(
                {
                    **r,
                    "score": rules.lot_value_score(r["grade"], int(r["qty"] or 0)),
                }
            )
        return {"items": scored}
    finally:
        conn.close()


@router.get("/seal-alignment")
def seal_alignment(_user=Depends(auth.current_user)):
    conn = db.connect()
    try:
        total = db.one(conn, "SELECT COUNT(*) AS c FROM inspect_lots")
        aligned = db.one(conn, "SELECT COUNT(*) AS c FROM inspect_lots WHERE aligned_seal=1")
        t = int(total["c"]) if total else 0
        a = int(aligned["c"]) if aligned else 0
        return {"total": t, "aligned": a, "rate": (a / t) if t else 1.0}
    finally:
        conn.close()
