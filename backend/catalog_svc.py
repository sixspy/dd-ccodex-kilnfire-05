"""窑业工艺目录与缺陷词表（只读 API）。"""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException

from backend import auth

router = APIRouter(prefix="/api/catalog", tags=["catalog"])

CLAY_BODIES = [
    {"code": "CB-高白", "name": "高白瓷泥", "shrink_pct": 14.5, "safe_peak_c": 1280},
    {"code": "CB-影青", "name": "影青泥", "shrink_pct": 13.2, "safe_peak_c": 1260},
    {"code": "CB-粗陶", "name": "日用粗陶", "shrink_pct": 10.0, "safe_peak_c": 1180},
    {"code": "CB-紫砂", "name": "紫砂坯", "shrink_pct": 9.5, "safe_peak_c": 1160},
    {"code": "CB-骨质", "name": "骨质瓷泥", "shrink_pct": 12.8, "safe_peak_c": 1240},
]

FIRING_PROFILES = [
    {
        "code": "P-氧化慢升",
        "segments": [
            {"to_c": 200, "rate": 80, "hold_min": 30},
            {"to_c": 600, "rate": 100, "hold_min": 20},
            {"to_c": 1000, "rate": 120, "hold_min": 0},
            {"to_c": 1260, "rate": 60, "hold_min": 15},
        ],
        "atmosphere": "oxidation",
    },
    {
        "code": "P-还原青瓷",
        "segments": [
            {"to_c": 300, "rate": 90, "hold_min": 20},
            {"to_c": 900, "rate": 110, "hold_min": 10},
            {"to_c": 1260, "rate": 50, "hold_min": 25},
        ],
        "atmosphere": "reduction",
    },
    {
        "code": "P-电窑快烧",
        "segments": [
            {"to_c": 150, "rate": 120, "hold_min": 10},
            {"to_c": 700, "rate": 150, "hold_min": 0},
            {"to_c": 1220, "rate": 80, "hold_min": 10},
        ],
        "atmosphere": "oxidation",
    },
]

DEFECTS = [
    {"code": "D-开裂", "stage": "cooling", "severity": "冷却过快或泥料含水不均"},
    {"code": "D-针孔", "stage": "glaze", "severity": "釉层排气不足或灰尘"},
    {"code": "D-烟熏", "stage": "reduction", "severity": "还原气氛过浓或排烟不畅"},
    {"code": "D-变形", "stage": "peak", "severity": "峰温过高或承烧支钉不当"},
    {"code": "D-积釉", "stage": "glaze", "severity": "浸釉过厚或流釉"},
    {"code": "D-欠火", "stage": "peak", "severity": "峰温不足或保温不够"},
    {"code": "D-过火", "stage": "peak", "severity": "峰温超限或保温过长"},
    {"code": "D-粘底", "stage": "loading", "severity": "垫饼不足或釉粘棚板"},
]


@router.get("/clay-bodies")
def clay_bodies(_user=Depends(auth.current_user)):
    return {"items": CLAY_BODIES}


@router.get("/firing-profiles")
def firing_profiles(_user=Depends(auth.current_user)):
    return {"items": FIRING_PROFILES}


@router.get("/defects")
def defects(_user=Depends(auth.current_user)):
    return {"items": DEFECTS}


@router.get("/profiles/{code}")
def profile_detail(code: str, _user=Depends(auth.current_user)):
    for p in FIRING_PROFILES:
        if p["code"] == code:
            return p
    raise HTTPException(status_code=404, detail="曲线模板不存在")


def estimate_duration_minutes(profile_code: str, start_c: float = 25.0) -> int:
    profile = next((p for p in FIRING_PROFILES if p["code"] == profile_code), None)
    if not profile:
        return 0
    total = 0
    cur = start_c
    for seg in profile["segments"]:
        delta = max(0.0, seg["to_c"] - cur)
        rate = max(seg["rate"], 1)
        total += int(delta / rate * 60) + int(seg["hold_min"])
        cur = seg["to_c"]
    return total
