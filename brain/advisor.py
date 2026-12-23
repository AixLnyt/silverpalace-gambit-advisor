"""Read-only tutorial advice that is invariant across unresolved rule variants.

Unlike LIVE's all-or-nothing gate, this module can recommend a basic play when every
still-possible rule assignment agrees on its hand type, score and best-play status.
It never performs input and never uses CANDIDATE's unsourced-hand escape hatch.
Implemented item effects may be evaluated; unimplemented effects still fail closed.
"""
from __future__ import annotations

from dataclasses import dataclass
from itertools import combinations, product

from brain.decision import (SCORING_VARIANTS, DataPolicy, UnverifiedDataError,
                            evaluate_play)
from brain.live_policy import TurnContext
from brain.schema import ENUMS
from brain.score import detect_hand

ADVISOR = DataPolicy(require_verified_items=False, require_verified_variants=False)
_VARIANT_VALUES = {
    "pips_add_to_chuanwen": (False, True),
    "court_pip": tuple(range(14)),
    "win_on_tie": (False, True),
    "allow_wheel_straight": (False, True),
    "deck_allows_duplicates": (False, True),
}


@dataclass(frozen=True)
class Advice:
    status: str                 # ok | invalid_context | blocked_data | no_action
    kind: str = "none"         # play | discard | none
    indices: tuple = ()
    score: int | None = None
    hand_type: str | None = None
    reason: str = ""
    core_indices: tuple = ()
    candidates_evaluated: int = 0
    candidates_blocked: int = 0

    @property
    def explanation(self) -> str:
        if self.status != "ok":
            return self.reason
        name = self.hand_type or "牌型"
        if self.kind == "play":
            return f"建議打出 {name}，預估得分 {self.score}"
        if not self.core_indices:
            return "依剩餘牌庫取樣，建議棄掉標記牌"
        return f"保留 {name} 核心，建議棄掉標記牌"


def _possible_rules(rules: dict):
    unresolved = []
    for key in sorted(SCORING_VARIANTS):
        verified = rules.get("verified_variants", {})
        if key in verified and verified[key] == rules["variants"][key]:
            continue
        values = ENUMS.get(key, _VARIANT_VALUES.get(key))
        if values is None:
            raise ValueError(f"no advisor variant domain for {key}")
        unresolved.append((key, tuple(values)))
    if not unresolved:
        yield rules
        return
    for values in product(*(values for _, values in unresolved)):
        variant_rules = dict(rules)
        variant_rules["variants"] = dict(rules["variants"])
        variant_rules["variants"].update(
            {item[0]: value for item, value in zip(unresolved, values)})
        yield variant_rules

_SAMPLING_RULE_KEYS = (
    "pips_add_to_chuanwen", "court_pip", "allow_wheel_straight",
    "deck_allows_duplicates", "round_mode",
)


def _possible_sampling_rules(rules):
    """Deduplicate variants that are inert without informants or level bonuses."""
    seen = set()
    for possible in _possible_rules(rules):
        signature = tuple(possible["variants"][key]
                          for key in _SAMPLING_RULE_KEYS)
        if signature not in seen:
            seen.add(signature)
            yield possible


def _invariant_sampled_discard(hand, rules, context, remaining):
    if remaining is None:
        return None
    try:
        deck = tuple(remaining)
        if (len(deck) < 5 or len(set(deck)) != len(deck)
                or set(deck) & set(hand)):
            return None
        # Imported lazily so the normal advisor path does not depend on sim.
        from sim.plays import enumerate_plays
        from sim.sampled_policy import _sampled_discard
        outcomes = []
        for possible in _possible_sampling_rules(rules):
            immediate = enumerate_plays(hand, possible, top_k=1)[0][0]
            drop = _sampled_discard(
                hand, deck, context.target, immediate, context.plays_left,
                context.discards_left, possible)
            outcomes.append(None if drop is None else tuple(drop))
        if outcomes and len(set(outcomes)) == 1:
            return outcomes[0]
    except (AttributeError, IndexError, TypeError, ValueError):
        pass
    return None



def advise(hand, rules: dict, context: TurnContext, informants=(), level: int = 1,
           remaining=None, hand_levels=None, two_pair_play_count=None) -> Advice:
    try:
        context.validate()
    except ValueError as exc:
        return Advice("invalid_context", reason=str(exc))
    if not hand:
        return Advice("no_action", reason="empty hand")

    outcomes = []
    evaluated = 0
    hand_level_sum = (len(rules["hands"]) if hand_levels is None else
                      sum(hand_levels.values()) if hand_levels.keys() == rules["hands"].keys()
                      and all(isinstance(value, int) and not isinstance(value, bool)
                              for value in hand_levels.values()) else None)
    limit = rules["limits"]["max_play_cards"]
    for n in range(1, min(limit, len(hand)) + 1):
        for indices in combinations(range(len(hand)), n):
            played = [hand[i] for i in indices]
            values = []
            for possible in _possible_rules(rules):
                if (not possible["variants"]["pips_add_to_chuanwen"] and any(
                        ef.get(key) for inf in informants for ef in inf.get("effects", [])
                        for key in ("retrigger_odd", "retrigger_even", "retrigger_persons"))):
                    continue
                try:
                    hand_type, scored = detect_hand(played, possible, informants)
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
                        values.append(None)
                        continue
                    result = evaluate_play(
                        played, scored, hand_type, hand_level, list(informants), possible,
                        plays_left=context.plays_left, discards_left=context.discards_left,
                        held=len(hand) - n, hand_level_sum=candidate_level_sum, policy=ADVISOR)
                except (UnverifiedDataError, ValueError):
                    values.append(None)
                    continue
                evaluated += 1
                values.append((result.total, hand_type))
            outcomes.append((indices, values))

    certain = []
    for indices, values in outcomes:
        present = [value for value in values if value is not None]
        if len(present) == len(values) and len(set(present)) == 1:
            certain.append((present[0][0], present[0][1], indices))
    if not certain:
        return Advice("blocked_data", reason="no rule-invariant play candidate",
                      candidates_evaluated=evaluated, candidates_blocked=len(outcomes))
    score_value, hand_type, indices = max(certain, key=lambda item: item[0])
    for other_indices, values in outcomes:
        if other_indices == indices:
            continue
        possible_scores = [value[0] for value in values if value is not None]
        if len(possible_scores) != len(values) or max(possible_scores) > score_value:
            return Advice("blocked_data", reason="best play depends on unresolved rules",
                          candidates_evaluated=evaluated, candidates_blocked=len(outcomes))

    needed = context.target - context.total
    if score_value * context.plays_left < needed and context.discards_left > 0:
        keep = set(indices)
        drop = tuple(i for i in range(len(hand)) if i not in keep)[:limit]
        if drop:
            sampled = None
            if not informants and level == 1:
                sampled = _invariant_sampled_discard(
                    hand, rules, context, remaining)
            sampled_changed = sampled is not None and sampled != drop
            if sampled_changed:
                drop = sampled
            return Advice("ok", "discard", drop, score_value, hand_type,
                          core_indices=() if sampled_changed else tuple(indices),
                          candidates_evaluated=evaluated,
                          candidates_blocked=len(outcomes))
    return Advice("ok", "play", tuple(indices), score_value, hand_type,
                  core_indices=tuple(indices), candidates_evaluated=evaluated,
                  candidates_blocked=len(outcomes))
