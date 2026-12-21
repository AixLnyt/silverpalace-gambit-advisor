import json
from pathlib import Path

import cv2
import pytest

from core.vision import evaluate as E
from core.vision.rank import RankLibrary, RANK_NAMES, read_rank
from core.vision.suit import read_suit

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "tests" / "fixtures" / "vision"
META = json.loads((FIXTURES / "ranks.json").read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def shipped_lib():
    return RankLibrary.load(ROOT / "lang" / "zh-Hant")


@pytest.mark.parametrize("item", META["cards"], ids=lambda x: x["file"])
def test_recorded_3_and_q_train_and_holdout_cards(shipped_lib, item):
    card = cv2.imread(str(FIXTURES / "rank_cards" / item["file"]))
    assert card is not None
    rank = read_rank(card, shipped_lib)
    assert rank.rank == item["rank"] and rank.status == "ok"
    assert read_suit(card).suit == item["suit"]


@pytest.mark.parametrize("kw", [
    {"factor": 0.5}, {"factor": 0.35}, {"jpeg_q": 25}, {"blur": 1.5},
    {"factor": 0.5, "jpeg_q": 50},
])
def test_recorded_3_and_q_holdouts_survive_degradation(shipped_lib, kw):
    for item in META["cards"]:
        if item["role"] != "holdout":
            continue
        card = cv2.imread(str(FIXTURES / "rank_cards" / item["file"]))
        rank = read_rank(E.degrade(card, **kw), shipped_lib)
        if item["rank"] == 3:
            # 3/J under blur or downscaling may lose margin; unknown is safe, J is not.
            assert rank.rank in (None, 3), (item["file"], kw, rank)
        else:
            assert rank.rank == item["rank"], (item["file"], kw, rank)


def test_shipped_rank_library_covers_all_thirteen_ranks(shipped_lib):
    assert shipped_lib.ranks() == list(range(1, 14))
    assert [RANK_NAMES[r] for r in shipped_lib.ranks()] == [
        "A", "2", "3", "4", "5", "6", "7", "8", "9", "T", "J", "Q", "K",
    ]
