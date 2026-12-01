"""装窑明细：匣钵/棚板占用（独立模块，便于 H2 跨模块）。"""
from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from backend import auth, db

router = APIRouter(prefix="/api/loading", tags=["loading"])


def ensure_tables(conn) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS loading_lines (
          id INTEGER PRIMARY KEY,
          cart_id INTEGER NOT NULL,
          firing_id INTEGER,
          sagger_code TEXT NOT NULL,
          tier INTEGER NOT NULL,
          piece_count INTEGER NOT NULL,
          created_at TEXT NOT NULL
        )
        """
    )


class LineIn(BaseModel):
    cart_id: int
    firing_id: int | None = None
    sagger_code: str
    tier: int = Field(ge=1, le=20)
    piece_count: int = Field(gt=0, le=500)


@router.get("")
def list_lines(cart_id: int | None = None, _user=Depends(auth.current_user)):
    conn = db.connect()
    try:
        ensure_tables(conn)
        conn.commit()
        if cart_id is None:
            return {"items": db.rows(conn, "SELECT * FROM loading_lines ORDER BY id DESC LIMIT 200")}
        return {
            "items": db.rows(
                conn,
                "SELECT * FROM loading_lines WHERE cart_id=? ORDER BY tier, id",
                (cart_id,),
            )
        }
    finally:
        conn.close()


@router.post("")
def add_line(body: LineIn, user=Depends(auth.current_user)):
    conn = db.connect()
    try:
        ensure_tables(conn)
        cart = db.one(conn, "SELECT * FROM carts WHERE id=?", (body.cart_id,))
        if not cart:
            raise HTTPException(status_code=404, detail="窑车不存在")
        if body.tier > cart["shelf_tiers"]:
            raise HTTPException(status_code=400, detail="层位超过窑车层数")
        now = datetime.now(timezone.utc).isoformat()
        cur = conn.execute(
            """
            INSERT INTO loading_lines(cart_id, firing_id, sagger_code, tier, piece_count, created_at)
            VALUES (?,?,?,?,?,?)
            """,
            (body.cart_id, body.firing_id, body.sagger_code, body.tier, body.piece_count, now),
        )
        db.audit(conn, user["username"], "loading.add", f"cart:{body.cart_id}", body.model_dump())
        conn.commit()
        return db.one(conn, "SELECT * FROM loading_lines WHERE id=?", (cur.lastrowid,))
    finally:
        conn.close()


@router.get("/density/{cart_id}")
def density(cart_id: int, _user=Depends(auth.current_user)):
    conn = db.connect()
    try:
        ensure_tables(conn)
        conn.commit()
        cart = db.one(conn, "SELECT * FROM carts WHERE id=?", (cart_id,))
        if not cart:
            raise HTTPException(status_code=404, detail="窑车不存在")
        lines = db.rows(conn, "SELECT * FROM loading_lines WHERE cart_id=?", (cart_id,))
        pieces = sum(int(x["piece_count"]) for x in lines)
        return {
            "cart": cart,
            "line_count": len(lines),
            "piece_count": pieces,
            "avg_per_tier": round(pieces / max(cart["shelf_tiers"], 1), 2),
        }
    finally:
        conn.close()
