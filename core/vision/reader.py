"""整手讀取：切牌 → 每張牌讀點數與花色。不確定一律 None，不強行猜。"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

import cv2
import numpy as np

from brain.score import STONE_RANK, STONE_SUIT
from core.vision.hand import HandLayout, find_cards
from core.vision.rank import RankLibrary, read_rank
from core.vision.suit import read_suit


@dataclass(frozen=True)
class CardReading:
    index: int
    rank: Optional[int]
    suit: Optional[int]
    rank_status: str
    suit_status: str
    lifted: bool
    rank_score: float = 0.0

    @property
    def complete(self) -> bool:
        """每格都讀到點數與花色。**不代表已獨立確認**，也不代表可以拿來決策。"""
        return self.rank is not None and self.suit is not None

    @property
    def rank_confirmed(self) -> bool:
        """未被選取：左上與右下兩個視角一致（status=ok）。被抬起的牌右下角被遮住，
        只能用左上角（single_view）。"""
        return self.rank is not None and (
            self.rank_status == "ok" or (self.lifted and self.rank_status == "single_view"))

    @property
    def suit_confirmed(self) -> bool:
        """至少兩個獨立線索（左上圖示、右下圖示、中央大圖）一致。"""
        return self.suit is not None and self.suit_status == "ok"

    @property
    def confirmed(self) -> bool:
        return self.rank_confirmed and self.suit_confirmed


@dataclass(frozen=True)
class HandReading:
    layout: HandLayout
    cards: tuple

    @property
    def ok(self) -> bool:
        return self.layout.ok and bool(self.cards)

    @property
    def complete(self) -> bool:
        return self.ok and all(c.complete for c in self.cards)

    @property
    def confirmed(self) -> bool:
        return self.ok and all(c.confirmed for c in self.cards)


def is_stone_card(card: np.ndarray) -> bool:
    """Recognize the uniform grey, no-rank/no-suit 混沌印記 face conservatively."""
    if card.size == 0:
        return False
    hsv = cv2.cvtColor(card, cv2.COLOR_BGR2HSV)
    # Ordinary cards are mostly white; a stone is mostly mid-grey and almost
    # entirely desaturated. Requiring both properties avoids grey UI/back cards.
    white = (card.min(axis=2) > 205) & (hsv[:, :, 1] < 40)
    grey = card.mean(axis=2) > 70
    return (float(white.mean()) < 0.20 and float(grey.mean()) > 0.70
            and float(np.percentile(hsv[:, :, 1], 90)) < 40)


def read_hand(canvas: np.ndarray, lib: RankLibrary, *, min_score: float = 0.85,
              min_margin: float = 0.08) -> HandReading:
    lay = find_cards(canvas)
    if not lay.ok:
        return HandReading(lay, ())
    out = []
    for c in lay.cards:
        card = c.crop(canvas)
        if is_stone_card(card):
            out.append(CardReading(c.index, STONE_RANK, STONE_SUIT,
                                   "ok", "ok", c.lifted, 1.0))
            continue
        rd = read_rank(card, lib, min_score=min_score, min_margin=min_margin,
                       use_br=not c.lifted)
        st = read_suit(card)
        out.append(CardReading(c.index, rd.rank, st.suit, rd.status, st.status, c.lifted,
                               max((v.score for v in (rd.tl, rd.br) if v), default=0.0)))
    return HandReading(lay, tuple(out))
