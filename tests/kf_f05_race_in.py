"""kilnfire-05 争用段（race_in）。

并发另开一段，占位键固定为「检选入仓互斥」：
- 两路（多线程）同时抢该键；旧锁实现是「先 SELECT 再 UPSERT」的非原子检查，
  并发窗口内两路都会拿到 won（无锁双成）——本测主测即盯这一事故；
- 正确实现必须原子抢键：恰好一路 won，其余路 409 并只写
  ``contention_traces(result='lost')`` 争用痕；
- 败路即便直闯货位写口，也会被 ``require_holder('检选入仓互斥')`` 挡在事务外，
  正式 ``warehouse_puts`` 零写、货位 used 零增。

修复前本文件应见红：``test_two_roads_grab_mutex_without_lock_double_win``
在旧实现下观测到多个 won。
"""
from __future__ import annotations

import threading

import pytest
from fastapi import HTTPException

from backend import db, locks_svc
from backend.warehouse_svc import PutIn, put_stock
from kf_f05_support import (
    ENTRY_MUTEX_KEY,
    create_aligned_lot_via_api,
    login,
)

RACE_N = 24


def _grab(actor: str) -> str:
    """直接调用锁服务写口（与 HTTP 端点同一函数），返回 'won' 或 'lost:<code>'。"""
    try:
        locks_svc.acquire(
            locks_svc.AcquireIn(lock_key=ENTRY_MUTEX_KEY, ttl_seconds=60),
            user={"username": actor, "role": "race-road"},
        )
        return "won"
    except HTTPException as exc:
        return f"lost:{exc.status_code}"
    except Exception as exc:  # 任何底层错误都记为失败路，便于断言
        return f"error:{type(exc).__name__}:{exc}"


def test_two_roads_grab_mutex_without_lock_double_win(kf_db):
    """争用失败测：N 路屏障齐发抢「检选入仓互斥」，正确口径恰好一路胜出。

    旧实现非原子 check-then-upsert，并发下多路双成 -> 本断言修复前红。
    """
    outcomes: list[tuple[str, str]] = []
    barrier = threading.Barrier(RACE_N)
    lock = threading.Lock()

    def road(i: int) -> None:
        actor = f"race-{i:02d}"
        barrier.wait()
        result = _grab(actor)
        with lock:
            outcomes.append((actor, result))

    threads = [threading.Thread(target=road, args=(i,), name=f"kf05-race-{i}") for i in range(RACE_N)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=30)
        assert not t.is_alive(), f"争用线程 {t.name} 超时未结束"

    assert len(outcomes) == RACE_N
    wins = [a for a, r in outcomes if r == "won"]
    losses = [(a, r) for a, r in outcomes if r.startswith("lost")]
    errors = [(a, r) for a, r in outcomes if r.startswith("error")]

    assert errors == [], f"抢键出现非预期错误: {errors}"
    assert len(wins) == 1, f"两路抢「{ENTRY_MUTEX_KEY}」无锁双成: wins={wins} outcomes={outcomes}"
    assert len(losses) == RACE_N - 1, f"败路应全部记 409 争用: {outcomes}"

    conn = db.connect()
    try:
        won_traces = db.rows(
            conn,
            "SELECT actor FROM contention_traces WHERE lock_key=? AND result='won'",
            (ENTRY_MUTEX_KEY,),
        )
        lost_traces = db.rows(
            conn,
            "SELECT actor FROM contention_traces WHERE lock_key=? AND result='lost'",
            (ENTRY_MUTEX_KEY,),
        )
        holder = db.one(conn, "SELECT holder FROM lock_holders WHERE lock_key=?", (ENTRY_MUTEX_KEY,))
    finally:
        conn.close()

    assert len(won_traces) == 1, f"won 争用痕应恰好一条: {won_traces}"
    assert len(lost_traces) == RACE_N - 1, f"lost 争用痕应 {RACE_N - 1} 条: {len(lost_traces)}"
    assert holder is not None and holder["holder"] == wins[0]
    assert {t["actor"] for t in lost_traces} == {a for a, _ in losses}


def test_loser_road_writes_no_formal_bay(kf_client, kf_db):
    """两路完整入仓竞争：抢键败路直闯货位写口也必须被拒，正式货位仅胜路一行。"""
    client = kf_client
    headers = login(client, "chief")
    lot = create_aligned_lot_via_api(client, headers, firing_id=1, grade="优等", qty=10)
    lot_id = int(lot["id"])

    results: dict[str, str] = {}
    barrier = threading.Barrier(2)

    def road(actor: str) -> None:
        barrier.wait()
        grab = _grab(actor)
        # 无论抢键成败都尝试入仓——验证写口自身的持锁核对（钉死写口、禁第三路）
        try:
            put_stock(
                PutIn(inspect_lot_id=lot_id, bay_code="W-A2", qty=3),
                user={"username": actor, "role": "race-road"},
            )
            results[actor] = f"put_ok(after_{grab})"
        except HTTPException as exc:
            results[actor] = f"put_{exc.status_code}(after_{grab})"
        except Exception as exc:
            results[actor] = f"put_error:{type(exc).__name__}(after_{grab})"

    t_a = threading.Thread(target=road, args=("road-winner",), name="kf05-duel-a")
    t_b = threading.Thread(target=road, args=("road-loser",), name="kf05-duel-b")
    t_a.start(); t_b.start()
    t_a.join(timeout=30); t_b.join(timeout=30)
    assert not t_a.is_alive() and not t_b.is_alive()

    ok = [a for a, r in results.items() if r.startswith("put_ok")]
    denied = [a for a, r in results.items() if r.startswith("put_409")]
    assert len(ok) == 1, f"并发入仓应恰好一路成功: {results}"
    assert len(denied) == 1, f"败路必须被写口 409 拒绝: {results}"

    conn = db.connect()
    try:
        puts = db.rows(conn, "SELECT * FROM warehouse_puts WHERE inspect_lot_id=?", (lot_id,))
        slot = db.one(conn, "SELECT used FROM warehouse_slots WHERE bay_code='W-A2'")
        lost = db.rows(
            conn,
            "SELECT COUNT(*) AS c FROM contention_traces WHERE lock_key=? AND result='lost'",
            (ENTRY_MUTEX_KEY,),
        )[0]["c"]
    finally:
        conn.close()

    assert len(puts) == 1, f"正式货位册只能有胜路一行: {puts}"
    assert int(puts[0]["qty"]) == 3
    assert puts[0]["seal_id"] is not None, "胜路入仓行必须带封存代次双外键"
    assert slot["used"] == 3, f"货位 used 只能增胜路数量 3，实际 {slot['used']}"
    assert lost >= 1, "败路必须留下入仓争用痕"


def test_race_module_constant_is_placeholder_key():
    """占位键固定为题面「检选入仓互斥」，防止改名绕行。"""
    assert ENTRY_MUTEX_KEY == "检选入仓互斥"
    assert locks_svc is not None and put_stock is not None
