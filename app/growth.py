"""Session-local persistent informant growth, initialized only by observed purchases."""
from __future__ import annotations

from dataclasses import dataclass

from brain.advisor import _possible_rules
from brain.score import Card, detect_hand


@dataclass(frozen=True)
class GrowthSpec:
    item_id: str
    name: str
    field: str
    initial: int
    amount: int
    hand_group: str | None = None
    unscored_eq: int | None = None


SPECS = (
    GrowthSpec("double_shot", "雙射之冠", "add_cr", 0, 8, hand_group="@pairish"),
    GrowthSpec("rhythm_crown", "節律之冠", "add_cw", 0, 15, hand_group="@straight"),
    GrowthSpec("solitary_crown", "孤行之冠", "add_cr", 5, 4, unscored_eq=1),
)
BY_NAME = {spec.name: spec for spec in SPECS}
BY_ID = {spec.item_id: spec for spec in SPECS}


class GrowthTracker:
    def __init__(self):
        self._values: dict[str, int] = {}
        self._previous_shop = None

    def invalidate(self) -> None:
        self._values.clear()

    def observe_held(self, used, held_names) -> None:
        if used == 0 or used is None or used != len(held_names):
            self._values.clear()
            return
        self._values = {name: value for name, value in self._values.items()
                        if name in held_names}

    def observe_shop(self, reading, held_names) -> None:
        """Initialize only a name added by an unambiguous observed purchase."""
        previous = self._previous_shop
        self._previous_shop = reading
        used = reading.informants_used
        self.observe_held(used, held_names)
        if used == 0 or used is None or used != len(held_names):
            return
        if previous is None or previous.informants_used is None:
            return
        if used != previous.informants_used + 1:
            return
        old_names = set(getattr(previous, "held_informants", ()))
        added = [name for name in held_names if name in BY_NAME and name not in old_names]
        if len(added) == 1:
            spec = BY_NAME[added[0]]
            self._values[spec.name] = spec.initial

    def apply(self, names, items, rules) -> tuple[dict, ...]:
        """Add current value and this-play growth as ordinary scoring effects."""
        result = [item for item in items if item.get("name") not in BY_NAME]
        for name in names:
            spec = BY_NAME.get(name)
            if spec is None or name not in self._values:
                continue
            value = self._values[name]
            effects = [{"when": {}, spec.field: value}]
            when = {}
            if spec.hand_group is not None:
                when["hand_in"] = list(rules["hand_groups"][spec.hand_group])
            if spec.unscored_eq is not None:
                when["unscored_eq"] = spec.unscored_eq
            effects.append({"when": when, spec.field: spec.amount})
            result.append({"id": spec.item_id, "name": spec.name,
                           "source": "pinned-lua+live-tooltip", "verified_in_game": False,
                           "effects": effects})
        return tuple(result)

    def observe_play(self, tracking: dict, rules: dict, informants) -> bool:
        """Apply an exactly observed play; missed actions invalidate every value."""
        reason = tracking.get("reason")
        played_raw = tracking.get("played") or ()
        if reason not in {"fresh_round", "repeat", "discard", "play"}:
            changed = bool(self._values)
            self._values.clear()
            return changed
        if reason != "play":
            return False
        if not played_raw:
            changed = bool(self._values)
            self._values.clear()
            return changed
        played = [Card(*card) for card in played_raw]
        changed = False
        for item in informants:
            spec = BY_ID.get(item.get("id"))
            if spec is None or spec.name not in self._values:
                continue
            outcomes = []
            for possible in _possible_rules(rules):
                try:
                    hand_type, scored = detect_hand(played, possible, informants)
                except ValueError:
                    outcomes.append(None)
                    continue
                if spec.hand_group is not None:
                    members = rules["hand_groups"][spec.hand_group]
                    outcomes.append(hand_type in members)
                else:
                    outcomes.append(len(played) - len(scored) == spec.unscored_eq)
            if not outcomes or any(value is None for value in outcomes) or len(set(outcomes)) != 1:
                if self._values.pop(spec.name, None) is not None:
                    changed = True
                continue
            if outcomes[0]:
                self._values[spec.name] += spec.amount
                changed = True
        return changed
