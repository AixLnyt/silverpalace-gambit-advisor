"""Right-anchored duel HUD score reader (normalized canvas coordinates)."""
from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

import cv2
import numpy as np

from core.vision.panel import (GLYPH_H, GLYPH_W, DigitResult, NumberReading,
                               _ink, ncc)

HUD_MAX_DIGITS = 4
HUD_CELL_W = 10
HUD_CELL_H = 24
HUD_SCORE_CY = 156
HUD_MY_CENTER_FROM_RIGHT = 320
HUD_TARGET_CENTER_FROM_RIGHT = 92
HUD_MY_ADVANCE = 11
HUD_TARGET_ADVANCE = 12


def _normalize_ink(ink: np.ndarray) -> Optional[np.ndarray]:
    ys, xs = np.where(ink > 0.15)
    if not len(xs):
        return None
    x0, x1, y0, y1 = xs.min(), xs.max() + 1, ys.min(), ys.max() + 1
    if y1 - y0 < 6:
        return None
    patch = ink[max(0, y0 - 1):min(ink.shape[0], y1 + 1),
                max(0, x0 - 1):min(ink.shape[1], x1 + 1)]
    ph, pw = patch.shape
    scale = min((GLYPH_H - 2) / ph, (GLYPH_W - 2) / pw)
    nw, nh = max(1, round(pw * scale)), max(1, round(ph * scale))
    patch = cv2.resize(patch, (nw, nh),
                       interpolation=cv2.INTER_AREA if scale < 1 else cv2.INTER_CUBIC)
    out = np.zeros((GLYPH_H, GLYPH_W), np.float32)
    oy, ox = (GLYPH_H - nh) // 2, (GLYPH_W - nw) // 2
    out[oy:oy + nh, ox:ox + nw] = patch
    return cv2.GaussianBlur(out, (3, 3), 0.8)


def _glyph(canvas: np.ndarray, cx: float) -> Optional[np.ndarray]:
    x0 = round(cx - HUD_CELL_W / 2)
    x1 = x0 + HUD_CELL_W
    y0, y1 = HUD_SCORE_CY - HUD_CELL_H // 2, HUD_SCORE_CY + HUD_CELL_H // 2
    if x0 < 0 or y0 < 0 or x1 > canvas.shape[1] or y1 > canvas.shape[0]:
        return None
    return _normalize_ink(_ink(canvas[y0:y1, x0:x1]))


def glyphs_for_number(canvas: np.ndarray, center: float, advance: float, value):
    text = str(value)
    if not text.isdigit() or not 1 <= len(text) <= HUD_MAX_DIGITS:
        raise ValueError("HUD value must contain one to four digits")
    for i, char in enumerate(text):
        cx = center + (i - (len(text) - 1) / 2) * advance
        glyph = _glyph(canvas, cx)
        if glyph is None:
            raise ValueError(f"empty HUD glyph in {value}")
        yield int(char), glyph


