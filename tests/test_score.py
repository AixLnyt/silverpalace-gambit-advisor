import pytest

from brain.rules import load_items, load_rules
from brain.score import Card, Score, detect_hand, is_win, score, straight_window

RULES = load_rules()
INF = load_items(RULES)


def rules(**o):
    r = load_rules(**o)
    r["variants"]["pips_add_to_chuanwen"] = False
    return r


def cards(spec):
    return [Card(r, s) for r, s in spec]


PAIR5 = [(7, 0), (7, 1), (9, 2), (11, 3), (13, 0)]
FLUSH5 = [(2, 1), (4, 1), (6, 1), (9, 1), (11, 1)]


@pytest.mark.parametrize("spec,ht,total", [
    ([(7, 0), (7, 1), (7, 2), (7, 3), (9, 0)], "FOUR", 80 * 8),
    ([(7, 0), (7, 1), (7, 2), (9, 3), (9, 0)], "FULL_HOUSE", 60 * 6),
    (FLUSH5, "FLUSH", 50 * 6),
    ([(3, 0), (4, 1), (5, 2), (6, 3), (7, 0)], "STRAIGHT", 40 * 4),
    ([(7, 0), (7, 1), (7, 2), (9, 3), (11, 0)], "THREE", 40 * 3),
    ([(7, 0), (7, 1), (9, 2), (9, 3), (11, 0)], "TWO_PAIR", 40 * 2),
    (PAIR5, "PAIR", 30 * 2),
    ([(2, 0), (5, 1), (9, 2), (11, 3), (13, 0)], "HIGH", 10 * 1),
    ([(3, 1), (4, 1), (5, 1), (6, 1), (7, 1)], "STRAIGHT_FLUSH", 100 * 10),
])
def test_hand_base(spec, ht, total):
    c = cards(spec)
    got, sc = detect_hand(c, rules())
    assert got == ht
    assert score(c, sc, got, 1, [], rules()).total == total


def test_stone_cards_always_score_fifty_without_rank_or_suit():
    stone = Card(0, -1)
    hand_type, scored = detect_hand([stone], RULES)
    assert hand_type == "HIGH" and scored == [stone]
    assert score([stone], scored, hand_type, 1, [], rules()).total == 60

    played = cards([(7, 0), (7, 1), (0, -1)])
    hand_type, scored = detect_hand(played, RULES)
    assert hand_type == "PAIR" and Card(0, -1) in scored and len(scored) == 3
    assert score(played, scored, hand_type, 1, [], rules()).total == 160


def test_stone_does_not_trigger_unenhanced_per_card_bonuses():
    played = cards([(7, 0), (7, 1), (0, -1)])
    hand_type, scored = detect_hand(played, RULES, [INF["heir_crown"]])
    assert score(played, scored, hand_type, 1, [INF["heir_crown"]], RULES).total == 600


def test_ace_high_straight():
    c = cards([(10, 0), (11, 1), (12, 2), (13, 3), (1, 0)])
    ht, sc = detect_hand(c, rules())
    assert ht == "STRAIGHT" and 1 in [x.rank for x in sc]


def test_wheel_gated():
    c = cards([(1, 0), (2, 1), (3, 2), (4, 3), (5, 0)])
    assert detect_hand(c, rules())[0] == "HIGH"
    assert detect_hand(c, rules(allow_wheel_straight=True))[0] == "STRAIGHT"


def test_five_needs_duplicates():
    c = cards([(7, 0), (7, 1), (7, 2), (7, 3), (7, 0)])
    assert detect_hand(c, rules())[0] == "FOUR"
    assert detect_hand(c, rules(deck_allows_duplicates=True))[0] == "FIVE"


def test_pips_add():
    r = rules()
    r["variants"]["pips_add_to_chuanwen"] = True
    c = cards(PAIR5)
    ht, sc = detect_hand(c, r)
    assert score(c, sc, ht, 1, [], r).total == (30 + 14) * 2


