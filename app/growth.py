"""Session-local persistent informant growth, initialized only by observed purchases."""
from __future__ import annotations

from collections import Counter
from copy import deepcopy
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
    destruction_any: bool = False
    lucky_trigger: bool = False
    enhancement_variety: bool = False
    stone_count: bool = False
    deck_shortage: bool = False
    card_added: bool = False
    steel_count: bool = False
    vampire: bool = False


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
    GrowthSpec("card_destruction", "強盜", "add_cw", 0, 20, destruction_any=True),
    GrowthSpec("lucky_trigger", "投機者", "mul_cr", 1, 0.2, lucky_trigger=True),
    GrowthSpec("mark_variety", "全成就者", "mul_cr", 1, 0.3,
               enhancement_variety=True),
    GrowthSpec("stone_count", "混沌之冠", "add_cw", 0, 25,
               stone_count=True),
    GrowthSpec("thin_deck", "刺客", "add_cr", 0, 10,
               deck_shortage=True),
    GrowthSpec("card_added", "博愛", "mul_cr", 1, 0.2,
               card_added=True),
    GrowthSpec("steel_count", "蟄伏者", "mul_cr", 1, 0.15,
               steel_count=True),
    GrowthSpec("vampire", "吞噬之冠", "mul_cr", 1, 0.1,
               vampire=True),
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
STONE_CROWN_NAME = "混沌之冠"
STONE_SEAL_NAME = "嬗變"
COPY_SEAL_NAME = "裂變"
MAGIC_NAME = "獨角之冠"
GAMBLER_NAME = "投機者"
LUCKY_SEAL_NAME = "機遇"
STEEL_NAME = "蟄伏者"
VAMPIRE_NAME = "吞噬之冠"
HOLOGRAM_NAME = "博愛"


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
        # 蟄伏者 counts every marked card, not merely distinct mark types.
        # A single first mark is exact; later overwrites require tooltip recovery.
        self._mark_card_count: int | None = 0
        self._steel_restored = False
        # 混沌之冠 counts live StoneCards in every zone. Exact 嬗變 uses and
        # observed deck-total increases initialize/update this persistent count;
        # ordinary-card destruction must not be mistaken for stone destruction.
        self._stone_count: int | None = 0
        self._deck_total: int | None = None
        self._deck_total_loss = False
        self._deck_addition_unknown = False
        # 獨角之冠 permanently enhances the scoring card of every HIGH play.
        # Remember those exact identities across rounds; unknown transitions
        # disable the item rather than forgetting a random persistent BuffType.
        self._magic_enhanced: set[Card] = set()
        self._magic_unknown = False
        self._magic_item = None

    def invalidate(self, *, new_game: bool = False) -> None:
        self._values.clear()
        self._steel_restored = False
        self._previous_seal_counter = None
        if new_game:
            self._active_marks.clear()
            self._pending_seals.clear()
            self._enhancement_known = True
            self._mark_card_count = 0
            self._cards_enhanced = False
            self._stone_count = 0
            self._deck_total = None
            self._deck_total_loss = False
            self._deck_addition_unknown = False
            self._magic_enhanced.clear()
            self._magic_unknown = False
            self._magic_item = None

    def leave_shop(self) -> None:
        """Do not compare offers from two separate desk-side visits."""
        self._previous_shop = None

    def _mark_multiplier(self) -> float:
        return 1 + BY_NAME[MARK_VARIETY_NAME].amount * len(self._active_marks)

    def _steel_unknown(self) -> bool:
        self._mark_card_count = None
        self._steel_restored = False
        return self._values.pop(STEEL_NAME, None) is not None

    def _refresh_steel(self) -> bool:
        if self._mark_card_count is None:
            return self._steel_unknown()
        spec = BY_NAME[STEEL_NAME]
        value = spec.initial + (self._mark_card_count // 2) * spec.amount
        changed = self._values.get(STEEL_NAME) != value
        self._values[STEEL_NAME] = value
        self._steel_restored = False
        return changed

    def _enhancement_unknown(self) -> bool:
        self._enhancement_known = False
        self._pending_seals.clear()
        changed = self._values.pop(MARK_VARIETY_NAME, None) is not None
        changed |= self._steel_unknown()
        return self._values.pop(GAMBLER_NAME, None) is not None or changed

    def _refresh_mark_variety(self) -> bool:
        if MARK_VARIETY_NAME not in self._values:
            return False
        value = self._mark_multiplier()
        changed = self._values[MARK_VARIETY_NAME] != value
        self._values[MARK_VARIETY_NAME] = value
        return changed

    def _refresh_stone_crown(self) -> bool:
        if self._stone_count is None:
            return False
        value = BY_NAME[STONE_CROWN_NAME].amount * self._stone_count
        changed = self._values.get(STONE_CROWN_NAME, 0) != value
        self._values[STONE_CROWN_NAME] = value
        return changed

    def _stone_unknown(self) -> bool:
        self._stone_count = None
        return self._values.pop(STONE_CROWN_NAME, None) is not None

    def observe_deck_total(self, total) -> None:
        """Track passive stone additions without treating normal copies as stones."""
        if not isinstance(total, int) or total < 0 or total > 200:
            return
        previous = self._deck_total
        self._deck_total = total
        if previous is None:
            if self._deck_addition_unknown:
                self._stone_unknown()
                self._values.pop(HOLOGRAM_NAME, None)
            elif total >= 52 and self._stone_count is not None:
                inferred = total - 52
                if inferred > self._stone_count:
                    self._stone_count = inferred
            elif STONE_CROWN_NAME in self._values and self._stone_count == 0:
                self._stone_count = None
            self._refresh_stone_crown()
            return
        delta = total - previous
        if delta > 0:
            if HOLOGRAM_NAME in self._values:
                self._values[HOLOGRAM_NAME] += BY_NAME[HOLOGRAM_NAME].amount * delta
            if self._deck_addition_unknown:
                self._stone_unknown()
            elif STONE_CROWN_NAME in self._values and self._stone_count is not None:
                self._stone_count += delta
            self._refresh_stone_crown()
        elif delta < 0:
            # The exact destroyed hand cards arrive through RoundCardTracker.
            self._deck_total_loss = True
        else:
            # A complete held-icon read can restore scoring after a transient
            # inventory OCR gap; the deck total itself has not changed.
            self._refresh_stone_crown()

    def observe_held(self, used, held_names) -> None:
        if used == 0 or used is None or used != len(held_names):
            if VAMPIRE_NAME in self._values and self._active_marks:
                self._steel_unknown()
            self._values.clear()
            self._steel_restored = False
            return
        self._values = {name: value for name, value in self._values.items()
                        if name in held_names}
        if STEEL_NAME not in held_names:
            self._steel_restored = False

    def observe_tooltip_values(self, values) -> bool:
        """Recover persistent destruction values from a selected held tooltip."""
        changed = False
        for name, value in values.items():
            spec = BY_NAME.get(name)
            if spec is None or not (spec.destruction_person or spec.destruction_any
                                    or spec.lucky_trigger or spec.card_added
                                    or spec.steel_count or spec.vampire):
                continue
            changed |= self._values.get(name) != value
            self._values[name] = value
            if spec.steel_count:
                self._mark_card_count = None
                self._steel_restored = True
        return changed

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
            elif spec.stone_count:
                if self._stone_count is not None:
                    self._values[spec.name] = spec.amount * self._stone_count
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
            mark_uses = sum(count for seal, count in self._pending_seals.items()
                            if seal in MARK_SEALS)
            steel_event = bool(mark_uses)
            if mark_uses:
                if self._mark_card_count == 0 and used == 1 and mark_uses == 1:
                    self._mark_card_count = 1
                else:
                    # A later seal may overwrite the same card instead of adding
                    # another marked card, so 蟄伏者 needs a fresh tooltip value.
                    self._mark_card_count = None
            for seal in self._pending_seals:
                if seal in MARK_SEALS:
                    self._active_marks.add(seal)
                if seal == STONE_SEAL_NAME and self._stone_count is not None:
                    self._stone_count += self._pending_seals[seal]
                if seal == COPY_SEAL_NAME:
                    self._deck_addition_unknown = True
                    if self._active_marks:
                        self._mark_card_count = None
                        steel_event = True
            self._pending_seals.clear()
            changed |= self._refresh_mark_variety()
            changed |= self._refresh_stone_crown()
            if steel_event:
                changed |= self._refresh_steel()
        else:
            changed |= self._enhancement_unknown()
            changed |= self._stone_unknown()
        if name in self._values:
            self._values[name] += BY_NAME[name].amount * used
            changed = True
        return changed

    def apply(self, names, items, rules) -> tuple[dict, ...]:
        """Add current value and this-play growth as ordinary scoring effects."""
        result = []
        for item in items:
            name = item.get("name")
            if name in BY_NAME or (name == HEIR_NAME and self._cards_enhanced):
                continue
            if name == MAGIC_NAME:
                self._magic_item = deepcopy(item)
                if self._magic_unknown:
                    continue
                item = deepcopy(item)
                for effect in item.get("effects", []):
                    if effect.get("random_high_buff"):
                        effect["enhanced_cards"] = [[card.rank, card.suit] for card in sorted(
                        self._magic_enhanced, key=lambda card: (card.rank, card.suit))]
            result.append(item)
        if (MAGIC_NAME not in names and self._magic_item is not None
                and (self._magic_enhanced or self._magic_unknown)):
            # Selling the crown does not remove enhancements already in the deck.
            result.append(deepcopy(self._magic_item))
        for name in names:
            spec = BY_NAME.get(name)
            if spec is None:
                continue
            if spec.deck_shortage:
                if self._deck_total is None:
                    continue
                value = max(52 - self._deck_total, 0) * spec.amount
            elif spec.steel_count:
                if self._mark_card_count is not None:
                    self._refresh_steel()
                elif not self._steel_restored:
                    continue
                if (VAMPIRE_NAME in names
                        and (self._active_marks or not self._enhancement_known)):
                    continue
                value = self._values[name]
            else:
                if name not in self._values:
                    continue
                value = self._values[name]
            if spec.stone_count and (self._stone_count is None or not self._values[name]):
                continue
            if spec.lucky_trigger and (LUCKY_SEAL_NAME in self._active_marks
                                       or not self._enhancement_known):
                continue
            if spec.vampire and (self._active_marks or not self._enhancement_known):
                continue
            effects = ([{"when": {}, "resource_only": True}]
                       if spec.play_hand_type is not None
                       else [{"when": {}, spec.field: value}])
            if spec.shop_reroll:
                effects[0]["mul_cr"] = spec.mul_cr_base + spec.mul_cr_step * (value / spec.amount)
            elif (spec.round_end_discards_min is None
                  and spec.round_end_plays_eq is None
                  and spec.play_hand_type is None
                  and not spec.seal_use and not spec.destruction_person
                  and not spec.destruction_any and not spec.lucky_trigger
                  and not spec.enhancement_variety and not spec.stone_count
                  and not spec.deck_shortage and not spec.card_added
                  and not spec.steel_count and not spec.vampire):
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
            stones = sum(card.is_stone for card in destroyed)
            if stones and self._stone_count is not None:
                self._stone_count = max(0, self._stone_count - stones)
                changed |= self._refresh_stone_crown()
            self._deck_total_loss = False
            persons = sum(card.rank >= 11 for card in destroyed)
            for spec in SPECS:
                if spec.name not in self._values:
                    continue
                if spec.destruction_any:
                    self._values[spec.name] += spec.amount * len(destroyed)
                    changed |= bool(destroyed)
                elif spec.destruction_person:
                    self._values[spec.name] += spec.amount * persons
                    changed |= bool(persons)
            return changed
        if reason == "target_reset":
            changed = self._observe_round_end(tracking)
            if self._deck_total_loss:
                changed |= self._stone_unknown()
                self._deck_total_loss = False
            return changed
        if reason not in {"fresh_round", "repeat", "discard", "play"}:
            changed = bool(self._values)
            if VAMPIRE_NAME in self._values and self._active_marks:
                self._steel_unknown()
            self._values.clear()
            self._steel_restored = False
            if (reason not in {"mid_round_start", "no_hand"}
                    and any(item.get("name") == MAGIC_NAME for item in informants)):
                self._magic_unknown = True
                changed = True
            return changed
        if reason != "play":
            return False
        if not played_raw:
            changed = bool(self._values)
            if VAMPIRE_NAME in self._values and self._active_marks:
                self._steel_unknown()
            self._values.clear()
            self._steel_restored = False
            return changed
        played = [Card(*card) for card in played_raw]
        changed = False
        if (VAMPIRE_NAME in self._values
                and (self._active_marks or not self._enhancement_known)):
            changed |= self._enhancement_unknown()
            changed |= self._values.pop(VAMPIRE_NAME, None) is not None
        # 獻禮 can randomly destroy its marked card when played. The visual
        # transition does not expose IsBroken, so destruction growth must recover
        # from a later selected tooltip rather than assuming no card broke.
        changed |= self._enhancement_unknown() if "獻禮" in self._active_marks else False
        if "獻禮" in self._active_marks:
            for spec in SPECS:
                if ((spec.destruction_person or spec.destruction_any)
                        and self._values.pop(spec.name, None) is not None):
                    changed = True
        if any(item.get("name") == MAGIC_NAME for item in informants):
            outcomes = []
            for possible in _possible_rules(rules):
                try:
                    hand_type, scored = detect_hand(played, possible, informants)
                except ValueError:
                    outcomes.append(None)
                    continue
                enhanced = ([] if hand_type != "HIGH" else
                            [card for card in scored if not card.is_stone])
                outcomes.append(enhanced)
            if not outcomes or any(value is None for value in outcomes):
                self._magic_unknown = True
                changed = True
            else:
                enhanced = {card for cards in outcomes for card in cards}
                if enhanced:
                    self._magic_enhanced.update(enhanced)
                    self._cards_enhanced = True
                    changed |= self._enhancement_unknown()
                    changed |= self._stone_unknown()
                    changed = True
        for item in informants:
            spec = BY_ID.get(item.get("id"))
            if (spec is None or spec.name not in self._values or spec.shop_reroll
                    or spec.seal_use or spec.destruction_person
                    or spec.destruction_any or spec.lucky_trigger
                    or spec.enhancement_variety or spec.stone_count
                    or spec.deck_shortage or spec.card_added or spec.steel_count
                    or spec.vampire or spec.round_end_discards_min is not None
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
