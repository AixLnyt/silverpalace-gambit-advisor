"""中央傳聞／可信度面板的數字讀取。

只用固定欄位內的白色數字，不做整頁 OCR。位數由 1～4 種切分競爭決定；
低信心、空欄或遮擋一律 unknown。選牌預覽與計分動畫共用同一面板。
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

import cv2
import numpy as np

from core.vision.rank import ncc

GLYPH_H, GLYPH_W = 32, 44
DIGIT_Y_C = 146
FIELD_OFFSETS_C = (-112, 107)       # 左：傳聞；右：可信度
DIGIT_ADVANCE_C = 18
CELL_W, CELL_H = 20, 32
MAX_DIGITS = 4


def _ink(cell: np.ndarray) -> np.ndarray:
    hsv = cv2.cvtColor(cell, cv2.COLOR_BGR2HSV)
    ink = np.clip((cell.min(axis=2).astype(np.float32) - 130.0) / 105.0, 0, 1)
    ink[hsv[:, :, 1] > 110] = 0
    return ink


def extract_digit(cell: np.ndarray) -> Optional[np.ndarray]:
    if cell.shape[:2] != (CELL_H, CELL_W):
        return None
    ink = _ink(cell)
    ys, xs = np.where(ink > 0.15)
    if len(xs) < 4:
        return None
    x0, x1, y0, y1 = xs.min(), xs.max() + 1, ys.min(), ys.max() + 1
    if x1 - x0 < 2 or y1 - y0 < 8:
        return None
    patch = ink[max(0, y0 - 1):min(CELL_H, y1 + 1),
                max(0, x0 - 1):min(CELL_W, x1 + 1)]
    ph, pw = patch.shape
    scale = min((GLYPH_H - 2) / ph, (GLYPH_W - 2) / pw)
    nw, nh = max(1, round(pw * scale)), max(1, round(ph * scale))
    patch = cv2.resize(patch, (nw, nh), interpolation=cv2.INTER_AREA if scale < 1 else cv2.INTER_CUBIC)
    out = np.zeros((GLYPH_H, GLYPH_W), np.float32)
    oy, ox = (GLYPH_H - nh) // 2, (GLYPH_W - nw) // 2
    out[oy:oy + nh, ox:ox + nw] = patch
    return cv2.GaussianBlur(out, (3, 3), 0.8)


def _cell(canvas: np.ndarray, cx: float, cy: float = DIGIT_Y_C) -> Optional[np.ndarray]:
    x, y = round(cx - CELL_W / 2), round(cy - CELL_H / 2)
    if x < 0 or y < 0 or y + CELL_H > canvas.shape[0] or x + CELL_W > canvas.shape[1]:
        return None
    return canvas[y:y + CELL_H, x:x + CELL_W]


def glyphs_for_number(canvas: np.ndarray, field_x: float, text: str) -> list:
    """訓練工具使用已知字串取得逐字字形；執行期不使用此函式。"""
    if not text or not text.isdigit() or len(text) > MAX_DIGITS:
        raise ValueError(f"bad panel number {text!r}")
    out = []
    for i, char in enumerate(text):
        cx = field_x + (i - (len(text) - 1) / 2) * DIGIT_ADVANCE_C
        cell = _cell(canvas, cx)
        glyph = extract_digit(cell) if cell is not None else None
        if glyph is None:
            raise ValueError(f"cannot extract digit {char!r} from panel")
        out.append((int(char), glyph))
    return out


@dataclass(frozen=True)
class DigitResult:
    best: Optional[int]
    score: float
    margin: float
    ranked: tuple


class DigitLibrary:
    def __init__(self):
        self.ex: dict[int, list] = {}

    def add(self, digit: int, glyph: np.ndarray):
        if not 0 <= digit <= 9:
            raise ValueError(f"bad digit {digit}")
        self.ex.setdefault(digit, []).append(glyph)

    def compact(self, thr: float = 0.99):
        for digit, exs in self.ex.items():
            keep = []
            for glyph in exs:
                if all(ncc(glyph, other) < thr for other in keep):
                    keep.append(glyph)
            self.ex[digit] = keep
        return self

    def classify(self, glyph: np.ndarray) -> DigitResult:
        if not self.ex:
            return DigitResult(None, 0.0, 0.0, ())
        scores = {d: max(ncc(glyph, e) for e in exs) for d, exs in self.ex.items()}
        ranked = tuple(sorted(scores.items(), key=lambda kv: -kv[1]))
        margin = ranked[0][1] - ranked[1][1] if len(ranked) > 1 else ranked[0][1]
        return DigitResult(ranked[0][0], ranked[0][1], margin, ranked)

    def save(self, directory):
        root = Path(directory)
        (root / "digit").mkdir(parents=True, exist_ok=True)
        for old in (root / "digit").glob("d_*.png"):
            old.unlink()
        pack = {}
        for digit, exs in sorted(self.ex.items()):
            names = []
            for i, glyph in enumerate(exs):
                name = f"digit/d_{digit}_{i}.png"
                cv2.imwrite(str(root / name), np.clip(glyph * 255, 0, 255).astype(np.uint8))
                names.append(name)
            pack[str(digit)] = names
        path = root / "pack.json"
        meta = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
        meta["digit_glyph"] = pack
        meta["digit_glyph_note"] = "central chuanwen/credibility panel digits; fixed-cell normalized exemplars"
        path.write_text(json.dumps(meta, indent=2, ensure_ascii=False), encoding="utf-8")

    @classmethod
    def load(cls, directory):
        root = Path(directory)
        meta = json.loads((root / "pack.json").read_text(encoding="utf-8"))
        lib = cls()
        for digit, files in meta.get("digit_glyph", {}).items():
            for name in files:
                image = cv2.imread(str(root / name), cv2.IMREAD_GRAYSCALE)
                if image is None:
                    raise ValueError(f"missing digit template {name}")
                lib.add(int(digit), image.astype(np.float32) / 255.0)
        return lib


@dataclass(frozen=True)
class NumberReading:
    value: Optional[int]
    status: str                  # "ok" | "unknown"
    score: float
    margin: float
    candidates: tuple = ()


@dataclass(frozen=True)
class PanelReading:
    raw_chuanwen: Optional[int]
    raw_credibility: Optional[int]
    status: str                  # "ok" | "partial" | "no_panel"
    left: NumberReading
    right: NumberReading


def read_number(canvas: np.ndarray, field_x: float, lib: DigitLibrary, *,
                min_score: float = 0.85, min_margin: float = 0.08) -> NumberReading:
    candidates = []
    for n in range(1, MAX_DIGITS + 1):
        results = []
        for i in range(n):
            cx = field_x + (i - (n - 1) / 2) * DIGIT_ADVANCE_C
            cell = _cell(canvas, cx)
            glyph = extract_digit(cell) if cell is not None else None
            if glyph is None:
                break
            result = lib.classify(glyph)
            if result.best is None:
                break
            results.append(result)
        if len(results) != n:
            continue
        low = min(r.score for r in results)
        mean = sum(r.score for r in results) / n
        margin = min(r.margin for r in results)
        candidates.append((low, mean, margin, n, results))
    if not candidates:
        return NumberReading(None, "unknown", 0.0, 0.0)
    low, mean, margin, n, results = max(candidates, key=lambda c: (c[0], c[1]))
    debug = tuple((c[3], round(c[0], 4), round(c[1], 4),
                   tuple(r.best for r in c[4])) for c in candidates)
    if low < min_score or margin < min_margin:
        return NumberReading(None, "unknown", low, margin, debug)
    value = int("".join(str(r.best) for r in results))
    return NumberReading(value, "ok", low, margin, debug)


def read_panel(canvas: np.ndarray, lib: DigitLibrary, *,
               min_score: float = 0.85, min_margin: float = 0.08) -> PanelReading:
    cx = canvas.shape[1] // 2
    left, right = [read_number(canvas, cx + offset, lib,
                               min_score=min_score, min_margin=min_margin)
                   for offset in FIELD_OFFSETS_C]
    count = int(left.value is not None) + int(right.value is not None)
    status = "ok" if count == 2 else ("partial" if count == 1 else "no_panel")
    return PanelReading(left.value, right.value, status, left, right)
