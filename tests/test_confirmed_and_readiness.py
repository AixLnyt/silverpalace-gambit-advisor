import json
from pathlib import Path
from types import SimpleNamespace as NS

import numpy as np
import pytest

import core.vision.rank as R
from app.readiness import assess_readiness
from core.capture import Frame
from core.normalize import Normalizer
from core.vision.hand import find_cards
from core.vision.rank import RankLibrary, RankResult, read_rank
from core.vision.reader import read_hand
from core.vision.vote import HandVote, SlotVote, vote_hand
from tests import vision_fixtures as V

ROOT = V.ROOT
LIB = RankLibrary.load(ROOT / "lang" / "zh-Hant")


def canvas(name):
    return Normalizer().observe(Frame(V.frame(name))).canvas


# ------------------------------------------------------------------ read_rank 衝突
class FakeLib(RankLibrary):
    def __init__(self, results):
        super().__init__()
        self.results = list(results)

    def classify(self, glyph):
        return self.results.pop(0)


def fake_read(tl, br, monkeypatch, **kw):
    monkeypatch.setattr(R, "extract_glyph",
                        lambda card, rotated=False: R.Glyph(np.zeros((32, 44), np.float32), (0, 0, 0, 0)))
    return read_rank(np.zeros((169, 110, 3), np.uint8), FakeLib([tl, br]), **kw)


A = RankResult(1, 0.90, 0.20, ((1, .90), (4, .70)))


@pytest.mark.parametrize("br,why", [
    (RankResult(11, 0.79, 0.20, ((11, .79), (1, .59))), "score just under the threshold"),
    (RankResult(11, 0.88, 0.03, ((11, .88), (3, .85))), "margin just under the threshold"),
])
def test_contradicting_second_view_is_a_conflict_not_single_view(br, why, monkeypatch):
    rd = fake_read(A, br, monkeypatch)
    assert rd.status == "conflict" and rd.rank is None, why


def test_same_rank_second_view_below_threshold_is_still_single_view(monkeypatch):
    rd = fake_read(A, RankResult(1, 0.78, 0.20, ((1, .78), (4, .50))), monkeypatch)
    assert rd.status == "single_view" and rd.rank == 1


@pytest.mark.parametrize("br", [
    RankResult(4, 0.757, 0.004, ((4, .757), (5, .753))),     # 被遮住後的碎片：近乎等分
    RankResult(11, 0.60, 0.30, ((11, .60), (1, .30))),         # 分數太低
])
def test_junk_second_view_is_not_strong_evidence_against(br, monkeypatch):
    rd = fake_read(A, br, monkeypatch)
    assert rd.status == "single_view" and rd.rank == 1


def test_conflict_is_symmetric_when_only_br_is_good(monkeypatch):
    tl = RankResult(11, 0.88, 0.03, ((11, .88), (3, .85)))
    rd = fake_read(tl, A, monkeypatch)
    assert rd.status == "conflict"


# ------------------------------------------------------------------ confirmed ≠ complete
@pytest.mark.parametrize("name", V.HANDS)
def test_clean_hands_are_confirmed(name):
    rd = read_hand(canvas(name), LIB)
    assert rd.complete and rd.confirmed
    v = vote_hand([rd, rd, rd])
    assert v.complete and v.confirmed and all(s.rank_ok_support == 3 for s in v.slots)


def test_selected_cards_are_confirmed_by_their_top_left_only():
    rd = read_hand(canvas(V.SELECTION), LIB)
    assert [c.lifted for c in rd.cards] == [True] * 4 + [False] * 4
    assert rd.confirmed
    assert all(c.rank_status == "single_view" for c in rd.cards[:4])
    v = vote_hand([rd, rd, rd])
    assert v.confirmed and [s.lifted for s in v.slots] == [True] * 4 + [False] * 4


def test_top_left_occluded_card_is_complete_but_not_confirmed():
    good = canvas(V.HANDS[1])
    bad = good.copy()
    c = find_cards(good).cards[3]
    bad[c.y:c.y + 50, c.x:c.x + 60] = 128
    rd = read_hand(bad, LIB)
    assert rd.cards[3].rank == 10 and rd.cards[3].rank_status == "single_view"
    assert rd.complete and not rd.confirmed                      # 這就是 complete 與 confirmed 的差別
    v = vote_hand([rd, rd, rd])
    assert v.complete and not v.confirmed and not v.slots[3].confirmed
    assert all(s.confirmed for i, s in enumerate(v.slots) if i != 3)


