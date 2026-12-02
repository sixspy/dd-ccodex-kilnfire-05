"""成品货位入仓：检选批次驱动。

kilnfire-05 能力主链：检选未对齐封存窑次禁入仓。

本模块是正式货位入仓的**唯一写口**（禁第三路），甲路径口径：
1. 写口必须持有并发段占位互斥键 ``检选入仓互斥``（原子抢键见 locks_svc）；
2. 双外键核对：入仓行同时落 ``inspect_lot_id``（检选版本）与
   ``seal_id``（封存代次 -> curve_seals.id），且 ``seal_id`` 必须等于该检选
   版本登记时对齐的 ``inspect_lots.aligned_seal_id``，代次所属窑次必须一致；
3. 对齐校验、warehouse_puts 插入、warehouse_slots.used 累加、审计在同一事务
   提交；任一不满足 -> 409，事务回滚/仅落拒绝审计，正式货位册零入仓行、
   货位 used 零增。

``GET /api/warehouse`` 额外回传每个检选批次的 ``align_ok/enterable`` 投影，
供货位仓页把未对齐批次明确映为「未对齐·禁入仓」而不是可入仓假绿。
"""
from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from backend import auth, db
from backend import locks_svc

router = APIRouter(prefix="/api/warehouse", tags=["warehouse"])

#: kilnfire-05 并发段占位键（题面钉死；入仓写口唯一互斥键，禁止改名/另开写路）
ENTRY_MUTEX_KEY = "检选入仓互斥"


class BayIn(BaseModel):
    bay_code: str
    capacity: int = Field(gt=0, le=100000)


class PutIn(BaseModel):
    inspect_lot_id: int
    bay_code: str
    qty: int = Field(gt=0)


@router.get("")
def overview(_user=Depends(auth.current_user)):
    conn = db.connect()
    try:
        lots = db.rows(
            conn,
            """
            SELECT i.id, i.firing_id, i.grade, i.qty, i.aligned_seal, i.aligned_seal_id,
                   i.created_at, i.operator, i.note,
                   f.run_no, f.sealed AS firing_sealed,
                   s.id AS seal_id, s.seal_token, s.sealed_at AS seal_generation_at,
                   CASE
                     WHEN i.aligned_seal = 1
                      AND i.aligned_seal_id IS NOT NULL
                      AND s.id = i.aligned_seal_id
                      AND s.firing_id = i.firing_id
                     THEN 1 ELSE 0
                   END AS align_ok
            FROM inspect_lots i
            JOIN firings f ON f.id = i.firing_id
            LEFT JOIN curve_seals s ON s.id = i.aligned_seal_id
            ORDER BY i.id DESC
            """,
        )
        for lot in lots:
            # 页面唯一可入仓判据：双外键齐全且代次一致（不看孤立的 aligned_seal 标志）
            lot["align_ok"] = bool(lot["align_ok"])
            lot["enterable"] = lot["align_ok"]
        return {
            "bays": db.rows(conn, "SELECT * FROM warehouse_slots ORDER BY bay_code"),
            "puts": db.rows(
                conn,
                """
                SELECT p.*, l.grade AS lot_grade, f.run_no
                FROM warehouse_puts p
                LEFT JOIN inspect_lots l ON l.id = p.inspect_lot_id
                LEFT JOIN firings f ON f.id = l.firing_id
                ORDER BY p.id DESC LIMIT 100
                """,
            ),
            "lots": lots,
        }
    finally:
        conn.close()


@router.post("/bays")
def create_bay(body: BayIn, user=Depends(auth.current_user)):
    conn = db.connect()
    try:
        cur = conn.execute(
            "INSERT INTO warehouse_slots(bay_code, capacity, used) VALUES (?,?,0)",
            (body.bay_code, body.capacity),
        )
        db.audit(conn, user["username"], "warehouse.bay", f"bay:{body.bay_code}", body.model_dump())
        conn.commit()
        return db.one(conn, "SELECT * FROM warehouse_slots WHERE id=?", (cur.lastrowid,))
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


@router.post("/puts")
def put_stock(body: PutIn, user=Depends(auth.current_user)):
    conn = db.connect()
    try:
        # 写口第一闸：必须持有「检选入仓互斥」。抢键败路只写争用痕，到不了本函数。
        locks_svc.require_holder(conn, ENTRY_MUTEX_KEY, user["username"])

        lot = db.one(conn, "SELECT * FROM inspect_lots WHERE id=?", (body.inspect_lot_id,))
        if not lot:
            raise HTTPException(status_code=404, detail="检选批次不存在")

        # 双外键核对：检选版本 -> 封存代次，且代次与检选登记的 aligned_seal_id 同代次
        aligned_seal_id = lot.get("aligned_seal_id")
        seal = None
        if aligned_seal_id is not None:
            seal = db.one(conn, "SELECT * FROM curve_seals WHERE id=?", (aligned_seal_id,))

        align_ok = (
            int(lot.get("aligned_seal") or 0) == 1
            and aligned_seal_id is not None
            and seal is not None
            and int(seal["id"]) == int(aligned_seal_id)
            and int(seal["firing_id"]) == int(lot["firing_id"])
        )
        if not align_ok:
            # 未对齐想入仓：只落拒绝审计（可追），业务表零写入后整笔拒绝
            db.audit(
                conn,
                user["username"],
                "warehouse.align_denied",
                f"lot:{body.inspect_lot_id}",
                {
                    "reason": "检选版本与封存代次双外键不齐或错位，货位零写入",
                    "inspect_lot_id": body.inspect_lot_id,
                    "firing_id": lot["firing_id"],
                    "aligned_seal": lot.get("aligned_seal"),
                    "aligned_seal_id": aligned_seal_id,
                },
            )
            conn.commit()
            raise HTTPException(
                status_code=409,
                detail="检选版本与封存代次未对齐，双外键不齐，货位零写入、禁止入仓",
            )

        bay = db.one(conn, "SELECT * FROM warehouse_slots WHERE bay_code=?", (body.bay_code,))
        if not bay:
            raise HTTPException(status_code=404, detail="货位不存在")
        if bay["used"] + body.qty > bay["capacity"]:
            raise HTTPException(status_code=409, detail="货位容量不足")

        now = datetime.now(timezone.utc).isoformat()
        cur = conn.execute(
            """
            INSERT INTO warehouse_puts(inspect_lot_id, seal_id, bay_code, qty, created_at)
            VALUES (?,?,?,?,?)
            """,
            (body.inspect_lot_id, seal["id"], body.bay_code, body.qty, now),
        )
        put_id = cur.lastrowid
        conn.execute(
            "UPDATE warehouse_slots SET used=used+? WHERE bay_code=?",
            (body.qty, body.bay_code),
        )
        db.audit(
            conn,
            user["username"],
            "warehouse.put",
            f"bay:{body.bay_code}",
            {
                "put_id": put_id,
                "inspect_lot_id": body.inspect_lot_id,
                "seal_id": seal["id"],
                "seal_token": seal["seal_token"],
                "bay_code": body.bay_code,
                "qty": body.qty,
                "mutex_key": ENTRY_MUTEX_KEY,
            },
        )
        # 对齐校验 + 入仓行 + 货位累加 + 审计同事务提交（甲口径）
        conn.commit()
        return {
            "ok": True,
            "put_id": put_id,
            "inspect_lot_id": body.inspect_lot_id,
            "seal_id": seal["id"],
            "mutex_key": ENTRY_MUTEX_KEY,
        }
    except HTTPException:
        conn.rollback()
        raise
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()
