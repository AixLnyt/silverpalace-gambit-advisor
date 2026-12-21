"""Build compact adaptive-polarity exemplars for central button counters."""
import json
from pathlib import Path
import sys

import cv2
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from core.vision.counters import CounterDigitLibrary, extract_counter_glyph


def main():
    root = Path(__file__).resolve().parent.parent
    samples = json.loads((root / "tests/fixtures/vision/counters.json").read_text())["samples"]
    lib = CounterDigitLibrary()
    for sample in samples:
        if sample["split"] != "train":
            continue
        image = cv2.imread(str(root / "tests/fixtures/vision/counters" / sample["file"]))
        if image is None:
            raise ValueError(sample["file"])
        glyph = extract_counter_glyph(image[:, 2:-2])
        if glyph is None:
            raise ValueError(f"no counter glyph: {sample['file']}")
        lib.ex[sample["value"]].append(glyph)
    lib.compact()
    lib.save(root / "lang/zh-Hant")
    print("counter templates:", {digit: len(items) for digit, items in lib.ex.items()})


if __name__ == "__main__":
    main()


