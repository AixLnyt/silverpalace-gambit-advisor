"""以實機向量淘汰候選規則，並列出下一批可區分規則的實驗。

用法：
  python -m tools.calibrate
  python -m tools.calibrate --json

目前求解 variant；等級加成與知情者效果仍需各自的新向量，不憑空擬合。
"""
from __future__ import annotations

import argparse
import csv
import itertools
import json
from pathlib import Path

from brain.rules import ROOT, load_items, load_rules
from brain.score import Card, detect_hand, score

VARIANT_DOMAINS = {
    "pips_add_to_chuanwen": (False, True),
    "court_pip": tuple(range(14)),
    "win_on_tie": (False, True),
    "allow_wheel_straight": (False, True),
    "deck_allows_duplicates": (False, True),
    "reshuffle_between_rounds": (False, True),
    "traitor_pair_mode": ("stack", "replace"),
    "effect_order": ("grouped", "left_to_right"),
    "round_mode": ("floor", "ceil", "half_up"),
    "unscored_scope": ("played", "held"),
}
VECTOR_PATH = ROOT / "tests" / "vectors.csv"

EXPERIMENTS = {
    "win_on_tie": "讓本次得分恰好等於目標分，記錄勝負與目標分。",
    "allow_wheel_straight": "打出 A、2、3、4、5，記錄牌型與計分面板。",
    "deck_allows_duplicates": "取得同點同花色重複牌或五條，記錄牌型判定。",
    "reshuffle_between_rounds": "跨回合記錄牌堆 43/52 與已出牌，確認是否重洗。",
    "traitor_pair_mode": "攜帶背叛者打出 PAIR 或 TWO_PAIR，記錄傳聞。",
    "effect_order": "同時攜帶節儉與背叛者出牌，保留完整面板。",
    "round_mode": "取得非整數的可信度或總倍率，記錄最終得分。",
    "unscored_scope": "攜帶棄子之冠，分別測試未計分的出牌與持牌。",
}


def parse_cards(value: str) -> list[Card]:
    if not value:
        return []
    return [Card(int(rank), int(suit))
            for rank, suit in (card.split("_", 1) for card in value.split("|"))]


def load_vectors(path=VECTOR_PATH):
    with Path(path).open(encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def _matches(row, rules, items):
    played = parse_cards(row["played"])
    expected_scored = parse_cards(row["scored"])
    detected, scored = detect_hand(played, rules)
    if detected != row["hand_type"] or set(scored) != set(expected_scored):
        return False
    result = score(played, scored, row["hand_type"], int(row["level"]),
                   [items[i] for i in row["informants"].split(";") if i], rules,
                   plays_left=int(row["plays_left"]),
                   discards_left=int(row["discards_left"]), held=int(row["held"]))
    if result.total != int(row["raw_screen_score"]):
        return False
    for column, actual in (("raw_chuanwen", result.chuanwen),
                           ("raw_credibility", result.credibility)):
        if row[column] and actual != float(row[column]):
            return False
    return True


def eliminate(vectors=None, *, keep_candidates=False):
    vectors = load_vectors() if vectors is None else vectors
    rules = load_rules()
    items = load_items(rules)
    names = list(VARIANT_DOMAINS)
    survivors = []
    tested = 0
    for values in itertools.product(*(VARIANT_DOMAINS[name] for name in names)):
        candidate = dict(zip(names, values))
        tested += 1
        rules = load_rules(**candidate)
        if all(_matches(row, rules, items) for row in vectors):
            survivors.append(candidate)
    possible = {name: sorted({candidate[name] for candidate in survivors}, key=str)
                for name in names}
    determined = {name: values[0] for name, values in possible.items() if len(values) == 1}
    result = {"vectors": len(vectors), "tested": tested, "surviving": len(survivors),
              "possible": possible, "determined": determined}
    if keep_candidates:
        result["candidates"] = survivors
    return result


def next_experiments(analysis):
    rules = load_rules()
    items = load_items(rules)
    out = []
    for name, values in analysis["possible"].items():
        if len(values) > 1:
            out.append({"kind": "variant", "id": name,
                        "request": EXPERIMENTS[name]})
    for hand, data in rules["hands"].items():
        if not data["sourced"]:
            out.append({"kind": "hand_base", "id": hand,
                        "request": f"取得 {hand} 等級 1 的完整計分面板。"})
        if not data["lvl_sourced"]:
            out.append({"kind": "hand_level", "id": hand,
                        "request": f"取得 {hand} 等級 2 的完整計分面板。"})
    for item_id, item in sorted(items.items()):
        if not item["verified_in_game"]:
            out.append({"kind": "informant", "id": item_id,
                        "request": f"取得並使用 {item['name']}，記錄觸發前後面板。"})
    return out


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--json", action="store_true", help="輸出完整 JSON 與後續實驗")
    parser.add_argument("--show-candidates", action="store_true", help="JSON 中保留每個存活組合")
    args = parser.parse_args(argv)
    analysis = eliminate(keep_candidates=args.show_candidates)
    experiments = next_experiments(analysis)
    if args.json:
        print(json.dumps({"analysis": analysis, "next_experiments": experiments},
                         indent=2, ensure_ascii=False))
        return 0
    print(f"vectors={analysis['vectors']} tested={analysis['tested']} surviving={analysis['surviving']}")
    print("determined:", json.dumps(analysis["determined"], ensure_ascii=False))
    print("unresolved:", ", ".join(k for k, v in analysis["possible"].items() if len(v) > 1))
    print(f"next experiments: {len(experiments)} (use --json for details)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
