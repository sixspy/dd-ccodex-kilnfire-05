#!/usr/bin/env python3
"""kilnfire-05 并发双请求 / P6 压迫脚本。

占位互斥键固定为「检选入仓互斥」，两段用法：

1. p6（默认，进程内压迫，目标 >110）：
   起一个临时库 + 真实 app，先经正式检选写口造一个双外键对齐批次，
   再用屏障让 N=120 路线程同时原子抢「检选入仓互斥」；
   唯一抢键成功者执行正式入仓，其余 119 路只产生 lost 争用痕。
   断言：恰 1 路 won、119 路 lost、正式 warehouse_puts 仅 1 行且带 seal_id、
   货位 used 仅增 1。请求总数 120 > P6 目标 110。

2. http（并发双请求补跑，需先起服务，例如
   KILNFIRE_DB=/tmp/kf05_http.db /tmp/kfvenv/bin/uvicorn app:app --port 12640）：
   对 --base-url 跑 --pairs 轮「双路并发」（chief 与 inspector 两个真实账密），
   每轮一路抢键成功并入仓、另一路 409 只记争用痕；胜路随后释放键供下一轮。
   总请求数 = 2*pairs（默认 120 > 110），并核对库卷行数/used/双外键。

用法：
    /tmp/kfvenv/bin/python scripts/kf_f05_race_in.py p6
    /tmp/kfvenv/bin/python scripts/kf_f05_race_in.py http --base-url http://127.0.0.1:12640 --pairs 60
"""
from __future__ import annotations

import argparse
import os
import sys
import tempfile
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import quote

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

MUTEX_KEY = "检选入仓互斥"
P6_TARGET = 110
P6_ROADS = 120  # > 110


