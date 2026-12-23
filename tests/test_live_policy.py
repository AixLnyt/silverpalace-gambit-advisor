from brain import decision
from brain.live_policy import TurnContext, choose_action
from brain.rules import load_rules
from brain.score import Card


def cards(*specs):
    return [Card(rank, suit) for rank, suit in specs]


def verified_rules(**overrides):
    rules = load_rules(**overrides)
    rules["verified_variants"] = {
        key: rules["variants"][key] for key in decision.SCORING_VARIANTS
    }
    return rules


def context(**overrides):
    values = dict(target=150, total=0, plays_left=2, discards_left=1)
    values.update(overrides)
    return TurnContext(**values)


def test_shipped_rules_fail_closed_before_any_action():
    hand = cards((5, 0), (5, 1), (6, 2))
    result = choose_action(hand, load_rules(), context())
    assert result.status == "blocked_data"
    assert result.kind == "none" and result.indices == ()
    assert "variants not verified" in result.reason


def test_verified_rules_select_pair_through_shared_enumerator():
    hand = cards((5, 0), (5, 1), (6, 2))
    result = choose_action(hand, verified_rules(), context())
    assert result.status == "ok"
    assert result.kind == "play" and result.indices == (0, 1)
    assert result.score == 80 and result.candidates_evaluated > 0


def test_live_policy_applies_favourite_crown_candidate_level_upgrade():
    hand = cards((5, 0), (5, 1), (6, 2), (6, 3), (7, 0))
    rules = verified_rules()
    levels = {name: 1 for name in rules["hands"]}
    assert choose_action(hand, rules, context(), hand_levels=levels,
                         two_pair_play_count=2).score == 124
    result = choose_action(hand, rules, context(), hand_levels=levels,
                           two_pair_play_count=3)
    assert result.status == "ok" and result.score == 328


def test_verified_rules_use_same_discard_heuristic_as_simulation():
    hand = cards((5, 0), (5, 1), (6, 2), (7, 3), (8, 0))
    result = choose_action(hand, verified_rules(), context(target=1000))
    assert result.status == "ok"
    assert result.kind == "discard" and result.indices == (2, 3, 4)


def test_invalid_context_never_becomes_an_action():
    hand = cards((5, 0), (5, 1))
    result = choose_action(hand, verified_rules(), context(plays_left=0))
    assert result.status == "invalid_context" and result.kind == "none"
