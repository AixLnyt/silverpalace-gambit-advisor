"""Live greedy action selection. Every candidate goes through evaluate_play(LIVE).

There is deliberately no CANDIDATE escape hatch in this module. Shadow mode and a
future input layer must see the same data-verification blocks.
"""
from __future__ import annotations

from dataclasses import dataclass
from itertools import combinations

from brain.decision import UnverifiedDataError, evaluate_play
from brain.score import Card, detect_hand


@dataclass(frozen=True)
class TurnContext:
    target: int
    total: int
    plays_left: int
    discards_left: int

    def validate(self) -> None:
        for name, value, minimum in (
            ("target", self.target, 0), ("total", self.total, 0),
            ("plays_left", self.plays_left, 1),
            ("discards_left", self.discards_left, 0),
        ):
            if isinstance(value, bool) or not isinstance(value, int) or value < minimum:
                raise ValueError(f"{name} must be an integer >= {minimum}")


@dataclass(frozen=True)
class ActionDecision:
    status: str                 # ok | invalid_context | blocked_data | no_action
    kind: str = "none"         # play | discard | none
    indices: tuple = ()
    score: int | None = None
    reason: str = ""
    candidates_evaluated: int = 0
    candidates_blocked: int = 0


def choose_action(hand: list[Card], rules: dict, context: TurnContext,
                  informants=(), level: int = 1, hand_levels=None,
                  two_pair_play_count=None) -> ActionDecision:
    try:
        context.validate()
    except ValueError as exc:
        return ActionDecision("invalid_context", reason=str(exc))
    if not hand:
        return ActionDecision("no_action", reason="empty hand")

    best = None
    blocked = []
    evaluated = 0
    hand_level_sum = (len(rules["hands"]) if hand_levels is None else
                      sum(hand_levels.values()) if hand_levels.keys() == rules["hands"].keys()
                      and all(isinstance(value, int) and not isinstance(value, bool)
                              for value in hand_levels.values()) else None)
    limit = rules["limits"]["max_play_cards"]
    for n in range(1, min(limit, len(hand)) + 1):
        for indices in combinations(range(len(hand)), n):
            played = [hand[i] for i in indices]
            hand_type, scored = detect_hand(played, rules, informants)
            hand_level = (level if hand_levels is None
                          else hand_levels.get(hand_type))
            # Pinned HandLevelUpJoker upgrades before every fourth TWO_PAIR.
            level_bonus = (0 if two_pair_play_count is None else
                           (two_pair_play_count + int(hand_type == "TWO_PAIR")) // 4)
            if hand_type == "TWO_PAIR" and hand_level is not None:
                hand_level += level_bonus
            candidate_level_sum = (None if hand_level_sum is None else
                                   hand_level_sum + level_bonus)
            if hand_level is None:
                blocked.append(f"unknown level for {hand_type}")
                continue
            try:
                result = evaluate_play(
                    played, scored, hand_type, hand_level, list(informants), rules,
                    plays_left=context.plays_left,
                    discards_left=context.discards_left,
                    held=len(hand) - n, hand_level_sum=candidate_level_sum,
                )
            except (UnverifiedDataError, ValueError) as exc:
                blocked.append(str(exc))
                continue
            evaluated += 1
            candidate = (result.total, indices)
            if best is None or candidate[0] > best[0]:
                best = candidate

    if best is None:
        reason = blocked[0] if blocked else "no LIVE-verifiable play candidate"
        return ActionDecision("blocked_data", reason=reason,
                              candidates_blocked=len(blocked))

    score_value, indices = best
    remaining = context.target - context.total
    if score_value * context.plays_left < remaining and context.discards_left > 0:
        keep = set(indices)
        drop = tuple(i for i in range(len(hand)) if i not in keep)[:limit]
        if drop:
            return ActionDecision(
                "ok", "discard", drop, score_value,
                candidates_evaluated=evaluated, candidates_blocked=len(blocked),
            )
    return ActionDecision(
        "ok", "play", tuple(indices), score_value,
        candidates_evaluated=evaluated, candidates_blocked=len(blocked),
    )
