from dataclasses import replace

import pytest

from app.growth import BY_NAME, GrowthTracker
from brain.advisor import TurnContext, advise
from brain.rules import load_items, load_rules
from brain.score import Card, detect_hand, score
from core.vision.shop import ShopOffer, ShopReading


def reading(name, used, held=(), reroll=4):
    offers = (ShopOffer(0, name, 5),) if name else ()
    return ShopReading("ok", offers, 100, used, 5, reroll, held)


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
    ("籠絡", ((2, 0), (3, 0), (4, 0), (5, 1), (6, 2)), 200, 200),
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


@pytest.mark.parametrize(("name", "end_key", "first", "second"), [
    ("苦修", "end_discards", 114, 140),
    ("兩面派", "end_plays", 96, 105),
])
def test_round_end_events_grow_persistent_multiplier(name, end_key, first, second):
    rules = load_rules()
    specs = ((7, 0), (7, 1), (6, 2))
    tracker = purchased(name)
    assert fixed_score(specs, rules, tracker.apply((name,), (), rules)) == 88
    trigger_value = 4 if end_key == "end_discards" else 3
    ending = {"reason": "target_reset", "played": [], end_key: trigger_value}
    assert tracker.observe_play(ending, rules, ())
    assert fixed_score(specs, rules, tracker.apply((name,), (), rules)) == first
    assert tracker.observe_play(ending, rules, ())
    assert fixed_score(specs, rules, tracker.apply((name,), (), rules)) == second
    # Below the threshold, keep the old multiplier without growing it.
    below = {"reason": "target_reset", "played": [], end_key: 2}
    assert not tracker.observe_play(below, rules, ())
    assert fixed_score(specs, rules, tracker.apply((name,), (), rules)) == second
    unknown = {"reason": "target_reset", "played": []}
    assert tracker.observe_play(unknown, rules, ())
    assert tracker.apply((name,), (), rules) == ()


def test_reroll_grows_both_chuanwen_and_credibility_multiplier():
    rules = load_rules()
    name = "好事之徒"
    specs = ((7, 0), (7, 1), (6, 2))
    tracker = purchased(name)
    assert fixed_score(specs, rules, tracker.apply((name,), (), rules)) == 88
    tracker.observe_shop(reading(None, 1, (name,), reroll=5), (name,))
    items = tracker.apply((name,), (), rules)
    assert fixed_score(specs, rules, items) == 140
    tracker.observe_shop(reading(None, 1, (name,), reroll=6), (name,))
    assert fixed_score(specs, rules, tracker.apply((name,), (), rules)) == 201
    # Repeating the same shop state must not count another reroll.
    tracker.observe_shop(reading(None, 1, (name,), reroll=6), (name,))
    assert fixed_score(specs, rules, tracker.apply((name,), (), rules)) == 201


def test_reroll_cost_gap_invalidates_reroll_growth():
    rules = load_rules()
    name = "好事之徒"
    tracker = purchased(name)
    tracker.observe_shop(reading(None, 1, (name,), reroll=None), (name,))
    assert tracker.apply((name,), (), rules) == ()
    tracker = purchased(name)
    tracker.observe_shop(reading(None, 1, (name,), reroll=6), (name,))
    assert tracker.apply((name,), (), rules) == ()


def test_suit_straight_requires_three_suits_and_honors_merged_suits():
    rules = load_rules()
    name = "籠絡"
    nontrigger = ((2, 0), (3, 0), (4, 1), (5, 2), (6, 3))
    tracker = purchased(name)
    items = tracker.apply((name,), (), rules)
    assert fixed_score(nontrigger, rules, items) == fixed_score(nontrigger, rules)
    tracking = {"reason": "play", "played": [list(spec) for spec in nontrigger]}
    assert not tracker.observe_play(tracking, rules, items)
    assert tracker._values[name] == 0

    merged_specs = ((2, 1), (3, 2), (4, 3), (5, 0), (6, 0))
    merged = (load_items(rules)["blurred_suits"],)
    merged_items = tracker.apply((name,), merged, rules)
    assert fixed_score(merged_specs, rules, merged_items) == (
        fixed_score(merged_specs, rules, merged) + 200)