def test_traitor_stack_is_net_one():
    r = rules()
    r["variants"]["pips_add_to_chuanwen"] = True
    c = cards(PAIR5)
    ht, sc = detect_hand(c, r)
    assert score(c, sc, ht, 1, [INF["traitor"]], r).total == (30 + 14) * 2


def test_traitor_replace_halves():
    r = rules(traitor_pair_mode="replace")
    r["variants"]["pips_add_to_chuanwen"] = True
    c = cards(PAIR5)
    ht, sc = detect_hand(c, r)
    assert score(c, sc, ht, 1, [INF["traitor"]], r).total == 44


def test_traitor_replace_non_pair_still_doubles():
    r = rules(traitor_pair_mode="replace")
    c = cards([(3, 0), (4, 1), (5, 2), (6, 3), (7, 0)])
    ht, sc = detect_hand(c, r)
    assert score(c, sc, ht, 1, [INF["traitor"]], r).total == 40 * 4 * 2


def test_traitor_replace_in_left_to_right():
    r = rules(traitor_pair_mode="replace", effect_order="left_to_right")
    c = cards(PAIR5)
    ht, sc = detect_hand(c, r)
    assert score(c, sc, ht, 1, [INF["traitor"]], r).total == 30


def test_last_stand_triples_once():
    c = cards(PAIR5)
    ht, sc = detect_hand(c, rules())
    base = score(c, sc, ht, 1, [], rules(), plays_left=1).total
    got = score(c, sc, ht, 1, [INF["last_stand"]], rules(), plays_left=1).total
    assert got == base * 3


def test_last_stand_in_left_to_right():
    r = rules(effect_order="left_to_right")
    c = cards(PAIR5)
    ht, sc = detect_hand(c, r)
    base = score(c, sc, ht, 1, [], r, plays_left=1).total
    got = score(c, sc, ht, 1, [INF["last_stand"]], r, plays_left=1).total
    assert got == base * 3


def test_unscored_two_played():
    c = cards([(7, 0), (7, 1), (9, 2), (11, 3)])
    ht, sc = detect_hand(c, rules())
    assert score(c, sc, ht, 1, [INF["stable_structure"]], rules()).credibility == 12


def test_unscored_scope_held():
    c = cards(PAIR5)
    ht, sc = detect_hand(c, rules())
    r = rules(unscored_scope="held")
    assert score(c, sc, ht, 1, [INF["stable_structure"]], r, held=2).credibility == 12


def test_discard_crown_counts_played_unscored():
    c = cards(PAIR5)
    ht, sc = detect_hand(c, rules())
    assert score(c, sc, ht, 1, [INF["discard_crown"]], rules()).chuanwen == 30 + 60


def test_luck_is_expected_value():
    c = cards(PAIR5)
    ht, sc = detect_hand(c, rules())
    assert score(c, sc, ht, 1, [INF["luck_crown"]], rules()).credibility == pytest.approx(2.75)


def test_round_mode():
    c = cards(PAIR5)
    for mode, want in [("floor", 82), ("ceil", 83), ("half_up", 83)]:
        r = rules(round_mode=mode)
        ht, sc = detect_hand(c, r)
        assert score(c, sc, ht, 1, [INF["luck_crown"]], r).total == want


def test_effect_order_flag():
    c = cards(FLUSH5)
    ht, sc = detect_hand(c, rules())
    inf = [INF["traitor"], INF["kin_crown"]]
    assert score(c, sc, ht, 1, inf, rules()).total == (50 + 60) * 2 * 6
    r = rules(effect_order="left_to_right")
    assert score(c, sc, ht, 1, inf, r).total == (50 * 2 + 60) * 6
    assert score(c, sc, ht, 1, inf[::-1], r).total == (50 + 60) * 2 * 6


