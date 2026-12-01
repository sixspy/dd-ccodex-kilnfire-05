"""窑次热工估算：升温时长、燃料粗算、冷却窗口。"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable

from backend import ref_data


@dataclass
class Segment:
    to_c: float
    rate_c_per_hour: float
    hold_min: float


def minutes_for_segments(segments: Iterable[Segment], start_c: float = 25.0) -> float:
    total = 0.0
    cur = start_c
    for seg in segments:
        delta = max(0.0, seg.to_c - cur)
        rate = max(seg.rate_c_per_hour, 1.0)
        total += (delta / rate) * 60.0 + seg.hold_min
        cur = seg.to_c
    return total


def gas_m3_rough(peak_c: float, duration_h: float, kiln_volume_m3: float = 2.4) -> float:
    """极粗天然气用量估算：体积 × 温升系数 × 时长系数。"""
    rise = max(peak_c - 25.0, 0.0)
    return round(kiln_volume_m3 * (rise / 1000.0) * 1.8 * max(duration_h, 0.5), 2)


def electric_kwh_rough(peak_c: float, duration_h: float, rated_kw: float = 45.0) -> float:
    load_factor = min(0.95, 0.35 + peak_c / 2000.0)
    return round(rated_kw * load_factor * max(duration_h, 0.5), 2)


def cooling_hours(peak_c: float, door_open_c: float = 200.0, max_drop_per_hour: float = 120.0) -> float:
    drop = max(peak_c - door_open_c, 0.0)
    return round(drop / max(max_drop_per_hour, 1.0), 2)


def recommend_shelf(peak_c: float) -> list[dict]:
    return [s for s in ref_data.SHELVES if s["max_c"] >= peak_c]


def recommend_sagger(piece_kg: float) -> list[dict]:
    return [s for s in ref_data.SAGGERS if s["max_kg"] >= piece_kg]


def atmosphere_checklist(kind: str) -> list[str]:
    base = [
        "确认排烟闸板位置",
        "记录气氛切换时刻",
        "核对测温仪空桩接通态",
    ]
    if kind == "reduction":
        base.extend(["监控还原窗时长", "防止烟熏缺陷累计"])
    elif kind == "oxidation":
        base.extend(["保持充足二次风", "避免局部缺氧"])
    else:
        base.append("中性段尽快过渡")
    tip = ref_data.atmosphere_help(kind)
    if tip:
        base.append(tip)
    return base


def score_schedule(conflict_risk: bool, stub_ready: bool, glaze_open: bool) -> int:
    score = 100
    if conflict_risk:
        score -= 40
    if not stub_ready:
        score -= 35
    if not glaze_open:
        score -= 25
    return max(score, 0)


def explain_score(score: int) -> str:
    if score >= 80:
        return "可排"
    if score >= 50:
        return "风险可控，建议错峰"
    return "不建议开烧，先排除冲突/空桩/釉料"


def normalize_minute_axis(points: list[dict]) -> list[dict]:
    ordered = sorted(points, key=lambda x: int(x["minute_offset"]))
    out = []
    last = -1
    for p in ordered:
        m = int(p["minute_offset"])
        if m < last:
            m = last
        last = m
        out.append({**p, "minute_offset": m})
    return out


def detect_jump(points: list[dict], threshold_c: float = 80.0) -> list[dict]:
    ordered = sorted(points, key=lambda x: int(x["minute_offset"]))
    jumps = []
    for a, b in zip(ordered, ordered[1:]):
        if abs(float(b["temp_c"]) - float(a["temp_c"])) >= threshold_c:
            jumps.append(
                {
                    "from_min": a["minute_offset"],
                    "to_min": b["minute_offset"],
                    "delta_c": float(b["temp_c"]) - float(a["temp_c"]),
                }
            )
    return jumps
