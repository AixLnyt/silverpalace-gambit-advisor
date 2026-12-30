"""Conservative same-round card history for future sampled-discard advice.

Only stable, independently confirmed full hands update the history. A single
observed play/discard transition preserves the exact seen-card set. Missed or
ambiguous transitions make remaining-deck inference unavailable until a clear
round reset; callers must then retain the existing greedy advice.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

from brain.score import Card


@dataclass(frozen=True)
class CardTracking:
    status: str                         # no_hand | ok | unavailable
    round_id: int
    seen: frozenset[Card]
    remaining: Optional[tuple[Card, ...]]
    reason: str = ""
    played: tuple[Card, ...] = ()
    destroyed: tuple[Card, ...] = ()
    end_discards: Optional[int] = None
    end_plays: Optional[int] = None


def _observation(record: dict, hand_size: int | None, *, ready: bool):
    hand = record.get("hand") or {}
    context = record.get("context") or {}
    if not (hand.get("complete") is True and hand.get("confirmed") is True
            and hand.get("stable") is not False):
        return None
    if ready and (record.get("readiness") or {}).get("ready") is not True:
        return None
    raw_cards = hand.get("cards") or []
    if hand_size is not None and len(raw_cards) != hand_size:
        return None
    values = tuple(context.get(name) for name in
                   ("target", "total", "plays_left", "discards_left"))
    if any(isinstance(value, bool) or not isinstance(value, int) or value < 0
           for value in values):
        return None
    try:
        cards = tuple(Card(*card) for card in raw_cards)
    except (TypeError, ValueError, IndexError):
        return None
    if len(set(cards)) != len(cards):
        return None
    return cards, values


def _stable_observation(record: dict, hand_size: int):
    return _observation(record, hand_size, ready=True)


class RoundCardTracker:
    def __init__(self, rules: dict):
        self.hand_size = rules["limits"]["hand_size"]
        self.expected_hand_size = self.hand_size
        self.initial_plays = rules["limits"]["plays"]
        self.initial_discards = rules["limits"]["discards"]
        self.deck = tuple(Card(rank, suit)
                          for suit in range(rules["deck"]["suits"])
                          for rank in range(1, rules["deck"]["ranks"] + 1))
        self.round_id = 0
        self.seen = set()
        self.remaining = None
        self.reason = ""
        self._last_cards = None
        self._last_context = None
        self._reliable = False

    def _snapshot(self, status: str, played=(), destroyed=(), end_discards=None,
                  end_plays=None) -> CardTracking:
        remaining = None
        if status == "ok":
            remaining = tuple(card for card in self.deck if card not in self.seen)
        return CardTracking(status, self.round_id, frozenset(self.seen),
                            remaining, self.reason, tuple(played), tuple(destroyed),
                            end_discards, end_plays)

    def _fresh(self, context) -> bool:
        _, total, plays, discards = context
        return (total == 0 and plays == self.initial_plays
                and discards == self.initial_discards)

    def _reset(self, cards, context, reason: str):
        self.round_id += 1
        self.expected_hand_size = self.hand_size
        self.seen = set(cards)
        self._reliable = self._fresh(context)
        self.reason = reason if self._reliable else "mid_round_start"

    def _observe_destruction(self, record: dict):
        if (self._last_cards is None or self._last_context is None
                or (record.get("panel") or {}).get("status", "no_panel") != "no_panel"):
            return None
        observation = _observation(record, None, ready=False)
        if observation is None:
            return None
        cards, context = observation
        previous = set(self._last_cards)
        current = set(cards)
        if (context != self._last_context or len(cards) >= len(self._last_cards)
                or not current < previous):
            return None
        destroyed = tuple(previous - current)
        self.expected_hand_size -= len(destroyed)
        self._last_cards = cards
        self._reliable = False
        self.reason = "destruction"
        return destroyed

    def observe(self, record: dict) -> CardTracking:
        destroyed = self._observe_destruction(record)
        if destroyed is not None:
            return self._snapshot("unavailable", destroyed=destroyed)
        observation = _stable_observation(record, self.expected_hand_size)
        if observation is None and self.expected_hand_size != self.hand_size:
            # A new round can restore the original hand size in one observation.
            observation = _stable_observation(record, self.hand_size)
        if observation is None:
            status = "ok" if self._reliable else (
                "unavailable" if self.round_id else "no_hand")
            return self._snapshot(status)
        cards, context = observation
        target, total, plays, discards = context
        end_discards = None
        end_plays = None
        if self._last_context is None:
            self._reset(cards, context, "fresh_round")
        else:
            old_target, old_total, old_plays, old_discards = self._last_context
            if target != old_target:
                if self._reliable and self._fresh(context) and target > old_target:
                    end_discards = old_discards
                    end_plays = old_plays
                self._reset(cards, context, "target_reset")
            elif plays > old_plays or discards > old_discards:
                self._reset(cards, context, "counter_reset")
            else:
                used_plays = old_plays - plays
                used_discards = old_discards - discards
                previous_cards = set(self._last_cards)
                current_cards = set(cards)
                changed = current_cards != previous_cards
                repeated = (used_plays == 0 and used_discards == 0
                            and total == old_total and not changed)
                played = (used_plays == 1 and used_discards == 0
                          and total > old_total and changed)
                discarded = (used_plays == 0 and used_discards == 1
                             and total == old_total and changed)
                returned = ((current_cards - previous_cards)
                            & (self.seen - previous_cards))
                if repeated:
                    if self._reliable:
                        self.reason = "repeat"
                elif returned:
                    self._reliable = False
                    self.reason = "same_round_reappearance"
                elif played or discarded:
                    if self._reliable:
                        self.reason = "play" if played else "discard"
                else:
                    self._reliable = False
                    if total < old_total:
                        self.reason = "score_drop"
                    elif used_plays > 1 or used_discards > 1:
                        self.reason = "missed_transition"
                    else:
                        self.reason = "unexpected_change"
                self.seen.update(cards)
        if any(card.is_stone for card in cards):
            # The exact replacement deck contains additional live StoneCards;
            # disable sampling while retaining exact destruction observations.
            self._reliable = False
        played_cards = ()
        if self.reason == "play" and self._reliable:
            played_cards = tuple(previous_cards - current_cards)
        self._last_cards = cards
        self._last_context = context
        return self._snapshot("ok" if self._reliable else "unavailable", played_cards,
                              end_discards=end_discards, end_plays=end_plays)
