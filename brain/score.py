"""確定性計分器。無 rng、無 I/O。機率效果以期望值計。"""
import math
from collections import Counter
from dataclasses import dataclass, field
from functools import lru_cache

from brain import effects

EPS = 1e-9
# 混沌印記在影像與遊戲邏輯中都沒有點數或花色；保留一個可序列化的卡片值，
# 讓既有 hand/tracking JSON 仍以 (rank, suit) 表示。
STONE_RANK, STONE_SUIT = 0, -1
STONE_CHIPS = 50
# EPS 的方向必須與取整方向一致：落在邊界 ±EPS 內的值一律視為邊界本身。
_ROUND = {"floor": lambda x: math.floor(x + EPS),
          "ceil": lambda x: math.ceil(x - EPS),
          "half_up": lambda x: math.floor(x + 0.5 + EPS)}


@dataclass(frozen=True)
class Card:
    rank: int
    suit: int

    @property
    def is_stone(self) -> bool:
        return self.rank == STONE_RANK and self.suit == STONE_SUIT


@dataclass
class Score:
    chuanwen: float = 0.0
    credibility: float = 0.0
    final_mult: float = 1.0
    round_mode: str = "floor"
    notes: list = field(default_factory=list)

    @property
    def total(self) -> int:
        raw = self.chuanwen * self.credibility * self.final_mult
        return _ROUND[self.round_mode](raw)


def pip(card: Card, rules: dict) -> int:
    if card.is_stone:
        return STONE_CHIPS
    if card.rank == 1:
        return rules["deck"]["ace_pip"]
    if card.rank <= 10:
        return card.rank
    return rules["variants"]["court_pip"]


def is_win(total: int, target: int, rules: dict) -> bool:
    return total >= target if rules["variants"]["win_on_tie"] else total > target


def _played_suit_counts(played, informants):
    merge_suits = any(ef.get("merge_suits")
                      for inf in informants for ef in inf.get("effects", []))
    return Counter((c.suit in {1, 2}) if merge_suits else c.suit
                   for c in played if not c.is_stone)


