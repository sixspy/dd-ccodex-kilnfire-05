"""kilnfire-05 共用夹具与场景构造。

题号 kilnfire-05 · 能力主链：检选未对齐封存窑次禁入仓。

本模块只提供：
- 事故夹具「检选未对齐却正式入仓」的声明式读取（fixtures/kf_f05_accident.json）
- 在临时库中构造事故状态（检选版本与封存代次双外键缺失/错位 + 残留正式入仓行）
- 登录头、表结构探测等小工具

三个红测文件：
- tests/kf_f05_align_wh.py   甲口径：未对齐仍插 formal 入仓行 -> 必须同事务拦截、零行
- tests/kf_f05_mirage_bay.py 乙口径（页面投影）：货位仓页不得把未对齐映成可入仓假绿
- tests/kf_f05_race_in.py    并发段：两路抢占位键「检选入仓互斥」不得无锁双成
"""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
FIXTURE_JSON = ROOT / "fixtures" / "kf_f05_accident.json"
WAREHOUSE_VIEW_JS = ROOT / "frontend" / "js" / "views" / "warehouse_bay.js"
INSPECT_VIEW_JS = ROOT / "frontend" / "js" / "views" / "inspect_desk.js"

#: 并发段占位键（题面钉死，不得改名、不得加第三路写口）
ENTRY_MUTEX_KEY = "检选入仓互斥"
INSPECT_LOCK_KEY = "inspect-write"
CHIEF = {"username": "chief", "password": "kiln-demo"}
INSPECTOR = {"username": "inspector", "password": "kiln-demo"}


def load_case() -> dict[str, Any]:
    return json.loads(FIXTURE_JSON.read_text(encoding="utf-8"))


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def table_columns(conn, table: str) -> set[str]:
    return {row[1] for row in conn.execute(f"PRAGMA table_info({table})").fetchall()}


def login(client, username: str = "chief", password: str = "kiln-demo") -> dict[str, str]:
    r = client.post("/api/login", json={"username": username, "password": password})
    assert r.status_code == 200, f"登录失败 {username}: {r.status_code} {r.text}"
    return {"Authorization": f"Bearer {r.json()['token']}"}


def ensure_bay(conn, bay_code: str, capacity: int = 500) -> None:
    row = conn.execute("SELECT id FROM warehouse_slots WHERE bay_code=?", (bay_code,)).fetchone()
    if not row:
        conn.execute(
            "INSERT INTO warehouse_slots(bay_code, capacity, used) VALUES (?,?,0)",
            (bay_code, capacity),
        )


def build_accident_scenario(conn, case: dict | None = None, *, with_legacy_put: bool = True) -> dict[str, Any]:
    """构造事故夹具「检选未对齐却正式入仓」。

    关键错位：检选行 ``aligned_seal=1``（页面/旧仓口只看这个标志 -> 假绿），
    但检选版本没有挂到封存代次（新列 ``aligned_seal_id`` 为 NULL；旧库无此列）。

    若 ``with_legacy_put`` 为真，再按事故描述落一条残留 formal 入仓行
    （``warehouse_puts`` 双外键之封存代次缺失）并累加货位 used，模拟已发生的事故库卷。
    """
    case = case or load_case()
    lot_cfg = case["accident_lot"]
    bay_code = case["bay"]["bay_code"]
    capacity = int(case["bay"].get("capacity", 500))
    firing_id = int(case["sealed_firing"]["seed_firing_id"])
    ensure_bay(conn, bay_code, capacity)

    lot_cols = table_columns(conn, "inspect_lots")
    if "aligned_seal_id" in lot_cols:
        cur = conn.execute(
            """
            INSERT INTO inspect_lots(firing_id, grade, qty, aligned_seal, aligned_seal_id,
                                     created_at, operator, note)
            VALUES (?,?,?,1,NULL,?,?,?)
            """,
            (firing_id, lot_cfg["grade"], int(lot_cfg["qty"]), now_iso(),
             lot_cfg.get("operator", "kf_f05_fixture"), lot_cfg.get("note", "")),
        )
    else:  # 修复前旧表结构：只有假绿标志位
        cur = conn.execute(
            """
            INSERT INTO inspect_lots(firing_id, grade, qty, aligned_seal, created_at, operator, note)
            VALUES (?,?,?,1,?,?,?)
            """,
            (firing_id, lot_cfg["grade"], int(lot_cfg["qty"]), now_iso(),
             lot_cfg.get("operator", "kf_f05_fixture"), lot_cfg.get("note", "")),
        )
    lot_id = int(cur.lastrowid)

    bay_before = conn.execute(
        "SELECT used FROM warehouse_slots WHERE bay_code=?", (bay_code,)
    ).fetchone()[0]

    legacy_put_id = None
    legacy_qty = 0
    if with_legacy_put:
        legacy_qty = int(case["legacy_formal_put"]["qty"])
        put_cols = table_columns(conn, "warehouse_puts")
        if "seal_id" in put_cols:
            cur = conn.execute(
                """
                INSERT INTO warehouse_puts(inspect_lot_id, seal_id, bay_code, qty, created_at)
                VALUES (?,NULL,?,?,?)
                """,
                (lot_id, bay_code, legacy_qty, now_iso()),
            )
        else:
            cur = conn.execute(
                """
                INSERT INTO warehouse_puts(inspect_lot_id, bay_code, qty, created_at)
                VALUES (?,?,?,?)
                """,
                (lot_id, bay_code, legacy_qty, now_iso()),
            )
        legacy_put_id = int(cur.lastrowid)
        conn.execute(
            "UPDATE warehouse_slots SET used=used+? WHERE bay_code=?",
            (legacy_qty, bay_code),
        )
    conn.commit()

    return {
        "case_id": case["case_id"],
        "lot_id": lot_id,
        "bay_code": bay_code,
        "firing_id": firing_id,
        "bay_before_used": int(bay_before),
        "legacy_put_id": legacy_put_id,
        "legacy_qty": legacy_qty,
        "entry_qty": int(case["entry_attempt"]["qty"]),
    }


