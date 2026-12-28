import pytest

from brain.advisor import advise
from brain.effects import hand_size
from brain.live_policy import TurnContext
from brain.rules import load_items, load_rules
from brain.score import Card, detect_hand, score


def cards(*specs):
    return [Card(rank, suit) for rank, suit in specs]


def context(**overrides):
    values = dict(target=150, total=0, plays_left=2, discards_left=1)
    values.update(overrides)
    return TurnContext(**values)


def test_basic_pair_is_recommended_before_all_rare_variants_are_verified():
    result = advise(cards((5, 0), (5, 1), (6, 2)), load_rules(), context())
    assert result.status == "ok"
    assert result.kind == "play" and result.indices == (0, 1)
    assert result.score == 80 and result.hand_type == "PAIR"
    assert "一對" not in result.explanation  # internal enum remains available to the UI
    assert "80" in result.explanation


def test_tracked_two_pair_level_changes_only_that_hands_score():
    hand = cards((5, 0), (5, 1), (6, 2), (6, 3), (7, 0))
    levels = {hand: 1 for hand in load_rules()["hands"]}
    levels["TWO_PAIR"] = 2
    result = advise(hand, load_rules(), context(), hand_levels=levels)
    assert result.status == "ok" and result.indices == (0, 1, 2, 3)
    assert result.score == 328
    levels["TWO_PAIR"] = None
    assert advise(hand, load_rules(), context(), hand_levels=levels).status == "blocked_data"


def test_favourite_crown_upgrades_the_fourth_and_later_two_pair_candidates():
    rules = load_rules()
    hand = cards((5, 0), (5, 1), (6, 2), (6, 3), (7, 0))
    levels = {name: 1 for name in rules["hands"]}
    assert advise(hand, rules, context(), hand_levels=levels,
                  two_pair_play_count=2).score == 124
    fourth = advise(hand, rules, context(), hand_levels=levels,
                    two_pair_play_count=3)
    assert fourth.status == "ok" and fourth.score == 328
    assert advise(hand, rules, context(), hand_levels=levels,
                  two_pair_play_count=4).score == 328
    levels["TWO_PAIR"] = None
    assert advise(hand, rules, context(), hand_levels=levels,
                  two_pair_play_count=3).status == "blocked_data"


def test_favourite_crown_level_bonus_also_changes_all_hand_level_sum():
    rules = load_rules()
    item = load_items(rules)["all_hand_level_mult"]
    hand = cards((7, 0), (7, 1), (6, 2))
    levels = {name: 1 for name in rules["hands"]}
    assert advise(hand, rules, context(), informants=[item], hand_levels=levels,
                  two_pair_play_count=3).score == 1056
    assert advise(hand, rules, context(), informants=[item], hand_levels=levels,
                  two_pair_play_count=4).score == 1144


def test_heir_crown_adds_three_chuanwen_and_two_credibility_per_scored_card():
    rules = load_rules()
    heir = load_items(rules)["heir_crown"]
    two_pair = cards((12, 0), (12, 1), (9, 2), (9, 3))
    hand_type, scored = detect_hand(two_pair, rules, [heir])
    assert hand_type == "TWO_PAIR"
    # Live recording: TWO_PAIR level 2, Q/Q/9/9, four plain cards = 110x12.
    assert score(two_pair, scored, hand_type, 2, [heir], rules).total == 1320

    pair_with_kicker = cards((12, 0), (12, 1), (9, 2))
    hand_type, scored = detect_hand(pair_with_kicker, rules, [heir])
    assert hand_type == "PAIR" and len(scored) == 2
    # The unscored kicker does not trigger a third copy of the bonus.
    assert score(pair_with_kicker, scored, hand_type, 1, [heir], rules).total == 336


def test_even_steven_adds_four_credibility_per_scored_even_card():
    rules = load_rules()
    even_steven = load_items(rules)["even_steven"]
    pair = cards((6, 0), (6, 1), (7, 2))
    result = advise(pair, rules, context(), informants=[even_steven])
    assert result.status == "ok" and result.kind == "play"
    assert result.score == 420 and result.hand_type == "PAIR"
    odd_pair = cards((7, 0), (7, 1), (6, 2))
    odd_result = advise(odd_pair, rules, context(), informants=[even_steven])
    assert odd_result.status == "ok" and odd_result.score == 88


