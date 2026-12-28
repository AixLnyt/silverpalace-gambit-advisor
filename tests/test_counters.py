import json
from pathlib import Path

import cv2
import numpy as np
import pytest

from core.vision.counters import (COUNTER_OFFSETS, SEAL_COUNTER_OFFSET,
                                  CounterDigitLibrary, SealDigitLibrary,
                                  read_counters, read_seal_counter)

ROOT = Path(__file__).resolve().parent.parent
FIXTURES = ROOT / "tests/fixtures/vision"
LIB = CounterDigitLibrary.load(ROOT / "lang/zh-Hant")
SEAL_LIB = SealDigitLibrary.load(ROOT / "lang/zh-Hant")
SAMPLES = json.loads((FIXTURES / "counters.json").read_text())["samples"]


def counter_canvas(sample, width=2580):
    image = cv2.imread(str(FIXTURES / "counters" / sample["file"]))
    canvas = np.zeros((1080, width, 3), np.uint8)
    cx = width // 2 + COUNTER_OFFSETS[sample["field"]]
    canvas[679:705, cx - 12:cx + 12] = image
    return canvas


def field_value(reading, field):
    return reading.plays_left if field == "play" else reading.discards_left


@pytest.mark.parametrize("sample", SAMPLES, ids=lambda s: s["file"])
def test_real_counter_fixtures_and_occlusions(sample):
    width = [1920, 2580, 3440][len(sample["file"]) % 3]
    result = read_counters(counter_canvas(sample, width), LIB)
    assert field_value(result, sample["field"]) == sample["value"]


def test_live_canvas_reads_both_current_counters():
    image = cv2.imread(str(ROOT / "probe_out/live_counters/canvas.png"))
    result = read_counters(image, LIB)
    assert (result.plays_left, result.discards_left, result.status) == (4, 4, "ok")


def test_counters_survive_jpeg_and_half_resolution_roundtrip():
    play = next(s for s in SAMPLES if s["file"] == "play_017.png")
    discard = next(s for s in SAMPLES if s["file"] == "discard_012.png")
    canvas = counter_canvas(play)
    other = counter_canvas(discard)
    canvas = cv2.bitwise_or(canvas, other)
    encoded = cv2.imencode(".jpg", canvas, [cv2.IMWRITE_JPEG_QUALITY, 25])[1]
    degraded = cv2.imdecode(encoded, cv2.IMREAD_COLOR)
    assert (read_counters(degraded, LIB).plays_left,
            read_counters(degraded, LIB).discards_left) == (1, 3)
    small = cv2.resize(canvas, (1290, 540), interpolation=cv2.INTER_AREA)
    resized = cv2.resize(small, (2580, 1080), interpolation=cv2.INTER_LINEAR)
    result = read_counters(resized, LIB)
    assert (result.plays_left, result.discards_left) == (1, 3)


def test_occluding_one_counter_keeps_the_other_independent():
    play = next(s for s in SAMPLES if s["file"] == "play_017.png")
    discard = next(s for s in SAMPLES if s["file"] == "discard_012.png")
    canvas = cv2.bitwise_or(counter_canvas(play), counter_canvas(discard))
    cx = canvas.shape[1] // 2 + COUNTER_OFFSETS["play"]
    canvas[679:705, cx - 12:cx + 12] = 0
    result = read_counters(canvas, LIB)
    assert (result.plays_left, result.discards_left, result.status) == (None, 3, "partial")


def test_blank_counters_fail_closed():
    result = read_counters(np.zeros((1080, 1920, 3), np.uint8), LIB)
    assert (result.plays_left, result.discards_left, result.status) == (None, None, "no_counters")


@pytest.mark.parametrize("value", [0, 1])
def test_real_seal_counters_and_blank_fail_closed(value):
    image = cv2.imread(str(FIXTURES / f"seal_count_{value}.png"))
    canvas = np.zeros((1080, 2580, 3), np.uint8)
    canvas[280:390, 1800:2100] = image
    assert read_seal_counter(canvas, SEAL_LIB) == value
    assert read_seal_counter(np.zeros_like(canvas), SEAL_LIB) is None
