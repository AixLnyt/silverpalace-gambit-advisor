"""影子日誌離線稽核：不需要新的遊戲操作，只用日誌內的資訊找「一致性」錯誤。

檢查項目（硬性違規 → 結束碼 1）：
  H1 同一手牌內出現重複牌
  H2 手牌未依點數遞減排列（A 最大；若遊戲改用花色排序請以 --no-sort-check 關閉）
  H3 同一目標分數下，完整 8 張手牌時我方分數下降（略過出牌動畫中間值）
軟性觀察（只回報、不影響結束碼）：
  S1 完整手牌的張數不是 --hand-size（常見於出牌動畫中途）
  S2 同一回合內，離開手牌的牌又出現（若屬實，表示回合內會重洗或讀錯）
  S3 跨回合再次出現的牌（支持「每回合牌庫重置」）
  S4 補回完整手牌且我方分數增加：用最後完整手牌移除的牌預測出牌分數，與 HUD 增量對照；
     面板若明確顯示升級後的基礎值／倍率，則同時檢查對應等級
  S5 面板讀數恰為某牌型的（基礎值, 倍率）：手牌是否含該牌型
  S6 schema 3 中 complete=True 但 confirmed=False 的筆數（complete_unconfirmed）
用法：python -m tools.audit_shadow logs/live_30rounds.jsonl [--hand-size 8] [--json]
注意：本工具抓得到「不一致」的錯誤，抓不到「一致地讀錯」（例如永遠把某張 3 讀成 J）。"""
from __future__ import annotations

import argparse
import itertools
import json
import sys
from collections import Counter

from brain.rules import load_rules
from brain.score import Card, detect_hand, score

NAMES = {1: "A", 10: "T", 11: "J", 12: "Q", 13: "K"}
SUITS = "RFSM"          # 0 薔薇 1 羽毛 2 雪花 3 月牙


def nm(c):
    return f"{NAMES.get(c[0], c[0])}{SUITS[c[1]]}"


def _key(rank):
    return 14 if rank == 1 else rank


def load(path):
    rows = []
    with open(path, encoding="utf-8") as f:
        for i, line in enumerate(f, 1):
            if line.strip():
                try:
                    rows.append(json.loads(line))
                except json.JSONDecodeError as e:
                    raise SystemExit(f"{path}:{i}: bad JSON ({e})")
    return rows


def hand_types_available(cards, rules):
    types = set()
    cs = [Card(*c) for c in cards]
    for n in range(1, min(5, len(cs)) + 1):
        for combo in itertools.combinations(cs, n):
            types.add(detect_hand(list(combo), rules)[0])
    return types