def build_mismatched_generation_lot(conn) -> dict[str, Any]:
    """构造显式代次错位：检选批次属于窑次 F1，却挂到另一封存代次 S2。

    仅在修复后带双外键列的表上可用；修复前调用会因缺列报错（目标契约测试）。
    """
    alt = load_case()["alt_sealed_firing"]
    now = now_iso()
    # 第二封存窑次（直接落库，绕开 API 以便夹具自足）
    cur = conn.execute(
        """
        INSERT INTO firings(kiln_id, cart_id, glaze_batch_id, run_no, state, sealed,
                            sealed_at, target_peak_c, created_at, note)
        VALUES (?,?,NULL,?,'sealed',1,?,1240,?,?)
        """,
        (alt["kiln_id"], alt["cart_id"], alt["run_no"], now, now, alt["note"]),
    )
    alt_firing_id = int(cur.lastrowid)
    cur = conn.execute(
        """
        INSERT INTO curve_seals(firing_id, seal_token, point_count, peak_c, sealed_by, sealed_at)
        VALUES (?,?,?,1240,'kf_f05_fixture',?)
        """,
        (alt_firing_id, f"kf05-alt-{alt_firing_id}", 3, now),
    )
    alt_seal_id = int(cur.lastrowid)
    # 检选行绑定窑次 1 的货，却挂 alt_seal_id（属于 alt_firing_id）-> 双外键核对不齐
    cur = conn.execute(
        """
        INSERT INTO inspect_lots(firing_id, grade, qty, aligned_seal, aligned_seal_id,
                                 created_at, operator, note)
        VALUES (1,'次品',6,1,?,?,?,'kilnfire-05 显式代次错位夹具')
        """,
        (alt_seal_id, now, "kf_f05_fixture"),
    )
    conn.commit()
    return {"lot_id": int(cur.lastrowid), "alt_firing_id": alt_firing_id, "alt_seal_id": alt_seal_id}


def create_aligned_lot_via_api(client, headers: dict[str, str], firing_id: int = 1,
                               grade: str = "合格", qty: int = 20) -> dict[str, Any]:
    """走正式检选写口创建一个真实对齐封存代次的检选批次（修复后会落 aligned_seal_id）。"""
    r = client.post(
        "/api/locks/acquire",
        headers=headers,
        json={"lock_key": INSPECT_LOCK_KEY, "ttl_seconds": 120},
    )
    assert r.status_code == 200, r.text
    r = client.post(
        "/api/inspect",
        headers=headers,
        json={
            "firing_id": firing_id,
            "grade": grade,
            "qty": qty,
            "mode": "formal",
            "lock_key": INSPECT_LOCK_KEY,
            "note": "kilnfire-05 对齐 happy path",
        },
    )
    assert r.status_code == 200, f"正式检选应成功: {r.status_code} {r.text}"
    return r.json()