def test_missed_play_and_incomplete_sale_invalidate_growth():
    rules = load_rules()
    name = "雙射之冠"
    for reason in ("missed_transition", "unexpected_change"):
        tracker = purchased(name)
        items = tracker.apply((name,), (), rules)
        assert tracker.observe_play({"reason": reason, "played": []}, rules, items)
        assert tracker.apply((name,), (), rules) == ()
    tracker = purchased(name)
    tracker.observe_held(0, ())
    assert tracker.apply((), (), rules) == ()


@pytest.mark.parametrize("name", [
    "雙射之冠", "節律之冠", "孤行之冠", "籠絡", "好事之徒", "偏愛之冠",
    "火漆收藏家", "奸細", "強盜", "投機者",
])
def test_persistent_growth_survives_an_ordinary_round_reset(name):
    rules = load_rules()
    tracker = purchased(name)
    assert tracker.apply((name,), (), rules)
    ending = {"reason": "target_reset", "played": []}
    assert not tracker.observe_play(ending, rules, ())
    assert tracker.apply((name,), (), rules)


def test_accumulated_play_growth_survives_an_ordinary_round_reset():
    rules = load_rules()
    name = "雙射之冠"
    specs = ((7, 0), (7, 1), (6, 2))
    tracker = purchased(name)
    items = tracker.apply((name,), (), rules)
    played = {"reason": "play", "played": [list(spec) for spec in specs]}
    assert tracker.observe_play(played, rules, items)
    expected = fixed_score(specs, rules, tracker.apply((name,), (), rules))
    assert not tracker.observe_play({"reason": "target_reset"}, rules, items)
    assert fixed_score(specs, rules, tracker.apply((name,), (), rules)) == expected


def test_favourite_crown_counts_only_two_pair_and_survives_round_reset():
    rules = load_rules()
    name = "偏愛之冠"
    tracker = purchased(name)
    items = tracker.apply((name,), (), rules)
    assert items[0]["effects"] == [{"when": {}, "resource_only": True}]
    assert tracker.hand_level_play_count((name,), "TWO_PAIR") == 0
    specs = ((5, 0), (5, 1), (6, 2), (6, 3), (7, 0))
    played = {"reason": "play", "played": [list(spec) for spec in specs]}
    for expected in range(1, 5):
        assert tracker.observe_play(played, rules, items)
        assert tracker.hand_level_play_count((name,), "TWO_PAIR") == expected
    assert not tracker.observe_play({"reason": "target_reset", "played": []}, rules, items)
    assert tracker.hand_level_play_count((name,), "TWO_PAIR") == 4
    pair = {"reason": "play", "played": [[7, 0], [7, 1], [8, 2]]}
    assert not tracker.observe_play(pair, rules, items)
    assert tracker.hand_level_play_count((name,), "TWO_PAIR") == 4
    assert tracker.observe_play({"reason": "missed_transition", "played": []}, rules, items)
    assert tracker.hand_level_play_count((name,), "TWO_PAIR") is None


def test_favourite_crown_requires_an_observed_purchase():
    name = "偏愛之冠"
    tracker = GrowthTracker()
    tracker.observe_shop(reading(None, 1, (name,)), (name,))
    assert tracker.hand_level_play_count((name,), "TWO_PAIR") is None
    assert tracker.apply((name,), (), load_rules()) == ()


def test_solitary_does_not_grow_for_two_unscored_cards():
    rules = load_rules()
    name = "孤行之冠"
    tracker = purchased(name)
    items = tracker.apply((name,), (), rules)
    specs = ((7, 0), (7, 1), (6, 2), (8, 3))
    tracking = {"reason": "play", "played": [list(spec) for spec in specs]}
    assert not tracker.observe_play(tracking, rules, items)
    assert tracker._values[name] == BY_NAME[name].initial