def audit(rows, *, hand_size=8, sort_check=True, rules=None) -> dict:
    rules = rules or load_rules()
    base_mult = {}
    for t, h in rules["hands"].items():
        base_mult.setdefault((h["base"], h["mult"]), []).append(t)
    hard, soft = [], []
    Sev = lambda lst, **kw: lst.append(kw)           # noqa: E731
    stats = Counter()
    seg, seg_gone, ever_seen_by_seg = 0, set(), {}
    last_target, last_score = None, None
    prev = None                                       # (cards, hud_score, index)
    recent_panels = []
    for i, r in enumerate(rows):
        h = r.get("hand", {})
        full_hand = (h.get("complete") and len(h.get("cards") or []) == hand_size
                     and (r.get("readiness") or {}).get("ready") is not False)
        hud = r.get("hud", {})
        if hud.get("status") == "ok":
            t, s = hud["target"], hud["my_score"]
            score_drop = last_score is not None and s < last_score
            if last_target is not None and t == last_target and score_drop and full_hand:
                Sev(hard, id="H3", index=i, msg=f"my_score fell {last_score}->{s} at target {t}")
            if ((last_target is not None and t != last_target)
                    or (score_drop and full_hand)):
                seg += 1
                seg_gone = set()
                prev = None
                recent_panels = []
            last_target, last_score = t, s
        pn = r.get("panel", {})
        if pn.get("status") == "ok" and pn.get("raw_chuanwen") is not None:
            recent_panels.append((pn["raw_chuanwen"], pn["raw_credibility"]))
            recent_panels = recent_panels[-32:]
        if not h.get("complete"):
            continue
        stats["complete_records"] += 1
        # Schema 3 records may carry independent-view confirmation separately
        # from the legacy complete flag. Older logs have no such assertion.
        if h.get("confirmed") is False:
            stats["complete_unconfirmed"] += 1
        elif h.get("confirmed") is True:
            stats["complete_confirmed"] += 1
        cards = [tuple(c) for c in h["cards"]]
        if len(set(cards)) != len(cards):
            Sev(hard, id="H1", index=i, msg="duplicate card in hand: " + " ".join(map(nm, cards)))
        if sort_check and [_key(c[0]) for c in cards] != sorted((_key(c[0]) for c in cards), reverse=True):
            Sev(hard, id="H2", index=i, msg="not sorted by rank: " + " ".join(map(nm, cards)))
        if len(cards) != hand_size:
            stats["complete_not_full"] += 1
            Sev(soft, id="S1", index=i, msg=f"complete hand has {len(cards)} cards (expected {hand_size}): " + " ".join(map(nm, cards)))
        stable_observation = (len(cards) == hand_size
                              and (r.get("readiness") or {}).get("ready") is not False)
        early_score_match = False
        cur_score = last_score
        if prev is not None and Counter(prev[0]) != Counter(cards):
            removed = list((Counter(prev[0]) - Counter(cards)).elements())
            added = list((Counter(cards) - Counter(prev[0])).elements())
            for c in added:
                if c in seg_gone:
                    stats["reappear_same_round"] += 1
                    Sev(soft, id="S2", index=i, msg=f"{nm(c)} left earlier this round and came back")
            seg_gone |= set(removed)
            seg_gone -= set(cards)
            if prev[1] is not None and cur_score is not None and cur_score > prev[1]:
                if 0 < len(removed) <= 5:
                    cs = [Card(*c) for c in removed]
                    ht, sc = detect_hand(cs, rules)
                    hand = rules["hands"][ht]
                    levels = {1}
                    for raw_cw, raw_cr in recent_panels:
                        for level in range(2, 101):
                            lv = level - 1
                            if (hand["base"] + hand["lvl_cw"] * lv == raw_cw
                                    and hand["mult"] + hand["lvl_cr"] * lv == raw_cr):
                                levels.add(level)
                    predictions = {
                        level: score(cs, sc, ht, level, [], rules).total
                        for level in sorted(levels)
                    }
                    ok = cur_score - prev[1] in predictions.values()
                    if not stable_observation and not ok:
                        # A partial or not-ready post-play hand can coincide with
                        # a HUD score animation. Defer a mismatch until a stable
                        # observation, but retain an exact early match as evidence.
                        continue
                    early_score_match = not stable_observation
                    stats["score_delta_match" if ok else "score_delta_mismatch"] += 1
                    pred = predictions[1] if len(predictions) == 1 else predictions
                    Sev(soft, id="S4", index=i, ok=ok,
                        msg=f"removed {' '.join(map(nm, removed))} ({'+' + ' '.join(map(nm, added)) if added else 'no draw seen'}) "
                            f"predicted {ht} {pred} vs HUD +{cur_score - prev[1]}")
                    recent_panels = []
                else:
                    stats["score_delta_skipped"] += 1
        # 跨回合再現（支持牌庫重置）
        for c in cards:
            first = ever_seen_by_seg.setdefault(c, seg)
            if first != seg:
                stats["cards_seen_in_earlier_round"] += 1
                ever_seen_by_seg[c] = seg
        if pn.get("status") == "ok" and pn.get("raw_chuanwen") is not None:
            key = (pn["raw_chuanwen"], pn["raw_credibility"])
            if key in base_mult:
                have = hand_types_available(cards, rules)
                ok = bool(set(base_mult[key]) & have)
                stats["panel_preview_consistent" if ok else "panel_preview_unexplained"] += 1
                if not ok:
                    Sev(soft, id="S5", index=i, msg=f"panel {key} looks like {base_mult[key]} but hand has no such subset")
        if stable_observation or early_score_match:
            prev = (cards, cur_score, i)
    stats["rounds_segments"] = seg + 1
    return {"records": len(rows), "stats": dict(stats), "hard": hard, "soft": soft}


def main(argv=None):
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("log", nargs="+")
    ap.add_argument("--hand-size", type=int, default=8)
    ap.add_argument("--no-sort-check", action="store_true")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    worst = 0
    for path in a.log:
        res = audit(load(path), hand_size=a.hand_size, sort_check=not a.no_sort_check)
        if a.json:
            print(json.dumps(res, ensure_ascii=False, indent=1))
        else:
            print(f"== {path}: {res['records']} records")
            for k, v in sorted(res["stats"].items()):
                print(f"   {k}: {v}")
            print(f"   HARD violations: {len(res['hard'])}")
            for v in res["hard"][:20]:
                print(f"     [{v['id']}] #{v['index']} {v['msg']}")
            for v in res["soft"]:
                if v["id"] in ("S4", "S5", "S2") or v["id"] == "S1":
                    flag = "" if v.get("ok", True) else "  <-- MISMATCH"
                    print(f"     [{v['id']}] #{v['index']} {v['msg']}{flag}")
        worst = max(worst, 1 if res["hard"] else 0)
    return worst


if __name__ == "__main__":
    sys.exit(main())
