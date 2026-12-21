import json
from pathlib import Path

import cv2
import numpy as np
import pytest

from core.vision import evaluate as E
from core.vision.hud import HUDDigitLibrary, ncc, read_hud

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "tests" / "fixtures" / "vision"
META = json.loads((FIXTURES / "hud.json").read_text(encoding="utf-8"))["samples"]
TEST_NAMES = [name for name, sample in META.items() if sample["split"] == "test"]
TRAIN_NAMES = [name for name, sample in META.items() if sample["split"] == "train"]
ANIMATED_NAMES = [name for name, sample in META.items() if sample["split"] == "animated"]


def canvas(name: str, width: int = 2580) -> np.ndarray:
    image = cv2.imread(str(FIXTURES / "hud" / f"{name}.png"))
    assert image is not None
    out = np.zeros((1080, width, 3), np.uint8)
    out[30:190, width - 480:width] = image
    return out


@pytest.fixture(scope="module")
def lib():
    return HUDDigitLibrary.load(ROOT / "lang" / "zh-Hant")


def check(name, canvas_value, lib):
    rd = read_hud(canvas_value, lib)
    assert rd.status == "ok"
    assert rd.my_score == META[name]["my"]
    assert rd.target == META[name]["target"]


@pytest.mark.parametrize("name", TEST_NAMES)
def test_hud_reads_held_out_scores(name, lib):
    check(name, canvas(name), lib)


@pytest.mark.parametrize("name", ANIMATED_NAMES)
def test_hud_enlarged_animation_never_misreads(name, lib):
    rd = read_hud(canvas(name), lib)
    assert rd.my_score in (None, META[name]["my"])
    assert rd.target == META[name]["target"]


@pytest.mark.parametrize("name", TRAIN_NAMES)
def test_hud_reads_all_template_sources(name, lib):
    check(name, canvas(name), lib)


def test_hud_supports_16_by_9_canvas(lib):
    check("test_164_225", canvas("test_164_225", 1920), lib)


def test_hud_rejects_idle_and_blank(lib):
    rd = read_hud(canvas("test_idle"), lib)
    assert rd.status == "no_hud" and rd.my_score is None and rd.target is None
    rd = read_hud(np.zeros((1080, 2580, 3), np.uint8), lib)
    assert rd.status == "no_hud"


def test_hud_occlusion_never_changes_the_other_field(lib):
    c = canvas("test_164_225")
    c[144:168, c.shape[1] - 340:c.shape[1] - 300] = 0
    rd = read_hud(c, lib)
    assert rd.my_score is None and rd.target == 225 and rd.status == "partial"


def test_hud_digit_library_is_complete_and_compact(lib):
    assert set(lib.ex) == set(range(10))
    for examples in lib.ex.values():
        for i, glyph in enumerate(examples):
            for other in examples[:i]:
                assert ncc(glyph, other) < 0.99


@pytest.mark.parametrize("kw", [{"jpeg_q": 25}])
def test_hud_tolerates_moderate_degradation(lib, kw):
    check("test_164_225", E.degrade(canvas("test_164_225"), **kw), lib)


@pytest.mark.parametrize("kw", [{"factor": 0.75}, {"factor": 0.5}, {"factor": 0.35}, {"blur": 1.5}])
def test_hud_severe_degradation_never_misreads(lib, kw):
    rd = read_hud(E.degrade(canvas("test_164_225"), **kw), lib)
    assert rd.my_score in (None, 164)
    assert rd.target in (None, 225)
