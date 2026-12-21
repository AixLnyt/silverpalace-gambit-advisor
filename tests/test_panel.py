import json
from pathlib import Path

import cv2
import numpy as np
import pytest

from core.vision import evaluate as E
from core.vision.panel import DigitLibrary, ncc, read_panel

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "tests" / "fixtures" / "vision"
META = json.loads((FIXTURES / "panels.json").read_text(encoding="utf-8"))["samples"]
TEST_NAMES = [name for name, sample in META.items() if sample["split"] == "test"]
TRAIN_NAMES = [name for name, sample in META.items() if sample["split"] == "train"]


def canvas(name: str, width: int = 2580) -> np.ndarray:
    image = cv2.imread(str(FIXTURES / "panels" / f"{name}.png"))
    assert image is not None
    out = np.zeros((1080, width, 3), np.uint8)
    cx = width // 2
    out[90:170, cx - 200:cx + 200] = image
    return out


@pytest.fixture(scope="module")
def lib():
    return DigitLibrary.load(ROOT / "lang" / "zh-Hant")


def check(name, canvas_value, lib):
    rd = read_panel(canvas_value, lib)
    assert rd.status == "ok"
    assert rd.raw_chuanwen == int(META[name]["left"])
    assert rd.raw_credibility == int(META[name]["right"])


@pytest.mark.parametrize("name", TEST_NAMES)
def test_panel_reads_held_out_numbers(name, lib):
    check(name, canvas(name), lib)


@pytest.mark.parametrize("name", TRAIN_NAMES)
def test_panel_reads_all_template_sources(name, lib):
    check(name, canvas(name), lib)


def test_panel_supports_16_by_9_canvas(lib):
    check("test_40_preview", canvas("test_40_preview", 1920), lib)


def test_panel_rejects_idle_and_blank(lib):
    rd = read_panel(canvas("test_idle"), lib)
    assert rd.status == "no_panel" and rd.raw_chuanwen is None and rd.raw_credibility is None
    rd = read_panel(np.zeros((1080, 2580, 3), np.uint8), lib)
    assert rd.status == "no_panel"


def test_panel_occlusion_never_changes_the_other_field(lib):
    c = canvas("test_40_preview")
    cx = c.shape[1] // 2
    c[130:162, cx - 122:cx - 102] = 0
    rd = read_panel(c, lib)
    assert rd.raw_chuanwen is None and rd.raw_credibility == 2 and rd.status == "partial"


def test_panel_digit_library_is_complete_and_compact(lib):
    assert set(lib.ex) == set(range(10))
    for exs in lib.ex.values():
        for i, glyph in enumerate(exs):
            for other in exs[:i]:
                assert ncc(glyph, other) < 0.99


@pytest.mark.parametrize("kw", [{"factor": 0.75}, {"jpeg_q": 25}])
def test_panel_tolerates_moderate_degradation(lib, kw):
    check("test_40_preview", E.degrade(canvas("test_40_preview"), **kw), lib)


@pytest.mark.parametrize("kw", [{"factor": 0.5}, {"factor": 0.35}, {"blur": 1.5}])
def test_panel_severe_degradation_never_misreads(lib, kw):
    rd = read_panel(E.degrade(canvas("test_40_preview"), **kw), lib)
    assert rd.raw_chuanwen in (None, 40)
    assert rd.raw_credibility in (None, 2)
