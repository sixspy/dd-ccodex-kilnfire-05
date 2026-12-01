"""窑车装窑编组。"""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from backend import auth, db

router = APIRouter(prefix="/api/carts", tags=["carts"])


class CartIn(BaseModel):
    code: str
    shelf_tiers: int = Field(ge=1, le=12)


@router.get("")
def list_carts(_user=Depends(auth.current_user)):
    conn = db.connect()
    try:
        return {"items": db.rows(conn, "SELECT * FROM carts ORDER BY code")}
    finally:
        conn.close()


@router.post("")
def create_cart(body: CartIn, user=Depends(auth.current_user)):
    conn = db.connect()
    try:
        cur = conn.execute(
            "INSERT INTO carts(code, shelf_tiers, status) VALUES (?,?,?)",
            (body.code, body.shelf_tiers, "idle"),
        )
        cid = cur.lastrowid
        db.audit(conn, user["username"], "cart.create", f"cart:{cid}", body.model_dump())
        conn.commit()
        return db.one(conn, "SELECT * FROM carts WHERE id=?", (cid,))
    finally:
        conn.close()


@router.post("/{cart_id}/occupy")
def occupy(cart_id: int, user=Depends(auth.current_user)):
    conn = db.connect()
    try:
        row = db.one(conn, "SELECT * FROM carts WHERE id=?", (cart_id,))
        if not row:
            raise HTTPException(status_code=404, detail="窑车不存在")
        if row["status"] == "loaded":
            raise HTTPException(status_code=409, detail="窑车已装窑")
        conn.execute("UPDATE carts SET status='loaded' WHERE id=?", (cart_id,))
        db.audit(conn, user["username"], "cart.occupy", f"cart:{cart_id}", {})
        conn.commit()
        return db.one(conn, "SELECT * FROM carts WHERE id=?", (cart_id,))
    finally:
        conn.close()


@router.post("/{cart_id}/release")
def release(cart_id: int, user=Depends(auth.current_user)):
    conn = db.connect()
    try:
        conn.execute("UPDATE carts SET status='idle' WHERE id=?", (cart_id,))
        db.audit(conn, user["username"], "cart.release", f"cart:{cart_id}", {})
        conn.commit()
        return db.one(conn, "SELECT * FROM carts WHERE id=?", (cart_id,))
    finally:
        conn.close()