class HUDDigitLibrary:
    """NCC exemplars for the smaller duel-HUD digit font."""

    def __init__(self):
        self.ex = {d: [] for d in range(10)}

    def add(self, digit: int, glyph: np.ndarray):
        if glyph.shape != (GLYPH_H, GLYPH_W):
            raise ValueError("wrong HUD glyph shape")
        for old in self.ex[digit]:
            if ncc(glyph, old) > 0.99:
                return
        self.ex[digit].append(glyph.astype(np.float32))

    def compact(self):
        for digit, examples in self.ex.items():
            kept = []
            for glyph in sorted(examples, key=lambda g: float(g.sum()), reverse=True):
                if all(ncc(glyph, old) <= 0.99 for old in kept):
                    kept.append(glyph)
            self.ex[digit] = kept

    def classify(self, glyph: np.ndarray) -> DigitResult:
        scores = []
        for digit, examples in self.ex.items():
            if examples:
                scores.append((max(ncc(glyph, ex) for ex in examples), digit))
        if not scores:
            return DigitResult(None, 0.0, 0.0, ())
        scores.sort(reverse=True)
        best = scores[0][0]
        second = scores[1][0] if len(scores) > 1 else 0.0
        return DigitResult(scores[0][1], best, best - second,
                           tuple((d, round(s, 4)) for s, d in scores))


    def save(self, root: Path):
        root = Path(root)
        manifest = json.loads((root / "pack.json").read_text(encoding="utf-8"))
        files = {}
        for digit, examples in self.ex.items():
            directory = root / "hud_digit"
            directory.mkdir(parents=True, exist_ok=True)
            files[str(digit)] = []
            for i, glyph in enumerate(examples):
                relative = Path("hud_digit") / f"d_{digit}_{i}.png"
                cv2.imwrite(str(root / relative), np.uint8(np.clip(glyph, 0, 1) * 255))
                files[str(digit)].append(relative.as_posix())
        manifest["hud_digit_glyph"] = files
        manifest["hud_digit_glyph_note"] = "right-anchored duel scores; tight-cell normalized exemplars"
        (root / "pack.json").write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n",
                                       encoding="utf-8")

    @classmethod
    def load(cls, root: Path) -> "HUDDigitLibrary":
        root = Path(root)
        manifest = json.loads((root / "pack.json").read_text(encoding="utf-8"))
        lib = cls()
        for digit, files in manifest.get("hud_digit_glyph", {}).items():
            for filename in files:
                glyph = cv2.imread(str(root / filename), cv2.IMREAD_GRAYSCALE)
                if glyph is None:
                    raise ValueError(f"missing HUD glyph {filename}")
                lib.ex[int(digit)].append(glyph.astype(np.float32) / 255.0)
        return lib


@dataclass(frozen=True)
class HUDReading:
    my_score: Optional[int]
    target: Optional[int]
    status: str                  # "ok" | "partial" | "no_hud"
    my: NumberReading
    target_reading: NumberReading


def _read_number(canvas: np.ndarray, center: float, advance: float,
                 lib: HUDDigitLibrary, *, min_score: float, min_margin: float) -> NumberReading:
    candidates = []
    for n in range(1, HUD_MAX_DIGITS + 1):
        results = []
        for i in range(n):
            cx = center + (i - (n - 1) / 2) * advance
            glyph = _glyph(canvas, cx)
            if glyph is None:
                break
            result = lib.classify(glyph)
            if result.best is None:
                break
            results.append(result)
        if len(results) != n:
            continue
        # A centred digit from a longer number must not win as a one-digit read.
        # Reject a segmentation when unexplained ink remains in the numeric zone.
        zone_w = max(n, 3) * advance
        zx0 = round(center - zone_w / 2)
        zx1 = zx0 + zone_w
        zy0, zy1 = HUD_SCORE_CY - HUD_CELL_H // 2, HUD_SCORE_CY + HUD_CELL_H // 2
        if zx0 < 0 or zx1 > canvas.shape[1]:
            continue
        residual = _ink(canvas[zy0:zy1, zx0:zx1]) > 0.15
        for i in range(n):
            cx = center + (i - (n - 1) / 2) * advance
            x0 = max(zx0, round(cx - advance / 2))
            x1 = min(zx1, round(cx - advance / 2) + advance)
            residual[:, x0 - zx0:x1 - zx0] = False
        if np.count_nonzero(residual) > 2:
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


def read_hud(canvas: np.ndarray, lib: HUDDigitLibrary, *,
             min_score: float = 0.70, min_margin: float = 0.03) -> HUDReading:
    right = canvas.shape[1]
    my = _read_number(canvas, right - HUD_MY_CENTER_FROM_RIGHT, HUD_MY_ADVANCE,
                      lib, min_score=min_score, min_margin=min_margin)
    target = _read_number(canvas, right - HUD_TARGET_CENTER_FROM_RIGHT, HUD_TARGET_ADVANCE,
                          lib, min_score=min_score, min_margin=min_margin)
    count = int(my.value is not None) + int(target.value is not None)
    status = "ok" if count == 2 else ("partial" if count == 1 else "no_hud")
    return HUDReading(my.value, target.value, status, my, target)
