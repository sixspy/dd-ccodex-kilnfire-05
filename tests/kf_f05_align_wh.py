"""kilnfire-05 失败测甲（align_wh）。

盯点：检选版本与封存代次错位（双外键不齐）时，旧写口只认 ``aligned_seal`` 标志位，
仍向 ``warehouse_puts`` 插入 formal 入仓行。

甲口径（本枪择定的单一写路径）：
- 检选正式落库时必须把检选版本钉到当时的封存代次 ``inspect_lots.aligned_seal_id``；
- 正式入仓与对齐校验在同一写口事务内完成，入仓行带
  ``warehouse_puts.inspect_lot_id``（检选版本）+ ``warehouse_puts.seal_id``（封存代次）双外键；
- 双外键不齐/不一致 -> 409，正式货位册零入仓行、货位 used 零增。

本文件在修复前运行应见红：主测 ``test_unaligned_fixture_entry_inserts_formal_row_pre_fix``
直接复现「未对齐仍插入 formal 入仓行」。
"""
from __future__ import annotations

from backend import db
from kf_f05_support import (
    ENTRY_MUTEX_KEY,
    build_accident_scenario,
    build_mismatched_generation_lot,
    create_aligned_lot_via_api,
    login,
)


def _seal_id_for_firing(conn, firing_id: int) -> int:
    row = db.one(conn, "SELECT id FROM curve_seals WHERE firing_id=?", (firing_id,))
    assert row is not None, f"种子窑次 {firing_id} 应有封存代次"
    return int(row["id"])


def test_unaligned_fixture_entry_must_not_insert_formal_put(kf_client, kf_db):
    """事故夹具「检选未对齐却正式入仓」：假绿标志 + 缺封存代次双外键。

    修复前：写口放行并插入 formal 入仓行（本测红灯所盯的事故）。
    修复后：持互斥键入仓仍被对齐核对拒绝，warehouse_puts 零行、used 零增。
    """
    client = kf_client
    headers = login(client)

    conn = db.connect()
    try:
        scen = build_accident_scenario(conn, with_legacy_put=False)
        lot_id, bay_code = scen["lot_id"], scen["bay_code"]
        before_used = scen["bay_before_used"]
        rows_before = db.one(
            conn,
            "SELECT COUNT(*) AS c FROM warehouse_puts WHERE inspect_lot_id=?",
            (lot_id,),
        )["c"]
    finally:
        conn.close()

    # 写口钉死：正式入仓必须先持有占位互斥键（旧实现不校验，属事故缺口的一部分）
    lock = client.post(
        "/api/locks/acquire",
        headers=headers,
        json={"lock_key": ENTRY_MUTEX_KEY, "ttl_seconds": 60},
    )
    assert lock.status_code == 200, lock.text

    attempt = client.post(
        "/api/warehouse/puts",
        headers=headers,
        json={"inspect_lot_id": lot_id, "bay_code": bay_code, "qty": scen["entry_qty"]},
    )

    # 甲口径：未对齐必须拒绝（409/400），而不是 200 落 formal 行
    assert attempt.status_code in (409, 400), (
        f"未对齐检选竟被放行入仓: status={attempt.status_code} body={attempt.text}"
    )

    conn = db.connect()
    try:
        put_count = db.one(
            conn,
            "SELECT COUNT(*) AS c FROM warehouse_puts WHERE inspect_lot_id=?",
            (lot_id,),
        )["c"]
        slot = db.one(conn, "SELECT used FROM warehouse_slots WHERE bay_code=?", (bay_code,))
        seal_linked = db.one(
            conn,
            "SELECT COUNT(*) AS c FROM warehouse_puts WHERE inspect_lot_id=? AND seal_id IS NOT NULL",
            (lot_id,),
        )["c"]
    finally:
        conn.close()

    assert put_count == rows_before == 0, (
        f"未对齐却写入 formal 入仓行: puts={put_count} before={rows_before}"
    )
    assert slot is not None and slot["used"] == before_used, (
        f"货位 used 被未对齐入仓累加: used={slot and slot['used']} before={before_used}"
    )
    assert seal_linked == 0


