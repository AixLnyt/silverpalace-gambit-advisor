"""手牌帶定位與切牌。在正規化後的畫布（高度 1080）上運作，與解析度無關。

實測幾何（3440x1440 原生，4 張樣本完全一致）：8 張牌緊貼排成一列，每張 147.4x225 px，
牌界有 4~5 px 寬的暗帶；沒有扇形旋轉；牌高寬比 CARD_ASPECT。
**尚未取得 9 張以上（可能重疊）與有牌被選取的樣本**：寬度不是整數倍牌寬時，
layout.ok 為 False 並說明原因，不硬猜。
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

import cv2
import numpy as np

CARD_ASPECT = 147.4 / 225.0         # 寬/高
WHITE_MIN, SAT_MAX = 205, 40        # 牌面：亮且低飽和

# 畫布（高度 1080）座標下的版面常數。UI 依高度縮放（同場景 2560/3440 實測），故為常數。
CARD_W_C, CARD_H_C = 110.55, 168.75
NORMAL_TOP_C = 805.5                # 未選取牌的上緣（原生 1074 × 0.75）
NORMAL_BOTTOM_C = NORMAL_TOP_C + CARD_H_C
# 選取狀態：由 two_pair_base40.jpg（多選）估得；live Q 單選及最左側 AQ 多選均已驗證。
SEL_SCALE = 1.16
SEL_LIFT_C = 51.0                   # 牌心上抬量（原生約 68 px）
SEL_EXT_C = (SEL_SCALE - 1) / 2 * CARD_W_C


@dataclass(frozen=True)
class CardBox:
    index: int
    x: int
    y: int
    w: int
    h: int
    lifted: bool = False        # 被選取（放大＋上抬，且畫在鄰牌上方，右下角可能被遮住）

    def crop(self, canvas: np.ndarray) -> np.ndarray:
        return canvas[self.y:self.y + self.h, self.x:self.x + self.w]


@dataclass(frozen=True)
class HandLayout:
    ok: bool
    strip: Optional[tuple]          # (x, y, w, h)
    cards: tuple
    notes: tuple = ()


def white_mask(img: np.ndarray) -> np.ndarray:
    hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)
    return (img.min(axis=2) > WHITE_MIN) & (hsv[:, :, 1] < SAT_MAX)


def card_mask(img: np.ndarray) -> np.ndarray:
    # 混沌印記把整張牌面變成無點數、無花色的灰色石紋。它的亮度低於普通
    # 白牌，但仍明顯高於牌桌與黑邊；只在手牌帶定位時納入這種灰牌。
    hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)
    stone = (img.min(axis=2) > 70) & (hsv[:, :, 1] < 10)
    return white_mask(img) | stone


def find_strip(canvas: np.ndarray, half_width: int = 700, y_from: float = 0.55):
    """回傳 (x, y, w, h) 或 None。搜尋範圍：畫布下方、水平置中 ±half_width。"""
    H, W = canvas.shape[:2]
    cx = W // 2
    xa, xb = max(0, cx - half_width), min(W, cx + half_width)
    ya = int(H * y_from)
    m = card_mask(canvas[ya:, xa:xb])
    rows = m.mean(axis=1) > 0.20
    if not rows.any():
        return None
    # 最長連續列段
    idx = np.flatnonzero(np.diff(np.concatenate([[0], rows.view(np.int8), [0]])))
    starts, ends = idx[::2], idx[1::2]
    k = int(np.argmax(ends - starts))
    r0, r1 = int(starts[k]), int(ends[k])
    if r1 - r0 < 0.08 * H:
        return None
    cols = np.flatnonzero(m[r0:r1].mean(axis=0) > 0.45)
    if cols.size == 0:
        return None
    return (int(cols[0]) + xa, r0 + ya, int(cols[-1] - cols[0] + 1), r1 - r0)


def strip_gaps(canvas: np.ndarray, strip, min_run: int = 9) -> list:
    """牌帶範圍內連續「幾乎沒有牌面」的欄段（缺牌、被 UI 遮住）。牌界暗帶只有約 3 px，
    min_run 以上才算缺口。回傳 [(x_start, length), ...]（畫布座標）。"""
    x, y, w, h = strip
    frac = card_mask(canvas[y:y + h, x:x + w]).mean(axis=0)
    low = np.concatenate([[False], frac < 0.45, [False]])
    idx = np.flatnonzero(np.diff(low.view(np.int8)))
    return [(int(x + a), int(b - a)) for a, b in zip(idx[::2], idx[1::2]) if b - a >= min_run]


def split_cards(canvas: np.ndarray, strip) -> HandLayout:
    if strip is None:
        return HandLayout(False, None, (), ("no card strip found",))
    x, y, w, h = strip
    # Grey stone highlights can extend the detected strip by a few pixels. Snap
    # back to the long-established unselected card height before cropping ranks.
    if abs(h - CARD_H_C) <= 4 and abs((y + h) - NORMAL_BOTTOM_C) <= 4:
        y, h = round(NORMAL_TOP_C), round(CARD_H_C)
        strip = (x, y, w, h)
    gaps = strip_gaps(canvas, strip)
    if gaps:
        return HandLayout(False, strip, (), (f"strip has gaps (missing or covered card?): {gaps}",))
    cw = CARD_ASPECT * h
    n = max(1, round(w / cw))
    notes = []
    if abs(w - n * cw) > 0.04 * n * cw:
        return HandLayout(False, strip, (), (
            f"strip width {w} is not an integer multiple of card width {cw:.1f}; "
            "possible overlap or partial occlusion (unverified layout)",))
    step = w / n
    # 以邊界暗帶微調並驗證
    g = canvas[y + int(0.3 * h): y + int(0.7 * h), :].min(axis=2).astype(float).mean(axis=0)
    xs, hits = [x], 0
    for i in range(1, n):
        c = int(round(x + i * step))
        lo, hi = max(0, c - 4), min(len(g), c + 5)
        j = lo + int(np.argmin(g[lo:hi]))
        base = np.median(g[max(0, c - 14):c + 15])
        hits += (base - g[j]) > 6
        xs.append(j)
    xs.append(x + w)
    if n > 1 and hits < 0.75 * (n - 1):
        notes.append(f"only {hits}/{n - 1} card boundaries confirmed by dark bands")
        return HandLayout(False, strip, (), tuple(notes))
    cards = tuple(CardBox(i, xs[i], y, xs[i + 1] - xs[i], h) for i in range(n))
    return HandLayout(True, strip, cards, tuple(notes))


def _slot_boxes(x0: float, n: int, lifted: list) -> tuple:
    boxes = []
    for i in range(n):
        if not lifted[i]:
            boxes.append(CardBox(i, round(x0 + i * CARD_W_C), round(NORMAL_TOP_C),
                                 round(CARD_W_C), round(CARD_H_C), False))
        else:
            w, h = CARD_W_C * SEL_SCALE, CARD_H_C * SEL_SCALE
            cx = x0 + (i + 0.5) * CARD_W_C
            cy = NORMAL_TOP_C + CARD_H_C / 2 - SEL_LIFT_C
            boxes.append(CardBox(i, round(cx - w / 2), round(cy - h / 2), round(w), round(h), True))
    return tuple(boxes)


def find_cards(canvas: np.ndarray) -> HandLayout:
    """未選取：沿用嚴格切分（邊界暗帶驗證）。出現被選取的牌時改用常數版面並逐槽判斷上抬。"""
    strip = find_strip(canvas)
    plain = split_cards(canvas, strip)
    if plain.ok or strip is None:
        return plain
    x, y, w, h = strip
    n = max(1, round(w / CARD_W_C))
    if abs(w - n * CARD_W_C) > 2 * SEL_EXT_C + 3:
        return HandLayout(False, strip, (), plain.notes + (
            f"strip width {w} fits no slot count (n={n}); layout unknown",))
    if abs((y + h) - NORMAL_BOTTOM_C) > 4 and h < 1.05 * CARD_H_C:
        return HandLayout(False, strip, (), plain.notes + (
            "strip bottom differs from the known layout; refusing to guess",))
    gaps = strip_gaps(canvas, strip)
    x0 = x + (w - n * CARD_W_C) / 2
    by0, by1 = int(NORMAL_BOTTOM_C - 14), int(NORMAL_BOTTOM_C - 3)
    wm = white_mask(canvas[by0:by1])
    lifted = []
    slot_centres = []
    for i in range(n):
        xa, xb = int(x0 + (i + 0.3) * CARD_W_C), int(x0 + (i + 0.7) * CARD_W_C)
        slot_centres.append((xa, xb))
        lifted.append(bool(wm[:, xa:xb].mean() < 0.6))
    # 單張抬起時，其他牌讓 strip 仍停在正常底緣，但抬起牌的底部會形成小暗缺口。
    # 只豁免完全位於抬起槽中央的小缺口；整張缺牌／大範圍遮擋仍必須拒絕。
    for gx, gw in gaps:
        if not any(lifted[i] and xa <= gx and gx + gw <= xb
                   for i, (xa, xb) in enumerate(slot_centres)):
            return HandLayout(False, strip, (), plain.notes + (
                f"strip has gaps (missing or covered card?): {gaps}",))
    if all(lifted) and abs((y + h) - NORMAL_BOTTOM_C) <= 4:
        return HandLayout(False, strip, (), plain.notes + ("all slots look raised but the strip bottom is at the normal edge",))
    note = f"selection-aware layout: {sum(lifted)}/{n} slots lifted"
    return HandLayout(True, strip, _slot_boxes(x0, n, lifted), (note,))
