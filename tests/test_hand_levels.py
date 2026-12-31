import pytest

from app.hand_levels import HAND_TYPES, HandLevelTracker
from brain.rules import load_rules
from core.vision.shop import ShopOffer, ShopReading


def reading(names, money=20, reroll=4):
    return ShopReading(
        "ok", tuple(ShopOffer(slot, name, None if name is None else 3)
                    for slot, name in enumerate(names)),
        money, 0, 5, reroll, ())


@pytest.mark.parametrize("name,hand", [
    ("琥珀拉格", "PAIR"), ("雙料拉格", "TWO_PAIR"),
    ("三花拉格", "THREE"), ("五月拉格", "STRAIGHT"),
    ("同心拉格", "FLUSH"), ("煙熏拉格", "FULL_HOUSE"),
    ("四彩拉格", "FOUR"), ("完美拉格", "FLUSH_FIVE"),
    ("孤獨拉格", "HIGH"),
])
def test_unique_lager_purchase_increments_only_its_hand(name, hand):
    tracker = HandLevelTracker()
    tracker.observe(reading((name, None, None, None)))
    levels = tracker.observe(reading((None, None, None, None), money=17))
    assert levels[hand] == 2
    assert all(levels[other] == 1 for other in HAND_TYPES if other != hand)
    assert tracker.observe(reading((None, None, None, None), money=17))[hand] == 2


def test_unique_purchase_followed_by_reroll_is_tracked():
    tracker = HandLevelTracker()
    tracker.observe(reading(("雙料拉格", None, None, None)))
    levels = tracker.observe(reading((None, None, None, None), money=13, reroll=5))
    assert levels["TWO_PAIR"] == 2


def test_equal_price_alternative_makes_offered_lager_levels_unknown():
    tracker = HandLevelTracker()
    tracker.observe(reading(("琥珀拉格", "衰變", None, None)))
    levels = tracker.observe(reading((None, None, None, None), money=13, reroll=5))
    assert levels["PAIR"] is None
    assert levels["HIGH"] == 1


def test_reroll_without_purchase_preserves_levels_until_shop_exit():
    tracker = HandLevelTracker()
    tracker.observe(reading(("孤獨拉格", "生息", None, None)))
    levels = tracker.observe(reading((None, None, None, None), money=16, reroll=5))
    assert levels["HIGH"] == 1


def test_unpurchased_lager_becomes_unknown_on_shop_exit_but_purchase_survives():
    tracker = HandLevelTracker()
    tracker.observe(reading(("孤獨拉格", None, None, None)))
    tracker.leave_shop()
    assert tracker.levels["HIGH"] is None

    tracker = HandLevelTracker()
    tracker.observe(reading(("孤獨拉格", None, None, None)))
    tracker.observe(reading((None, None, None, None), money=17))
    tracker.leave_shop()
    assert tracker.levels["HIGH"] == 2


def test_explicit_new_game_resets_unknown_and_upgraded_levels():
    tracker = HandLevelTracker()
    tracker.observe(reading(("孤獨拉格", None, None, None)))
    tracker.leave_shop()
    assert tracker.observe_turn({"target": 150, "total": 20}) is False
    assert tracker.observe_turn({"target": 150, "total": 0}) is True
    assert tracker.levels["HIGH"] == 1


def selected_panel(cards, selected, raw_cw, raw_cr):
    return {
        "hand": {
            "complete": True, "confirmed": True, "cards": cards,
            "slots": [{"lifted": index in selected} for index in range(len(cards))],
        },
        "panel": {"status": "ok", "raw_chuanwen": raw_cw,
                  "raw_credibility": raw_cr},
    }


def test_selected_pair_preview_recovers_level_two_after_restart():
    tracker = HandLevelTracker()
    cards = [[11, 0], [11, 1], [9, 2], [8, 3], [7, 0], [6, 1], [5, 2], [4, 3]]
    record = selected_panel(cards, {0, 1}, 45, 4)
    assert tracker.observe_panel(record, load_rules()) is True
    assert tracker.levels["PAIR"] == 2
    assert tracker.observe_panel(record, load_rules()) is False
    assert all(tracker.levels[hand] == 1 for hand in HAND_TYPES if hand != "PAIR")


def test_selected_panel_requires_exact_hand_and_upgraded_base_mult():
    tracker = HandLevelTracker()
    cards = [[11, 0], [11, 1], [9, 2], [8, 3], [7, 0], [6, 1], [5, 2], [4, 3]]
    # Level-one PAIR is 30x2; these unrelated values must not change state.
    assert not tracker.observe_panel(selected_panel(cards, {0, 1}, 45, 3), load_rules())
    assert not tracker.observe_panel(selected_panel(cards, {0}, 45, 4), load_rules())
    occluded = selected_panel(cards, {0, 1}, 45, 4)
    occluded["hand"]["confirmed"] = False
    assert not tracker.observe_panel(occluded, load_rules())
    assert tracker.levels["PAIR"] == 1
