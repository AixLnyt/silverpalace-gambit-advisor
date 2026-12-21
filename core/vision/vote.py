"""多幀投票。切牌失敗的幀（動畫中、被遮擋）直接略過；張數不一致視為不穩定。
每個槽位須有足夠比例的幀同意才採用，否則該槽為 unknown。"""
from __future__ import annotations

import math
from collections import Counter
from dataclasses import dataclass
from typing import Optional, Sequence

from core.vision.reader import HandReading


@dataclass(frozen=True)
class SlotVote:
    rank: Optional[int]
    suit: Optional[int]
    rank_support: int
    suit_support: int
    rank_ok_support: int = 0     # 以「獨立確認」方式讀到該點數的幀數
    suit_ok_support: int = 0
    lifted: bool = False         # 多數幀中該牌被選取（抬起）
    confirmed: bool = False      # 點數與花色皆有足夠幀數是獨立確認的


@dataclass(frozen=True)
class HandVote:
    stable: bool
    n_cards: int
    frames_used: int
    frames_total: int
    slots: tuple
    notes: tuple = ()

    @property
    def complete(self) -> bool:
        """每格都讀到點數與花色且多幀一致。**不代表已獨立確認**。"""
        return self.stable and all(s.rank is not None and s.suit is not None for s in self.slots)

    @property
    def confirmed(self) -> bool:
        return self.stable and bool(self.slots) and all(s.confirmed for s in self.slots)

    @property
    def cards(self):
        return [(s.rank, s.suit) for s in self.slots]


def _majority(vals: Sequence, need: int):
    c = Counter(v for v in vals if v is not None)
    if not c:
        return None, 0
    v, n = c.most_common(1)[0]
    return (v, n) if n >= need else (None, n)


def vote_hand(readings: Sequence[HandReading], *, min_frames: int = 3,
              min_agree: float = 0.7) -> HandVote:
    total = len(readings)
    good = [r for r in readings if r.ok]
    notes = []
    if len(good) < min_frames:
        return HandVote(False, 0, len(good), total, (),
                        (f"only {len(good)} usable frames (< {min_frames})",))
    sizes = Counter(len(r.cards) for r in good)
    n, cnt = sizes.most_common(1)[0]
    if cnt < len(good) or len(sizes) > 1:
        notes.append(f"card count differs across frames {dict(sizes)}")
        if cnt < max(min_frames, math.ceil(min_agree * len(good))):
            return HandVote(False, n, len(good), total, (), tuple(notes))
        good = [r for r in good if len(r.cards) == n]
    need = max(1, math.ceil(min_agree * len(good)))
    slots = []
    for i in range(n):
        rk, rn = _majority([r.cards[i].rank for r in good], need)
        su, sn = _majority([r.cards[i].suit for r in good], need)
        rok = sum(1 for r in good if rk is not None and r.cards[i].rank == rk
                  and r.cards[i].rank_confirmed)
        sok = sum(1 for r in good if su is not None and r.cards[i].suit == su
                  and r.cards[i].suit_confirmed)
        lifted = 2 * sum(1 for r in good if r.cards[i].lifted) > len(good)
        slots.append(SlotVote(rk, su, rn, sn, rok, sok, lifted,
                              rk is not None and su is not None and rok >= need and sok >= need))
    pairs = [(s.rank, s.suit) for s in slots if s.rank is not None and s.suit is not None]
    dup = [p for p, k in Counter(pairs).items() if k > 1]
    if dup:
        notes.append(f"duplicate cards {dup}: warning only (deck_allows_duplicates is unverified)")
    return HandVote(True, n, len(good), total, tuple(slots), tuple(notes))
