"""Deterministic scoring observations captured from the global game client."""
import csv
from pathlib import Path

import pytest

from brain.rules import ROOT, load_items, load_rules
from brain.score import Card, detect_hand, score

RULES = load_rules()
ITEMS = load_items(RULES)


def parse_cards(value: str) -> list[Card]:
    if not value:
        return []
    return [Card(int(rank), int(suit))
            for rank, suit in (card.split("_", 1) for card in value.split("|"))]


def parse_informants(value: str):
    return [ITEMS[i] for i in value.split(";") if i]


def optional_number(value: str):
    return float(value) if value else None


with (Path(ROOT) / "tests" / "vectors.csv").open(encoding="utf-8", newline="") as f:
    ROWS = list(csv.DictReader(f))


@pytest.mark.parametrize("row", ROWS, ids=lambda row: row["evidence"])
def test_live_scoring_vector(row):
    played = parse_cards(row["played"])
    scored = parse_cards(row["scored"])
    hand_type = row["hand_type"]
    detected, detected_scored = detect_hand(played, RULES)
    assert detected == hand_type
    assert set(detected_scored) == set(scored)

    result = score(
        played, scored, hand_type, int(row["level"]),
        parse_informants(row["informants"]), RULES,
        plays_left=int(row["plays_left"]),
        discards_left=int(row["discards_left"]),
        held=int(row["held"]),
    )
    assert result.total == int(row["raw_screen_score"]), row["evidence"]
    raw_cw = optional_number(row["raw_chuanwen"])
    raw_cr = optional_number(row["raw_credibility"])
    if raw_cw is not None:
        assert result.chuanwen == raw_cw, row["evidence"]
    if raw_cr is not None:
        assert result.credibility == raw_cr, row["evidence"]