def test_win_on_tie():
    assert is_win(100, 100, rules()) is False
    assert is_win(100, 100, rules(win_on_tie=True)) is True


def test_tier_monotonic_sourced():
    order = ["HIGH", "PAIR", "TWO_PAIR", "THREE", "STRAIGHT", "FLUSH",
             "FULL_HOUSE", "FOUR", "STRAIGHT_FLUSH"]
    specs = {
        "HIGH": [(2, 0), (5, 1), (9, 2), (11, 3), (13, 0)],
        "PAIR": PAIR5,
        "TWO_PAIR": [(7, 0), (7, 1), (9, 2), (9, 3), (11, 0)],
        "THREE": [(7, 0), (7, 1), (7, 2), (9, 3), (11, 0)],
        "STRAIGHT": [(3, 0), (4, 1), (5, 2), (6, 3), (7, 0)],
        "FLUSH": FLUSH5,
        "FULL_HOUSE": [(7, 0), (7, 1), (7, 2), (9, 3), (9, 0)],
        "FOUR": [(7, 0), (7, 1), (7, 2), (7, 3), (9, 0)],
        "STRAIGHT_FLUSH": [(3, 1), (4, 1), (5, 1), (6, 1), (7, 1)],
    }
    totals = []
    for ht in order:
        c = cards(specs[ht])
        got, sc = detect_hand(c, rules())
        assert got == ht
        totals.append(score(c, sc, ht, 1, [], rules()).total)
    assert all(a < b for a, b in zip(totals, totals[1:]))


@pytest.mark.xfail(reason="FIVE base 未實測", strict=False)
def test_five_tier():
    r = rules(deck_allows_duplicates=True)
    five = score(cards([(7, 0), (7, 1), (7, 2), (7, 3), (7, 0)]),
                 cards([(7, 0)]), "FIVE", 1, [], r).total
    four = score(cards([(7, 0), (7, 1), (7, 2), (7, 3), (9, 0)]),
                 cards([(7, 0)]), "FOUR", 1, [], r).total
    assert five > four


@pytest.mark.xfail(reason="FLUSH_FIVE base 未實測", strict=False)
def test_flush_five_tier():
    r = rules(deck_allows_duplicates=True)
    ff = score(cards([(7, 1)] * 5), cards([(7, 1)]), "FLUSH_FIVE", 1, [], r).total
    sf = score(cards([(3, 1), (4, 1), (5, 1), (6, 1), (7, 1)]),
               cards([(3, 1)]), "STRAIGHT_FLUSH", 1, [], r).total
    assert ff > sf


def test_strict_raises_on_stub():
    c = cards(PAIR5)
    ht, sc = detect_hand(c, rules())
    stub = {"id": "stub", "effects": []}
    score(c, sc, ht, 1, [stub], rules())
    with pytest.raises(ValueError):
        score(c, sc, ht, 1, [stub], rules(), strict=True)


def test_scored_must_be_subset():
    with pytest.raises(ValueError):
        score(cards([(7, 0), (7, 1)]), [Card(9, 9)], "PAIR", 1, [], rules())


def test_unknown_variant_rejected():
    with pytest.raises(KeyError):
        load_rules(round_mod="floor")
    with pytest.raises(ValueError):
        load_rules(round_mode="bankers")


# ---------- 第一組：計分錯誤修正 ----------
def test_straight_window_finds_five_among_six_ranks():
    assert straight_window([3, 4, 5, 6, 7, 9]) == [3, 4, 5, 6, 7]


def test_detect_hand_rejects_over_limit():
    c = cards([(3, 0), (4, 1), (5, 2), (6, 3), (7, 0), (9, 1)])
    with pytest.raises(ValueError):
        detect_hand(c, rules())


def test_detect_hand_rejects_empty():
    with pytest.raises(ValueError):
        detect_hand([], rules())


