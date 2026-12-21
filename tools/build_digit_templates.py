"""從獨立保存的面板樣本建立中央數字模板庫。"""
from __future__ import annotations

import json
from pathlib import Path

import cv2
import numpy as np

from core.vision.panel import DigitLibrary, FIELD_OFFSETS_C, glyphs_for_number

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "tests" / "fixtures" / "vision"


def fixture_canvas(name: str) -> np.ndarray:
    image = cv2.imread(str(FIXTURES / "panels" / f"{name}.png"))
    if image is None:
        raise ValueError(f"missing panel fixture {name}")
    canvas = np.zeros((1080, 2580, 3), np.uint8)
    canvas[90:170, 1090:1490] = image
    return canvas


def main() -> int:
    meta = json.loads((FIXTURES / "panels.json").read_text(encoding="utf-8"))
    lib = DigitLibrary()
    for name, sample in meta["samples"].items():
        if sample["split"] != "train":
            continue
        canvas = fixture_canvas(name)
        cx = canvas.shape[1] // 2
        for offset, key in zip(FIELD_OFFSETS_C, ("left", "right")):
            for digit, glyph in glyphs_for_number(canvas, cx + offset, sample[key]):
                lib.add(digit, glyph)
    lib.compact()
    lib.save(ROOT / "lang" / "zh-Hant")
    print("saved panel digits", {d: len(v) for d, v in sorted(lib.ex.items())})
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
