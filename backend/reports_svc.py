"""窑次报表汇总（只读）。"""
from __future__ import annotations

from fastapi import APIRouter, Depends

from backend import auth, db
from backend import history_samples

router = APIRouter(prefix="/api/reports", tags=["reports"])


@router.get("/history-samples")
def history(_user=Depends(auth.current_user)):
    return {"items": history_samples.SAMPLES, "summary": history_samples.summarize_history()}


@router.get("/summary")
def summary(_user=Depends(auth.current_user)):
    conn = db.connect()
    try:
        by_state = db.rows(
            conn,
            "SELECT state, COUNT(*) AS c FROM firings GROUP BY state",
        )
        sealed = db.one(conn, "SELECT COUNT(*) AS c FROM firings WHERE sealed=1")
        lots = db.one(conn, "SELECT COUNT(*) AS c, COALESCE(SUM(qty),0) AS qty FROM inspect_lots")
        peaks = db.rows(
            conn,
            """
            SELECT f.run_no, s.peak_c, s.point_count
            FROM curve_seals s JOIN firings f ON f.id=s.firing_id
            ORDER BY s.id DESC LIMIT 20
            """,
        )
        return {
            "by_state": by_state,
            "sealed_count": sealed["c"] if sealed else 0,
            "inspect_lots": lots["c"] if lots else 0,
            "inspect_qty": lots["qty"] if lots else 0,
            "recent_peaks": peaks,
        }
    finally:
        conn.close()


@router.get("/glaze-usage")
def glaze_usage(_user=Depends(auth.current_user)):
    conn = db.connect()
    try:
        return {
            "items": db.rows(
                conn,
                """
                SELECT g.batch_no, g.status, COUNT(f.id) AS firing_count
                FROM glaze_batches g
                LEFT JOIN firings f ON f.glaze_batch_id=g.id
                GROUP BY g.id
                ORDER BY g.id DESC
                """,
            )
        }
    finally:
        conn.close()