def test_heir_crown_stops_scoring_after_observed_card_enhancement():
    rules = load_rules()
    heir = load_items(rules)["heir_crown"]
    names = ("儲君之冠",)

    tracker = GrowthTracker()
    assert tracker.apply(names, (heir,), rules) == (heir,)
    tracker.observe_seal_counter(1)
    assert tracker.apply(names, (heir,), rules) == (heir,)
    tracker.observe_seal_counter(0)
    assert tracker.apply(names, (heir,), rules) == ()

    # Direct shop application has no later consumable-counter transition.
    tracker = GrowthTracker()
    before = reading("賦權", 0)
    after = replace(before, offers=(ShopOffer(0, None, None),))
    tracker.observe_shop(before, ())
    tracker.observe_shop(after, ())
    assert tracker.apply(names, (heir,), rules) == ()


def test_spy_grows_by_point_three_per_destroyed_person_only():
    rules = load_rules()
    name = "奸細"
    specs = ((7, 0), (7, 1), (6, 2))
    tracker = purchased(name)
    assert fixed_score(specs, rules, tracker.apply((name,), (), rules)) == 88

    nonperson = {"reason": "destruction", "destroyed": [[10, 0]]}
    assert not tracker.observe_play(nonperson, rules, ())
    assert fixed_score(specs, rules, tracker.apply((name,), (), rules)) == 88

    person = {"reason": "destruction", "destroyed": [[13, 3]]}
    assert tracker.observe_play(person, rules, ())
    items = tracker.apply((name,), (), rules)
    assert items[0]["effects"] == [{"when": {}, "mul_cr": 1.3}]
    assert fixed_score(specs, rules, items) == 114

    repeated = {"reason": "destruction", "destroyed": []}
    assert not tracker.observe_play(repeated, rules, items)
    assert fixed_score(specs, rules, tracker.apply((name,), (), rules)) == 114
    assert not tracker.observe_play({"reason": "target_reset"}, rules, items)
    assert fixed_score(specs, rules, tracker.apply((name,), (), rules)) == 114


def test_robber_grows_by_twenty_chuanwen_per_destroyed_card():
    rules = load_rules()
    name = "強盜"
    specs = ((7, 0), (7, 1), (6, 2))
    tracker = purchased(name)
    baseline = fixed_score(specs, rules)
    items = tracker.apply((name,), (), rules)
    assert items[0]["effects"] == [{"when": {}, "add_cw": 0}]
    assert fixed_score(specs, rules, items) == baseline

    destroyed = {"reason": "destruction", "destroyed": [[10, 0], [13, 3]]}
    assert tracker.observe_play(destroyed, rules, ())
    items = tracker.apply((name,), (), rules)
    assert items[0]["effects"] == [{"when": {}, "add_cw": 40}]
    assert fixed_score(specs, rules, items) == baseline + 80

    repeated = {"reason": "destruction", "destroyed": []}
    assert not tracker.observe_play(repeated, rules, items)
    assert fixed_score(specs, rules, tracker.apply((name,), (), rules)) == baseline + 80
    assert not tracker.observe_play({"reason": "target_reset"}, rules, items)
    assert fixed_score(specs, rules, tracker.apply((name,), (), rules)) == baseline + 80


def test_robber_recovers_current_chuanwen_from_selected_tooltip():
    rules = load_rules()
    name = "強盜"
    specs = ((7, 0), (7, 1), (6, 2))
    tracker = GrowthTracker()
    assert tracker.apply((name,), (), rules) == ()
    assert tracker.observe_tooltip_values({name: 40})
    items = tracker.apply((name,), (), rules)
    assert fixed_score(specs, rules, items) == fixed_score(specs, rules) + 80


def test_gambler_restores_multiplier_and_blocks_when_lucky_card_identity_is_unknown():
    rules = load_rules()
    name = "投機者"
    specs = ((7, 0), (7, 1), (6, 2))
    tracker = GrowthTracker()
    assert tracker.apply((name,), (), rules) == ()
    assert tracker.observe_tooltip_values({name: 1.4})
    items = tracker.apply((name,), (), rules)
    assert items[0]["effects"] == [{"when": {}, "mul_cr": 1.4}]
    assert fixed_score(specs, rules, items) == 123

    # An exactly consumed 機遇 has an unknown card target. Until that card is
    # visible, both successful rolls and the informant's growth are uncertain.
    buy_seal(tracker, name, "機遇")
    tracker.observe_seal_counter(1)
    tracker.observe_seal_counter(0)
    assert tracker.apply((name,), (), rules) == ()
    assert not tracker.observe_play({"reason": "target_reset"}, rules, items)


