import os
from pathlib import Path

import cv2
import numpy as np
import pytest

from core.capture import Frame
from core.normalize import Normalizer
from core.vision import evaluate as E
from core.vision.hand import CARD_W_C, find_cards, split_cards
from core.vision.rank import RANK_NAMES, RankLibrary, extract_glyph, ncc, read_rank
from core.vision.reader import read_hand
from core.vision.suit import classify_hue, read_suit
from core.vision.vote import vote_hand
from tests import vision_fixtures as V

ROOT = V.ROOT


def canvas(name):
    return Normalizer().observe(Frame(V.frame(name))).canvas


@pytest.fixture(scope="module")
def canvases():
    return {n: canvas(n) for n in V.HANDS + [V.SELECTION]}


@pytest.fixture(scope="module")
def samples(canvases):
    out = []
    for n in V.HANDS:
        lay = find_cards(canvases[n])
        for c, (r, s) in zip(lay.cards, V.labels(n)):
            card = c.crop(canvases[n])
            out.append(E.CardSample(n, c.index, card, r, s, extract_glyph(card), extract_glyph(card, True)))
    return out


@pytest.fixture(scope="module")
def shipped_lib():
    return RankLibrary.load(ROOT / "lang" / "zh-Hant")


# ------------------------------------------------------------------ 切牌
@pytest.mark.parametrize("name", V.HANDS)
def test_unselected_hands_split_into_eight_cards(canvases, name):
    lay = find_cards(canvases[name])
    assert lay.ok and len(lay.cards) == 8 and not any(c.lifted for c in lay.cards)
    assert canvases[name].shape[:2] == (1080, 2580)


def test_selection_frame_marks_the_raised_slots(canvases):
    lay = find_cards(canvases[V.SELECTION])
    assert lay.ok and len(lay.cards) == 8
    assert [c.lifted for c in lay.cards] == [True] * 4 + [False] * 4
    assert "selection-aware" in lay.notes[0]


def test_live_stone_hand_reads_all_eight_cards(shipped_lib):
    import cv2
    image = cv2.imread(str(V.FIX / "live_stone_hand.jpg"))
    reading = read_hand(image, shipped_lib)
    vote = vote_hand([reading, reading, reading])
    assert vote.stable and vote.confirmed
    assert [(slot.rank, slot.suit) for slot in vote.slots] == [
        (1, 1), (11, 2), (11, 1), (10, 1),
        (8, 3), (6, 2), (5, 3), (0, -1),
    ]


@pytest.mark.parametrize("name,lifted", [
    (V.SELECTION_SINGLE, [False, True] + [False] * 6),
    (V.SELECTION_EDGE, [True, True] + [False] * 6),
])
def test_live_raised_cards_are_not_mistaken_for_strip_gaps(shipped_lib, name, lifted):
    selected = canvas(name)
    lay = find_cards(selected)
    assert lay.ok and len(lay.cards) == 8
    assert [c.lifted for c in lay.cards] == lifted
    hr = read_hand(selected, shipped_lib)
    assert hr.complete and hr.confirmed
    assert hr.cards[1].rank_status == "single_view"
    if lifted[0]:
        assert hr.cards[0].rank_status == "single_view"
    assert [(c.rank, c.suit) for c in hr.cards] == [
        (1, 0), (12, 0), (10, 3), (9, 3), (9, 0), (9, 1), (4, 1), (2, 1)]
    assert vote_hand([hr, hr, hr]).confirmed


def test_non_hand_screens_are_rejected():
    black = np.zeros((1080, 2580, 3), np.uint8)
    assert not find_cards(black).ok
    panel = black.copy()
    panel[300:700, 300:900] = 240                       # 大片白色 UI
    assert not find_cards(panel).ok


def test_unknown_layouts_fail_safe(canvases):
    c = canvases[V.HANDS[0]].copy()
    c[800:980, 860:1000] = 0                            # 抹掉第一張牌 → 帶寬不再是整數倍
    lay = find_cards(c)
    assert not lay.ok or len(lay.cards) != 8
    assert split_cards(c, None).ok is False


def test_card_geometry_constant_matches_measurement(canvases):
    lay = find_cards(canvases[V.HANDS[1]])
    widths = [c.w for c in lay.cards]
    assert abs(np.mean(widths) - CARD_W_C) < 1.5


def test_simulated_2560_windowed_matches_native(canvases):
    from core.normalize import Rect
    for n in V.HANDS:
        win = np.full((1479, 2562, 3), 30, np.uint8)
        win[38:38 + 1440, 1:1 + 2560] = V.frame(n)[:, 440:3000]
        obs = Normalizer().observe(Frame(win), os_client_rect_screen=Rect(1, 38, 2560, 1440))
        assert obs.canvas.shape[:2] == (1080, 1920)
        assert len(find_cards(obs.canvas).cards) == 8


