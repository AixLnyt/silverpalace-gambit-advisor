"""Session-local persistent informant growth, initialized only by observed purchases."""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass

from app.hand_levels import _purchased_offers
from brain.advisor import _possible_rules
from brain.score import Card, _played_suit_counts, detect_hand


@dataclass(frozen=True)
class GrowthSpec:
    item_id: str
    name: str
    field: str
    initial: float
    amount: float
    hand_group: str | None = None
    unscored_eq: int | None = None
    played_same_suit_min: int | None = None
    shop_reroll: bool = False
    mul_cr_base: float = 1.0
    mul_cr_step: float = 0.0
    round_end_discards_min: int | None = None
    round_end_plays_eq: int | None = None
    play_hand_type: str | None = None
    seal_use: bool = False
    destruction_person: bool = False
    enhancement_variety: bool = False


SPECS = (
    GrowthSpec("double_shot", "雙射之冠", "add_cr", 0, 8, hand_group="@pairish"),
    GrowthSpec("rhythm_crown", "節律之冠", "add_cw", 0, 15, hand_group="@straight"),
    GrowthSpec("solitary_crown", "孤行之冠", "add_cr", 5, 4, unscored_eq=1),
    GrowthSpec("suit_straight", "籠絡", "add_cw", 0, 50,
               hand_group="@straight", played_same_suit_min=3),
    GrowthSpec("refresh_stronger", "好事之徒", "add_cw", 0, 20,
               shop_reroll=True, mul_cr_step=0.1),
    GrowthSpec("end_round3", "苦修", "mul_cr", 1, 0.3,
               round_end_discards_min=3),
    GrowthSpec("one_turn_kill", "兩面派", "mul_cr", 1, 0.1,
               round_end_plays_eq=3),
    GrowthSpec("favourite_crown", "偏愛之冠", "resource_only", 0, 1,
               play_hand_type="TWO_PAIR"),
    GrowthSpec("use_item", "火漆收藏家", "mul_cr", 1, 0.1, seal_use=True),
    GrowthSpec("spy", "奸細", "mul_cr", 1, 0.3, destruction_person=True),
    GrowthSpec("mark_variety", "全成就者", "mul_cr", 1, 0.3,
               enhancement_variety=True),
)
BY_NAME = {spec.name: spec for spec in SPECS}
BY_ID = {spec.item_id: spec for spec in SPECS}
HEIR_NAME = "儲君之冠"
# BuffType-bearing seals counted by 全成就者. Editions are not BuffTypes.
MARK_SEALS = frozenset({"賦權", "升格", "鍊金", "嬗變", "熄跡", "獻禮", "枷鎖", "機遇"})
SEAL_NAMES = MARK_SEALS | frozenset({
    "溢流", "結晶", "振翅", "生息", "趨光", "威懾", "矯飾", "取悅", "裂變", "衰變",
})
ENHANCING_SEALS = MARK_SEALS | frozenset({"威懾", "矯飾", "取悅"})
MARK_VARIETY_NAME = "全成就者"


