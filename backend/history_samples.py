"""历史窑次样例数据（只读参考，不落库也能被报表/手册引用）。"""
from __future__ import annotations

SAMPLES = [
    {
        "run_no": "HIST-2301",
        "clay": "CB-高白",
        "glaze": "G-影青-历史",
        "peak_c": 1265,
        "result": "优等偏多",
        "notes": "还原窗 18 分钟，冷却平稳",
        "defects": [],
    },
    {
        "run_no": "HIST-2302",
        "clay": "CB-粗陶",
        "glaze": "G-天目-历史",
        "peak_c": 1185,
        "result": "合格为主",
        "notes": "峰温略欠，釉面成熟度一般",
        "defects": ["D-欠火"],
    },
    {
        "run_no": "HIST-2303",
        "clay": "CB-影青",
        "glaze": "G-青瓷-历史",
        "peak_c": 1278,
        "result": "次品升高",
        "notes": "冷却过快出现开裂",
        "defects": ["D-开裂"],
    },
    {
        "run_no": "HIST-2304",
        "clay": "CB-骨质",
        "glaze": "透明釉",
        "peak_c": 1235,
        "result": "优等",
        "notes": "电窑快烧，气氛稳定",
        "defects": [],
    },
    {
        "run_no": "HIST-2305",
        "clay": "CB-紫砂",
        "glaze": "无釉",
        "peak_c": 1150,
        "result": "合格",
        "notes": "素烧，无釉缺陷",
        "defects": [],
    },
]

LESSONS = [
    "封存前核对测温桩与人工点是否同轴",
    "还原段不要凭经验口头改保温，必须写进曲线",
    "出窑检选未对齐封存戳的批次一律退回",
    "窑车层位超限是装窑阶段就该拦下的问题",
    "湿度空桩断开时禁止用昨日读数顶替",
    "争用锁失败只记痕，不得写正式封存",
    "釉料关闭后仍引用批号会造成追溯断裂",
    "货位超容量必须整笔拒绝而不是截断入库",
]


def find_sample(run_no: str) -> dict | None:
    return next((x for x in SAMPLES if x["run_no"] == run_no), None)


def lessons_for_defect(code: str) -> list[str]:
    mapping = {
        "D-开裂": ["降低冷却速率", "检查泥料含水"],
        "D-欠火": ["提高峰温或延长保温", "校准测温仪"],
        "D-烟熏": ["缩短还原窗", "检查排烟"],
        "D-针孔": ["加强素烧排气", "清洁匣钵"],
    }
    return mapping.get(code, LESSONS[:2])


def summarize_history() -> dict:
    total = len(SAMPLES)
    defect_runs = sum(1 for s in SAMPLES if s["defects"])
    avg_peak = sum(s["peak_c"] for s in SAMPLES) / max(total, 1)
    return {
        "sample_count": total,
        "defect_run_count": defect_runs,
        "avg_peak_c": round(avg_peak, 1),
        "lessons": LESSONS,
    }


CLAY_TIPS = {
    "CB-高白": ["素烧充分排气", "釉层不宜过厚", "冷却过快易开裂"],
    "CB-影青": ["还原窗控制在十五至二十分钟", "峰温勿超一千二百八十"],
    "CB-粗陶": ["可略欠火仍保持强度", "适合日用器快烧"],
    "CB-紫砂": ["多数素烧无釉", "注意匣钵隔离以免串色"],
    "CB-骨质": ["电窑更稳", "对测温精度要求高"],
}


def tips_for_clay(code: str) -> list[str]:
    return list(CLAY_TIPS.get(code, ["按手册巡检"]))


def merge_lessons(*codes: str) -> list[str]:
    out: list[str] = []
    seen: set[str] = set()
    for code in codes:
        for tip in lessons_for_defect(code):
            if tip not in seen:
                seen.add(tip)
                out.append(tip)
    return out


def sample_index_by_clay() -> dict[str, list[str]]:
    idx: dict[str, list[str]] = {}
    for s in SAMPLES:
        idx.setdefault(s["clay"], []).append(s["run_no"])
    return idx
