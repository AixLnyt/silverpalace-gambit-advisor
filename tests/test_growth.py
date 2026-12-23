import pytest

from app.growth import BY_NAME, GrowthTracker
from brain.rules import load_rules
from brain.score import Card, detect_hand, score
from core.vision.shop import ShopOffer, ShopReading


def reading(name, used, held=()):
    offers = (ShopOffer(0, name, 5),) if name else ()
    return ShopReading("ok", offers, 100, used, 5, None, held)


def purchased(name):
    tracker = GrowthTracker()
    tracker.observe_shop(reading(name, 0), ())
    tracker.observe_shop(reading(None, 1, (name,)), (name,))
    return tracker


def cards(specs):
    return [Card(rank, suit) for rank, suit in specs]


def fixed_score(specs, rules, items=()):
    played = cards(specs)
    hand_type, scored = detect_hand(played, rules, items)
    return score(played, scored, hand_type, 1, items, rules).total


@pytest.mark.parametrize(("name", "specs", "delta", "growth_delta"), [
    ("雙射之冠", ((7, 0), (7, 1), (6, 2)), 352, 352),
    ("節律之冠", ((2, 0), (3, 1), (4, 2), (5, 3), (6, 0)), 60, 60),
    ("孤行之冠", ((7, 0), (7, 1), (6, 2)), 396, 176),
])
def test_observed_purchase_scores_and_accumulates_triggering_play(name, specs, delta, growth_delta):
    rules = load_rules()
    tracker = purchased(name)
    items = tracker.apply((name,), (), rules)
    baseline = fixed_score(specs, rules)
    first = fixed_score(specs, rules, items)
    assert first == baseline + delta

    played = {"reason": "play", "played": [list(spec) for spec in specs]}
    assert tracker.observe_play(played, rules, items)
    grown = tracker.apply((name,), (), rules)
    second = fixed_score(specs, rules, grown)
    assert second == first + growth_delta


def test_growth_requires_observed_purchase_and_initial_nontrigger_is_fail_closed():
    rules = load_rules()
    name = "雙射之冠"
    assert GrowthTracker().apply((name,), (), rules) == ()
    tracker = GrowthTracker()
    tracker.observe_shop(reading(None, 1, (name,)), (name,))  # restart, not a purchase
    assert tracker.apply((name,), (), rules) == ()

    tracker = purchased(name)
    items = tracker.apply((name,), (), rules)
    pair_specs = ((7, 0), (7, 1), (6, 2))
    tracking = {"reason": "play", "played": [list(spec) for spec in pair_specs]}
    assert tracker.observe_play(tracking, rules, items)
    # The next non-pair keeps the accumulated +8, but does not grow again.
    high_specs = ((5, 0), (6, 1), (8, 2))
    baseline = fixed_score(high_specs, rules)
    grown = tracker.apply((name,), (), rules)
    assert fixed_score(high_specs, rules, grown) > baseline
    high_tracking = {"reason": "play", "played": [list(spec) for spec in high_specs]}
    assert not tracker.observe_play(high_tracking, rules, grown)
    assert tracker._values[name] == BY_NAME[name].amount


def test_missed_play_and_incomplete_sale_invalidate_growth():
    rules = load_rules()
    name = "雙射之冠"
    for reason in ("missed_transition", "target_reset", "unexpected_change"):
        tracker = purchased(name)
        items = tracker.apply((name,), (), rules)
        assert tracker.observe_play({"reason": reason, "played": []}, rules, items)
        assert tracker.apply((name,), (), rules) == ()
    tracker = purchased(name)
    tracker.observe_held(0, ())
    assert tracker.apply((), (), rules) == ()


def test_solitary_does_not_grow_for_two_unscored_cards():
    rules = load_rules()
    name = "孤行之冠"
    tracker = purchased(name)
    items = tracker.apply((name,), (), rules)
    specs = ((7, 0), (7, 1), (6, 2), (8, 3))
    tracking = {"reason": "play", "played": [list(spec) for spec in specs]}
    assert not tracker.observe_play(tracking, rules, items)
    assert tracker._values[name] == BY_NAME[name].initial
