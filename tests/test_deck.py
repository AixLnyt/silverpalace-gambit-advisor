import numpy as np

from core.vision.deck import DeckCounterOCR


def test_deck_counter_accepts_only_a_valid_remaining_total_pair(monkeypatch):
    calls = []

    class Completed:
        returncode = 0
        stdout = b"45/53\n"

    def fake_run(command, **kwargs):
        calls.append(command)
        return Completed()

    monkeypatch.setattr("core.vision.deck.subprocess.run", fake_run)
    ocr = DeckCounterOCR(executable="tesseract")
    canvas = np.zeros((1080, 2580, 3), np.uint8)
    assert ocr.read(canvas) == 53
    assert ocr.read(canvas) == 53
    assert len(calls) == 1


def test_live_deck_counter_reads_total():
    import cv2
    import pytest
    from tests import vision_fixtures as V
    ocr = DeckCounterOCR()
    if ocr.executable is None:
        pytest.skip("optional tesseract OCR is not installed")
    image = cv2.imread(str(V.FIX / "live_stone_hand.jpg"))
    assert ocr.read(image) == 53


def test_deck_counter_fails_closed_without_an_executable():
    ocr = DeckCounterOCR(executable="")
    # An empty executable falls back to PATH by design; explicitly clear it to
    # model machines without the optional OCR dependency.
    ocr.executable = None
    assert ocr.read(np.zeros((1080, 2580, 3), np.uint8)) is None