def buy_seal(tracker, informant, seal):
    names = (() if informant is None else
             (informant,) if isinstance(informant, str) else tuple(informant))
    before = reading(seal, len(names), names)
    tracker.observe_shop(before, names)
    after = replace(reading(None, len(names), names), money=95)
    tracker.observe_shop(after, names)


@pytest.mark.parametrize("name", ["奸細", "強盜"])
def test_destruction_growth_fails_closed_on_possible_gift_break(name):
    rules = load_rules()
    tracker = purchased(name)
    buy_seal(tracker, name, "獻禮")
    tracker.observe_seal_counter(1)
    tracker.observe_seal_counter(0)
    items = tracker.apply((name,), (), rules)
    assert items
    played = {"reason": "play", "played": [[7, 0], [7, 1], [6, 2]]}
    assert tracker.observe_play(played, rules, items)
    assert tracker.apply((name,), (), rules) == ()


def test_mark_variety_counts_each_exactly_consumed_mark_type_once():
    rules = load_rules()
    name = "全成就者"
    specs = ((7, 0), (7, 1), (6, 2))
    tracker = purchased(name)
    assert fixed_score(specs, rules, tracker.apply((name,), (), rules)) == 88

    # Buying a seal does not enhance a card until its counter is consumed.
    buy_seal(tracker, name, "賦權")
    assert fixed_score(specs, rules, tracker.apply((name,), (), rules)) == 88
    assert not tracker.observe_seal_counter(1)
    assert tracker.observe_seal_counter(0)
    items = tracker.apply((name,), (), rules)
    assert items[0]["effects"] == [{"when": {}, "mul_cr": 1.3}]
    assert fixed_score(specs, rules, items) == 114

    # A second copy of the same BuffType is still only one variety.
    buy_seal(tracker, name, "賦權")
    tracker.observe_seal_counter(1)
    tracker.observe_seal_counter(0)
    assert fixed_score(specs, rules, tracker.apply((name,), (), rules)) == 114

    buy_seal(tracker, name, "升格")
    tracker.observe_seal_counter(1)
    tracker.observe_seal_counter(0)
    items = tracker.apply((name,), (), rules)
    assert abs(items[0]["effects"][0]["mul_cr"] - 1.6) < 1e-9
    assert not tracker.observe_play({"reason": "target_reset"}, rules, items)
    assert tracker.apply((name,), (), rules) == items


def test_mark_variety_requires_known_seals_and_surviving_cards():
    rules = load_rules()
    name = "全成就者"
    tracker = purchased(name)
    assert not tracker.observe_seal_counter(1)
    # A seal already held before tracking has an unknown type.
    assert tracker.observe_seal_counter(0)
    assert tracker.apply((name,), (), rules) == ()

    tracker = purchased(name)
    buy_seal(tracker, name, "賦權")
    tracker.observe_seal_counter(1)
    tracker.observe_seal_counter(0)
    assert tracker.observe_play({"reason": "destruction", "destroyed": [[10, 0]]},
                                rules, ())
    assert tracker.apply((name,), (), rules) == ()

    # Non-mark seals are safe when their purchase and sole use are both exact.
    tracker = purchased(name)
    buy_seal(tracker, name, "衰變")
    tracker.observe_seal_counter(1)
    assert not tracker.observe_seal_counter(0)
    assert tracker.apply((name,), (), rules)[0]["effects"] == [
        {"when": {}, "mul_cr": 1}]