def test_aligned_lot_entry_commits_dual_foreign_keys(kf_client, kf_db):
    """对齐 happy path：检选版本与封存代次双外键齐全且同代次，入仓同事务落库。"""
    client = kf_client
    headers = login(client)

    conn = db.connect()
    try:
        expected_seal_id = _seal_id_for_firing(conn, 1)
    finally:
        conn.close()

    lot = create_aligned_lot_via_api(client, headers, firing_id=1, grade="合格", qty=20)
    assert lot["aligned_seal"] == 1
    assert lot["aligned_seal_id"] == expected_seal_id, (
        f"正式检选必须钉住封存代次: got {lot.get('aligned_seal_id')} want {expected_seal_id}"
    )

    lock = client.post(
        "/api/locks/acquire",
        headers=headers,
        json={"lock_key": ENTRY_MUTEX_KEY, "ttl_seconds": 60},
    )
    assert lock.status_code == 200, lock.text

    put = client.post(
        "/api/warehouse/puts",
        headers=headers,
        json={"inspect_lot_id": lot["id"], "bay_code": "W-A2", "qty": 7},
    )
    assert put.status_code == 200, f"双外键对齐的检选应可入仓: {put.status_code} {put.text}"

    conn = db.connect()
    try:
        row = db.one(
            conn,
            "SELECT * FROM warehouse_puts WHERE inspect_lot_id=? ORDER BY id DESC LIMIT 1",
            (lot["id"],),
        )
        assert row is not None, "正式入仓行缺失"
        assert row["inspect_lot_id"] == lot["id"]  # 双外键之一：检选版本
        assert row["seal_id"] == expected_seal_id  # 双外键之二：封存代次
        seal = db.one(conn, "SELECT * FROM curve_seals WHERE id=?", (row["seal_id"],))
        assert seal is not None and seal["firing_id"] == 1
        lot_row = db.one(conn, "SELECT * FROM inspect_lots WHERE id=?", (lot["id"],))
        assert lot_row["aligned_seal_id"] == row["seal_id"], "检选版本与入仓行必须指向同一封存代次"
        slot = db.one(conn, "SELECT used FROM warehouse_slots WHERE bay_code='W-A2'")
        assert slot["used"] == 7, f"货位 used 应为入仓数量 7，实际 {slot['used']}"
        audit = db.one(
            conn,
            "SELECT COUNT(*) AS c FROM audit_events WHERE action='warehouse.put' AND entity LIKE ?",
            (f"%W-A2%",),
        )
        assert audit["c"] >= 1
    finally:
        conn.close()


def test_explicit_generation_mismatch_zero_write(kf_client, kf_db):
    """显式错位：检选行绑定窑次 1 却挂窑次 3 的封存代次 -> 双外键核对不齐 -> 货位零写。"""
    client = kf_client
    headers = login(client)

    conn = db.connect()
    try:
        mismatch = build_mismatched_generation_lot(conn)
        lot_id = mismatch["lot_id"]
    finally:
        conn.close()

    client.post(
        "/api/locks/acquire",
        headers=headers,
        json={"lock_key": ENTRY_MUTEX_KEY, "ttl_seconds": 60},
    )
    r = client.post(
        "/api/warehouse/puts",
        headers=headers,
        json={"inspect_lot_id": lot_id, "bay_code": "W-A2", "qty": 3},
    )
    assert r.status_code in (409, 400), f"代次错位必须拒绝: {r.status_code} {r.text}"

    conn = db.connect()
    try:
        puts = db.rows(conn, "SELECT * FROM warehouse_puts WHERE inspect_lot_id=?", (lot_id,))
        slot = db.one(conn, "SELECT used FROM warehouse_slots WHERE bay_code='W-A2'")
    finally:
        conn.close()
    assert puts == [], f"代次错位不得有任何入仓行: {puts}"
    assert slot["used"] == 0, f"货位零写入被破坏: used={slot['used']}"