@pytest.mark.parametrize(("item_id", "suit"), [
    ("blood_rose_crown", 0), ("wind_crown", 1),
    ("snow_crown", 2), ("moon_crown", 3),
])
def test_suit_crowns_only_bonus_scored_matching_cards(item_id, suit):
    items = load_items(load_rules())
    result = advise(cards((7, suit), (7, (suit + 1) % 4), (6, 2)),
                    load_rules(), context(), informants=[items[item_id]])
    assert result.status == "ok" and result.score == 220
    off_suit = advise(cards((7, (suit + 1) % 4), (7, (suit + 2) % 4), (6, 2)),
                      load_rules(), context(), informants=[items[item_id]])
    assert off_suit.status == "ok" and off_suit.score == 88


def test_odd_todd_adds_thirty_chuanwen_per_scored_odd_card():
    items = load_items(load_rules())
    odd_pair = cards((7, 0), (7, 1), (6, 2))
    result = advise(odd_pair, load_rules(), context(), informants=[items["odd_todd"]])
    assert result.status == "ok" and result.score == 208
    even_pair = cards((6, 0), (6, 1), (7, 2))
    even_result = advise(even_pair, load_rules(), context(),
                         informants=[items["odd_todd"]])
    assert even_result.status == "ok" and even_result.score == 84


@pytest.mark.parametrize(("item_id", "specs", "expected"), [
    ("pair_chips_crown", [(7, 0), (7, 1), (6, 2)], 188),
    ("binary_crown", [(7, 0), (7, 1), (6, 2)], 748),
    ("two_pair_chips_crown", [(11, 0), (11, 1), (2, 2), (2, 3), (7, 0)], 248),
    ("flush_mult", [(2, 0), (3, 0), (4, 0), (5, 0), (9, 0)], 3066),
    ("straight_mult", [(2, 0), (3, 1), (4, 2), (5, 3), (6, 0)], 1920),
    ("saturated_set", [(7, 0), (7, 1), (7, 2), (6, 0), (6, 1)], 930),
    ("mirror_crown", [(11, 0), (11, 1), (2, 2), (2, 3), (7, 0)], 768),
    ("flowing_crown", [(2, 0), (3, 1), (4, 2), (5, 3), (6, 0)], 960),
    ("shared_joy_crown", [(2, 0), (3, 0), (4, 0), (5, 0), (9, 0)], 1168),
    ("three_way_crown", [(7, 0), (7, 1), (7, 2)], 423),
    ("unique_ranks", [(2, 0), (3, 1), (4, 2), (5, 3), (6, 0)], 480),
])
def test_reviewed_conditional_item_effects(item_id, specs, expected):
    hand = cards(*specs)
    item = load_items(load_rules())[item_id]
    result = advise(hand, load_rules(), context(), informants=[item])
    assert result.status == "ok" and result.score == expected


@pytest.mark.parametrize("item_id", [
    "trade", "picky", "miser", "silver_growth", "professional_drinker",
    "commoner_history", "chaos_summon", "ouroboros", "same_hand",
])
def test_resource_only_items_do_not_block_or_change_scoring(item_id):
    items = load_items(load_rules())
    hand = cards((7, 0), (7, 1), (6, 2))
    baseline = advise(hand, load_rules(), context())
    result = advise(hand, load_rules(), context(), informants=[items[item_id]])
    assert baseline.status == result.status == "ok"
    assert (result.score, result.indices) == (baseline.score, baseline.indices)


def test_hand_level_scaling_item_effect():
    items = load_items(load_rules())
    hand = cards((7, 0), (7, 1), (6, 2))
    result = advise(hand, load_rules(), context(), informants=[items["higher_education"]])
    assert result.status == "ok" and result.score == 118


def test_all_hand_level_item_uses_the_complete_tracked_level_sum():
    rules = load_rules()
    item = load_items(rules)["all_hand_level_mult"]
    hand = cards((7, 0), (7, 1), (6, 2))
    levels = {name: 1 for name in rules["hands"]}
    baseline = advise(hand, rules, context(), informants=[item], hand_levels=levels)
    assert baseline.status == "ok" and baseline.score == 1056
    levels["STRAIGHT"] = 2
    upgraded = advise(hand, rules, context(), informants=[item], hand_levels=levels)
    assert upgraded.status == "ok" and upgraded.score == 1144
    levels["STRAIGHT"] = None
    assert advise(hand, rules, context(), informants=[item],
                  hand_levels=levels).status == "blocked_data"


