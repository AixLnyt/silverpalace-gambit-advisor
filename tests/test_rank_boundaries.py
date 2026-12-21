import inspect
import itertools

import pytest

from core.vision.rank import RankLibrary, ncc, read_rank
from core.vision.reader import read_hand


@pytest.fixture(scope="module")
def library():
    return RankLibrary.load("lang/zh-Hant")


def test_all_rank_cross_template_boundary_remains_below_point_nine(library):
    worst = max(
        (ncc(a, b), ra, rb)
        for ra, rb in itertools.combinations(library.ranks(), 2)
        for a in library.ex[ra] for b in library.ex[rb]
    )
    assert worst[0] < 0.90
    assert worst[1:] == (3, 11)       # current closest pair is 3/J


def test_3_and_q_same_rank_exemplars_beat_their_nearest_other_rank(library):
    for rank in (3, 12):
        same = min(ncc(a, b) for a, b in itertools.combinations(library.ex[rank], 2))
        other = max(ncc(a, b) for a in library.ex[rank]
                    for other_rank, exemplars in library.ex.items() if other_rank != rank
                    for b in exemplars)
        assert same > other


def test_shipped_decision_thresholds_are_unchanged():
    hand = inspect.signature(read_hand).parameters
    rank = inspect.signature(read_rank).parameters
    assert (hand["min_score"].default, hand["min_margin"].default) == (0.85, 0.08)
    assert (rank["min_score"].default, rank["min_margin"].default) == (0.80, 0.05)
