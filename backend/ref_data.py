"""窑业参考表：匣钵规格、棚板、燃料热值等。"""
from __future__ import annotations

SAGGERS = [
    {"code": "SG-方12", "inner_mm": 120, "max_kg": 2.5},
    {"code": "SG-方15", "inner_mm": 150, "max_kg": 3.5},
    {"code": "SG-圆18", "inner_mm": 180, "max_kg": 4.0},
    {"code": "SG-高筒", "inner_mm": 100, "max_kg": 2.0},
    {"code": "SG-异形", "inner_mm": 0, "max_kg": 1.5},
]

SHELVES = [
    {"code": "SH-碳化硅", "max_c": 1450, "load_kg": 25},
    {"code": "SH-堇青石", "max_c": 1280, "load_kg": 18},
    {"code": "SH-莫来石", "max_c": 1350, "load_kg": 22},
]

FUELS = [
    {"code": "FU-天然气", "mj_per_m3": 36.0},
    {"code": "FU-液化气", "mj_per_kg": 46.0},
    {"code": "FU-电", "kwh_note": "按峰谷电价核算"},
]

ATMOSPHERE_NOTES = {
    "oxidation": "氧化气氛适合白瓷与多数色釉，排烟保持通畅。",
    "reduction": "还原气氛用于青瓷/钧瓷显色，需严格控制 CO 窗口。",
    "neutral": "中性过渡段，避免长时间滞留造成烟熏。",
}


def sagger_by_code(code: str) -> dict | None:
    return next((x for x in SAGGERS if x["code"] == code), None)


def shelf_by_code(code: str) -> dict | None:
    return next((x for x in SHELVES if x["code"] == code), None)


def atmosphere_help(kind: str) -> str:
    return ATMOSPHERE_NOTES.get(kind, "")


INSPECTION_PACKING = [
    {"grade": "优等", "pack": "单件棉袋+外箱", "label_color": "绿"},
    {"grade": "合格", "pack": "隔板装箱", "label_color": "蓝"},
    {"grade": "次品", "pack": "返修区暂存", "label_color": "黄"},
    {"grade": "废品", "pack": "碎瓷回收桶", "label_color": "红"},
]


def packing_for_grade(grade: str) -> dict | None:
    return next((x for x in INSPECTION_PACKING if x["grade"] == grade), None)


def list_fuels() -> list[dict]:
    return list(FUELS)


def list_saggers() -> list[dict]:
    return list(SAGGERS)


def list_shelves() -> list[dict]:
    return list(SHELVES)