def test_discard_threshold_item_effect():
    hand = cards((7, 0), (7, 1), (6, 2))
    item = load_items(load_rules())["poor_crown"]
    result = advise(hand, load_rules(), context(discards_left=2), informants=[item])
    assert result.status == "ok" and result.score == 748


@pytest.mark.parametrize(("item_id", "specs"), [
    ("pair_chips_crown", [(7, 0), (6, 1), (2, 2)]),
    ("poor_crown", [(7, 0), (7, 1), (6, 2)]),
    ("two_pair_chips_crown", [(7, 0), (7, 1), (6, 2)]),
    ("flush_mult", [(7, 0), (7, 1), (6, 2)]),
    ("straight_mult", [(7, 0), (7, 1), (6, 2)]),
    ("saturated_set", [(7, 0), (7, 1), (6, 2)]),
    ("mirror_crown", [(7, 0), (7, 1), (6, 2)]),
    ("flowing_crown", [(7, 0), (7, 1), (6, 2)]),
    ("shared_joy_crown", [(7, 0), (7, 1), (6, 2)]),
    ("three_way_crown", [(7, 0), (7, 1), (6, 2)]),
    ("unique_ranks", [(7, 0), (7, 1), (6, 2)]),
])
def test_conditional_item_effects_do_not_trigger_outside_their_conditions(item_id, specs):
    hand = cards(*specs)
    item = load_items(load_rules())[item_id]
    baseline = advise(hand, load_rules(), context())
    result = advise(hand, load_rules(), context(), informants=[item])
    assert baseline.status == "ok" and result.status == "ok"
    assert result.score == baseline.score


@pytest.mark.parametrize(("item_id", "specs", "expected_type", "expected"), [
    ("tolerance", [(2, 0), (3, 1), (4, 2), (5, 3)], "STRAIGHT", 216),
    ("tolerance", [(2, 0), (3, 0), (4, 0), (9, 0)], "FLUSH", 408),
    ("shortcut", [(2, 0), (3, 1), (4, 2), (6, 0), (7, 3)], "STRAIGHT", 248),
])
def test_hand_recognition_modifiers(item_id, specs, expected_type, expected):
    items = load_items(load_rules())
    result = advise(cards(*specs), load_rules(), context(), informants=[items[item_id]])
    assert result.status == "ok" and result.hand_type == expected_type
    assert result.score == expected


@pytest.mark.parametrize(("item_id", "rank", "expected"), [
    ("odd_retrigger", 3, 84),
    ("even_retrigger", 2, 76),
])
def test_rank_retrigger_modifiers(item_id, rank, expected):
    items = load_items(load_rules())
    result = advise(cards((rank, 0), (rank, 1), (6 if rank != 6 else 7, 2)),
                    load_rules(), context(), informants=[items[item_id]])
    assert result.status == "ok" and result.score == expected


def test_person_retrigger_modifier():
    rules = load_rules()
    rules["verified_variants"]["court_pip"] = 10
    items = load_items(rules)
    result = advise(cards((13, 0), (13, 1), (6, 2)), rules, context(),
                    informants=[items["encore"]])
    assert result.status == "ok" and result.score == 100


def test_all_persons_modifier():
    items = load_items(load_rules())
    hand = cards((2, 0), (2, 1), (6, 2))
    result = advise(hand, load_rules(), context(),
                    informants=[items["crowd_portrait"], items["debut"]])
    assert result.status == "ok" and result.score == 476


def test_exactly_two_scored_effect_does_not_trigger_on_three():
    hand = cards((7, 0), (7, 1), (7, 2))
    rules = load_rules()
    item = load_items(rules)["binary_crown"]
    baseline = score(hand, hand, "THREE", 1, [], rules,
                     plays_left=2, discards_left=1, strict=True)
    result = score(hand, hand, "THREE", 1, [item], rules,
                   plays_left=2, discards_left=1, strict=True)
    assert result.total == baseline.total


def test_juggler_increases_the_expected_complete_hand_by_one():
    item = load_items(load_rules())["juggler"]
    assert hand_size(8, [item]) == 9
    assert hand_size(None, [item]) is None