# (raw, floor, ceil, half_up)；EPS=1e-9，邊界 ±EPS 內視為邊界本身
@pytest.mark.parametrize("raw,fl,ce,hu", [
    (0.0, 0, 0, 0),
    (60.0, 60, 60, 60),
    (60.0 + 1e-12, 60, 60, 60),
    (60.0 - 1e-12, 60, 60, 60),
    (60.0 + 1e-10, 60, 60, 60),
    (60.0 - 1e-10, 60, 60, 60),
    (60.0001, 60, 61, 60),
    (59.9999, 59, 60, 60),
    (60.4999, 60, 61, 60),
    (60.5 - 1e-12, 60, 61, 61),
    (60.5, 60, 61, 61),
    (60.5 + 1e-12, 60, 61, 61),
    (60.5001, 60, 61, 61),
])
def test_round_boundaries(raw, fl, ce, hu):
    for mode, want in (("floor", fl), ("ceil", ce), ("half_up", hu)):
        got = Score(chuanwen=raw, credibility=1.0, round_mode=mode).total
        assert got == want, (mode, raw, got, want)


def test_ceil_exact_integer_end_to_end():
    r = rules(round_mode="ceil")
    c = cards(PAIR5)
    ht, sc = detect_hand(c, r)
    assert score(c, sc, ht, 1, [], r).total == 60


def test_last_stand_needs_explicit_plays_left():
    r = rules()
    c = cards(PAIR5)
    ht, sc = detect_hand(c, r)
    base = score(c, sc, ht, 1, [], r).total
    ls = [INF["last_stand"]]
    assert score(c, sc, ht, 1, ls, r).total == base                  # 未傳
    for pl, mult in [(None, 1), (1, 3), (2, 1), (3, 1), (0, 1)]:
        assert score(c, sc, ht, 1, ls, r, plays_left=pl).total == base * mult, pl


# ---------- 第二組：背叛者 DSL 遷移 ----------
import copy
import json

from brain.rules import ROOT
from brain.schema import prepare_items


def _seq(ids):
    return [INF[i] for i in ids]


@pytest.mark.parametrize("seq", [["conspiracy", "traitor"], ["traitor", "conspiracy"]])
@pytest.mark.parametrize("order", ["grouped", "left_to_right"])
@pytest.mark.parametrize("mode,total", [("stack", 240), ("replace", 120)])
def test_traitor_conspiracy_count_independent_of_mode(seq, order, mode, total):
    r = rules(traitor_pair_mode=mode, effect_order=order)
    c = cards(PAIR5)
    ht, sc = detect_hand(c, r)
    s = score(c, sc, ht, 1, _seq(seq), r)
    assert s.credibility == 8          # 2 + 3*2：背叛者也算一名知情者
    assert s.total == total


@pytest.mark.parametrize("order,mode,seq,total", [
    ("grouped", "stack", ["high_society", "traitor"], 180),
    ("grouped", "stack", ["traitor", "high_society"], 180),
    ("left_to_right", "stack", ["high_society", "traitor"], 180),
    ("left_to_right", "stack", ["traitor", "high_society"], 180),
    ("grouped", "replace", ["high_society", "traitor"], 90),
    ("grouped", "replace", ["traitor", "high_society"], 90),
    ("left_to_right", "replace", ["high_society", "traitor"], 90),
    ("left_to_right", "replace", ["traitor", "high_society"], 150),
])
def test_traitor_position_matters_only_in_left_to_right(order, mode, seq, total):
    r = rules(traitor_pair_mode=mode, effect_order=order)
    c = cards(PAIR5)                       # 兩張 7 都是人物牌 → 高社會 +60 傳聞
    ht, sc = detect_hand(c, r)
    assert score(c, sc, ht, 1, _seq(seq), r).total == total


