"""正式決策入口。policy／rollout／market 只能經由 evaluate_play 取得分數。

計分引擎 brain.score 本身不檢查資料可信度，讓校準器與 sim 能拿候選資料試算；
實機決策路徑則預設 fail-closed（LIVE）。
"""
from dataclasses import dataclass

from brain.score import Score, score

# 會影響分數結果的旗標；全部列入 rules["verified_variants"] 後 LIVE 才放行。
SCORING_VARIANTS = frozenset({
    "pips_add_to_chuanwen", "court_pip", "win_on_tie", "allow_wheel_straight",
    "deck_allows_duplicates", "traitor_pair_mode", "effect_order",
    "round_mode", "unscored_scope",
})


class UnverifiedDataError(RuntimeError):
    pass


@dataclass(frozen=True)
class DataPolicy:
    require_sourced_hands: bool = True
    require_verified_items: bool = True
    require_verified_variants: bool = True
    strict_stubs: bool = True


LIVE = DataPolicy()
CANDIDATE = DataPolicy(False, False, False, False)


def check_data(hand_type, level, informants, rules, policy: DataPolicy) -> None:
    problems = []
    if policy.require_sourced_hands:
        h = rules["hands"][hand_type]
        if not h["sourced"]:
            problems.append(f"hand {hand_type}: base/mult has no source")
        if level > 1 and not h["lvl_sourced"]:
            problems.append(f"hand {hand_type}: level bonus has no source (level={level})")
    if policy.require_verified_items:
        bad = [i["id"] for i in informants if not i["verified_in_game"]]
        if bad:
            problems.append(f"informants not verified in game: {bad}")
    if policy.require_verified_variants:
        vv = rules["verified_variants"]
        bad = sorted(k for k in SCORING_VARIANTS
                     if k not in vv or vv[k] != rules["variants"][k])
        if bad:
            problems.append(
                f"variants not verified in game (or changed since): {bad}")
    if problems:
        raise UnverifiedDataError("; ".join(problems))


def _need_int(name, v, minimum):
    if v is None:
        raise ValueError(f"{name} is required on the decision path")
    if isinstance(v, bool) or not isinstance(v, int):
        raise ValueError(f"{name} must be int, got {type(v).__name__}")
    if v < minimum:
        raise ValueError(f"{name} must be >= {minimum}, got {v}")


def evaluate_play(played, scored, hand_type, level, informants, rules, *,
                  plays_left, discards_left, held, hand_level_sum=None,
                  policy: DataPolicy = LIVE) -> Score:
    _need_int("plays_left", plays_left, 1)
    _need_int("discards_left", discards_left, 0)
    _need_int("held", held, 0)
    check_data(hand_type, level, informants, rules, policy)
    return score(played, scored, hand_type, level, informants, rules,
                 plays_left=plays_left, discards_left=discards_left, held=held, hand_level_sum=hand_level_sum,
                 strict=policy.strict_stubs)
