"""計分快照：只用公開 API，跨版本比對行為是否改變。
用法：PYTHONPATH=. python tools/golden.py OUT.json"""
import itertools
import json
import sys

from brain.rules import load_items, load_rules
from brain.score import Card, detect_hand, score

SPECS = {
    "HIGH": [(2, 0), (5, 1), (9, 2), (11, 3), (13, 0)],
    "PAIR": [(7, 0), (7, 1), (9, 2), (11, 3), (13, 0)],
    "PAIR4": [(7, 0), (7, 1), (9, 2), (11, 3)],
    "TWO_PAIR": [(7, 0), (7, 1), (9, 2), (9, 3), (11, 0)],
    "THREE": [(7, 0), (7, 1), (7, 2), (9, 3), (11, 0)],
    "STRAIGHT": [(3, 0), (4, 1), (5, 2), (6, 3), (7, 0)],
    "FLUSH": [(2, 1), (4, 1), (6, 1), (9, 1), (11, 1)],
    "FULL_HOUSE": [(7, 0), (7, 1), (7, 2), (9, 3), (9, 0)],
    "FOUR": [(7, 0), (7, 1), (7, 2), (7, 3), (9, 0)],
    "STRAIGHT_FLUSH": [(3, 1), (4, 1), (5, 1), (6, 1), (7, 1)],
    "PAIR8_9": [(8, 0), (8, 1), (9, 2), (12, 3), (1, 0)],
}
VARS = {
    "round_mode": ["floor", "ceil", "half_up"],
    "effect_order": ["grouped", "left_to_right"],
    "traitor_pair_mode": ["stack", "replace"],
    "unscored_scope": ["played", "held"],
    "pips_add_to_chuanwen": [False, True],
}


def main(out):
    base = load_rules()
    ids = sorted(load_items(base))
    subsets = [()] + [(i,) for i in ids] + list(itertools.combinations(ids, 2))
    res = {}
    names = list(VARS)
    for combo in itertools.product(*VARS.values()):
        o = dict(zip(names, combo))
        rules = load_rules(**o)
        items = load_items(rules)
        for sname, spec in SPECS.items():
            c = [Card(r, s) for r, s in spec]
            ht, sc = detect_hand(c, rules)
            for sub in subsets:
                inf = [items[i] for i in sub]
                for lvl in (1, 2):
                    for pl in (1, 2):
                        for dl in (0, 4):
                            s = score(c, sc, ht, lvl, inf, rules, plays_left=pl,
                                      discards_left=dl, held=8 - len(c))
                            key = "|".join([sname, "+".join(sub), o["round_mode"],
                                            o["effect_order"], o["traitor_pair_mode"],
                                            o["unscored_scope"], str(o["pips_add_to_chuanwen"]),
                                            str(lvl), str(pl), str(dl)])
                            res[key] = [s.total, round(s.chuanwen, 9),
                                        round(s.credibility, 9), round(s.final_mult, 9)]
    json.dump(res, open(out, "w"))
    print(f"{len(res)} cases -> {out}")


if __name__ == "__main__":
    main(sys.argv[1])