@pytest.mark.parametrize("order", ["grouped", "left_to_right"])
@pytest.mark.parametrize("mode", ["stack", "replace"])
def test_traitor_non_pairish_always_doubles(order, mode):
    r = rules(traitor_pair_mode=mode, effect_order=order)
    c = cards([(3, 0), (4, 1), (5, 2), (6, 3), (7, 0)])
    ht, sc = detect_hand(c, r)
    assert score(c, sc, ht, 1, [INF["traitor"]], r).total == 40 * 4 * 2


def _syn(*effects):
    return {"id": "syn", "effects": list(effects)}


ADD10 = {"when": {}, "add_cw": 10}
MUL2 = {"when": {}, "mul_cw": 2.0}


@pytest.mark.parametrize("effs,order,total", [
    ([ADD10, MUL2, ADD10], "grouped", 200),            # (30+20)*2 * cr2
    ([MUL2, ADD10, ADD10], "grouped", 200),
    ([ADD10, MUL2, ADD10], "left_to_right", 180),      # ((30+10)*2)+10 = 90
    ([MUL2, ADD10, ADD10], "left_to_right", 160),      # 30*2+20 = 80
])
def test_effects_within_one_informant_keep_array_order(effs, order, total):
    r = rules(effect_order=order)
    c = cards(PAIR5)
    ht, sc = detect_hand(c, r)
    assert score(c, sc, ht, 1, [_syn(*effs)], r).total == total


def test_missing_when_key_means_always():
    c = cards(PAIR5)
    r = rules()
    ht, sc = detect_hand(c, r)
    base = score(c, sc, ht, 1, [], r).chuanwen
    assert score(c, sc, ht, 1, [_syn({"add_cw": 5})], r).chuanwen == base + 5


def _data(when):
    return {"informants": [{"id": "x", "name": "x", "source": "t",
                            "verified_in_game": False,
                            "effects": [{"when": when, "add_cw": 1}]}]}


@pytest.mark.parametrize("when", [
    {"variant": {"no_such_flag": True}},
    {"variant": {"traitor_pair_mode": "bogus"}},
    {"variant": {"win_on_tie": "yes"}},
    {"variant": {}},
    {"variant": "stack"},
    {"hand_in": ["@nope"]},
    {"hand_in": ["NOT_A_HAND"]},
    {"hand_in": "PAIR"},
    {"bogus_key": 1},
])
def test_schema_rejects(when):
    with pytest.raises(ValueError):
        prepare_items(_data(when), RULES)


def test_schema_rejects_bad_group_member():
    r = copy.deepcopy(RULES)
    r["hand_groups"]["@x"] = ["NOPE"]
    with pytest.raises(ValueError):
        prepare_items(_data({}), r)


def test_schema_expands_and_dedupes_groups():
    d = prepare_items(_data({"hand_in": ["@pairish", "PAIR", "STRAIGHT"],
                             "variant": {"traitor_pair_mode": "stack"}}), RULES)
    hi = d["informants"][0]["effects"][0]["when"]["hand_in"]
    assert hi.count("PAIR") == 1 and "STRAIGHT" in hi and "FIVE" in hi
    assert not any(h.startswith("@") for h in hi)


def test_loaded_items_have_no_unexpanded_groups():
    for inf in INF.values():
        for ef in inf["effects"]:
            assert not any(h.startswith("@") for h in ef.get("when", {}).get("hand_in", []))


def test_engine_has_no_informant_id_special_cases():
    raw = json.loads((ROOT / "data" / "items.json").read_text(encoding="utf-8"))
    ids = [i["id"] for i in raw["informants"]]
    for f in ("brain/score.py", "brain/effects.py"):
        src = (ROOT / f).read_text(encoding="utf-8")
        for i in ids:
            assert f'"{i}"' not in src and f"'{i}'" not in src, (f, i)


