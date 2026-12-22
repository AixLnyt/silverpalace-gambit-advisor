from app.tutorial import (Highlight, TutorialMemory, TutorialState, card_presentation,
                          from_record)


def record(decision, complete=True):
    cards = [(5, 0), (5, 1), (6, 2), (7, 3), (8, 0), (9, 1), (10, 2), (11, 3)]
    return {"hand": {"complete": complete, "cards": cards}, "decision": decision}


def test_play_advice_becomes_green_play_markers_and_score_explanation():
    state = from_record(record({
        "status": "ok", "kind": "play", "indices": [0, 1], "core_indices": [0, 1],
        "hand_type": "PAIR", "score": 80,
    }), {"PAIR": "一對"})
    assert state.visible
    assert "一對" in state.text and "80" in state.text
    assert "第 1、2 張" in state.text and "5、5" in state.text
    assert [(h.index, h.role) for h in state.highlights] == [(0, "play"), (1, "play")]


def test_discard_marks_drop_and_core_differently():
    state = from_record(record({
        "status": "ok", "kind": "discard", "indices": [2, 3, 4],
        "core_indices": [0, 1], "hand_type": "PAIR", "score": 80,
    }), {"PAIR": "一對"})
    assert "第 3、4、5 張" in state.text and "6、7、8" in state.text
    assert "保留 一對" in state.text and "核心" not in state.text
    assert [(h.index, h.role) for h in state.highlights] == [
        (2, "discard"), (3, "discard"), (4, "discard"), (0, "keep"), (1, "keep")]


def test_sampled_discard_does_not_claim_to_preserve_a_broken_core():
    state = from_record(record({
        "status": "ok", "kind": "discard", "indices": [2, 3, 4],
        "core_indices": [], "hand_type": "PAIR", "score": 80,
    }), {"PAIR": "一對"})
    assert "依剩餘牌庫取樣" in state.text and "保留 一對" not in state.text
    assert [(h.index, h.role) for h in state.highlights] == [
        (2, "discard"), (3, "discard"), (4, "discard")]


def test_incomplete_or_rule_dependent_hand_never_gets_card_markers():
    assert not from_record(record({}, complete=False), {}).visible
    state = from_record(record({"status": "blocked_data", "kind": "none"}), {})
    assert not state.visible and not state.highlights


def test_uncertain_owned_informants_suppress_otherwise_valid_card_advice():
    rec = record({"status": "ok", "kind": "play", "indices": [0],
                  "core_indices": [0], "hand_type": "HIGH", "score": 16})
    assert card_presentation(rec, {"HIGH": "散證"}).visible
    assert not card_presentation(rec, {"HIGH": "散證"}, True).visible


def test_transient_recognition_gap_does_not_hide_or_move_existing_advice():
    memory = TutorialMemory(retention_seconds=1.0)
    cards = [(5, 0), (5, 1)]
    advice = TutorialState(True, "play", (Highlight(0, "play", "打 1"),))
    boxes = {0: (10, 20, 100, 200)}
    assert memory.update(advice, cards, boxes, 10.0)[0] == advice

    # Incomplete OCR and missing layout keep the original marker and its original box.
    assert memory.update(TutorialState(False), (), {}, 10.5) == (advice, boxes)
    assert memory.update(TutorialState(False), cards, {}, 10.8) == (advice, boxes)
    # Losing foreground hides immediately; a genuinely changed hand clears memory.
    assert not memory.update(advice, cards, boxes, 10.9, False)[0].visible
    assert memory.update(advice, cards, boxes, 11.0)[0] == advice
    assert not memory.update(TutorialState(False), [(9, 0)], {}, 11.1)[0].visible
    assert not memory.update(TutorialState(False), [(9, 0)], {}, 11.2)[0].visible


def test_recognition_gap_longer_than_grace_period_clears_advice():
    memory = TutorialMemory(retention_seconds=1.0)
    advice = TutorialState(True, "play", (Highlight(0, "play", "打 1"),))
    cards = [(5, 0)]
    boxes = {0: (10, 20, 100, 200)}
    memory.update(advice, cards, boxes, 10.0)
    assert memory.update(TutorialState(False), cards, {}, 19.9)[0].visible
    assert not memory.update(TutorialState(False), cards, {}, 20.01)[0].visible
    memory.update(advice, cards, boxes, 30.0)
    assert not memory.update(TutorialState(False), (), {}, 31.01)[0].visible