def test_mark_variety_mixed_seals_and_gift_play_fail_closed():
    rules = load_rules()
    name = "全成就者"
    tracker = purchased(name)
    buy_seal(tracker, name, "賦權")
    buy_seal(tracker, name, "衰變")
    assert not tracker.observe_seal_counter(2)
    assert tracker.observe_seal_counter(1)
    assert tracker.apply((name,), (), rules) == ()

    tracker = purchased(name)
    buy_seal(tracker, name, "獻禮")
    tracker.observe_seal_counter(1)
    tracker.observe_seal_counter(0)
    items = tracker.apply((name,), (), rules)
    assert items[0]["effects"] == [{"when": {}, "mul_cr": 1.3}]
    assert tracker.observe_play({"reason": "play", "played": [[7, 0], [7, 1]]},
                                rules, items)
    assert tracker.apply((name,), (), rules) == ()


def test_mark_variety_purchase_uses_previously_established_mark_types():
    rules = load_rules()
    name = "全成就者"
    tracker = GrowthTracker()
    buy_seal(tracker, None, "賦權")
    tracker.observe_seal_counter(1)
    tracker.observe_seal_counter(0)
    tracker.observe_shop(reading(name, 0), ())
    tracker.observe_shop(reading(None, 1, (name,)), (name,))
    assert tracker.apply((name,), (), rules)[0]["effects"] == [
        {"when": {}, "mul_cr": 1.3}]


def test_stone_crown_uses_deck_total_and_tracks_passive_and_exact_destruction():
    rules = load_rules()
    name = "混沌之冠"
    specs = ((7, 0), (7, 1), (0, -1))
    tracker = GrowthTracker()
    assert tracker.apply((name,), (), rules) == ()
    tracker.observe_deck_total(53)
    assert fixed_score(specs, rules, tracker.apply((name,), (), rules)) == 238
    tracker.observe_deck_total(54)  # next-round 混沌召喚 adds one stone
    assert fixed_score(specs, rules, tracker.apply((name,), (), rules)) == 288

    tracker.observe_deck_total(53)
    tracker.observe_play({"reason": "destruction", "destroyed": [(7, 0)]}, rules, ())
    assert fixed_score(specs, rules, tracker.apply((name,), (), rules)) == 288
    tracker.observe_deck_total(52)
    tracker.observe_play({"reason": "destruction", "destroyed": [(0, -1)]}, rules, ())
    assert fixed_score(specs, rules, tracker.apply((name,), (), rules)) == 238


def test_stone_crown_counts_exact_transformation_but_not_unknown_copy():
    rules = load_rules()
    name = "混沌之冠"
    tracker = GrowthTracker()
    tracker.observe_deck_total(52)
    buy_seal(tracker, None, "嬗變")
    tracker.observe_seal_counter(1)
    tracker.observe_seal_counter(0)
    assert tracker.apply((name,), (), rules)[0]["effects"] == [{"when": {}, "add_cw": 25}]

    other = GrowthTracker()
    other.observe_deck_total(52)
    buy_seal(other, None, "裂變")
    other.observe_seal_counter(1)
    other.observe_seal_counter(0)
    other.observe_deck_total(53)
    assert other.apply((name,), (), rules) == ()

    # A copy used before the first deck OCR must not later be inferred as stone.
    before_reading = GrowthTracker()
    buy_seal(before_reading, None, "裂變")
    before_reading.observe_seal_counter(1)
    before_reading.observe_seal_counter(0)
    before_reading.observe_deck_total(53)
    assert before_reading.apply((name,), (), rules) == ()

    # The same fail-closed rule applies when the consumed seal type is unknown.
    unknown_seal = GrowthTracker()
    unknown_seal.observe_seal_counter(1)
    unknown_seal.observe_seal_counter(0)
    unknown_seal.observe_deck_total(53)
    assert unknown_seal.apply((name,), (), rules) == ()


def test_thin_deck_uses_current_deck_shortage_without_purchase_history():
    rules = load_rules()
    name = "刺客"
    specs = ((7, 0), (7, 1), (6, 2))
    tracker = GrowthTracker()
    assert tracker.apply((name,), (), rules) == ()
    tracker.observe_deck_total(52)
    assert fixed_score(specs, rules, tracker.apply((name,), (), rules)) == 88
    tracker.observe_deck_total(51)
    items = tracker.apply((name,), (), rules)
    assert items[0]["effects"] == [{"when": {}, "add_cr": 10}]
    assert fixed_score(specs, rules, items) == 528
    tracker.observe_deck_total(50)
    assert fixed_score(specs, rules, tracker.apply((name,), (), rules)) == 968
    tracker.observe_deck_total(53)
    assert fixed_score(specs, rules, tracker.apply((name,), (), rules)) == 88


