import argparse
import json
import random
from pathlib import Path

from brain.rules import load_rules
from brain.score import detect_hand, is_win, score
import sim.policy as P
from sim.sampled_policy import sampled
from sim.deck import assert_consistent, draw, fresh_deck

ROOT = Path(__file__).resolve().parents[1]


def play_round(hand, deck, target, policy, rng, rules, events):
    total, plays = 0, rules["limits"]["plays"]
    discards = rules["limits"]["discards"]
    while plays > 0 and not is_win(total, target, rules):
        kind, idx = policy(hand, deck, target, plays, discards, total, rng,
                           rules=rules)
        if kind == "discard" and discards > 0:
            for i in sorted(idx, reverse=True):
                hand.pop(i)
            draw(hand, deck, len(idx), rng, events)
            assert_consistent(hand, rules)
            discards -= 1
            continue
        played = [hand[i] for i in idx]
        ht, sc = detect_hand(played, rules)
        total += score(played, sc, ht, 1, [], rules, plays_left=plays,
                       discards_left=discards,
                       held=len(hand) - len(played)).total
        for i in sorted(idx, reverse=True):
            hand.pop(i)
        draw(hand, deck, len(played), rng, events)
        assert_consistent(hand, rules)
        plays -= 1
    return total, is_win(total, target, rules)


def run_once(policy, targets, rng, rules, events):
    deck = fresh_deck(rng)
    hand = [deck.pop() for _ in range(rules["limits"]["hand_size"])]
    reached = 0
    for rnd, target in enumerate(targets, 1):
        if rules["variants"]["reshuffle_between_rounds"]:
            deck = fresh_deck(rng)
            hand = [deck.pop() for _ in range(rules["limits"]["hand_size"])]
        _, won = play_round(hand, deck, target, policy, rng, rules, events)
        if not won:
            return reached
        reached = rnd
    return reached


def parse_sets(items):
    out = {}
    for kv in items:
        k, _, v = kv.partition("=")
        if v in ("true", "false"):
            out[k] = v == "true"
        elif v.lstrip("-").isdigit():
            out[k] = int(v)
        else:
            out[k] = v
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--runs", type=int, default=500)
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--policy", default="greedy", choices=["greedy", "random", "sampled"])
    ap.add_argument("--targets", default="data/targets/red_rose/1.json")
    ap.add_argument("--set", action="append", default=[], metavar="K=V")
    a = ap.parse_args()

    rules = load_rules(**parse_sets(a.set))
    targets = json.loads((ROOT / a.targets).read_text(encoding="utf-8"))["targets"]
    fn = {"greedy": P.greedy, "random": P.random_play, "sampled": sampled}[a.policy]
    rng = random.Random(a.seed)

    events = []
    depths = [run_once(fn, targets, rng, rules, events) for _ in range(a.runs)]
    full = sum(d == len(targets) for d in depths)
    print(f"runs={a.runs} full={full} ({full / a.runs:.1%}) "
          f"avg_depth={sum(depths) / len(depths):.2f} "
          f"deck_exhausted={events.count('deck_exhausted')}")


if __name__ == "__main__":
    main()
