import json

import cv2
import pytest

from app.shadow import JsonlLogger, ShadowSession
from app.tutorial import from_record
from brain.live_policy import TurnContext
from brain.rules import load_items, load_rules
from core.capture import Frame
from core.normalize import Normalizer
from core.vision.counters import CounterDigitLibrary
from core.vision.hud import HUDDigitLibrary
from core.vision.panel import DigitLibrary
from core.vision.rank import RankLibrary
from tools import shadow as shadow_cli
from tests import vision_fixtures as V


@pytest.fixture(scope="module")
def session():
    return ShadowSession(load_rules(), RankLibrary.load("lang/zh-Hant"),
                         DigitLibrary.load("lang/zh-Hant"),
                         HUDDigitLibrary.load("lang/zh-Hant"),
                         CounterDigitLibrary.load("lang/zh-Hant"))


@pytest.fixture(scope="module")
def pair_canvas():
    return Normalizer().observe(Frame(V.frame(V.HANDS[0]))).canvas


def test_complete_hand_without_context_is_logged_but_not_decided(session, pair_canvas):
    record = session.analyze([pair_canvas] * 3, source={"test": True})
    assert record["dry_run"] is True
    assert record["hand"]["complete"] and record["hand"]["n_cards"] == 8
    assert record["hand"]["cards"] == V.labels(V.HANDS[0])
    assert record["decision"]["status"] == "missing_context"
    assert record["decision"]["kind"] == "none"


def test_complete_hand_with_context_hits_live_data_gate(session, pair_canvas):
    context = TurnContext(target=150, total=0, plays_left=3, discards_left=2)
    record = session.analyze([pair_canvas] * 3, context)
    assert record["hand"]["complete"]
    assert record["decision"]["status"] == "blocked_data"
    assert record["decision"]["kind"] == "none"
    assert "variants not verified" in record["decision"]["reason"]
    assert record["tracking"]["status"] == "unavailable"
    assert record["tracking"]["remaining"] is None


def test_fresh_ready_hand_exposes_exact_tracking_state(
        session, pair_canvas, monkeypatch):
    from app import shadow as shadow_module
    from brain.advisor import Advice
    captured = []

    def fake_advise(hand, rules, context, *, remaining=None):
        captured.append(remaining)
        return Advice("no_action", reason="test")

    monkeypatch.setattr(shadow_module, "advise", fake_advise)
    session.tutorial = True
    try:
        context = TurnContext(target=150, total=0, plays_left=4, discards_left=4)
        record = session.analyze([pair_canvas] * 3, context)
    finally:
        session.tutorial = False
    assert record["tracking"]["status"] == "ok"
    assert record["tracking"]["seen"] == 8
    assert record["tracking"]["remaining"] == 44
    assert len(captured) == 1 and len(captured[0]) == 44


def test_real_recording_with_3_and_q_reads_the_complete_hand(session):
    image = cv2.imread("tests/fixtures/vision/full_score_pair6.jpg")
    canvas = Normalizer().observe(Frame(image)).canvas
    record = session.analyze([canvas] * 3)
    assert record["hand"]["complete"]
    assert record["hand"]["cards"] == [(13, 2), (12, 0), (11, 0), (11, 1),
                                       (7, 3), (3, 0), (2, 0), (2, 2)]
    assert record["decision"]["status"] == "blocked_data"
    assert record["hud"]["status"] == "ok"
    assert record["hud"]["my_score"] == 125 and record["hud"]["target"] == 150
    assert record["counters"]["status"] == "ok"
    assert record["counters"]["plays_left"] == 1
    assert record["counters"]["discards_left"] == 4
    assert record["context"] == {"target": 150, "total": 125,
                                  "plays_left": 1, "discards_left": 4}


def test_real_recording_produces_tutorial_play_markers(session):
    image = cv2.imread("tests/fixtures/vision/full_score_pair6.jpg")
    canvas = Normalizer().observe(Frame(image)).canvas
    session.tutorial = True
    try:
        record = session.analyze([canvas] * 3)
    finally:
        session.tutorial = False
    decision = record["decision"]
    assert decision["status"] == "ok" and decision["kind"] == "play"
    assert decision["indices"] == [2, 3, 6, 7]
    assert decision["core_indices"] == [2, 3, 6, 7]
    assert decision["hand_type"] == "TWO_PAIR" and decision["score"] == 128
    state = from_record(record, {"TWO_PAIR": "兩對"})
    assert [(h.index, h.role) for h in state.highlights] == [
        (2, "play"), (3, "play"), (6, "play"), (7, "play")]
    assert "兩對" in state.text and "128" in state.text
    assert "第 3、4、7、8 張" in state.text and "J、J、2、2" in state.text



