import random

from brain.rules import load_rules
from brain.score import Card
from sim.policy import greedy
from sim.sampled_policy import _discard_candidates, sampled


def cards(*specs):
    return [Card(rank, suit) for rank, suit in specs]


def context(hand, **overrides):
    values = dict(hand=hand, deck=cards(*[(r, s) for r in range(1, 14) for s in range(4)
                                          if (r, s) not in [(c.rank, c.suit) for c in hand]]),
                  target=1000, plays=2, discards=1, total=0,
                  rng=random.Random(7), rules=load_rules())
    values.update(overrides)
    return values


def test_immediate_winning_play_is_never_discarded():
    hand = cards((3, 1), (4, 1), (5, 1), (6, 1), (7, 1),
                 (9, 0), (10, 2), (12, 3))
    result = sampled(**context(hand, target=100))
    assert result == ("play", [0, 1, 2, 3, 4])


def test_pair_core_is_a_discard_candidate_and_decision_is_deterministic():
    hand = cards((8, 0), (8, 1), (7, 2), (6, 3),
                 (5, 0), (4, 1), (3, 2), (2, 3))
    candidates = _discard_candidates(hand, load_rules())
    assert candidates
    assert any({0, 1}.isdisjoint(drop) for drop in candidates)
    first = sampled(**context(hand, plays=1))
    second = sampled(**context(hand, plays=1, rng=random.Random(999)))
    assert first == second
    assert first[0] == "discard"


def test_protected_full_house_is_played_with_multiple_plays_left():
    hand = cards((7, 0), (7, 1), (7, 2), (9, 0), (9, 1),
                 (2, 2), (3, 3), (4, 0))
    result = sampled(**context(hand))
    assert result == ("play", [0, 1, 2, 3, 4])


def test_existing_greedy_behavior_is_unchanged():
    hand = cards((5, 0), (5, 1), (6, 2))
    result = greedy(hand, [], 1000, 2, 1, 0, random.Random(1), load_rules())
    assert result == ("discard", [2])
