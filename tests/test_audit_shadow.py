import json
from pathlib import Path

import pytest

from tools.audit_shadow import audit, load, main

FIX = Path(__file__).resolve().parent / "fixtures" / "shadow_excerpt.jsonl"
H8 = [(12, 3), (10, 0), (9, 1), (7, 2), (6, 0), (6, 2), (5, 0), (3, 3)]       # Q T 9 7 6 6 5 3


def row(cards, *, target=150, score=0, panel=None, complete=True, confirmed=None):
    hand = {"complete": complete, "stable": complete, "cards": [list(c) for c in cards]}
    if confirmed is not None:
        hand["confirmed"] = confirmed
    return {"schema_version": 3, "dry_run": True,
            "hand": hand,
            "hud": {"status": "ok", "target": target, "my_score": score},
            "panel": {"status": "ok" if panel else "no_panel",
                      "raw_chuanwen": panel[0] if panel else None,
                      "raw_credibility": panel[1] if panel else None}}


def ids(res, key="hard"):
    return [v["id"] for v in res[key]]


def test_real_excerpt_has_two_exact_score_matches_and_no_violations():
    res = audit(load(FIX))
    assert res["hard"] == []
    assert res["stats"]["score_delta_match"] == 2 and "score_delta_mismatch" not in res["stats"]
    assert res["stats"]["complete_not_full"] == 2               # 兩筆 6 張過渡狀態
    assert res["stats"]["panel_preview_consistent"] == 3        # (30,2) 與手牌中的一對相符


def test_clean_play_sequence_matches_prediction():
    six = [c for c in H8 if c != (6, 0) and c != (6, 2)]
    res = audit([row(H8), row(six, score=84), row([(1, 3), (13, 3)] + six, score=84)])
    assert res["hard"] == [] and res["stats"]["score_delta_match"] == 1


def test_level_two_panel_is_used_for_score_delta_prediction():
    six = [c for c in H8 if c != (6, 0) and c != (6, 2)]
    refill = [(1, 3), (13, 3)] + six
    rows = [row(H8), row([], complete=False, panel=(45, 4)),
            row(six, score=228), row(refill, score=228)]
    res = audit(rows)
    assert res["stats"]["score_delta_match"] == 1
    assert "score_delta_mismatch" not in res["stats"]


def test_level_two_panel_does_not_excuse_a_wrong_delta():
    six = [c for c in H8 if c != (6, 0) and c != (6, 2)]
    refill = [(1, 3), (13, 3)] + six
    rows = [row(H8), row([], complete=False, panel=(45, 4)),
            row(six, score=99), row(refill, score=99)]
    res = audit(rows)
    assert res["stats"]["score_delta_mismatch"] == 1


def test_wrong_hud_delta_is_reported_as_mismatch_not_hard():
    six = [c for c in H8 if c not in ((6, 0), (6, 2))]
    refill = [(1, 3), (13, 3)] + six
    res = audit([row(H8), row(six, score=99), row(refill, score=99)])
    assert res["stats"]["score_delta_mismatch"] == 1 and res["hard"] == []
    assert [v for v in res["soft"] if v["id"] == "S4"][0]["ok"] is False


def test_not_ready_full_hand_defers_mismatch_until_stable():
    six = [c for c in H8 if c not in ((6, 0), (6, 2))]
    refill = [(1, 3), (13, 3)] + six
    unready = row(refill, score=99)
    unready["readiness"] = {"ready": False}
    res = audit([row(H8), unready])
    assert "score_delta_mismatch" not in res["stats"]
    res = audit([row(H8), unready, row(refill, score=99)])
    assert res["stats"]["score_delta_mismatch"] == 1


def test_duplicate_card_is_hard_violation():
    bad = H8[:-1] + [H8[0]]
    assert "H1" in ids(audit([row(bad)]))


def test_unsorted_hand_is_hard_violation_and_can_be_disabled():
    bad = [H8[1], H8[0]] + H8[2:]
    assert "H2" in ids(audit([row(bad)]))
    assert audit([row(bad)], sort_check=False)["hard"] == []


def test_ace_counts_as_highest_rank():
    ok = [(1, 3), (13, 0), (12, 1), (5, 2), (4, 0), (3, 1), (2, 2), (2, 0)]
    assert audit([row(ok)])["hard"] == []


def test_score_drop_within_same_target_is_hard_violation():
    res = audit([row(H8, score=84), row(H8, score=40)])
    assert "H3" in ids(res)


def test_transitional_score_drop_is_not_a_hard_violation_or_round_reset():
    res = audit([row(H8, score=107), row(H8[:6], score=25)])
    assert res["hard"] == []
    assert res["stats"]["rounds_segments"] == 1


def test_new_target_resets_the_round_without_violation():
    res = audit([row(H8, target=150, score=160), row(H8, target=225, score=0)])
    assert res["hard"] == [] and res["stats"]["rounds_segments"] == 2


def test_same_round_reappearance_vs_cross_round_reappearance():
    a = H8
    b = [c for c in H8 if c != (3, 3)] + [(13, 0)]          # 3M 離開
    c = [x for x in b if x != (13, 0)] + [(3, 3)]            # 3M 又回來（同回合）
    same = audit([row(a), row(b), row(c)])
    assert any(v["id"] == "S2" for v in same["soft"])
    cross = audit([row(a, target=150), row(b, target=150), row(c, target=225)])
    assert not any(v["id"] == "S2" for v in cross["soft"])
    assert cross["stats"]["cards_seen_in_earlier_round"] >= 1


def test_partial_hands_are_ignored():
    res = audit([row(H8, complete=False), row(H8)])
    assert res["stats"]["complete_records"] == 1


def test_complete_unconfirmed_is_counted_without_treating_legacy_rows_as_confirmed():
    res = audit([row(H8), row(H8, confirmed=False), row(H8, confirmed=True)])
    assert res["stats"]["complete_unconfirmed"] == 1
    assert res["stats"]["complete_confirmed"] == 1


def test_panel_that_cannot_exist_in_hand_is_flagged():
    nine = [(13, 0), (11, 1), (9, 2), (7, 3), (5, 0), (4, 1), (3, 2), (2, 3)]   # 無任何對子
    res = audit([row(nine, panel=(30, 2))])
    assert res["stats"].get("panel_preview_unexplained") == 1


def test_cli_exit_code(tmp_path):
    p = tmp_path / "bad.jsonl"
    p.write_text(json.dumps(row(H8[:-1] + [H8[0]])) + "\n", encoding="utf-8")
    assert main([str(p)]) == 1
    q = tmp_path / "ok.jsonl"
    q.write_text(json.dumps(row(H8)) + "\n", encoding="utf-8")
    assert main([str(q)]) == 0
