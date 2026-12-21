import copy

import pytest

from tools import calibrate


@pytest.fixture(scope="module")
def analysis():
    return calibrate.eliminate()


def test_live_vectors_determine_only_the_two_observed_pip_rules(analysis):
    assert analysis["vectors"] == 11
    assert analysis["tested"] == 10752
    assert analysis["surviving"] > 1
    assert analysis["determined"] == {"pips_add_to_chuanwen": True, "court_pip": 10}
    assert analysis["possible"]["pips_add_to_chuanwen"] == [True]
    assert analysis["possible"]["court_pip"] == [10]


def test_next_experiments_target_every_unresolved_variant(analysis):
    experiments = calibrate.next_experiments(analysis)
    variant_requests = {e["id"] for e in experiments if e["kind"] == "variant"}
    unresolved = {k for k, values in analysis["possible"].items() if len(values) > 1}
    assert variant_requests == unresolved
    assert {e["id"] for e in experiments if e["kind"] == "hand_level"} == {
        "HIGH", "PAIR", "THREE", "STRAIGHT", "FLUSH", "FULL_HOUSE",
        "FOUR", "FIVE", "STRAIGHT_FLUSH", "FLUSH_FIVE",
    }
    assert {e["id"] for e in experiments if e["kind"] == "hand_base"} == {"FIVE", "FLUSH_FIVE"}


def test_contradictory_observation_eliminates_all_candidates():
    rows = calibrate.load_vectors()
    broken = copy.deepcopy(rows)
    broken[0]["raw_screen_score"] = str(int(broken[0]["raw_screen_score"]) + 1)
    result = calibrate.eliminate(broken)
    assert result["surviving"] == 0
    assert result["determined"] == {}
