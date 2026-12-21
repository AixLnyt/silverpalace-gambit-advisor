"""Add labelled real card fixtures to an existing rank library.

The original hand sources and these later recording supplements have different
fixture formats. This command preserves the shipped library and adds only the
entries marked ``train`` in tests/fixtures/vision/ranks.json.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import cv2

from core.vision.rank import RankLibrary, RANK_NAMES, extract_glyph

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "tests" / "fixtures" / "vision"


def main(argv=None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--tag", default="zh-Hant")
    args = parser.parse_args(argv)
    meta = json.loads((FIXTURES / "ranks.json").read_text(encoding="utf-8"))
    lib = RankLibrary.load(ROOT / "lang" / args.tag)
    added = []
    for item in meta["cards"]:
        if item["role"] != "train":
            continue
        card = cv2.imread(str(FIXTURES / "rank_cards" / item["file"]))
        if card is None:
            raise FileNotFoundError(item["file"])
        glyphs = [extract_glyph(card), extract_glyph(card, True)]
        if any(g is None for g in glyphs):
            raise ValueError(f"{item['file']}: rank glyph extraction failed")
        for glyph in glyphs:
            lib.add(item["rank"], glyph)
        added.append(RANK_NAMES[item["rank"]])
    lib.compact().save(ROOT / "lang" / args.tag, args.tag)
    print(f"added {added}; ranks={ [RANK_NAMES[r] for r in lib.ranks()] }; "
          f"exemplars={sum(len(v) for v in lib.ex.values())}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
