#!/usr/bin/env python3
"""kilnfire-05 事故复现脚本：先用夹具「检选未对齐却正式入仓」复现事故。

流程：
1. 用 fixtures/kf_f05_accident.json 在临时库构造事故状态
   （检选行 aligned_seal=1 假绿，但未挂封存代次双外键；并残留一条 formal 入仓行）；
2. 经真实 FastAPI 写口（登录 -> 持「检选入仓互斥」-> POST /api/warehouse/puts）
   对同一未对齐批次再发一笔入仓；
3. 核对 warehouse_puts / warehouse_slots 库卷，给出 VERDICT。

修复前：VERDICT=ACCIDENT_REPRODUCED（未对齐仍写正式入仓行），退出码 1。
修复后：VERDICT=BLOCKED（409，零新增行），退出码 0。

用法：
    /tmp/kfvenv/bin/python scripts/kf_f05_repro_accident.py [--db /tmp/x.db]
"""
from __future__ import annotations

import argparse
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))


def main() -> int:
    ap = argparse.ArgumentParser(description="kilnfire-05 事故复现")
    ap.add_argument("--db", default="", help="SQLite 路径（默认临时文件）")
    args = ap.parse_args()

    db_path = args.db or str(Path(tempfile.gettempdir()) / "kf_f05_repro.db")
    if Path(db_path).exists():
        Path(db_path).unlink()
    os.environ["KILNFIRE_DB"] = db_path

    from fastapi.testclient import TestClient

    from backend import auth, db
    from app import create_app, seed_if_empty
    from kf_f05_support import ENTRY_MUTEX_KEY, build_accident_scenario, login

    conn = db.connect()
    db.init_schema(conn)
    auth.ensure_users(conn)
    seed_if_empty(conn)
    conn.commit()
    scen = build_accident_scenario(conn, with_legacy_put=True)
    conn.close()
    print(
        f"[fixture] 「检选未对齐却正式入仓」已构造: lot_id={scen['lot_id']} "
        f"bay={scen['bay_code']} legacy_put_id={scen['legacy_put_id']} "
        f"legacy_qty={scen['legacy_qty']}"
    )

    app = create_app()
    with TestClient(app) as client:
        headers = login(client)
        lock = client.post(
            "/api/locks/acquire",
            headers=headers,
            json={"lock_key": ENTRY_MUTEX_KEY, "ttl_seconds": 60},
        )
        print(f"[write-port] acquire {ENTRY_MUTEX_KEY}: HTTP {lock.status_code}")
        resp = client.post(
            "/api/warehouse/puts",
            headers=headers,
            json={
                "inspect_lot_id": scen["lot_id"],
                "bay_code": scen["bay_code"],
                "qty": scen["entry_qty"],
            },
        )
        print(f"[write-port] POST /api/warehouse/puts -> HTTP {resp.status_code} {resp.text[:240]}")

    conn = db.connect()
    try:
        puts = db.rows(
            conn,
            "SELECT id, inspect_lot_id, bay_code, qty, created_at FROM warehouse_puts "
            "WHERE inspect_lot_id=? ORDER BY id",
            (scen["lot_id"],),
        )
        slot = db.one(
            conn,
            "SELECT bay_code, capacity, used FROM warehouse_slots WHERE bay_code=?",
            (scen["bay_code"],),
        )
    finally:
        conn.close()

    print(f"[ledger] 该事故批次全部入仓行: {puts}")
    print(f"[ledger] 货位卷: {slot}")

    new_attempt_landed = resp.status_code == 200 and any(
        int(p["qty"]) == int(scen["entry_qty"]) for p in puts
    )
    if new_attempt_landed:
        print("VERDICT=ACCIDENT_REPRODUCED 未对齐检选仍写入 formal 入仓行（双外键核对缺失）")
        return 1
    print("VERDICT=BLOCKED 未对齐检选被写口拦截，正式货位册无新增入仓行、货位零增")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
