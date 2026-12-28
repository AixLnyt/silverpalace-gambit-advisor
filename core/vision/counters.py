"""Single-digit play/discard counters on the two central buttons."""
from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

import cv2
import numpy as np

from core.vision.hud import HUDDigitLibrary, _normalize_ink
from core.vision.panel import DigitResult

COUNTER_Y = 692
COUNTER_OFFSETS = {"discard": -245, "play": 290}
SEAL_COUNTER_Y = 340
SEAL_COUNTER_OFFSET = 677
COUNTER_W, COUNTER_H = 20, 26
COUNTER_DIGITS = frozenset(range(5))
SEAL_COUNTER_DIGITS = frozenset(range(3))


def extract_counter_glyph(cell: np.ndarray) -> Optional[np.ndarray]:
    """Normalize grey-on-dark or dark-on-light text using local contrast."""
    if cell.shape[:2] != (COUNTER_H, COUNTER_W):
        return None
    gray = cv2.cvtColor(cell, cv2.COLOR_BGR2GRAY).astype(np.float32)
    background = float(np.median(gray))
    high = float(np.percentile(gray, 99))
    low = float(np.percentile(gray, 1))
    if high - background > background - low:
        ink = np.clip((gray - background) / max(high - background, 1.0), 0, 1)
    else:
        ink = np.clip((background - gray) / max(background - low, 1.0), 0, 1)
    return _normalize_ink(ink)


def counter_glyph(canvas: np.ndarray, field: str) -> Optional[np.ndarray]:
    if field not in COUNTER_OFFSETS:
        raise ValueError(f"unknown counter field {field!r}")
    cx = canvas.shape[1] // 2 + COUNTER_OFFSETS[field]
    x0, y0 = cx - COUNTER_W // 2, COUNTER_Y - COUNTER_H // 2
    if x0 < 0 or y0 < 0 or x0 + COUNTER_W > canvas.shape[1] or y0 + COUNTER_H > canvas.shape[0]:
        return None
    return extract_counter_glyph(canvas[y0:y0 + COUNTER_H, x0:x0 + COUNTER_W])


class CounterDigitLibrary(HUDDigitLibrary):
    """Compact exemplars shared by both button counters (digits 0-4)."""

    def save(self, root: Path):
        root = Path(root)
        manifest = json.loads((root / "pack.json").read_text(encoding="utf-8"))
        files = {}
        directory = root / "counter_digit"
        directory.mkdir(parents=True, exist_ok=True)
        for digit, examples in self.ex.items():
            files[str(digit)] = []
            for i, glyph in enumerate(examples):
                relative = Path("counter_digit") / f"d_{digit}_{i}.png"
                cv2.imwrite(str(root / relative), np.uint8(np.clip(glyph, 0, 1) * 255))
                files[str(digit)].append(relative.as_posix())
        manifest["counter_digit_glyph"] = files
        manifest["counter_digit_glyph_note"] = "central play/discard counters; adaptive-polarity exemplars"
        (root / "pack.json").write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n",
                                       encoding="utf-8")

    @classmethod
    def load(cls, root: Path) -> "CounterDigitLibrary":
        root = Path(root)
        manifest = json.loads((root / "pack.json").read_text(encoding="utf-8"))
        lib = cls()
        for digit, files in manifest.get("counter_digit_glyph", {}).items():
            for filename in files:
                glyph = cv2.imread(str(root / filename), cv2.IMREAD_GRAYSCALE)
                if glyph is None:
                    raise ValueError(f"missing counter glyph {filename}")
                lib.ex[int(digit)].append(glyph.astype(np.float32) / 255.0)
        return lib


class SealDigitLibrary(CounterDigitLibrary):
    """Independent exemplars for the right-side seal-use counter."""

    @classmethod
    def load(cls, root: Path) -> "SealDigitLibrary":
        root = Path(root)
        manifest = json.loads((root / "pack.json").read_text(encoding="utf-8"))
        lib = cls()
        for digit, files in manifest.get("seal_digit_glyph", {}).items():
            for filename in files:
                glyph = cv2.imread(str(root / filename), cv2.IMREAD_GRAYSCALE)
                if glyph is None:
                    raise ValueError(f"missing seal glyph {filename}")
                lib.ex[int(digit)].append(glyph.astype(np.float32) / 255.0)
        return lib


@dataclass(frozen=True)
class CounterReading:
    plays_left: Optional[int]
    discards_left: Optional[int]
    status: str                         # "ok" | "partial" | "no_counters"
    play: DigitResult
    discard: DigitResult


def _read_one(canvas: np.ndarray, field: str, lib: CounterDigitLibrary,
              min_score: float, min_margin: float) -> DigitResult:
    glyph = counter_glyph(canvas, field)
    if glyph is None:
        return DigitResult(None, 0.0, 0.0, ())
    result = lib.classify(glyph)
    if result.best not in COUNTER_DIGITS or result.score < min_score or result.margin < min_margin:
        return DigitResult(None, result.score, result.margin, result.ranked)
    return result


def read_counters(canvas: np.ndarray, lib: CounterDigitLibrary, *,
                  min_score: float = 0.80, min_margin: float = 0.08) -> CounterReading:
    play = _read_one(canvas, "play", lib, min_score, min_margin)
    discard = _read_one(canvas, "discard", lib, min_score, min_margin)
    count = int(play.best is not None) + int(discard.best is not None)
    status = "ok" if count == 2 else ("partial" if count == 1 else "no_counters")
    return CounterReading(play.best, discard.best, status, play, discard)


def read_seal_counter(canvas: np.ndarray, lib: SealDigitLibrary, *,
                      min_score: float = 0.80,
                      min_margin: float = 0.08) -> Optional[int]:
    """Read the current count from the right-side 火漆印章 n/2 label."""
    cx = canvas.shape[1] // 2 + SEAL_COUNTER_OFFSET
    x0, y0 = cx - COUNTER_W // 2, SEAL_COUNTER_Y - COUNTER_H // 2
    if x0 < 0 or y0 < 0 or x0 + COUNTER_W > canvas.shape[1]:
        return None
    glyph = extract_counter_glyph(canvas[y0:y0 + COUNTER_H, x0:x0 + COUNTER_W])
    if glyph is None:
        return None
    result = lib.classify(glyph)
    if (result.best not in SEAL_COUNTER_DIGITS or result.score < min_score
            or result.margin < min_margin):
        return None
    return result.best
