"""Track lager upgrades from unambiguous consecutive desk-side observations.

The game's initial hand levels are level 1.  Only a uniquely inferred purchase
increments a level; in particular, a purchase immediately followed by a reroll is
supported when the two money deltas and the reroll-cost transition identify the
purchased offers exactly.
"""
from __future__ import annotations

from itertools import combinations

from brain.advisor import _possible_rules
from brain.score import Card, detect_hand
from core.vision.shop import ShopReading

LAGER_HANDS = {
    "完美拉格": "FLUSH_FIVE",
    "三花拉格": "THREE",
    "煙熏拉格": "FULL_HOUSE",
    "四彩拉格": "FOUR",
    "同心拉格": "FLUSH",
    "五月拉格": "STRAIGHT",
    "琥珀拉格": "PAIR",
    "雙料拉格": "TWO_PAIR",
    "孤獨拉格": "HIGH",
}
HAND_TYPES = (
    "FLUSH_FIVE", "STRAIGHT_FLUSH", "FIVE", "FOUR", "FULL_HOUSE", "FLUSH",
    "STRAIGHT", "THREE", "TWO_PAIR", "PAIR", "HIGH",
)


def _named_offers(reading: ShopReading):
    return tuple(offer for offer in reading.offers
                 if offer.name is not None and offer.cost is not None)


def _purchased_offers(previous: ShopReading, current: ShopReading):
    """Return the unique purchased offer tuple, or None when ambiguous."""
    if previous.money is None or current.money is None:
        return None
    spent = previous.money - current.money
    rerolled = (previous.reroll_cost is not None
                and current.reroll_cost == previous.reroll_cost + 1)
    if rerolled:
        spent -= previous.reroll_cost
        candidates = _named_offers(previous)
    else:
        if current.reroll_cost != previous.reroll_cost:
            return None
        current_by_slot = {offer.slot: offer.name for offer in current.offers}
        candidates = tuple(offer for offer in _named_offers(previous)
                           if current_by_slot.get(offer.slot) != offer.name)
    if spent < 0:
        return None
    matches = []
    for size in range(len(candidates) + 1):
        for chosen in combinations(candidates, size):
            if sum(offer.cost for offer in chosen) == spent:
                matches.append(chosen)
    return matches[0] if len(matches) == 1 else None


class HandLevelTracker:
    def __init__(self):
        self._levels: dict[str, int | None] = {hand: 1 for hand in HAND_TYPES}
        self._previous: ShopReading | None = None
        self._previous_turn: tuple[int, int] | None = None

    @property
    def levels(self) -> dict[str, int | None]:
        return dict(self._levels)

    def observe(self, reading: ShopReading) -> dict[str, int | None]:
        if not reading.is_shop or reading.money is None:
            # Incomplete frames do not undo previously confirmed upgrades.
            return self.levels
        if self._previous is not None:
            purchased = _purchased_offers(self._previous, reading)
            if purchased is not None:
                for offer in purchased:
                    hand = LAGER_HANDS.get(offer.name)
                    if hand is not None and self._levels[hand] is not None:
                        self._levels[hand] += 1
            elif reading != self._previous:
                # An ambiguous transition may include any previously offered lager.
                for offer in _named_offers(self._previous):
                    hand = LAGER_HANDS.get(offer.name)
                    if hand is not None:
                        self._levels[hand] = None
        self._previous = reading
        return self.levels

    def leave_shop(self) -> None:
        """The player may buy an affordable offer after our final shop frame."""
        if self._previous is not None:
            for offer in _named_offers(self._previous):
                hand = LAGER_HANDS.get(offer.name)
                if hand is not None and offer.cost <= self._previous.money:
                    self._levels[hand] = None
            self._previous = None

    def observe_panel(self, record: dict, rules: dict, informants=()) -> bool:
        """Recover a lager level from an exact selected-hand base/mult preview."""
        panel = record.get("panel") or {}
        raw_cw = panel.get("raw_chuanwen")
        raw_cr = panel.get("raw_credibility")
        hand = record.get("hand") or {}
        if (panel.get("status") != "ok" or not isinstance(raw_cw, int)
                or not isinstance(raw_cr, int) or hand.get("complete") is not True
                or hand.get("confirmed") is not True):
            return False
        cards = hand.get("cards") or []
        slots = hand.get("slots") or []
        if len(cards) != len(slots):
            return False
        selected = [Card(*card) for card, slot in zip(cards, slots)
                    if slot.get("lifted")]
        if not 0 < len(selected) <= rules["limits"]["max_play_cards"]:
            return False
        matches = set()
        for possible in _possible_rules(rules):
            try:
                hand_type, _ = detect_hand(selected, possible, informants)
            except (TypeError, ValueError):
                continue
            spec = possible["hands"][hand_type]
            cw_delta = raw_cw - spec["base"]
            cr_delta = raw_cr - spec["mult"]
            if (spec["lvl_cw"] > 0 and spec["lvl_cr"] > 0
                    and cw_delta >= 0 and cw_delta % spec["lvl_cw"] == 0
                    and cr_delta >= 0 and cr_delta % spec["lvl_cr"] == 0):
                level = cw_delta // spec["lvl_cw"] + 1
                if level == cr_delta // spec["lvl_cr"] + 1 and level <= 100:
                    matches.add((hand_type, level))
        if len(matches) != 1:
            return False
        hand_type, level = matches.pop()
        changed = self._levels.get(hand_type) != level
        self._levels[hand_type] = level
        return changed

    def observe_turn(self, context: dict) -> bool:
        """Reset all levels only when the HUD clearly identifies a new game."""
        target, total = context.get("target"), context.get("total")
        if isinstance(target, bool) or not isinstance(target, int):
            return False
        if isinstance(total, bool) or not isinstance(total, int):
            return False
        previous = self._previous_turn
        self._previous_turn = (target, total)
        new_game = target == 150 and total == 0 and previous is not None and (
            previous[0] != 150 or previous[1] != 0)
        if new_game:
            self._levels = {hand: 1 for hand in HAND_TYPES}
            self._previous = None
        return new_game
