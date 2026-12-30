from brain.rules import load_rules
from brain.score import Card
from app.card_tracker import RoundCardTracker

H8 = tuple((rank, suit) for rank, suit in
           ((13, 3), (12, 2), (11, 1), (10, 0), (9, 3), (8, 2), (7, 1), (6, 0)))
NEW_CARDS = ((1, 0), (2, 1), (3, 2), (4, 3), (5, 0))


def row(cards=H8, *, target=150, total=0, plays=4, discards=4,
        complete=True, confirmed=True, ready=True):
    return {
        "hand": {"complete": complete, "confirmed": confirmed,
                 "cards": [list(card) for card in cards] if complete else []},
        "readiness": {"ready": ready},
        "context": {"target": target, "total": total,
                    "plays_left": plays, "discards_left": discards},
    }


def replaced(hand, remove_count=1, additions=NEW_CARDS):
    return tuple(hand[:-remove_count]) + tuple(additions[:remove_count])


def tracker():
    return RoundCardTracker(load_rules())


def test_fresh_hand_and_repeat_expose_exact_remaining_deck():
    state = tracker()
    first = state.observe(row())
    assert first.status == "ok" and first.round_id == 1
    assert first.seen == frozenset(Card(*card) for card in H8)
    assert first.remaining is not None and len(first.remaining) == 44
    assert not set(first.remaining) & first.seen
    repeat = state.observe(row())
    assert repeat.status == "ok" and repeat.reason == "repeat"
    assert repeat.seen == first.seen and repeat.remaining == first.remaining


def test_stone_hand_does_not_claim_an_exact_normal_only_remaining_deck():
    state = tracker()
    result = state.observe(row(H8[:-1] + ((0, -1),)))
    assert result.status == "unavailable"
    assert result.remaining is None


def test_single_play_and_discard_union_new_cards_across_transitional_gaps():
    state = tracker()
    state.observe(row())
    after_play = replaced(H8)
    played = state.observe(row(after_play, total=50, plays=3))
    assert played.status == "ok" and played.reason == "play"
    assert played.played == (Card(6, 0),)
    assert len(played.seen) == 9 and len(played.remaining) == 43

    ignored = state.observe(row(complete=False, confirmed=False, ready=False))
    assert ignored.status == "ok" and ignored.seen == played.seen
    after_discard = replaced(after_play, additions=NEW_CARDS[1:])
    discarded = state.observe(row(after_discard, total=50, plays=3, discards=3))
    assert discarded.status == "ok" and discarded.reason == "discard"
    assert len(discarded.seen) == 10 and len(discarded.remaining) == 42


def test_confirmed_person_destruction_reduces_hand_size_until_next_round():
    state = tracker()
    state.observe(row())
    partial = H8[1:]
    destroyed = state.observe(row(partial, ready=False))
    assert destroyed.status == "unavailable"
    assert destroyed.reason == "destruction"
    assert destroyed.destroyed == (Card(13, 3),)
    assert state.expected_hand_size == 7

    repeated = state.observe(row(partial))
    assert repeated.reason == "destruction" and repeated.destroyed == ()
    assert state.expected_hand_size == 7

    reset = state.observe(row(target=225))
    assert reset.reason == "target_reset"
    assert state.expected_hand_size == 8


def test_new_target_and_counter_reset_clear_seen_cards():
    for kwargs in ({"target": 225}, {"total": 0, "plays": 4, "discards": 4}):
        state = tracker()
        state.observe(row())
        state.observe(row(replaced(H8), total=50, plays=3))
        reset = state.observe(row(replaced(H8, additions=NEW_CARDS[1:]), **kwargs))
        assert reset.status == "ok" and reset.round_id == 2
        assert reset.seen == frozenset(
            Card(*card) for card in replaced(H8, additions=NEW_CARDS[1:]))
        assert len(reset.remaining) == 44
        assert reset.end_discards == (4 if "target" in kwargs else None)
        assert reset.end_plays == (3 if "target" in kwargs else None)


def test_round_end_discards_require_progress_and_reliable_history():
    state = tracker()
    state.observe(row())
    backward = state.observe(row(target=100))
    assert backward.end_discards is None
    assert backward.end_plays is None

    state = tracker()
    state.observe(row())
    state.observe(row(replaced(H8, remove_count=2), total=100, plays=2))
    missed = state.observe(row(target=225))
    assert missed.end_discards is None
    assert missed.end_plays is None


def test_midround_start_and_nonfresh_counter_reset_are_unavailable():
    state = tracker()
    started = state.observe(row(total=20, plays=3))
    assert started.status == "unavailable" and started.remaining is None
    assert started.reason == "mid_round_start"

    state = tracker()
    state.observe(row())
    state.observe(row(replaced(H8), total=50, plays=3))
    reset = state.observe(row(replaced(H8, additions=NEW_CARDS[1:]),
                              total=50, plays=4, discards=4))
    assert reset.status == "unavailable" and reset.reason == "mid_round_start"


def test_missed_multiple_actions_require_next_round_before_sampling():
    state = tracker()
    state.observe(row())
    changed = replaced(H8, remove_count=2)
    missed = state.observe(row(changed, total=100, plays=2))
    assert missed.status == "unavailable" and missed.reason == "missed_transition"
    assert missed.remaining is None and len(missed.seen) == 10
    assert state.observe(row(changed, total=100, plays=2)).status == "unavailable"

    reset = state.observe(row(target=225))
    assert reset.status == "ok" and reset.round_id == 2


def test_unexplained_hand_change_and_score_drop_fail_closed():
    state = tracker()
    state.observe(row())
    changed = state.observe(row(replaced(H8)))
    assert changed.status == "unavailable" and changed.reason == "unexpected_change"

    state = tracker()
    state.observe(row(total=50, plays=4))
    dropped = state.observe(row(total=40, plays=4))
    assert dropped.status == "unavailable" and dropped.reason == "score_drop"


def test_same_round_reappearance_is_invalid_but_cross_round_reappearance_is_fresh():
    state = tracker()
    state.observe(row())
    first_discard = replaced(H8)
    state.observe(row(first_discard, discards=3))
    second_discard = tuple(first_discard[:-1]) + (H8[-1],)
    returned = state.observe(row(second_discard, discards=2))
    assert returned.status == "unavailable"
    assert returned.reason == "same_round_reappearance"

    reset = state.observe(row(second_discard, target=225))
    assert reset.status == "ok" and reset.round_id == 2


def test_incomplete_unconfirmed_or_unready_records_do_not_start_history():
    state = tracker()
    for partial in (row(complete=False), row(confirmed=False), row(ready=False),
                    row(H8[:-1])):
        current = state.observe(partial)
        assert current.status == "no_hand" and current.round_id == 0
        assert not current.seen and current.remaining is None


def test_replay_tool_counts_stable_actions_and_round_resets():
    from tools.replay_card_tracker import replay

    rows = [row(), row(replaced(H8), total=50, plays=3), row(target=225)]
    result = replay(rows)
    assert result["records"] == 3
    assert result["stats"] == {"stable": 3, "ok": 3, "max_seen": 9, "rounds": 2}
    assert result["reasons"] == {"fresh_round": 1, "play": 1, "target_reset": 1}
    assert result["unavailable"] == []
