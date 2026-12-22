"""Pure presentation model for the read-only tutorial overlay."""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Highlight:
    index: int
    role: str                  # play | discard | keep
    label: str


@dataclass(frozen=True)
class TutorialState:
    visible: bool
    text: str = ""
    highlights: tuple = ()


class TutorialMemory:
    """Retain real advice through transient OCR gaps, never across a changed hand."""

    def __init__(self, retention_seconds=1.0):
        self.retention_seconds = retention_seconds
        self.state = TutorialState(False)
        self.cards = ()
        self.boxes = {}
        self.updated_at = 0.0

    def update(self, state, cards, boxes, now, game_foreground=True):
        cards = tuple(tuple(card) for card in (cards or ()))
        if not game_foreground:
            return TutorialState(False), {}
        has_boxes = all(highlight.index in boxes for highlight in state.highlights)
        if state.visible and state.highlights and has_boxes:
            self.state, self.cards, self.boxes, self.updated_at = state, cards, boxes, now
            return state, boxes
        if self.state.highlights:
            same_complete_hand = bool(cards and cards == self.cards)
            changed_hand = bool(cards and self.cards and cards != self.cards)
            retention = 10.0 if same_complete_hand else self.retention_seconds
            if not changed_hand and now - self.updated_at <= retention:
                return self.state, self.boxes
        self.state, self.cards, self.boxes = TutorialState(False), cards, {}
        return self.state, self.boxes


def _positions(indices) -> str:
    return "、".join(str(index + 1) for index in indices)


def _ranks(cards, indices) -> str:
    names = []
    for index in indices:
        try:
            rank = cards[index][0]
        except (IndexError, TypeError):
            return ""
        names.append({1: "A", 11: "J", 12: "Q", 13: "K"}.get(rank, str(rank)))
    return "、".join(names)


def from_record(record: dict, hand_names: dict) -> TutorialState:
    hand = record.get("hand") or {}
    decision = record.get("decision") or {}
    if not hand.get("complete"):
        return TutorialState(False)
    if decision.get("status") != "ok":
        return TutorialState(False)
    kind = decision.get("kind")
    indices = tuple(decision.get("indices") or ())
    core = tuple(decision.get("core_indices") or ())
    hand_type = decision.get("hand_type")
    name = hand_names.get(hand_type, hand_type or "牌型")
    highlights = []
    cards = hand.get("cards") or ()
    ranks = _ranks(cards, indices)
    if kind == "play":
        highlights = [Highlight(i, "play", f"打 {i + 1}") for i in indices]
        details = f"{ranks}｜" if ranks else ""
        text = (f"建議打出：第 {_positions(indices)} 張\n"
                f"{details}{name}｜{decision.get('score')} 分")
    elif kind == "discard":
        highlights = ([Highlight(i, "discard", f"棄 {i + 1}") for i in indices]
                      + [Highlight(i, "keep", f"留 {i + 1}") for i in core])
        details = f"牌面：{ranks}\n" if ranks else ""
        reason = f"保留 {name}" if core else "依剩餘牌庫取樣"
        text = f"建議棄牌：第 {_positions(indices)} 張\n{details}{reason}"
    else:
        return TutorialState(False)
    return TutorialState(True, text, tuple(highlights))


def shop_presentation(decision) -> TutorialState:
    if decision.status != "ok" or decision.kind not in {"buy", "reroll", "next"}:
        return TutorialState(False)
    labels = {"buy": f"買 {decision.index + 1}", "reroll": "更換", "next": "下一回合"}
    return TutorialState(True, decision.explanation,
                         (Highlight(decision.index, "play", labels[decision.kind]),))


def card_presentation(record: dict, hand_names: dict,
                      informants_uncertain=False) -> TutorialState:
    if informants_uncertain:
        return TutorialState(False)
    return from_record(record, hand_names)