def test_real_recording_applies_held_even_steven(session):
    image = cv2.imread("tests/fixtures/vision/full_score_pair6.jpg")
    canvas = Normalizer().observe(Frame(image)).canvas
    session.tutorial = True
    try:
        record = session.analyze(
            [canvas] * 3, informants=[load_items(session.rules)["even_steven"]])
    finally:
        session.tutorial = False
    decision = record["decision"]
    assert decision["status"] == "ok" and decision["kind"] == "play"
    assert decision["hand_type"] == "TWO_PAIR" and decision["score"] == 640


def test_held_informant_duel_fixture_produces_unsuppressed_advice(session):
    image = cv2.imread("tests/fixtures/vision/held_informant_round.jpg")
    canvas = Normalizer().observe(Frame(image)).canvas
    session.tutorial = True
    try:
        record = session.analyze(
            [canvas] * 3, informants=[load_items(session.rules)["even_steven"]])
    finally:
        session.tutorial = False
    decision = record["decision"]
    assert decision["status"] == "ok" and decision["kind"] == "play"
    assert decision["indices"] == [1, 2, 4, 5]
    assert decision["hand_type"] == "TWO_PAIR" and decision["score"] == 148


def test_not_ready_readiness_object_does_not_break_card_tracker(session, pair_canvas):
    context = TurnContext(target=150, total=0, plays_left=3, discards_left=2)
    session.settle = True
    try:
        record = session.analyze([pair_canvas] * 3, context)
    finally:
        session.settle = False
    assert record["decision"]["status"] == "not_ready"


def test_incomplete_multiframe_observation_cannot_decide(session, pair_canvas):
    record = session.analyze([pair_canvas] * 2)
    assert not record["hand"]["complete"]
    assert record["decision"]["status"] == "incomplete_hand"


def test_empty_observation_is_explicit(session):
    record = session.analyze([])
    assert record["decision"]["status"] == "no_frame"
    assert record["hand"]["frames_total"] == 0


def test_jsonl_round_trip_and_dry_run_guard(tmp_path, session, pair_canvas):
    path = tmp_path / "shadow.jsonl"
    logger = JsonlLogger(path)
    record = session.analyze([pair_canvas] * 3)
    logger.write(record)
    loaded = json.loads(path.read_text(encoding="utf-8"))
    assert loaded["dry_run"] and loaded["hand"]["complete"]
    with pytest.raises(ValueError, match="dry-run"):
        logger.write({"dry_run": False})


def test_live_one_shot_waits_for_three_frames(tmp_path, monkeypatch, session):
    from types import SimpleNamespace
    from core import winapi

    class FakeChain:
        def __init__(self):
            self.calls = 0
            self.closed = False

        def grab(self):
            self.calls += 1
            return Frame(V.frame(V.HANDS[0]), backend="fake")

        def close(self):
            self.closed = True

    chain = FakeChain()
    monkeypatch.setattr(winapi, "IS_WINDOWS", True)
    monkeypatch.setattr(winapi, "enable_dpi_awareness", lambda: True)
    monkeypatch.setattr(winapi, "find_windows", lambda title: [(1, "SilverPalace")])
    monkeypatch.setattr(winapi, "client_rect_screen", lambda hwnd: (0, 0, 3440, 1440))
    monkeypatch.setattr(winapi, "query", lambda hwnd: SimpleNamespace(client=(0, 0, 3440, 1440)))
    monkeypatch.setattr(winapi, "foreground_hwnd", lambda: 1)
    monkeypatch.setattr(shadow_cli, "live_chain", lambda *args: chain)
    args = SimpleNamespace(title="SilverPalace", backend="auto", frames=3,
                           seconds=0, log_interval=1.0)
    logger = JsonlLogger(tmp_path / "live.jsonl")
    assert shadow_cli.run_live(args, session, logger, None) == 0
    assert chain.calls == 3 and chain.closed
    record = json.loads((tmp_path / "live.jsonl").read_text(encoding="utf-8"))
    assert record["hand"]["complete"] and record["hand"]["frames_total"] == 3
    assert record["decision"]["status"] == "missing_context"


def test_offline_cli_runs_full_pipeline_and_writes_jsonl(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    source = tmp_path / "pair.png"
    cv2.imwrite(str(source), V.frame(V.HANDS[0]))
    log = tmp_path / "result.jsonl"
    args = ["--image", str(source)] * 3 + ["--log", str(log)]
    assert shadow_cli.main(args) == 0
    record = json.loads(log.read_text(encoding="utf-8"))
    assert record["source"]["kind"] == "image"
    assert record["hand"]["complete"]
    assert record["decision"]["status"] == "missing_context"
