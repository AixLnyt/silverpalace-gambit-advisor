import pytest

from core.vision.hand import CardBox, HandLayout
from tools.input_probe import card_center, game_window, point_inside


def layout(*boxes):
    return HandLayout(True, None, tuple(boxes))


def test_card_center_uses_the_detected_box_not_a_fixed_screen_coordinate():
    box = CardBox(0, 101, 805, 110, 169)
    assert card_center(layout(box), 0) == (156.0, 889.5)


def test_card_center_rejects_unknown_indices_and_incomplete_layouts():
    box = CardBox(0, 101, 805, 110, 169)
    with pytest.raises(ValueError, match="card index"):
        card_center(layout(box), 1)
    with pytest.raises(ValueError, match="layout"):
        card_center(HandLayout(False, None, ()), 0)


def test_game_window_ignores_browser_and_workspace_titles(monkeypatch):
    monkeypatch.setattr("tools.input_probe.winapi.find_windows", lambda _: [
        (1, "SilverPalace strategy - Visual Studio Code"),
        (2, "SilverPalace  "),
        (3, "白銀之城規格 - Google Chrome"),
    ])
    assert game_window() == (2, "SilverPalace  ")


def test_game_window_requires_exactly_one_game(monkeypatch):
    monkeypatch.setattr("tools.input_probe.winapi.find_windows", lambda _: [])
    with pytest.raises(RuntimeError, match="expected one"):
        game_window()


def test_point_inside_client_boundaries():
    rect = (100, 200, 300, 400)
    assert point_inside((100, 200), rect)
    assert point_inside((399, 599), rect)
    assert not point_inside((400, 599), rect)
    assert not point_inside((399, 600), rect)

