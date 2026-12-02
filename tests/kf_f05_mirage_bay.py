"""kilnfire-05 失败测乙（mirage_bay）。

盯点：货位仓页（及其消费的 /api/warehouse 总览投影）不得把「未对齐封存代次」
的检选批次映成「可入仓」假绿——例如只看 aligned_seal 标志位或只看货位容量，
就让页面给出绿色可入仓入口。

修复后总览必须逐批次给出 ``align_ok`` / ``enterable`` 投影（双外键核对结果），
货位仓页按投影渲染：未对齐 -> 红色「未对齐·禁入仓」且入仓入口禁用。
"""
from __future__ import annotations

from pathlib import Path

from backend import db
from kf_f05_support import (
    INSPECT_VIEW_JS,
    WAREHOUSE_VIEW_JS,
    build_accident_scenario,
    login,
)


def test_warehouse_overview_projects_accident_lot_as_not_enterable(kf_client, kf_db):
    """事故夹具（含已残留的 formal 事故行）在货位仓总览中必须显式判为不可入仓。"""
    client = kf_client
    headers = login(client)

    conn = db.connect()
    try:
        scen = build_accident_scenario(conn, with_legacy_put=True)
        lot_id = scen["lot_id"]
        legacy_put_id = scen["legacy_put_id"]
    finally:
        conn.close()
    assert legacy_put_id is not None  # 事故库卷确实残留 formal 行

    r = client.get("/api/warehouse", headers=headers)
    assert r.status_code == 200, r.text
    data = r.json()

    # 总览必须回传检选批次对齐投影（旧实现只有 bays/puts，页面无从判对齐 -> 假绿根源）
    lots = {int(l["id"]): l for l in data.get("lots", [])}
    assert lot_id in lots, "GET /api/warehouse 必须返回 lots 对齐投影"

    view = lots[lot_id]
    assert view.get("align_ok") is False, f"错位批次 align_ok 必须为 False: {view}"
    assert view.get("enterable") is False, f"未对齐批次被映成可入仓假绿: {view}"

    # 残留事故入仓行仍在库卷中可追（不删史），但不得据此把批次判绿
    put_ids = {int(p["id"]) for p in data.get("puts", [])}
    assert legacy_put_id in put_ids
    accident_puts = [p for p in data["puts"] if int(p["inspect_lot_id"]) == lot_id]
    assert accident_puts, "事故 formal 行应保留在 puts 流水里供审计追溯"


def test_warehouse_overview_marks_aligned_lot_enterable(kf_client, kf_db):
    """对照：双外键对齐的批次投影为可入仓（绿），保证闸门不是一刀切全红。"""
    from kf_f05_support import create_aligned_lot_via_api

    client = kf_client
    headers = login(client)
    lot = create_aligned_lot_via_api(client, headers, firing_id=1, qty=8)

    data = client.get("/api/warehouse", headers=headers).json()
    view = next(l for l in data["lots"] if int(l["id"]) == lot["id"])
    assert view["align_ok"] is True, view
    assert view["enterable"] is True, view
    assert view.get("seal_id") == lot["aligned_seal_id"]


def test_warehouse_page_js_gates_entry_on_alignment(kf_client):
    """货位仓页源码必须消费对齐投影并禁用未对齐入口，且写口走「检选入仓互斥」键。"""
    js = WAREHOUSE_VIEW_JS.read_text(encoding="utf-8")
    assert "enterable" in js, "货位仓页必须使用 enterable 投影"
    assert "align_ok" in js, "货位仓页必须展示 align_ok 核对结果"
    assert "检选入仓互斥" in js, "货位仓页入仓写口必须持占位互斥键"
    assert ":disabled" in js or "disabled" in js, "未对齐批次的入仓入口必须可禁用"
    assert "未对齐" in js and "禁入仓" in js, "页面必须明示未对齐禁入仓，不得假绿"

    # 静态资源经 FastAPI 挂载实际可服务，且内容与磁盘一致
    r = kf_client.get("/assets/js/views/warehouse_bay.js")
    assert r.status_code == 200
    assert "enterable" in r.text and "检选入仓互斥" in r.text


def test_inspect_page_surfaces_seal_generation_binding():
    """起手页「出窑检选」必须展示检选版本所对齐的封存代次，错位在检选侧即可见。"""
    js = INSPECT_VIEW_JS.read_text(encoding="utf-8")
    assert "aligned_seal_id" in js, "出窑检选页必须展示 aligned_seal_id 封存代次外键"
    assert "代次" in js
