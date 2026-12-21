"""花色辨識：以色相分類，不需模板、跨語言共用。三個獨立線索投票：
左上小圖示、右下小圖示（整張牌旋轉 180° 後同位置）、中央大圖。牌重疊時只剩左上小圖示。

色相中心（OpenCV H，薔薇為紅色環繞故為 0）取自 4 張樣本、32 張牌的實測：
薔薇 -4~1、月牙 20~21、羽毛 74~83、雪花 109~111。標註為 data/vision/annotations_v2.json（待使用者確認）。
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

import cv2
import numpy as np

SUITS = {0: "rose", 1: "feather", 2: "snow", 3: "moon"}
HUE_CENTER = {0: 0.0, 3: 20.5, 1: 79.0, 2: 110.0}
MAX_HUE_DIST = 14.0
ICON_REGION = (0.06, 0.225, 0.50, 0.40)      # 牌角小圖示（相對牌寬高）
CENTER_REGION = (0.12, 0.30, 0.88, 0.85)


def region_hue(card: np.ndarray, region, *, smin=30, ink_max=175, min_px=4):
    """非白底且略有色彩的像素之色相中位數；不足 min_px 回 None。"""
    h, w = card.shape[:2]
    x0, y0, x1, y1 = region
    sub = card[int(y0 * h):int(y1 * h), int(x0 * w):int(x1 * w)]
    hsv = cv2.cvtColor(sub, cv2.COLOR_BGR2HSV)
    ink = (sub.mean(axis=2) < ink_max) & (hsv[:, :, 1] > smin)
    if int(ink.sum()) < min_px:
        return None
    hh = hsv[:, :, 0][ink].astype(int)
    hh = np.where(hh > 150, hh - 180, hh)           # 紅色環繞
    return float(np.median(hh))


def classify_hue(hue: Optional[float], max_dist: float = MAX_HUE_DIST) -> Optional[int]:
    if hue is None:
        return None
    best = min(HUE_CENTER, key=lambda s: abs(hue - HUE_CENTER[s]))
    return best if abs(hue - HUE_CENTER[best]) <= max_dist else None


@dataclass(frozen=True)
class SuitReading:
    suit: Optional[int]
    status: str                  # "ok" | "single_cue" | "conflict" | "unknown"
    cues: dict


def read_suit(card: np.ndarray) -> SuitReading:
    rot = cv2.rotate(card, cv2.ROTATE_180)
    cues = {"tl": classify_hue(region_hue(card, ICON_REGION)),
            "br": classify_hue(region_hue(rot, ICON_REGION)),
            "center": classify_hue(region_hue(card, CENTER_REGION))}
    votes = {v for v in cues.values() if v is not None}
    n = sum(v is not None for v in cues.values())
    if not votes:
        return SuitReading(None, "unknown", cues)
    if len(votes) > 1:
        return SuitReading(None, "conflict", cues)
    return SuitReading(votes.pop(), "ok" if n >= 2 else "single_cue", cues)