# v0.4 的 replace 實作會在「沒有背叛者」時也把對子類牌型傳聞減半（快照比對發現）
PAIRISH_SPECS = {
    "PAIR": PAIR5,
    "TWO_PAIR": [(7, 0), (7, 1), (9, 2), (9, 3), (11, 0)],
    "THREE": [(7, 0), (7, 1), (7, 2), (9, 3), (11, 0)],
    "FULL_HOUSE": [(7, 0), (7, 1), (7, 2), (9, 3), (9, 0)],
    "FOUR": [(7, 0), (7, 1), (7, 2), (7, 3), (9, 0)],
}


@pytest.mark.parametrize("spec", PAIRISH_SPECS)
@pytest.mark.parametrize("order", ["grouped", "left_to_right"])
@pytest.mark.parametrize("ids", [[], ["high_society", "twin_crown"], ["conspiracy"]])
def test_replace_mode_inert_without_traitor(spec, order, ids):
    c = cards(PAIRISH_SPECS[spec])
    out = {}
    for mode in ("stack", "replace"):
        r = rules(traitor_pair_mode=mode, effect_order=order)
        ht, sc = detect_hand(c, r)
        out[mode] = score(c, sc, ht, 1, _seq(ids), r).total
    assert out["stack"] == out["replace"]


# ---------- 第三組：資料政策與命名遷移 ----------
import ast
import subprocess
import sys

from brain import decision
from brain.decision import (CANDIDATE, LIVE, DataPolicy, UnverifiedDataError,
                            evaluate_play)
from brain.schema import validate_rules


def vrules(**o):
    r = rules(**o)
    r["verified_variants"] = {k: r["variants"][k] for k in decision.SCORING_VARIANTS}
    return r


def vitem(i):
    d = copy.deepcopy(INF[i])
    d["verified_in_game"] = True
    return d


KW = dict(plays_left=2, discards_left=1, held=3)


def _eval(r, spec=PAIR5, hand="PAIR", level=1, inf=(), **kw):
    c = cards(spec)
    ht, sc = detect_hand(c, r)
    return evaluate_play(c, sc, ht, level, list(inf), r, **{**KW, **kw})


def test_live_blocks_on_shipped_data_listing_all_problems():
    with pytest.raises(UnverifiedDataError, match="variants not verified"):
        _eval(rules())


def test_live_passes_when_everything_verified():
    assert _eval(vrules()).total == 60
    assert _eval(vrules(), inf=[vitem("thrift")]).total > 60


def test_live_blocks_unsourced_hand():
    r = vrules(deck_allows_duplicates=True)
    c = cards([(7, 0), (7, 1), (7, 2), (7, 3), (7, 0)])
    ht, sc = detect_hand(c, r)
    assert ht == "FIVE"
    with pytest.raises(UnverifiedDataError, match="FIVE: base/mult"):
        evaluate_play(c, sc, ht, 1, [], r, **KW)


def test_live_blocks_unsourced_level_bonus_only_above_level_1():
    r = vrules()
    assert _eval(r, level=1).total == 60
    with pytest.raises(UnverifiedDataError, match="level bonus"):
        _eval(r, level=2)
    r["hands"]["PAIR"]["lvl_sourced"] = True
    assert _eval(r, level=2).total > 60


def test_live_blocks_unverified_item():
    r = vrules()
    with pytest.raises(UnverifiedDataError, match="thrift"):
        _eval(r, inf=[INF["thrift"]])


def test_live_blocks_stub_informant_even_if_marked_verified():
    r = vrules()
    stub = {"id": "stub", "effects": [], "verified_in_game": True}
    with pytest.raises(ValueError, match="unimplemented"):
        _eval(r, inf=[stub])
    relaxed = DataPolicy(strict_stubs=False)
    assert _eval(r, inf=[stub], policy=relaxed).total == 60


def test_decision_path_requires_context_arguments():
    c = cards(PAIR5)
    ht, sc = detect_hand(c, vrules())
    with pytest.raises(TypeError):
        evaluate_play(c, sc, ht, 1, [], vrules())
    with pytest.raises(ValueError):
        evaluate_play(c, sc, ht, 1, [], vrules(), plays_left=None,
                      discards_left=0, held=0)


