"""Write the complete 13x13 shipped-rank NCC boundary matrix."""
from __future__ import annotations

import itertools
import inspect
import json
from pathlib import Path

from core.vision.rank import RankLibrary, RANK_NAMES, ncc
from core.vision.reader import read_hand
from core.vision.rank import read_rank

ROOT = Path(__file__).resolve().parents[1]


def main() -> int:
    lib = RankLibrary.load(ROOT / "lang" / "zh-Hant")
    if lib.ranks() != list(range(1, 14)):
        raise ValueError("rank boundary report requires all 13 ranks")
    matrix = {}
    same_min = {}
    for rank, exemplars in lib.ex.items():
        values = [ncc(a, b) for a, b in itertools.combinations(exemplars, 2)]
        same_min[RANK_NAMES[rank]] = min(values) if values else None
    for a in lib.ranks():
        row = {}
        for b in lib.ranks():
            row[RANK_NAMES[b]] = max(ncc(x, y) for x in lib.ex[a] for y in lib.ex[b])
        matrix[RANK_NAMES[a]] = row
    cross = [(matrix[RANK_NAMES[a]][RANK_NAMES[b]], RANK_NAMES[a], RANK_NAMES[b])
             for a, b in itertools.combinations(lib.ranks(), 2)]
    result = {
        "metric": "maximum pairwise NCC across shipped exemplars; diagonal includes self",
        "same_rank_pair_min": same_min,
        "cross_rank_max": dict(zip(("score", "rank_a", "rank_b"), max(cross))),
        "matrix": matrix,
        "thresholds": {
            "read_hand": {k: v.default for k, v in inspect.signature(read_hand).parameters.items()
                          if k in ("min_score", "min_margin")},
            "read_rank": {k: v.default for k, v in inspect.signature(read_rank).parameters.items()
                          if k in ("min_score", "min_margin")},
        },
    }
    out = ROOT / "reports" / "rank_boundaries.json"
    out.write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(json.dumps({k: result[k] for k in ("same_rank_pair_min", "cross_rank_max", "thresholds")},
                     indent=2))
    print(f"-> {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
