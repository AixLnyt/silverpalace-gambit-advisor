"""Offline sampled/core-preserving discard candidate.

This intentionally does not change sim.policy.greedy or brain.live_policy. Samples
come from the actual remaining deck and never consume the simulation RNG.
"""
from collections import Counter
from functools import lru_cache
from itertools import combinations
import random

from brain.score import detect_hand, pip, score
from sim.plays import enumerate_plays

SAMPLE_COUNT = 16
MIN_IMPROVEMENT = 1.06
PROTECTED_MADE_HANDS = {"FULL_HOUSE", "FOUR", "STRAIGHT_FLUSH"}


def _discard_candidates(hand, rules):
    counts = Counter(c.rank for c in hand)
    suits = Counter(c.suit for c in hand)
    candidates = set()

    def keep(predicate):
        drop = sorted(
            (i for i, card in enumerate(hand) if not predicate(i, card)),
            key=lambda i: (pip(hand[i], rules), hand[i].rank, hand[i].suit),
        )[:5]
        if drop:
            candidates.add(tuple(sorted(drop)))

    keep(lambda i, c: counts[c.rank] >= 2)
    keep(lambda i, c: False)
    for suit, count in suits.items():
        if count >= 3:
            keep(lambda i, c, suit=suit: c.suit == suit)
    for low in range(1, 10):
        window = set(range(low, low + 5))
        if len({c.rank for c in hand} & window) >= 4:
            seen = set()

            def in_straight_core(i, c):
                if c.rank not in window or c.rank in seen:
                    return False
                seen.add(c.rank)
                return True

            keep(in_straight_core)
    return sorted(candidates)


def _sampled_discard(hand, deck, goal, immediate_score, plays, discards, rules):
    candidates = _discard_candidates(hand, rules)
    if not candidates or len(deck) < 5:
        return []
    seed = ",".join(f"{c.rank}:{c.suit}" for c in hand) + f"|{discards}"
    rng = random.Random(seed)
    samples = [rng.sample(deck, 5) for _ in range(SAMPLE_COUNT)]

    @lru_cache(maxsize=32768)
    def value(combo):
        hand_type, scored = detect_hand(combo, rules)
        return score(combo, scored, hand_type, 1, [], rules).total

    def capped(cards):
        maximum = 0
        ordered = tuple(sorted(cards, key=lambda c: (c.rank, c.suit)))
        for size in range(min(5, len(ordered)), 0, -1):
            for combo in combinations(ordered, size):
                maximum = max(maximum, value(combo))
                if maximum >= goal:
                    return goal
        return maximum

    top = (-1, -1.0)
    result = []
    for drop in candidates:
        left = [card for i, card in enumerate(hand) if i not in drop]
        values = []
        for sample in samples:
            sampled_hand = left + sample[:len(drop)]
            values.append(capped(sampled_hand))
        metric = (sum(value >= goal for value in values), sum(values) / len(values))
        if metric > top:
            top = metric
            result = list(drop)
    if plays == 1 or top[1] > immediate_score * MIN_IMPROVEMENT:
        return result
    return []


def sampled(hand, deck, target, plays, discards, total, rng, rules=None):
    best = enumerate_plays(hand, rules, top_k=1)[0]
    immediate_score, hand_type, indices = best
    remaining = target - total
    if immediate_score >= remaining:
        return ("play", list(indices))
    goal = remaining / max(plays, 1)
    should_consider = discards > 0 and (
        plays == 1 or immediate_score < goal * .85
        or (discards >= 3 and immediate_score < goal and immediate_score < 1000)
    )
    if should_consider:
        if plays > 1 and hand_type in PROTECTED_MADE_HANDS:
            return ("play", list(indices))
        drop = _sampled_discard(
            hand, deck, goal, immediate_score, plays, discards, rules)
        if drop:
            return ("discard", drop)
    return ("play", list(indices))
