"""Build independent right-anchored duel-HUD fixtures and digit templates."""
from __future__ import annotations

import json
from pathlib import Path

import cv2
import numpy as np

from core.capture import Frame
from core.normalize import Normalizer
from core.vision.hud import (HUDDigitLibrary, HUD_MY_ADVANCE,
                             HUD_MY_CENTER_FROM_RIGHT, HUD_TARGET_ADVANCE,
                             HUD_TARGET_CENTER_FROM_RIGHT, glyphs_for_number)

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "tests" / "fixtures" / "vision"


def fixture_canvas(name: str, width: int = 2580) -> np.ndarray:
    image = cv2.imread(str(FIXTURES / "hud" / f"{name}.png"))
    if image is None:
        raise ValueError(f"missing HUD fixture {name}")
    canvas = np.zeros((1080, width, 3), np.uint8)
    canvas[30:190, width - 480:width] = image
    return canvas


def main() -> int:
    meta = json.loads((FIXTURES / "hud.json").read_text(encoding="utf-8"))
    output = FIXTURES / "hud"
    output.mkdir(exist_ok=True)
    normalizer = Normalizer()
    for name, sample in meta["samples"].items():
        image = cv2.imread(str(ROOT / sample["evidence"]), cv2.IMREAD_COLOR)
        if image is None:
            raise ValueError(f"missing HUD evidence: {sample['evidence']}")
        canvas = normalizer.observe(Frame(image)).canvas
        crop = canvas[30:190, canvas.shape[1] - 480:canvas.shape[1]]
        cv2.imwrite(str(output / f"{name}.png"), crop)
    lib = HUDDigitLibrary()
    for name, sample in meta["samples"].items():
        if sample["split"] != "train":
            continue
        canvas = fixture_canvas(name)
        right = canvas.shape[1]
        for center, advance, key in (
            (right - HUD_MY_CENTER_FROM_RIGHT, HUD_MY_ADVANCE, "my"),
            (right - HUD_TARGET_CENTER_FROM_RIGHT, HUD_TARGET_ADVANCE, "target"),
        ):
            for digit, glyph in glyphs_for_number(canvas, center, advance, sample[key]):
                lib.add(digit, glyph)
    # Small-font digits also appear in the desk-side money/reroll fields.
    # Keep independently reviewed normalized supplements as reproducible inputs.
    for path in sorted((FIXTURES / "hud_digit_supplements").glob("d_*.png")):
        digit = int(path.stem.split("_")[1])
        glyph = cv2.imread(str(path), cv2.IMREAD_GRAYSCALE)
        if glyph is None:
            raise ValueError(f"invalid HUD digit supplement {path}")
        lib.add(digit, glyph.astype(np.float32) / 255.0)
    lib.compact()
    lib.save(ROOT / "lang" / "zh-Hant")
    print("saved HUD digits", {d: len(v) for d, v in sorted(lib.ex.items())})
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