@pytest.mark.parametrize("relax", ["require_sourced_hands",
                                   "require_verified_items",
                                   "require_verified_variants"])
def test_each_policy_flag_is_independent(relax):
    # 三種資料全部不可信；只放寬一項時，其餘兩項仍必須擋
    r = rules(deck_allows_duplicates=True)
    c = cards([(7, 0), (7, 1), (7, 2), (7, 3), (7, 0)])
    ht, sc = detect_hand(c, r)
    pol = DataPolicy(**{relax: False})
    with pytest.raises(UnverifiedDataError) as e:
        evaluate_play(c, sc, ht, 1, [INF["thrift"]], r, policy=pol, **KW)
    msg = str(e.value)
    assert ("FIVE" in msg) == (relax != "require_sourced_hands")
    assert ("thrift" in msg) == (relax != "require_verified_items")
    assert ("variants not verified" in msg) == (relax != "require_verified_variants")


def test_candidate_policy_equals_raw_score():
    r = rules()
    c = cards(PAIR5)
    ht, sc = detect_hand(c, r)
    inf = [INF["thrift"], INF["traitor"]]
    a = evaluate_play(c, sc, ht, 2, inf, r, policy=CANDIDATE, **KW)
    b = score(c, sc, ht, 2, inf, r, **KW)
    assert (a.total, a.chuanwen, a.credibility) == (b.total, b.chuanwen, b.credibility)


# 絆線：bot 的 policy／rollout／market 不得繞過 decision 直接用 score()
GATE_ALLOW = ("brain/score.py", "brain/decision.py", "tests/", "sim/", "tools/")


def direct_score_users(root, allow=GATE_ALLOW):
    hits = []
    for p in sorted(root.rglob("*.py")):
        rel = p.relative_to(root).as_posix()
        if rel.startswith(allow) or ".git" in p.parts:
            continue
        for n in ast.walk(ast.parse(p.read_text(encoding="utf-8"))):
            if isinstance(n, ast.ImportFrom):
                names = {a.name for a in n.names}
                if (n.module == "brain.score" and "score" in names) or (
                        n.module == "brain" and "score" in names):
                    hits.append(rel)
            elif isinstance(n, ast.Import):
                if any(a.name.startswith("brain.score") for a in n.names):
                    hits.append(rel)
    return hits


def test_no_module_bypasses_the_decision_gate():
    assert direct_score_users(ROOT) == []


def test_gate_scanner_detects_bypass(tmp_path):
    (tmp_path / "brain").mkdir()
    (tmp_path / "brain" / "policy.py").write_text("from brain.score import Card, score\n")
    (tmp_path / "brain" / "rollout.py").write_text("from brain import score\n")
    (tmp_path / "brain" / "market.py").write_text("import brain.score as s\n")
    (tmp_path / "brain" / "ok.py").write_text(
        "from brain.score import Card, detect_hand\nfrom brain.decision import evaluate_play\n")
    assert direct_score_users(tmp_path) == [
        "brain/market.py", "brain/policy.py", "brain/rollout.py"]


# 命名遷移
def test_renamed_variant_override_gives_migration_error():
    with pytest.raises(KeyError, match="court_pip"):
        load_rules(face_card_pip=10)


@pytest.mark.parametrize("sec,old,new", [("deck", "face_min", "person_min"),
                                         ("deck", "face_max", "person_max"),
                                         ("variants", "face_card_pip", "court_pip")])
def test_renamed_rules_keys_rejected(sec, old, new):
    r = copy.deepcopy(RULES)
    r[sec][old] = 1
    with pytest.raises(ValueError, match=new):
        validate_rules(r)