def score(played, scored, hand_type, level, informants, rules, *,
          plays_left=None, discards_left=0, held=0, strict=False,
          hand_level_sum=None, _magic_buff=None) -> Score:
    limit = rules["limits"]["max_play_cards"]
    if len(played) > limit:
        raise ValueError("too many played cards")
    if not set(scored) <= set(played):
        raise ValueError("scored must be subset of played")
    if any(ef.get("score_all_played")
           for inf in informants for ef in inf.get("effects", [])):
        scored = played

    magic = next((ef for inf in informants for ef in inf.get("effects", [])
                  if ef.get("random_high_buff")), None)
    if _magic_buff is None and magic is not None:
        enhanced = {tuple(card) for card in magic.get("enhanced_cards", [])}
        if any((card.rank, card.suit) in enhanced for card in played):
            raise ValueError("a played card has an unknown persistent random buff")
        targets = [card for card in scored if not card.is_stone]
        target = targets[0] if targets else None
        if hand_type == "HIGH" and len(targets) > 1:
            raise ValueError("multiple independent random buff targets are unsupported")
        if hand_type == "HIGH" and target is not None:
            # MagicJoker uniformly applies BuffTypes 1..8 before per-card scoring.
            # Average the eight complete, already rounded outcomes, just as the
            # scorer does for other probabilistic effects.
            totals = [score(played, scored, hand_type, level, informants, rules,
                            plays_left=plays_left, discards_left=discards_left,
                            held=held, strict=strict, hand_level_sum=hand_level_sum,
                            _magic_buff=buff).total
                      for buff in range(1, 9)]
            return Score(chuanwen=sum(totals) / len(totals), credibility=1,
                         round_mode=rules["variants"]["round_mode"],
                         notes=["expected:magic_crown"])

    magic_target = (next((card for card in scored if not card.is_stone), None)
                    if _magic_buff is not None else None)

    def effective_stone(card):
        return card.is_stone or (_magic_buff == 8 and card == magic_target)

    def card_pip(card):
        if effective_stone(card):
            return STONE_CHIPS
        value = pip(card, rules)
        if _magic_buff == 1 and card == magic_target:
            value += 30
        return value

    h = rules["hands"][hand_type]
    lv = max(level - 1, 0)
    out = Score(round_mode=rules["variants"]["round_mode"])
    out.chuanwen += h["base"] + h["lvl_cw"] * lv
    out.credibility += h["mult"] + h["lvl_cr"] * lv
    all_persons = any(ef.get("all_persons")
                      for inf in informants for ef in inf.get("effects", []))
    retrigger_odd = sum(ef.get("retrigger_odd", 0)
                        for inf in informants for ef in inf.get("effects", []))
    retrigger_even = sum(ef.get("retrigger_even", 0)
                         for inf in informants for ef in inf.get("effects", []))
    retrigger_persons = sum(ef.get("retrigger_persons", 0)
                            for inf in informants for ef in inf.get("effects", []))
    def card_triggers(card):
        if effective_stone(card):
            return 0
        person = all_persons or rules["deck"]["person_min"] <= card.rank <= rules["deck"]["person_max"]
        return (retrigger_odd * (card.rank in {1, 3, 5, 7, 9})
                + retrigger_even * (card.rank in {2, 4, 6, 8, 10})
                + retrigger_persons * person)
    # StoneCard always contributes 50 chips, independently of the ordinary-pip
    # variant. It is also always appended to scoringCards by HandRecognizer.
    out.chuanwen += sum(card_pip(c) * (1 + card_triggers(c))
                        for c in scored if effective_stone(c))
    if rules["variants"]["pips_add_to_chuanwen"]:
        out.chuanwen += sum(card_pip(c) * (1 + card_triggers(c))
                            for c in scored if not effective_stone(c))

    persons = [c for c in scored if not effective_stone(c) and (
        all_persons or rules["deck"]["person_min"] <= c.rank <= rules["deck"]["person_max"])]
    scored_suit_counts = Counter(c.suit for c in scored if not effective_stone(c))
    unscored = (held if rules["variants"]["unscored_scope"] == "held"
                else len(played) - len(scored))
    ctx = {
        "hand_type": hand_type,
        "hand_level": level,
        "hand_level_sum": hand_level_sum,
        "scored_suits": {c.suit for c in scored},
        "scored_suit_counts": scored_suit_counts,
        "played_suit_counts": _played_suit_counts(played, informants),
        "scored_rank_counts": Counter(c.rank for c in scored if not effective_stone(c)),
        "scored_count": len(scored),
        "scored_nonstone_count": sum(not effective_stone(c) for c in scored),
        "scored_even": sum(c.rank in {2, 4, 6, 8, 10} and not effective_stone(c)
                           for c in scored),
        "scored_odd": sum(c.rank in {1, 3, 5, 7, 9} and not effective_stone(c)
                          for c in scored),
        "scored_persons": len(persons),
        "unscored": unscored,
        "plays_left": plays_left,
        "discards_left": discards_left,
        "variants": rules["variants"],
    }

    acc = {"add_cw": 0.0, "add_cr": 0.0, "mul_cw": 1.0, "mul_cr": 1.0,
           "mul_total": 1.0, "chuanwen": out.chuanwen,
           "credibility": out.credibility, "notes": []}
    if magic_target is not None:
        triggers = 1 + card_triggers(magic_target)
        if _magic_buff in {2, 7}:  # MultCard; LuckyCard expectation = .2 * 20
            acc["add_cr"] += 4 * triggers
        elif _magic_buff == 4:    # GlassCard
            acc["mul_cr"] *= 2 ** triggers
    effects.apply(informants, ctx, acc, order=rules["variants"]["effect_order"],
                  strict=strict)

    if rules["variants"]["effect_order"] == "left_to_right":
        out.chuanwen, out.credibility = acc["chuanwen"], acc["credibility"]
    else:
        out.chuanwen = (out.chuanwen + acc["add_cw"]) * acc["mul_cw"]
        out.credibility = (out.credibility + acc["add_cr"]) * acc["mul_cr"]
    out.final_mult = acc["mul_total"]
    out.notes = acc["notes"]
    return out


def straight_window(ranks, allow_wheel=False, size=5, allow_gap=False):
    from itertools import combinations
    s = set(ranks)
    if allow_wheel and set(range(1, size + 1)) <= s:
        return list(range(1, size + 1))
    if 1 in s:
        s.add(14)
    for current_size in range(5, size - 1, -1):
        for top in range(14, current_size - 1, -1):
            if top == current_size and not allow_wheel:
                continue
            w = set(range(top - current_size + 1, top + 1))
            if w <= s:
                return [1 if r == 14 else r for r in sorted(w)]
    if allow_gap and size == 5:
        for combo in combinations(sorted(s), 5):
            if all(b - a <= 2 for a, b in zip(combo, combo[1:])):
                return [1 if r == 14 else r for r in sorted(combo)]
    return None


def _take(cards, ranks):
    picked, used = [], set()
    for r in ranks:
        for i, c in enumerate(cards):
            if c.rank == r and i not in used:
                picked.append(c)
                used.add(i)
                break
    return picked


