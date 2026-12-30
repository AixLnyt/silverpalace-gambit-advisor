"""資料載入層驗證。未知鍵、未知牌型／群組、非法 variant 值一律拒絕。"""
import copy

ENUMS = {
    "traitor_pair_mode": {"stack", "replace"},
    "effect_order": {"grouped", "left_to_right"},
    "round_mode": {"floor", "ceil", "half_up"},
    "unscored_scope": {"played", "held"},
}
RENAMED_EFFECT_KEYS = {
    "scored_face": "scored_person",
    "add_cw_per_scored_face": "add_cw_per_scored_person",
    "add_cr_per_scored_face": "add_cr_per_scored_person",
}
RENAMED_RULE_KEYS = {
    ("deck", "face_min"): "person_min",
    ("deck", "face_max"): "person_max",
    ("variants", "face_card_pip"): "court_pip",
}
RENAMED_VARIANTS = {"face_card_pip": "court_pip"}
REQUIRED_RULE_KEYS = {
    "deck": {"suits", "ranks", "ace_pip", "person_min", "person_max"},
    "limits": {"hand_size", "plays", "discards", "hand_cap_max", "max_play_cards"},
    "variants": {"pips_add_to_chuanwen", "court_pip", "win_on_tie",
                 "allow_wheel_straight", "deck_allows_duplicates",
                 "reshuffle_between_rounds", "traitor_pair_mode",
                 "effect_order", "round_mode", "unscored_scope"},
}
REQUIRED_HAND_KEYS = {"base", "mult", "lvl_cw", "lvl_cr", "tier", "sourced",
                      "lvl_sourced"}

WHEN_KEYS = {"hand_in", "scored_suit", "scored_person", "scored_rank", "unscored_eq",
             "scored_eq", "scored_unique_min", "played_same_suit_min",
             "plays_left_eq", "discards_left_min", "variant"}
EFFECT_KEYS = {"when", "add_cw", "add_cr", "add_cw_per_unscored",
               "add_cw_per_discard_left", "add_cw_per_scored_person", "add_cw_per_hand_level",
               "add_cw_per_scored_card", "add_cr_per_scored_card",
               "add_cr_per_informant", "add_cr_per_scored_person",
               "add_cr_per_hand_level_sum",
               "add_cr_per_scored_suit_card", "add_cr_per_scored_even_card",
               "add_cw_per_scored_odd_card", "mul_cw", "mul_cr",
               "mul_cr_per_scored_rank", "mul_total", "score_all_played",
               "merge_suits", "short_straight_flush", "straight_gap", "all_persons",
                "retrigger_odd", "retrigger_even", "retrigger_persons", "resource_only", "hand_size_bonus", "chance",
                "random_high_buff", "enhanced_cards"}


def validate_rules(rules: dict) -> None:
    for (sec, old), new in RENAMED_RULE_KEYS.items():
        if old in rules.get(sec, {}):
            raise ValueError(f"rules.{sec}.{old} was renamed to {new!r}")
    for sec, keys in REQUIRED_RULE_KEYS.items():
        if missing := keys - set(rules.get(sec, {})):
            raise ValueError(f"rules.{sec}: missing {sorted(missing)}")
    for name, h in rules["hands"].items():
        if missing := REQUIRED_HAND_KEYS - set(h):
            raise ValueError(f"rules.hands.{name}: missing {sorted(missing)}")
    vv = rules.get("verified_variants", {})
    if not isinstance(vv, dict):
        raise ValueError("verified_variants must be an object {flag: verified_value}")
    for k, v in vv.items():
        if k not in rules["variants"]:
            raise ValueError(f"verified_variants: unknown variant {k!r}")
        if k in ENUMS:
            if v not in ENUMS[k]:
                raise ValueError(f"verified_variants: {k}={v!r} not in {sorted(ENUMS[k])}")
        elif type(v) is not type(rules["variants"][k]):
            raise ValueError(f"verified_variants: {k!r} expects "
                             f"{type(rules['variants'][k]).__name__}")
    hands = set(rules["hands"])
    for g, members in rules.get("hand_groups", {}).items():
        if not g.startswith("@"):
            raise ValueError(f"hand group {g!r} must start with '@'")
        if bad := set(members) - hands:
            raise ValueError(f"hand group {g}: unknown hand types {sorted(bad)}")


def expand_hand_groups(hand_in, rules: dict, where: str) -> list:
    if not isinstance(hand_in, list):
        raise ValueError(f"{where}: hand_in must be a list")
    groups = rules.get("hand_groups", {})
    out = []
    for h in hand_in:
        if isinstance(h, str) and h.startswith("@"):
            if h not in groups:
                raise ValueError(f"{where}: unknown hand group {h!r}")
            members = groups[h]
        else:
            members = [h]
        out.extend(m for m in members if m not in out)
    return out


def _check_variant(where: str, cond, rules: dict) -> None:
    if not isinstance(cond, dict) or not cond:
        raise ValueError(f"{where}: 'variant' must be a non-empty object")
    known = rules["variants"]
    for k, v in cond.items():
        if k not in known:
            raise ValueError(f"{where}: unknown variant {k!r}")
        if k in ENUMS:
            if v not in ENUMS[k]:
                raise ValueError(f"{where}: variant {k}={v!r} not in {sorted(ENUMS[k])}")
        elif type(v) is not type(known[k]):
            raise ValueError(f"{where}: variant {k!r} expects {type(known[k]).__name__}")


def prepare_items(data: dict, rules: dict) -> dict:
    """驗證並展開牌型群組；回傳新字典，不改動輸入。"""
    validate_rules(rules)
    data = copy.deepcopy(data)
    hands = set(rules["hands"])
    for inf in data["informants"]:
        for k in ("id", "name", "source", "verified_in_game", "effects"):
            if k not in inf:
                raise ValueError(f"{inf.get('id')}: missing {k}")
        for ef in inf["effects"]:
            for old, new in RENAMED_EFFECT_KEYS.items():
                if old in ef or old in ef.get("when", {}):
                    raise ValueError(f"{inf['id']}: {old!r} was renamed to {new!r}")
            if bad := set(ef) - EFFECT_KEYS:
                raise ValueError(f"{inf['id']}: unknown effect keys {bad}")
            when = ef.get("when", {})
            if bad := set(when) - WHEN_KEYS:
                raise ValueError(f"{inf['id']}: unknown when keys {bad}")
            if ("add_cr_per_scored_suit_card" in ef
                    and "scored_suit" not in when):
                raise ValueError(
                    f"{inf['id']}: add_cr_per_scored_suit_card needs scored_suit")
            if ("mul_cr_per_scored_rank" in ef
                    and "scored_rank" not in when):
                raise ValueError(
                    f"{inf['id']}: mul_cr_per_scored_rank needs scored_rank")
            if "hand_in" in when:
                when["hand_in"] = expand_hand_groups(when["hand_in"], rules, inf["id"])
                if bad := set(when["hand_in"]) - hands:
                    raise ValueError(f"{inf['id']}: unknown hand types {sorted(bad)}")
            if "variant" in when:
                _check_variant(inf["id"], when["variant"], rules)
            if "chance" in ef and "p" not in ef["chance"]:
                raise ValueError(f"{inf['id']}: chance needs p")
    return data