class GrowthTracker:
    def __init__(self):
        self._values: dict[str, float] = {}
        self._previous_shop = None
        self._previous_seal_counter = None
        # 儲君 requires unenhanced scored cards. Until card marks are visible,
        # any observed enhancing-seal purchase/use disables it for this session.
        self._cards_enhanced = False
        # MarkVariety counts distinct BuffTypes across every live card zone.
        # Purchased seals stay pending until an exact all-held-seals consumption.
        self._active_marks: set[str] = set()
        self._pending_seals = Counter()
        self._enhancement_known = True

    def invalidate(self, *, new_game: bool = False) -> None:
        self._values.clear()
        self._previous_seal_counter = None
        if new_game:
            self._active_marks.clear()
            self._pending_seals.clear()
            self._enhancement_known = True
            self._cards_enhanced = False

    def leave_shop(self) -> None:
        """Do not compare offers from two separate desk-side visits."""
        self._previous_shop = None

    def _mark_multiplier(self) -> float:
        return 1 + BY_NAME[MARK_VARIETY_NAME].amount * len(self._active_marks)

    def _enhancement_unknown(self) -> bool:
        self._enhancement_known = False
        self._pending_seals.clear()
        return self._values.pop(MARK_VARIETY_NAME, None) is not None

    def _refresh_mark_variety(self) -> bool:
        if MARK_VARIETY_NAME not in self._values:
            return False
        value = self._mark_multiplier()
        changed = self._values[MARK_VARIETY_NAME] != value
        self._values[MARK_VARIETY_NAME] = value
        return changed

    def observe_held(self, used, held_names) -> None:
        if used == 0 or used is None or used != len(held_names):
            self._values.clear()
            return
        self._values = {name: value for name, value in self._values.items()
                        if name in held_names}

    def _observe_reroll(self, previous, reading) -> None:
        spec = BY_NAME["好事之徒"]
        if spec.name not in self._values or previous is None:
            return
        old_cost = previous.reroll_cost
        new_cost = reading.reroll_cost
        if old_cost is None or new_cost is None:
            self._values.pop(spec.name, None)
            return
        if new_cost == old_cost + 1:
            self._values[spec.name] += spec.amount
        elif new_cost > old_cost:
            # A skipped frame or OCR jump must not become speculative growth.
            self._values.pop(spec.name, None)

    def observe_shop(self, reading, held_names) -> None:
        """Initialize only a name added by an unambiguous observed purchase."""
        previous = self._previous_shop
        if previous is not None:
            purchased = _purchased_offers(previous, reading)
            if purchased is not None:
                for offer in purchased:
                    if offer.name in SEAL_NAMES:
                        self._pending_seals[offer.name] += 1
            for old_offer, new_offer in zip(previous.offers, reading.offers):
                if old_offer.name in ENHANCING_SEALS and new_offer.name != old_offer.name:
                    # A purchase followed by reroll can change every offer at once.
                    self._cards_enhanced = True
        self._previous_shop = reading
        self._previous_seal_counter = None
        used = reading.informants_used
        self.observe_held(used, held_names)
        if used == 0 or used is None or used != len(held_names):
            return
        if previous is None or previous.informants_used is None:
            return
        self._observe_reroll(previous, reading)
        if used != previous.informants_used + 1:
            return
        old_names = set(getattr(previous, "held_informants", ()))
        added = [name for name in held_names if name in BY_NAME and name not in old_names]
        if len(added) == 1:
            spec = BY_NAME[added[0]]
            if spec.enhancement_variety:
                if self._enhancement_known:
                    self._values[spec.name] = self._mark_multiplier()
            else:
                self._values[spec.name] = spec.initial

    def observe_seal_counter(self, count) -> bool:
        """Track seal growth and disable unenhanced-card scoring after seal use."""
        name = "火漆收藏家"
        if count is None:
            # Keep the last reliable count through a transient OCR gap. A later
            # reliable decrease still includes every consumed seal.
            return False
        previous = self._previous_seal_counter
        self._previous_seal_counter = count
        if previous is None or count >= previous:
            return False
        used = previous - count
        self._cards_enhanced = True
        changed = False
        # Exact only when every held seal was consumed and all were purchased
        # through unambiguous shop transitions. Otherwise the used type is unknown.
        if previous == used and sum(self._pending_seals.values()) == used:
            for seal in self._pending_seals:
                if seal in MARK_SEALS:
                    self._active_marks.add(seal)
            self._pending_seals.clear()
            changed |= self._refresh_mark_variety()
        else:
            changed |= self._enhancement_unknown()
        if name in self._values:
            self._values[name] += BY_NAME[name].amount * used
            changed = True
        return changed

    def apply(self, names, items, rules) -> tuple[dict, ...]:
        """Add current value and this-play growth as ordinary scoring effects."""
        result = [item for item in items
                  if item.get("name") not in BY_NAME
                  and not (item.get("name") == HEIR_NAME and self._cards_enhanced)]
        for name in names:
            spec = BY_NAME.get(name)
            if spec is None or name not in self._values:
                continue
            value = self._values[name]
            effects = ([{"when": {}, "resource_only": True}]
                       if spec.play_hand_type is not None
                       else [{"when": {}, spec.field: value}])
            if spec.shop_reroll:
                effects[0]["mul_cr"] = spec.mul_cr_base + spec.mul_cr_step * (value / spec.amount)
            elif (spec.round_end_discards_min is None
                  and spec.round_end_plays_eq is None
                  and spec.play_hand_type is None
                  and not spec.seal_use and not spec.destruction_person
                  and not spec.enhancement_variety):
                when = {}
                if spec.hand_group is not None:
                    when["hand_in"] = list(rules["hand_groups"][spec.hand_group])
                if spec.unscored_eq is not None:
                    when["unscored_eq"] = spec.unscored_eq
                if spec.played_same_suit_min is not None:
                    when["played_same_suit_min"] = spec.played_same_suit_min
                effects.append({"when": when, spec.field: spec.amount})
            result.append({"id": spec.item_id, "name": spec.name,
                           "source": "pinned-lua+live-tooltip", "verified_in_game": False,
                           "effects": effects})
        return tuple(result)

    def _observe_round_end(self, tracking) -> bool:
        changed = False
        for name, value in list(self._values.items()):
            spec = BY_NAME[name]
            if (spec.round_end_discards_min is None
                    and spec.round_end_plays_eq is None):
                # Play/reroll growth belongs to the informant, not to one round.
                continue
            if spec.round_end_discards_min is not None:
                end_value = tracking.get("end_discards")
                trigger = (end_value is not None
                           and end_value >= spec.round_end_discards_min)
            elif spec.round_end_plays_eq is not None:
                end_value = tracking.get("end_plays")
                trigger = end_value == spec.round_end_plays_eq
            else:
                end_value = None
                trigger = False
            if end_value is None:
                del self._values[name]
                changed = True
            elif trigger:
                self._values[name] = value + spec.amount
                changed = True
        return changed

    def observe_play(self, tracking: dict, rules: dict, informants) -> bool:
        """Apply an exactly observed play; missed actions invalidate every value."""
        reason = tracking.get("reason")
        played_raw = tracking.get("played") or ()
        if reason == "destruction":
            # Any live BuffType may have been the last copy on a destroyed card.
            changed = self._enhancement_unknown() if self._active_marks else False
            destroyed = [Card(*card) for card in tracking.get("destroyed") or ()]
            persons = sum(card.rank >= 11 for card in destroyed)
            if not persons:
                return changed
            for spec in SPECS:
                if spec.destruction_person and spec.name in self._values:
                    self._values[spec.name] += spec.amount * persons
                    changed = True
            return changed
        if reason == "target_reset":
            return self._observe_round_end(tracking)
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
        # 獻禮 can randomly destroy its marked card when played.
        changed = self._enhancement_unknown() if "獻禮" in self._active_marks else False
        for item in informants:
            spec = BY_ID.get(item.get("id"))
            if (spec is None or spec.name not in self._values or spec.shop_reroll
                    or spec.seal_use or spec.destruction_person
                    or spec.enhancement_variety
                    or spec.round_end_discards_min is not None
                    or spec.round_end_plays_eq is not None):
                continue
            outcomes = []
            for possible in _possible_rules(rules):
                try:
                    hand_type, scored = detect_hand(played, possible, informants)
                except ValueError:
                    outcomes.append(None)
                    continue
                if spec.play_hand_type is not None:
                    trigger = hand_type == spec.play_hand_type
                elif spec.hand_group is not None:
                    members = rules["hand_groups"][spec.hand_group]
                    trigger = hand_type in members
                else:
                    trigger = len(played) - len(scored) == spec.unscored_eq
                if spec.played_same_suit_min is not None:
                    counts = _played_suit_counts(played, informants)
                    trigger = trigger and bool(counts) and max(counts.values()) >= spec.played_same_suit_min
                outcomes.append(trigger)
            if not outcomes or any(value is None for value in outcomes) or len(set(outcomes)) != 1:
                if self._values.pop(spec.name, None) is not None:
                    changed = True
                continue
            if outcomes[0]:
                self._values[spec.name] += spec.amount
                changed = True
        return changed

    def hand_level_play_count(self, names, hand_type: str) -> int | None:
        """Return a reliable serialized play count for candidate level upgrades."""
        for name in names:
            spec = BY_NAME.get(name)
            if (spec is not None and spec.play_hand_type == hand_type
                    and name in self._values):
                return int(self._values[name])
        return None