# ------------------------------------------------------------------ 花色
def test_suit_hue_bands_are_separated():
    assert [classify_hue(h) for h in (-3, 20, 78, 110)] == [0, 3, 1, 2]
    assert classify_hue(50) is None and classify_hue(None) is None


@pytest.mark.parametrize("name", V.HANDS + [V.SELECTION])
def test_suits_match_annotations_with_three_agreeing_cues(canvases, name):
    lay = find_cards(canvases[name])
    for c, (_, s) in zip(lay.cards, V.labels(name)):
        rd = read_suit(c.crop(canvases[name]))
        assert rd.suit == s and rd.status == "ok", (name, c.index, rd)


# ------------------------------------------------------------------ 標註自洽性（不使用標註分群）
def test_labels_are_self_consistent_without_using_labels(samples):
    r = E.label_free_check(samples)
    assert r["clusters"] == r["ranks_labelled"] == 11
    assert r["impure_clusters"] == 0 and r["split_ranks"] == []
    assert r["same_rank_min"] > 0.95
    assert r["diff_rank_max"] < 0.85                    # 最像的異點數 4/J 約 0.818
    assert r["tl_vs_own_br_min"] > 0.95


def test_rank_labels_cover_what_we_claim(samples):
    have = {s.rank for s in samples}
    assert have == {1, 2, 4, 5, 6, 7, 8, 9, 10, 11, 13}
    assert 3 not in have and 12 not in have             # 原始交叉驗證集；錄影補樣另測


# ------------------------------------------------------------------ 點數辨識
def test_leave_one_hand_out_has_no_misreads(samples):
    _, rows = E.leave_one_hand_out(samples)
    sm = E.summarize(rows)
    assert sm["known_wrong"] == 0 and sm["known_correct"] == sm["known_n"] == 28
    assert sm["novel_misread"] == 0 and sm["novel_rejected"] == sm["novel_n"] == 4


def test_leave_one_rank_out_rejects_every_unseen_rank(samples):
    _, rows = E.leave_one_rank_out(samples)
    sm = E.summarize(rows)
    assert sm["novel_n"] == len(samples) and sm["novel_misread"] == 0


@pytest.mark.parametrize("a,b", [(6, 9), (10, 11), (7, 8)])
def test_confusable_pairs_keep_a_wide_margin(samples, a, b):
    for k, (m, n) in E.pair_margin(samples, a, b).items():
        assert n >= 2 and m > 0.20, (k, m, n)          # 6/9 最緊，約 0.26


def test_shipped_templates_read_every_known_card(canvases, shipped_lib):
    assert [RANK_NAMES[r] for r in shipped_lib.ranks()] == \
        ["A", "2", "3", "4", "5", "6", "7", "8", "9", "T", "J", "Q", "K"]
    for n in V.HANDS:
        hr = read_hand(canvases[n], shipped_lib)
        assert hr.complete
        assert [(c.rank, c.suit) for c in hr.cards] == V.labels(n)


def test_template_save_load_roundtrip(tmp_path, shipped_lib):
    shipped_lib.save(tmp_path, "zh-Hant")
    again = RankLibrary.load(tmp_path)
    assert again.ranks() == shipped_lib.ranks()
    g = extract_glyph(find_cards(canvas(V.HANDS[0])).cards[3].crop(canvas(V.HANDS[0])))
    assert again.classify(g).best == shipped_lib.classify(g).best == 13


def test_ncc_is_symmetric_and_self_one(shipped_lib):
    e = shipped_lib.ex[9][0]
    assert ncc(e, e) == pytest.approx(1.0, abs=1e-4)
    assert ncc(e, shipped_lib.ex[6][0]) < 0.8


def test_shipped_templates_have_no_near_duplicates(shipped_lib):
    for exs in shipped_lib.ex.values():
        for i, glyph in enumerate(exs):
            for other in exs[:i]:
                assert ncc(glyph, other) < 0.99


# ------------------------------------------------------------------ 選取狀態
def test_lifted_cards_read_correctly_with_the_same_hand_excluded(samples, canvases):
    lib = E.build_library(samples, exclude_hand="hand_299KQ677.jpg")
    hr = read_hand(canvases[V.SELECTION], lib)
    want = V.labels(V.SELECTION)
    got = [(c.rank, c.suit) for c in hr.cards]
    for g, w, c in zip(got, want, hr.cards):
        if w[0] in lib.ex:
            assert g == w, (c.index, g, w)
        else:
            assert g[0] is None and g[1] == w[1]        # 庫內無此點數 → unknown，花色仍可讀
    assert hr.cards[0].rank_status == "single_view" and hr.cards[0].lifted


def test_lifted_cards_ignore_the_occluded_bottom_right_view(canvases, shipped_lib):
    lay = find_cards(canvases[V.SELECTION])
    card = lay.cards[0].crop(canvases[V.SELECTION])
    assert read_rank(card, shipped_lib, use_br=False).status == "single_view"