# ------------------------------------------------------------------ 就緒檢查
def make_vote(n=8, *, lifted=(), unconfirmed=()):
    slots = tuple(SlotVote(13 - i, i % 4, 3, 3, 3, 3, i in lifted, i not in unconfirmed) for i in range(n))
    return HandVote(True, n, 3, 3, slots)


def hud(score=0, target=150, status="ok"):
    return NS(status=status, my_score=score, target=target)


def ctr(p=4, d=4, status="ok"):
    return NS(status=status, plays_left=p, discards_left=d)


def test_ready_when_everything_agrees():
    r, sig = assess_readiness(make_vote(), hud_frames=[hud()] * 3, counter_frames=[ctr()] * 3)
    assert r.ready and r.reasons == ()


def test_six_card_transition_is_blocked():
    r, _ = assess_readiness(make_vote(6), hud_frames=[hud(84)] * 3, counter_frames=[ctr(3, 4)] * 3)
    assert not r.ready and "hand has 6 cards, expected 8" in r.reasons[0]


def test_hand_size_check_can_be_disabled_for_hand_cap_items():
    r, _ = assess_readiness(make_vote(10), expected_hand_size=None)
    assert r.ready


def test_unconfirmed_and_lifted_slots_are_reported():
    r, _ = assess_readiness(make_vote(unconfirmed=(2, 5), lifted=(0,)))
    assert not r.ready
    assert any("slots [2, 5]" in x for x in r.reasons) and any("selected" in x for x in r.reasons)


def test_hud_or_counter_disagreement_across_frames_blocks():
    r, _ = assess_readiness(make_vote(), hud_frames=[hud(0), hud(84), hud(84)])
    assert "hud differs across frames" in r.reasons
    r, _ = assess_readiness(make_vote(), counter_frames=[ctr(4, 4), ctr(4, 4), ctr(3, 4)])
    assert "counters differ across frames" in r.reasons


def test_missing_hud_is_not_this_modules_job():
    r, _ = assess_readiness(make_vote(), hud_frames=[hud(status="no_hud")] * 3)
    assert r.ready


def test_settle_needs_two_identical_consecutive_observations():
    v, h, c = make_vote(), [hud()] * 3, [ctr()] * 3
    r1, sig = assess_readiness(v, hud_frames=h, counter_frames=c, settle=True)
    assert not r1.ready and "not settled" in r1.reasons[0]
    r2, sig2 = assess_readiness(v, hud_frames=h, counter_frames=c, settle=True, previous_signature=sig)
    assert r2.ready
    r3, _ = assess_readiness(v, hud_frames=[hud(84)] * 3, counter_frames=c, settle=True, previous_signature=sig2)
    assert not r3.ready


def test_idle_panel_requirement_is_opt_in():
    busy = NS(status="ok")
    assert assess_readiness(make_vote(), panel=busy)[0].ready
    assert not assess_readiness(make_vote(), panel=busy, require_idle_panel=True)[0].ready
    assert assess_readiness(make_vote(), panel=NS(status="no_panel"), require_idle_panel=True)[0].ready


# ------------------------------------------------------------------ 用實際日誌的歷史失敗做回歸
EXCERPT = ROOT / "tests" / "fixtures" / "shadow_excerpt.jsonl"


def vote_from_log(rec):
    h = rec["hand"]
    slots = tuple(SlotVote(s["rank"], s["suit"], s["rank_support"], s["suit_support"], 3, 3, False, True)
                  for s in h["slots"])
    return HandVote(h["stable"], h["n_cards"], h["frames_used"], h["frames_total"], slots)


def test_the_two_real_six_card_records_are_no_longer_decision_ready():
    recs = [json.loads(x) for x in EXCERPT.read_text(encoding="utf-8").splitlines() if x.strip()]
    six = [r for r in recs if r["hand"]["complete"] and r["hand"]["n_cards"] == 6]
    eight = [r for r in recs if r["hand"]["complete"] and r["hand"]["n_cards"] == 8]
    assert len(six) == 2 and eight
    for r in six:
        assert vote_from_log(r).complete                              # 舊閘門：放行
        assert not assess_readiness(vote_from_log(r))[0].ready        # 新閘門：擋下
    assert assess_readiness(vote_from_log(eight[0]))[0].ready