@pytest.mark.parametrize("data,new", [
    ({"when": {"scored_face": True}, "add_cw": 1}, "scored_person"),
    ({"when": {}, "add_cw_per_scored_face": 1}, "add_cw_per_scored_person"),
    ({"when": {}, "add_cr_per_scored_face": 1}, "add_cr_per_scored_person"),
])
def test_renamed_dsl_keys_rejected(data, new):
    d = {"informants": [{"id": "x", "name": "x", "source": "t",
                         "verified_in_game": False, "effects": [data]}]}
    with pytest.raises(ValueError, match=new):
        prepare_items(d, RULES)


def test_court_pip_applies_to_jqk_only():
    for pipv in (10, 11):
        r = rules(court_pip=pipv)
        r["variants"]["pips_add_to_chuanwen"] = True
        for rank, want in [(9, 9), (10, 10), (11, pipv), (12, pipv), (13, pipv)]:
            c = cards([(rank, 0)])
            ht, sc = detect_hand(c, r)
            assert score(c, sc, ht, 1, [], r).chuanwen == 10 + want


@pytest.mark.parametrize("rank,bonus", [(1, 0), (2, 60), (8, 60), (9, 0), (13, 0)])
def test_person_range_boundaries(rank, bonus):
    c = cards([(rank, 0), (rank, 1), (3 if rank != 3 else 4, 2),
               (5 if rank != 5 else 6, 3), (10 if rank != 10 else 12, 0)])
    r = rules()
    ht, sc = detect_hand(c, r)
    assert ht == "PAIR"
    assert score(c, sc, ht, 1, [INF["high_society"]], r).chuanwen == 30 + bonus


def _run_sim(*flags):
    return subprocess.run([sys.executable, "-m", "sim.run", "--runs", "1", *flags],
                          cwd=ROOT, capture_output=True, text=True)


def test_sim_rejects_old_key_and_accepts_new():
    old = _run_sim("--set", "face_card_pip=10")
    assert old.returncode != 0 and "court_pip" in old.stderr
    assert _run_sim("--set", "court_pip=11").returncode == 0


# ---------- 第四組：決策閘門邊界 ----------
def test_overriding_a_verified_flag_invalidates_it():
    verified = {k: rules()["variants"][k] for k in decision.SCORING_VARIANTS}
    r = rules(round_mode="ceil")                 # 只驗證過 floor
    r["verified_variants"] = verified
    with pytest.raises(UnverifiedDataError, match="round_mode"):
        _eval(r)


def test_mutating_a_variant_after_verification_invalidates_it():
    r = vrules()
    assert _eval(r).total == 60
    r["variants"]["effect_order"] = "left_to_right"
    with pytest.raises(UnverifiedDataError, match="effect_order"):
        _eval(r)


def test_restoring_the_verified_value_passes_again():
    r = vrules()
    r["variants"]["round_mode"] = "ceil"
    r["variants"]["round_mode"] = "floor"
    assert _eval(r).total == 60


def test_non_scoring_flags_do_not_block():
    r = vrules()
    r["variants"]["reshuffle_between_rounds"] = False
    assert _eval(r).total == 60


def test_verified_variants_schema():
    for bad in (["round_mode"], {"no_such": 1}, {"round_mode": "bankers"},
                {"win_on_tie": "yes"}):
        r = copy.deepcopy(RULES)
        r["verified_variants"] = bad
        with pytest.raises(ValueError):
            validate_rules(r)


@pytest.mark.parametrize("name,val", [
    ("plays_left", None), ("discards_left", None), ("held", None),
    ("plays_left", 0), ("discards_left", -1), ("held", -1),
    ("held", 2.5), ("plays_left", True), ("discards_left", "1"),
])
def test_decision_context_rejects_bad_values(name, val):
    c = cards(PAIR5)
    r = vrules()
    ht, sc = detect_hand(c, r)
    kw = {**KW, name: val}
    with pytest.raises(ValueError, match=name):
        evaluate_play(c, sc, ht, 1, [], r, **kw)
