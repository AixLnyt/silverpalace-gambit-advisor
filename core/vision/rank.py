"""點數辨識：左上角點數字形（權威來源）＋右下倒置字形（獨立交叉檢查）。

不做整手 OCR、不直接讀未旋轉的右下角。字形為深色低飽和的連通元件，取緊鄰邊界框後
等比縮放並置中，再與已知字形做正規化互相關（容許 ±3 px 位移）。信心不足或兩個視角不一致
一律輸出 None（unknown），不強行猜。
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

import cv2
import numpy as np

from core.vision.hand import white_mask

RANK_NAMES = {1: "A", **{r: str(r) for r in range(2, 10)}, 10: "T", 11: "J", 12: "Q", 13: "K"}
NAME_RANKS = {v: k for k, v in RANK_NAMES.items()}
GLYPH_REGION = (0.0, 0.0, 0.40, 0.225)       # x0,y0,x1,y1 相對牌寬高；避開下方小花色圖示
GLYPH_H, GLYPH_W = 32, 44
DARK_MAX, SAT_MAX = 130, 70


@dataclass(frozen=True)
class Glyph:
    ink: np.ndarray             # (GLYPH_H, GLYPH_W) float32, 0..1
    bbox: tuple                 # 相對牌寬高 (x0,y0,x1,y1)


def face_origin(img: np.ndarray) -> tuple:
    """牌面（亮且低飽和）實際的左上角。方框可能因版面常數誤差多含牌外背景，
    深色低飽和的背景（陰影、黑邊）會被誤當字形，所以取樣原點不能直接用方框左上角。"""
    h, w = img.shape[:2]
    wm = white_mask(img)
    cols = wm[int(.25 * h):int(.75 * h)].mean(axis=0) > 0.5
    rows = wm[:, int(.25 * w):int(.75 * w)].mean(axis=1) > 0.5
    return (int(np.argmax(cols)) if cols.any() else 0, int(np.argmax(rows)) if rows.any() else 0)


def extract_glyph(card: np.ndarray, rotated: bool = False) -> Optional[Glyph]:
    """rotated=True：先把整張牌轉 180°，讀右下角那份倒置字形。找不到或被區域邊界截斷回 None。"""
    img = cv2.rotate(card, cv2.ROTATE_180) if rotated else card
    h, w = img.shape[:2]
    fx, fy = face_origin(img)
    rx1, ry1 = int(GLYPH_REGION[2] * w), int(GLYPH_REGION[3] * h)
    reg = img[fy:fy + ry1, fx:fx + rx1]
    hsv = cv2.cvtColor(reg, cv2.COLOR_BGR2HSV)
    gray = reg.mean(axis=2)
    dark = ((gray < DARK_MAX) & (hsv[:, :, 1] < SAT_MAX)).astype(np.uint8)
    n, _, st, _ = cv2.connectedComponentsWithStats(dark, connectivity=8)
    comps = [i for i in range(1, n) if st[i, 4] >= 6]
    if not comps:
        return None
    big = max(st[i, 4] for i in comps)
    comps = [i for i in comps if st[i, 4] >= 0.25 * big]
    x0 = min(st[i, 0] for i in comps)
    y0 = min(st[i, 1] for i in comps)
    x1 = max(st[i, 0] + st[i, 2] for i in comps)
    y1 = max(st[i, 1] + st[i, 3] for i in comps)
    if x0 <= 0 or y0 <= 0 or x1 >= rx1 or y1 >= ry1:
        return None                                      # 字形被取樣區域截斷
    pad = 1
    patch = gray[max(0, y0 - pad):y1 + pad, max(0, x0 - pad):x1 + pad]
    ink = np.clip((235.0 - patch) / (235.0 - 45.0), 0, 1).astype(np.float32)
    ph, pw = ink.shape
    s = min((GLYPH_H - 2) / ph, (GLYPH_W - 2) / pw)
    nw, nh = max(1, round(pw * s)), max(1, round(ph * s))
    ink = cv2.resize(ink, (nw, nh), interpolation=cv2.INTER_AREA if s < 1 else cv2.INTER_CUBIC)
    out = np.zeros((GLYPH_H, GLYPH_W), np.float32)
    oy, ox = (GLYPH_H - nh) // 2, (GLYPH_W - nw) // 2
    out[oy:oy + nh, ox:ox + nw] = ink
    out = cv2.GaussianBlur(out, (3, 3), 0.8)
    return Glyph(out, ((x0 + fx) / w, (y0 + fy) / h, (x1 + fx) / w, (y1 + fy) / h))


def ncc(a: np.ndarray, b: np.ndarray, shift: int = 3) -> float:
    """正規化互相關，容許 ±shift px 位移（取最大值）。"""
    ap = cv2.copyMakeBorder(a, shift, shift, shift, shift, cv2.BORDER_CONSTANT, value=0)
    tpl = b[shift:-shift, shift:-shift]
    res = cv2.matchTemplate(ap, tpl, cv2.TM_CCOEFF_NORMED)
    return float(res.max())


@dataclass(frozen=True)
class RankResult:
    best: Optional[int]
    score: float
    margin: float               # 最佳與次佳（不同點數）的分差
    ranked: tuple               # ((rank, score), ...) 由高到低


class RankLibrary:
    def __init__(self):
        self.ex: dict[int, list] = {}

    def add(self, rank: int, glyph: Glyph):
        self.ex.setdefault(rank, []).append(glyph.ink)

    def ranks(self):
        return sorted(self.ex)

    def compact(self, thr: float = 0.99):
        """去除近重複範例；0.99 已通過留一手牌與解析度／壓縮劣化驗證。"""
        for r, exs in self.ex.items():
            keep = []
            for e in exs:
                if all(ncc(e, k) < thr for k in keep):
                    keep.append(e)
            self.ex[r] = keep
        return self

    def classify(self, glyph: Glyph) -> RankResult:
        if not self.ex:
            return RankResult(None, 0.0, 0.0, ())
        sc = {r: max(ncc(glyph.ink, e) for e in exs) for r, exs in self.ex.items()}
        ranked = tuple(sorted(sc.items(), key=lambda kv: -kv[1]))
        margin = ranked[0][1] - ranked[1][1] if len(ranked) > 1 else ranked[0][1]
        return RankResult(ranked[0][0], ranked[0][1], margin, ranked)

    def save(self, directory, tag="zh-Hant"):
        d = Path(directory)
        (d / "rank").mkdir(parents=True, exist_ok=True)
        pack = {}
        for r, exs in sorted(self.ex.items()):
            names = []
            for k, e in enumerate(exs):
                fn = f"rank/r_{RANK_NAMES[r]}_{k}.png"
                cv2.imwrite(str(d / fn), np.clip(e * 255, 0, 255).astype(np.uint8))
                names.append(fn)
            pack[RANK_NAMES[r]] = names
        pf = d / "pack.json"
        meta = json.loads(pf.read_text(encoding="utf-8")) if pf.exists() else {"tag": tag}
        meta.update({"glyph_hw": [GLYPH_H, GLYPH_W], "rank_glyph": pack,
                     "rank_glyph_note": "values are lists of exemplar PNGs (spec 8.1 shows one per rank)"})
        pf.write_text(json.dumps(meta, indent=2, ensure_ascii=False), encoding="utf-8")

    @classmethod
    def load(cls, directory):
        d = Path(directory)
        meta = json.loads((d / "pack.json").read_text(encoding="utf-8"))
        lib = cls()
        for name, files in meta["rank_glyph"].items():
            for fn in files:
                im = cv2.imread(str(d / fn), cv2.IMREAD_GRAYSCALE).astype(np.float32) / 255.0
                lib.ex.setdefault(NAME_RANKS[name], []).append(im)
        return lib


@dataclass(frozen=True)
class RankReading:
    rank: Optional[int]
    status: str                  # "ok" | "unknown" | "conflict" | "single_view"
    tl: Optional[RankResult]
    br: Optional[RankResult]


def read_rank(card: np.ndarray, lib: RankLibrary, *, min_score: float = 0.80,
              min_margin: float = 0.05, use_br: bool = True,
              conflict_floor: float = 0.70, conflict_margin: float = 0.02) -> RankReading:
    """use_br=False：右下視角不可信（例如被選取的牌其右下角被鄰牌遮住）。
    conflict_floor／conflict_margin：只有一個視角過門檻時，若另一視角雖未過門檻，卻以
    不低於 conflict_floor 的分數、且至少有 conflict_margin 的區分度指向**不同**點數，視為
    conflict（unknown），而不是 single_view。區分度近乎為 0 的讀數（例如被遮住後抓到的
    碎片，第一與第二名只差 0.004）不算有力反證。"""
    def view(rotated):
        g = extract_glyph(card, rotated)
        return lib.classify(g) if g else None
    tl, br = view(False), (view(True) if use_br else None)

    def good(r):
        return r is not None and r.best is not None and r.score >= min_score and r.margin >= min_margin
    if good(tl) and good(br):
        return RankReading(tl.best if tl.best == br.best else None,
                           "ok" if tl.best == br.best else "conflict", tl, br)
    if good(tl) != good(br):
        only, other = (tl, br) if good(tl) else (br, tl)
        if (other is not None and other.best is not None and other.best != only.best
                and other.score >= conflict_floor and other.margin >= conflict_margin):
            return RankReading(None, "conflict", tl, br)
        return RankReading(only.best, "single_view", tl, br)
    return RankReading(None, "unknown", tl, br)