def test_hologram_tracks_every_later_deck_addition_and_tooltip_restore():
    rules = load_rules()
    name = "博愛"
    tracker = purchased(name)
    tracker.observe_deck_total(52)
    assert tracker.apply((name,), (), rules)[0]["effects"] == [{"when": {}, "mul_cr": 1}]
    tracker.observe_deck_total(53)
    assert tracker.apply((name,), (), rules)[0]["effects"] == [{"when": {}, "mul_cr": 1.2}]
    tracker.observe_deck_total(55)
    assert tracker.apply((name,), (), rules)[0]["effects"] == [{"when": {}, "mul_cr": 1.6}]
    tracker.observe_deck_total(50)
    assert tracker.apply((name,), (), rules)[0]["effects"] == [{"when": {}, "mul_cr": 1.6}]
    tracker.observe_play({"reason": "target_reset", "played": []}, rules, ())
    assert tracker.apply((name,), (), rules)[0]["effects"] == [{"when": {}, "mul_cr": 1.6}]

    restored = GrowthTracker()
    assert restored.observe_tooltip_values({name: 1.4})
    assert restored.apply((name,), (), rules)[0]["effects"] == [{"when": {}, "mul_cr": 1.4}]


def test_steel_counts_only_provable_mark_cards_and_recovers_tooltip():
    rules = load_rules()
    name = "蟄伏者"
    tracker = purchased(name)
    assert tracker.apply((name,), (), rules)[0]["effects"] == [{"when": {}, "mul_cr": 1}]
    buy_seal(tracker, name, "賦權")
    tracker.observe_seal_counter(1)
    tracker.observe_seal_counter(0)
    # One marked card is still below the two-card trigger.
    assert tracker.apply((name,), (), rules)[0]["effects"] == [{"when": {}, "mul_cr": 1}]
    buy_seal(tracker, name, "升格")
    tracker.observe_seal_counter(1)
    assert tracker.observe_seal_counter(0)
    # The second seal may overwrite the first card, so the count is not provable.
    assert tracker.apply((name,), (), rules) == ()

    restored = GrowthTracker()
    assert restored.observe_tooltip_values({name: 1.3})
    assert restored.apply((name,), (), rules)[0]["effects"] == [{"when": {}, "mul_cr": 1.3}]
    buy_seal(restored, name, "賦權")
    restored.observe_seal_counter(1)
    assert restored.observe_seal_counter(0)
    assert restored.apply((name,), (), rules) == ()


def test_vampire_blocks_uncertain_same_play_devour_and_restores_tooltip():
    rules = load_rules()
    name = "吞噬之冠"
    restored = GrowthTracker()
    assert restored.observe_tooltip_values({name: 1.2})
    items = restored.apply((name,), (), rules)
    assert items[0]["effects"] == [{"when": {}, "mul_cr": 1.2}]

    tracker = purchased(name)
    buy_seal(tracker, name, "賦權")
    tracker.observe_seal_counter(1)
    tracker.observe_seal_counter(0)
    # Lua devours marked played cards and grows before its multiplier is scored.
    assert tracker.apply((name,), (), rules) == ()
    assert tracker.observe_play({"reason": "play", "played": [[7, 0], [7, 1]]},
                                rules, ())
    assert tracker.apply((name,), (), rules) == ()

    # A missed transition may hide a devour. Its effect on 蟄伏者 must survive
    # even if the vampire itself is no longer held when advice resumes.
    combo = purchased("蟄伏者")
    combo.observe_tooltip_values({name: 1})
    buy_seal(combo, ("蟄伏者", name), "賦權")
    combo.observe_seal_counter(1)
    combo.observe_seal_counter(0)
    assert combo._mark_card_count == 1
    assert combo.observe_play({"reason": "missed_transition", "played": []}, rules, ())
    assert combo.apply(("蟄伏者",), (), rules) == ()