# ------------------------------------------------------------------ 劣化：只會變 unknown，不會讀錯
@pytest.mark.parametrize("kw", [{"factor": 0.5}, {"factor": 0.35}, {"jpeg_q": 25},
                                {"blur": 1.5}, {"factor": 0.5, "jpeg_q": 50}])
def test_moderate_degradation_keeps_all_readings(canvases, shipped_lib, kw):
    for n in V.HANDS:
        hr = read_hand(E.degrade(canvases[n], **kw), shipped_lib)
        assert hr.complete and [(c.rank, c.suit) for c in hr.cards] == V.labels(n), (n, kw)


def test_severe_degradation_never_misreads(canvases, shipped_lib):
    for n in V.HANDS:
        hr = read_hand(E.degrade(canvases[n], factor=0.25), shipped_lib)
        if not hr.ok:
            continue
        for c, (r, s) in zip(hr.cards, V.labels(n)):
            assert c.rank in (None, r)


# ------------------------------------------------------------------ 多幀投票
def _readings(name, lib, variants):
    base = canvases_for(name)
    return [read_hand(E.degrade(base, **kw) if kw else base, lib) for kw in variants]


_CACHE = {}


def canvases_for(name):
    if name not in _CACHE:
        _CACHE[name] = canvas(name)
    return _CACHE[name]


def test_vote_recovers_from_one_occluded_frame(shipped_lib):
    name = V.HANDS[1]
    good = canvases_for(name)
    bad = good.copy()
    lay = find_cards(good)
    c = lay.cards[3]
    bad[c.y:c.y + 50, c.x:c.x + 60] = 128                 # 遮住左上角
    bad[c.y + c.h - 60:c.y + c.h, c.x + c.w - 70:c.x + c.w] = 128   # 遮住右下角
    frames = [good, good, bad, good, good]
    rds = [read_hand(f, shipped_lib) for f in frames]
    # 兩個視角都被遮住：該幀要嘛整幀被判為不可用（缺口偵測），要嘛該槽為 unknown，絕不能讀錯
    assert (not rds[2].ok) or rds[2].cards[3].rank is None
    v = vote_hand(rds)
    assert v.stable and v.complete and v.cards == V.labels(name)
    assert v.frames_used >= 4 and v.frames_total == 5


def test_second_view_recovers_a_card_when_only_top_left_is_covered(shipped_lib):
    name = V.HANDS[1]
    good = canvases_for(name)
    bad = good.copy()
    c = find_cards(good).cards[3]
    bad[c.y:c.y + 50, c.x:c.x + 60] = 128
    cr = read_hand(bad, shipped_lib).cards[3]
    assert cr.rank == 10 and cr.rank_status == "single_view" and cr.rank_score > 0.9


def test_vote_skips_unusable_frames_and_reports_it(shipped_lib):
    name = V.HANDS[0]
    good = canvases_for(name)
    blank = np.zeros_like(good)
    rds = [read_hand(f, shipped_lib) for f in (good, blank, good, blank, good)]
    v = vote_hand(rds, min_frames=3)
    assert v.stable and v.frames_used == 3 and v.frames_total == 5 and v.complete
    v2 = vote_hand(rds, min_frames=4)
    assert not v2.stable and "usable frames" in v2.notes[0]


def test_vote_rejects_unstable_card_count(shipped_lib):
    a, b = V.HANDS[0], V.HANDS[2]
    ca = canvases_for(a)
    cut = ca.copy()
    lay = find_cards(ca)
    last = lay.cards[-1]
    cut[last.y - 5:last.y + last.h + 5, last.x - 3:last.x + last.w + 20] = 0   # 少一張
    rds = [read_hand(f, shipped_lib) for f in (ca, cut, ca, cut, ca, cut)]
    v = vote_hand(rds, min_frames=3)
    assert not v.stable or v.n_cards == 8


def test_vote_warns_on_duplicates_without_dropping(shipped_lib):
    from core.vision.reader import CardReading, HandReading
    from core.vision.hand import HandLayout
    cards = tuple(CardReading(i, r, s, "ok", "ok", False, 1.0)
                  for i, (r, s) in enumerate([(9, 2), (9, 2), (4, 1)]))
    rd = HandReading(HandLayout(True, (0, 0, 1, 1), (1, 2, 3)), cards)
    v = vote_hand([rd, rd, rd])
    assert v.stable and "duplicate" in v.notes[0] and v.cards[0] == (9, 2)


# ------------------------------------------------------------------ 完整整幀（需要原始截圖；CI 預設略過）
SAMPLES = os.environ.get("SILVERPALACE_SAMPLES")


@pytest.mark.skipif(not SAMPLES or not Path(SAMPLES).exists(),
                    reason="set SILVERPALACE_SAMPLES to the folder holding the full frames")
def test_full_frames_match_fixture_results(shipped_lib):
    for n in V.HANDS:
        hr = read_hand(Normalizer().observe(Frame(cv2.imread(str(Path(SAMPLES) / n)))).canvas, shipped_lib)
        assert hr.complete and [(c.rank, c.suit) for c in hr.cards] == V.labels(n)
