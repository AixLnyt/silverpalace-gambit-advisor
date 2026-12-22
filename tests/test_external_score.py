"""Differential vectors from Gloaming02/silverpalace-auto at commit 4adeadae.

External agreement is candidate-model evidence only, never LIVE verification.
"""
import pytest

from brain import decision
from brain.decision import UnverifiedDataError, evaluate_play
from brain.rules import load_items, load_rules
from brain.schema import prepare_items
from brain.score import Card, detect_hand, score

RULES = load_rules()
ITEMS = load_items(RULES)


def cards(spec):
    return [Card(rank, suit) for rank, suit in spec]


def no_pips_rules(**overrides):
    rules = load_rules(**overrides)
    rules["variants"]["pips_add_to_chuanwen"] = False
    return rules


def score_detected(played, informants, rules, **kwargs):
    hand_type, scored = detect_hand(played, rules, informants)
    return score(played, scored, hand_type, 1, informants, rules, **kwargs)


@pytest.mark.parametrize("spec,expected", [
    # score.py test(): AM KM QM JM 9M -> 600.
    ([(1, 0), (13, 0), (12, 0), (11, 0), (9, 0)], 600),
    # score.py test(): AR KR QR JR 10R -> 1510.
    ([(1, 0), (13, 0), (12, 0), (11, 0), (10, 0)], 1510),
])
def test_external_recorded_flush_vectors(spec, expected):
    assert score_detected(cards(spec), [], RULES).total == expected


def test_external_suit_crown_counts_every_scored_card():
    played = cards([(2, 0), (4, 0), (6, 0), (9, 0), (11, 0)])
    result = score_detected(played, [ITEMS["blood_rose_crown"]], no_pips_rules())
    # advise.py: each scored matching-suit card adds 3 credibility.
    assert result.chuanwen == 50
    assert result.credibility == 6 + 5 * 3
    assert result.total == 1050


def test_external_suit_crown_ignores_unscored_cards():
    played = cards([(7, 1), (7, 2), (9, 0), (11, 3), (13, 1)])
    result = score_detected(played, [ITEMS["blood_rose_crown"]], no_pips_rules())
    assert result.credibility == 2
    assert result.total == 60


@pytest.mark.parametrize("informant_ids,expected_credibility", [
    (["last_stand", "conspiracy"], 2 * 3 + 3 * 2),
    (["conspiracy", "last_stand"], (2 + 3 * 2) * 3),
])
def test_external_last_stand_respects_effect_order(informant_ids,
                                                   expected_credibility):
    played = cards([(7, 0), (7, 1), (9, 2), (11, 3), (13, 0)])
    informants = [ITEMS[item_id] for item_id in informant_ids]
    result = score_detected(played, informants,
                            no_pips_rules(effect_order="left_to_right"),
                            plays_left=1)
    # advise.py applies 最後一戰's credibility multiplier in slot order.
    assert result.credibility == expected_credibility
    assert result.total == 30 * expected_credibility


def test_per_suit_card_effect_requires_a_suit_condition():
    data = {"informants": [{
        "id": "bad_suit_effect", "name": "bad", "source": "differential",
        "verified_in_game": False,
        "effects": [{"when": {}, "add_cr_per_scored_suit_card": 3}],
    }]}
    with pytest.raises(ValueError, match="needs scored_suit"):
        prepare_items(data, RULES)


@pytest.mark.parametrize("item_id", ["blood_rose_crown", "last_stand", "even_steven"])
def test_external_differential_items_remain_live_blocked(item_id):
    assert ITEMS[item_id]["verified_in_game"] is False
    rules = no_pips_rules()
    rules["verified_variants"] = {
        key: rules["variants"][key] for key in decision.SCORING_VARIANTS
    }
    played = cards([(7, 0), (7, 1), (9, 2), (11, 3), (13, 0)])
    hand_type, scored = detect_hand(played, rules)
    with pytest.raises(UnverifiedDataError, match=item_id):
        evaluate_play(played, scored, hand_type, 1, [ITEMS[item_id]], rules,
                      plays_left=1, discards_left=0, held=3)