@pytest.mark.parametrize("suits", [((0, 0, 0, 3, 3)), ((1, 1, 2, 2, 2))])
def test_blurred_suits_merges_only_the_two_documented_suit_pairs(suits):
    hand = cards(*zip((2, 4, 6, 8, 10), suits))
    rules = load_rules()
    item = load_items(rules)["blurred_suits"]
    assert detect_hand(hand, rules)[0] == "HIGH"
    hand_type, scored = detect_hand(hand, rules, [item])
    assert hand_type == "FLUSH"
    assert set(scored) == set(hand)


def test_blurred_suits_does_not_merge_across_the_two_groups():
    hand = cards((2, 0), (4, 0), (6, 0), (8, 1), (10, 1))
    rules = load_rules()
    item = load_items(rules)["blurred_suits"]
    assert detect_hand(hand, rules, [item])[0] == "HIGH"


def test_splash_scores_every_played_card_without_changing_the_hand_type():
    played = cards((7, 0), (7, 1), (6, 2))
    scoring_pair = played[:2]
    rules = load_rules()
    item = load_items(rules)["splash"]
    baseline = score(played, played, "PAIR", 1, [], rules,
                     plays_left=2, discards_left=1, strict=True)
    result = score(played, scoring_pair, "PAIR", 1, [item], rules,
                   plays_left=2, discards_left=1, strict=True)
    assert result == baseline


@pytest.mark.parametrize(("rank", "multiplier"), [(12, 4), (13, 4), (11, 1)])
def test_coronation_multiplies_credibility_for_each_scored_king_or_queen(rank, multiplier):
    hand = cards((rank, 0), (rank, 1))
    rules = load_rules()
    item = load_items(rules)["coronation"]
    baseline = score(hand, hand, "PAIR", 1, [], rules,
                     plays_left=2, discards_left=1, strict=True)
    result = score(hand, hand, "PAIR", 1, [item], rules,
                   plays_left=2, discards_left=1, strict=True)
    assert result.total == baseline.total * multiplier


def test_rule_dependent_wheel_play_does_not_become_a_tutorial_recommendation():
    hand = cards((1, 0), (2, 1), (3, 2), (4, 3), (5, 0))
    result = advise(hand, load_rules(), context())
    assert result.status == "blocked_data"
    assert result.kind == "none" and result.indices == ()


def test_invariant_best_play_uses_the_same_discard_threshold_as_live():
    hand = cards((5, 0), (5, 1), (6, 2), (7, 3), (8, 0))
    result = advise(hand, load_rules(), context(target=1000))
    assert result.status == "ok" and result.kind == "discard"
    assert result.indices == (2, 3, 4)
    assert result.core_indices == (0, 1)
    assert result.hand_type == "PAIR"


def test_invalid_context_and_empty_hand_fail_closed():
    hand = cards((5, 0), (5, 1))
    assert advise(hand, load_rules(), context(plays_left=0)).status == "invalid_context"
    assert advise([], load_rules(), context()).status == "no_action"


def test_rule_invariant_sampled_discard_uses_exact_remaining_deck():
    hand = cards((12, 0), (10, 1), (9, 2), (7, 1),
                 (5, 0), (5, 2), (4, 2), (3, 0))
    ctx = context(target=1000, total=622, plays_left=2, discards_left=4)
    baseline = advise(hand, load_rules(), ctx)
    assert baseline.kind == "discard" and baseline.indices == (0, 1, 2, 3, 6)
    deck = [Card(rank, suit) for suit in range(4) for rank in range(1, 14)
            if Card(rank, suit) not in hand]
    sampled = advise(hand, load_rules(), ctx, remaining=deck)
    assert sampled.status == "ok" and sampled.kind == "discard"
    assert sampled.indices == (0, 1, 3, 4, 7)
    assert sampled.core_indices == ()
    assert "取樣" in sampled.explanation


def test_invalid_or_overlapping_remaining_deck_retains_greedy_discard():
    hand = cards((12, 0), (10, 1), (9, 2), (7, 1),
                 (5, 0), (5, 2), (4, 2), (3, 0))
    ctx = context(target=1000, total=622, plays_left=2, discards_left=4)
    result = advise(hand, load_rules(), ctx, remaining=hand[:5])
    assert result.kind == "discard" and result.indices == (0, 1, 2, 3, 6)
