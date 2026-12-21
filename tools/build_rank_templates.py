"""由標註樣本建立點數字形模板庫 lang/<tag>/ 並輸出聯絡表供人工確認字形名稱。
用法：python -m tools.build_rank_templates --samples DIR [--tag zh-Hant]"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import cv2
import numpy as np

from core.vision import evaluate as E
from core.vision.rank import RANK_NAMES


def contact_sheet(lib, samples, path):
    tiles = []
    for r in lib.ranks():
        g = lib.ex[r][0]
        big = cv2.resize((np.clip(g, 0, 1) * 255).astype(np.uint8), None, fx=6, fy=6,
                         interpolation=cv2.INTER_NEAREST)
        tile = 255 - cv2.cvtColor(big, cv2.COLOR_GRAY2BGR)
        n_cards = sum(s.rank == r for s in samples)
        tile = cv2.copyMakeBorder(tile, 36, 8, 8, 8, cv2.BORDER_CONSTANT, value=(255, 255, 255))
        cv2.putText(tile, f"{RANK_NAMES[r]}  (n={n_cards})", (10, 26), cv2.FONT_HERSHEY_SIMPLEX,
                    0.8, (0, 0, 180), 2)
        tiles.append(tile)
    cols = 4
    rows = [np.hstack(tiles[i:i + cols] + [np.full_like(tiles[0], 255)] * (cols - len(tiles[i:i + cols])))
            for i in range(0, len(tiles), cols)]
    cv2.imwrite(str(path), np.vstack(rows))


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--samples", required=True)
    ap.add_argument("--ann", default="data/vision/annotations_v2.json")
    ap.add_argument("--tag", default="zh-Hant")
    a = ap.parse_args(argv)
    ann = json.loads(Path(a.ann).read_text(encoding="utf-8"))["hands"]
    frames = {n: cv2.imread(str(Path(a.samples) / n)) for n in ann}
    samples = E.collect(frames, ann)
    lib = E.build_library(samples).compact()
    out = Path("lang") / a.tag
    lib.save(out, a.tag)
    Path("reports").mkdir(exist_ok=True)
    contact_sheet(lib, samples, Path("reports/glyph_contact_sheet.png"))
    missing = [RANK_NAMES[r] for r in range(1, 14) if r not in lib.ex]
    print(f"saved {sum(len(v) for v in lib.ex.values())} exemplars for ranks "
          f"{[RANK_NAMES[r] for r in lib.ranks()]} -> {out}; MISSING ranks: {missing}")


if __name__ == "__main__":
    main()