def _detect_regular_hand_uncached(cards, rules, merge_suits=False,
                                  short_straight_flush=False, straight_gap=False):
    if not cards:
        raise ValueError("no cards")
    if len(cards) > rules["limits"]["max_play_cards"]:
        raise ValueError(f"{len(cards)} cards > max_play_cards")
    dup = rules["variants"]["deck_allows_duplicates"]
    ranks = Counter(c.rank for c in cards)
    def effective_suit(card):
        if merge_suits:
            return card.suit in {1, 2}
        return card.suit
    suits = Counter(effective_suit(c) for c in cards)
    counts = sorted(ranks.values(), reverse=True)
    top_suit, top_suit_n = suits.most_common(1)[0]
    flush_cards = [c for c in cards if effective_suit(c) == top_suit]
    wheel = rules["variants"]["allow_wheel_straight"]
    sequence_size = 4 if short_straight_flush else 5
    flush_ranks = straight_window([c.rank for c in flush_cards], wheel,
                                  sequence_size, straight_gap)
    straight_ranks = straight_window([c.rank for c in cards], wheel,
                                     sequence_size, straight_gap)
    best_rank = ranks.most_common(1)[0][0]

    if dup and counts[0] >= 5 and top_suit_n >= 5:
        return "FLUSH_FIVE", [c for c in cards if c.rank == best_rank][:5]
    if flush_ranks and len(flush_cards) >= sequence_size:
        return "STRAIGHT_FLUSH", _take(flush_cards, flush_ranks)
    if dup and counts[0] >= 5:
        return "FIVE", [c for c in cards if c.rank == best_rank][:5]
    if counts[0] >= 4:
        return "FOUR", [c for c in cards if c.rank == best_rank][:4]
    if counts[0] >= 3 and len(counts) > 1 and counts[1] >= 2:
        pair = [r for r, n in ranks.items() if n >= 2 and r != best_rank][0]
        return "FULL_HOUSE", ([c for c in cards if c.rank == best_rank][:3]
                              + [c for c in cards if c.rank == pair][:2])
    if top_suit_n >= sequence_size:
        return "FLUSH", sorted(flush_cards, key=lambda c: pip(c, rules),
                               reverse=True)[:sequence_size]
    if straight_ranks:
        return "STRAIGHT", _take(cards, straight_ranks)
    if counts[0] >= 3:
        return "THREE", [c for c in cards if c.rank == best_rank][:3]
    pairs = sorted((r for r, n in ranks.items() if n >= 2), reverse=True)
    if len(pairs) >= 2:
        return "TWO_PAIR", ([c for c in cards if c.rank == pairs[0]][:2]
                            + [c for c in cards if c.rank == pairs[1]][:2])
    if pairs:
        return "PAIR", [c for c in cards if c.rank == pairs[0]][:2]
    return "HIGH", [max(cards, key=lambda c: pip(c, rules))]


def _detect_hand_uncached(cards, rules, merge_suits=False,
                          short_straight_flush=False, straight_gap=False):
    if not cards:
        raise ValueError("no cards")
    if len(cards) > rules["limits"]["max_play_cards"]:
        raise ValueError(f"{len(cards)} cards > max_play_cards")
    stones = [card for card in cards if card.is_stone]
    regular = [card for card in cards if not card.is_stone]
    if not regular:
        return "HIGH", stones
    hand_type, scored = _detect_regular_hand_uncached(
        regular, rules, merge_suits, short_straight_flush, straight_gap)
    # Pinned HandRecognizer appends every played StoneCard to scoringCards even
    # when it is not part of the ordinary poker combination.
    return hand_type, stones + scored


@lru_cache(maxsize=65536)
def _detect_hand_cached(cards, max_play_cards, ace_pip, court_pip,
                        allow_duplicates, allow_wheel, merge_suits,
                        short_straight_flush, straight_gap):
    # Hand detection depends only on these values, not on the other scoring
    # variants. Sharing it is important when the advisor checks every variant.
    rules = {
        "limits": {"max_play_cards": max_play_cards},
        "deck": {"ace_pip": ace_pip},
        "variants": {"court_pip": court_pip,
                     "deck_allows_duplicates": allow_duplicates,
                     "allow_wheel_straight": allow_wheel},
    }
    hand_type, scored = _detect_hand_uncached(
        cards, rules, merge_suits, short_straight_flush, straight_gap)
    return hand_type, tuple(scored)


def detect_hand(cards, rules, informants=()):
    merge_suits = any(ef.get("merge_suits")
                      for inf in informants for ef in inf.get("effects", []))
    short_straight_flush = any(
        ef.get("short_straight_flush")
        for inf in informants for ef in inf.get("effects", []))
    straight_gap = any(ef.get("straight_gap")
                       for inf in informants for ef in inf.get("effects", []))
    hand_type, scored = _detect_hand_cached(
        tuple(cards), rules["limits"]["max_play_cards"],
        rules["deck"]["ace_pip"], rules["variants"]["court_pip"],
        rules["variants"]["deck_allows_duplicates"],
        rules["variants"]["allow_wheel_straight"], merge_suits,
        short_straight_flush, straight_gap)
    return hand_type, list(scored)