def _p6_inprocess() -> int:
    db_path = str(Path(tempfile.gettempdir()) / "kf_f05_p6.db")
    if Path(db_path).exists():
        Path(db_path).unlink()
    os.environ["KILNFIRE_DB"] = db_path

    from fastapi.testclient import TestClient

    from backend import auth, db, locks_svc
    from backend.warehouse_svc import PutIn, put_stock
    from app import create_app, seed_if_empty
    from kf_f05_support import create_aligned_lot_via_api, login

    conn = db.connect()
    db.init_schema(conn)
    auth.ensure_users(conn)
    seed_if_empty(conn)
    conn.commit()
    conn.close()

    app = create_app()
    with TestClient(app) as client:
        headers = login(client, "chief")
        lot = create_aligned_lot_via_api(client, headers, firing_id=1, grade="优等", qty=100)
        lot_id = int(lot["id"])
        expected_seal_id = int(lot["aligned_seal_id"])
        print(f"[p6] 对齐批次就绪 lot_id={lot_id} aligned_seal_id={expected_seal_id} db={db_path}")

        outcomes: list[tuple[str, str]] = []
        barrier = threading.Barrier(P6_ROADS)
        append_lock = threading.Lock()

        def road(i: int) -> None:
            actor = f"p6-{i:03d}"
            barrier.wait()
            try:
                locks_svc.acquire(
                    locks_svc.AcquireIn(lock_key=MUTEX_KEY, ttl_seconds=120),
                    user={"username": actor, "role": "p6"},
                )
                grab = "won"
            except Exception as exc:  # 败路：409 已由锁服务记 lost 痕
                grab = f"lost:{getattr(exc, 'status_code', type(exc).__name__)}"
            put_result = None
            if grab == "won":
                try:
                    put_result = put_stock(
                        PutIn(inspect_lot_id=lot_id, bay_code="W-A2", qty=1),
                        user={"username": actor, "role": "p6"},
                    )
                except Exception as exc:
                    put_result = f"PUT_ERROR:{exc}"
            with append_lock:
                outcomes.append((actor, grab, put_result))

        threads = [threading.Thread(target=road, args=(i,), name=f"p6-{i:03d}") for i in range(P6_ROADS)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(timeout=60)
            if t.is_alive():
                print(f"[p6] FATAL 线程 {t.name} 超时")
                return 2

    wins = [o for o in outcomes if o[1] == "won"]
    losses = [o for o in outcomes if o[1].startswith("lost")]
    put_ok = [o for o in wins if isinstance(o[2], dict) and o[2].get("ok")]

    conn = db.connect()
    try:
        won_traces = db.one(
            conn, "SELECT COUNT(*) AS c FROM contention_traces WHERE lock_key=? AND result='won'", (MUTEX_KEY,)
        )["c"]
        lost_traces = db.one(
            conn, "SELECT COUNT(*) AS c FROM contention_traces WHERE lock_key=? AND result='lost'", (MUTEX_KEY,)
        )["c"]
        puts = db.rows(conn, "SELECT * FROM warehouse_puts WHERE inspect_lot_id=?", (lot_id,))
        slot = db.one(conn, "SELECT used FROM warehouse_slots WHERE bay_code='W-A2'")
        holder = db.one(conn, "SELECT holder FROM lock_holders WHERE lock_key=?", (MUTEX_KEY,))
    finally:
        conn.close()

    print(f"[p6] roads={len(outcomes)} won={len(wins)} lost={len(losses)} put_ok={len(put_ok)}")
    print(f"[p6] traces won={won_traces} lost={lost_traces} holder={holder and holder['holder']}")
    print(f"[p6] warehouse_puts for lot={len(puts)} -> {puts}")
    print(f"[p6] bay W-A2 used={slot['used']}")

    ok = (
        len(outcomes) == P6_ROADS
        and P6_ROADS > P6_TARGET
        and len(wins) == 1
        and len(losses) == P6_ROADS - 1
        and len(put_ok) == 1
        and won_traces == 1
        and lost_traces == P6_ROADS - 1
        and len(puts) == 1
        and int(puts[0]["seal_id"]) == expected_seal_id
        and slot["used"] == 1
    )
    if ok:
        print(f"P6_OK pressure_requests={P6_ROADS} target={P6_TARGET} mutex_single_writer=1 contention_traces={lost_traces}")
        return 0
    print("P6_FAIL 并发互斥或零写核对未通过")
    return 1


def _http_dual_pairs(base_url: str, pairs: int) -> int:
    import httpx

    base = base_url.rstrip("/")
    timeout = httpx.Timeout(30.0)
    with httpx.Client(base_url=base, timeout=timeout) as http:
        def login(username: str) -> dict[str, str]:
            r = http.post("/api/login", json={"username": username, "password": "kiln-demo"})
            r.raise_for_status()
            return {"Authorization": f"Bearer {r.json()['token']}"}

        h_chief = login("chief")
        h_inspector = login("inspector")
        print(f"[http] 登录 chief / inspector 成功 base={base}")

        bay_code = "W-KF05-RACE"
        overview = http.get("/api/warehouse", headers=h_chief).json()
        if not any(b["bay_code"] == bay_code for b in overview["bays"]):
            r = http.post("/api/warehouse/bays", headers=h_chief,
                          json={"bay_code": bay_code, "capacity": 100000})
            r.raise_for_status()
            print(f"[http] 新建压测货位 {bay_code}")

        r = http.post("/api/locks/acquire", headers=h_chief,
                      json={"lock_key": "inspect-write", "ttl_seconds": 120})
        r.raise_for_status()
        r = http.post("/api/inspect", headers=h_chief, json={
            "firing_id": 1, "grade": "优等", "qty": 10000, "mode": "formal",
            "lock_key": "inspect-write", "note": "kilnfire-05 并发双请求压测批次",
        })
        r.raise_for_status()
        lot = r.json()
        lot_id = int(lot["id"])
        seal_id = int(lot["aligned_seal_id"])
        print(f"[http] 对齐压测批次 lot_id={lot_id} seal_id={seal_id}")

        used_before = next(b for b in http.get("/api/warehouse", headers=h_chief).json()["bays"]
                           if b["bay_code"] == bay_code)["used"]

        pair_results: list[dict] = []
        results_lock = threading.Lock()

        def road(account: str, headers: dict[str, str], pair_i: int,
                 barrier: threading.Barrier) -> dict:
            # 每路独立 HTTP 客户端 + 独立连接，保证双请求真正并发（共享 Client
            # 的连接池会让两路在客户端侧排队，掩盖争用）
            with httpx.Client(base_url=base, timeout=timeout) as road_http:
                # 两路抢键前齐步，制造真实的「同刻抢键」窗口
                barrier.wait()
                try:
                    g = road_http.post("/api/locks/acquire", headers=headers,
                                        json={"lock_key": MUTEX_KEY, "ttl_seconds": 60})
                except Exception as exc:
                    return {"pair": pair_i, "account": account, "grab": f"error:{exc}"}
                if g.status_code == 200:
                    pr = road_http.post("/api/warehouse/puts", headers=headers,
                                        json={"inspect_lot_id": lot_id, "bay_code": bay_code, "qty": 1})
                    out = {"pair": pair_i, "account": account, "grab": "won",
                           "put_status": pr.status_code, "put_body": pr.text[:160]}
                    # 胜路释放互斥键，保证下一轮是干净竞争
                    rel = road_http.post(f"/api/locks/release?lock_key={quote(MUTEX_KEY)}", headers=headers)
                    out["release_status"] = rel.status_code
                    return out
                # 败路：仅由锁服务记 lost 争用痕，不发入仓请求、不碰正式货位
                return {"pair": pair_i, "account": account, "grab": f"lost:{g.status_code}"}

        for i in range(pairs):
            barrier = threading.Barrier(2)
            with ThreadPoolExecutor(max_workers=2) as pool:
                fut_a = pool.submit(road, "chief", h_chief, i, barrier)
                fut_b = pool.submit(road, "inspector", h_inspector, i, barrier)
                ra, rb = fut_a.result(), fut_b.result()
            with results_lock:
                pair_results.extend([ra, rb])
            wins = [r for r in (ra, rb) if r["grab"] == "won"]
            losses = [r for r in (ra, rb) if r["grab"].startswith("lost")]
            puts_ok = [r for r in wins if r.get("put_status") == 200]
            if not (len(wins) == 1 and len(losses) == 1 and len(puts_ok) == 1):
                print(f"[http] 第 {i} 轮竞争异常: {ra} | {rb}")
                return 1
            if i % 10 == 0:
                print(f"[http] pair {i:03d}: winner={wins[0]['account']} put=200 loser={losses[0]['grab']}")

        total_requests = pairs * 2
        overview = http.get("/api/warehouse", headers=h_chief).json()
        bay = next(b for b in overview["bays"] if b["bay_code"] == bay_code)
        race_puts = [p for p in overview["puts"] if int(p["inspect_lot_id"]) == lot_id and p["bay_code"] == bay_code]
        bad_fk = [p for p in race_puts if p.get("seal_id") != seal_id]
        win_count = sum(1 for r in pair_results if r["grab"] == "won")
        lost_count = sum(1 for r in pair_results if r["grab"].startswith("lost"))

        print(f"[http] pairs={pairs} total_dual_requests={total_requests} (> {P6_TARGET}: {total_requests > P6_TARGET})")
        print(f"[http] grab wins={win_count} lost={lost_count} ledger_puts={len(race_puts)} bay_used={bay['used']} bad_fk={len(bad_fk)}")

        ok = (
            total_requests > P6_TARGET
            and win_count == pairs
            and lost_count == pairs
            and len(race_puts) == pairs
            and bay["used"] - used_before == pairs
            and not bad_fk
        )
        if ok:
            print(f"P6_HTTP_OK dual_requests={total_requests} pairs={pairs} one_writer_per_pair=1")
            return 0
        print("P6_HTTP_FAIL 双请求竞争/库卷核对未通过")
        return 1


def main() -> int:
    ap = argparse.ArgumentParser(description="kilnfire-05 并发双请求 / P6 压迫脚本")
    ap.add_argument("mode", nargs="?", choices=["p6", "http"], default="p6")
    ap.add_argument("--base-url", default="http://127.0.0.1:12640")
    ap.add_argument("--pairs", type=int, default=60)
    args = ap.parse_args()
    if args.mode == "p6":
        return _p6_inprocess()
    return _http_dual_pairs(args.base_url, args.pairs)


if __name__ == "__main__":
    raise SystemExit(main())