def test_seal_counter_grows_collector_once_per_consumed_seal():
    rules = load_rules()
    name = "火漆收藏家"
    specs = ((7, 0), (7, 1), (6, 2))
    tracker = purchased(name)
    assert fixed_score(specs, rules, tracker.apply((name,), (), rules)) == 88
    assert not tracker.observe_seal_counter(1)
    assert tracker.observe_seal_counter(0)
    assert fixed_score(specs, rules, tracker.apply((name,), (), rules)) == 96
    assert not tracker.observe_seal_counter(0)

    # A refill establishes a new baseline; an OCR gap does not lose a later
    # two-seal decrease, and both uses are applied together.
    assert not tracker.observe_seal_counter(2)
    assert not tracker.observe_seal_counter(None)
    assert tracker.observe_seal_counter(0)
    assert fixed_score(specs, rules, tracker.apply((name,), (), rules)) == 114


def test_magic_crown_averages_all_uniform_buffs_and_preserves_pair_scores():
    rules = load_rules()
    magic = load_items(rules)["magic_crown"]
    high = [Card(1, 0)]
    hand_type, scored = detect_hand(high, rules, [magic])
    assert hand_type == "HIGH"
    branches = [51, 105, 21, 42, 21, 21, 105, 60]
    assert [score(high, scored, hand_type, 1, [magic], rules,
                  _magic_buff=buff).total for buff in range(1, 9)] == branches
    assert score(high, scored, hand_type, 1, [magic], rules).total == 53
    assert fixed_score(((11, 0), (11, 1)), rules, [magic]) == 100
    hand = cards(((13, 0), (12, 0), (11, 0), (11, 1),
                  (7, 1), (6, 0), (6, 1), (3, 1)))
    decision = advise(hand, rules, TurnContext(225, 60, 3, 3), [magic])
    assert (decision.status, decision.kind, decision.indices,
            decision.score, decision.hand_type) == (
                "ok", "play", (2, 3, 5, 6), 144, "TWO_PAIR")


def test_magic_crown_tracks_persistent_enhanced_card_identities():
    rules = load_rules()
    name = "獨角之冠"
    magic = load_items(rules)["magic_crown"]
    tracker = GrowthTracker()
    items = tracker.apply((name,), (magic,), rules)
    assert fixed_score(((1, 0),), rules, items) == 53
    assert tracker.observe_play({"reason": "play", "played": [[1, 0]]}, rules, items)
    items = tracker.apply((name,), (magic,), rules)
    assert fixed_score(((11, 0), (11, 1)), rules, items) == 100
    with pytest.raises(ValueError, match="persistent random buff"):
        fixed_score(((1, 0),), rules, items)

    # Ordinary rounds do not erase card enhancements; explicit new games do.
    tracker.observe_play({"reason": "target_reset", "played": []}, rules, items)
    items = tracker.apply((name,), (magic,), rules)
    with pytest.raises(ValueError, match="persistent random buff"):
        fixed_score(((1, 0),), rules, items)
    tracker.invalidate(new_game=True)
    items = tracker.apply((name,), (magic,), rules)
    assert fixed_score(((1, 0),), rules, items) == 53


def test_magic_crown_non_high_play_and_missed_transition_fail_safely():
    rules = load_rules()
    name = "獨角之冠"
    magic = load_items(rules)["magic_crown"]
    tracker = GrowthTracker()
    items = tracker.apply((name,), (magic,), rules)
    assert not tracker.observe_play({"reason": "mid_round_start", "played": []},
                                    rules, items)
    assert not tracker.observe_play(
        {"reason": "play", "played": [[11, 0], [11, 1]]}, rules, items)
    items = tracker.apply((name,), (magic,), rules)
    assert fixed_score(((1, 0),), rules, items) == 53
    assert tracker.observe_play({"reason": "missed_transition", "played": []}, rules, items)
    assert tracker.apply((name,), (magic,), rules) == ()
