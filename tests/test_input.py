import pytest

from core.input import MouseInputError, WindowsMouse


def test_left_click_moves_then_sends_one_down_up_pair(monkeypatch):
    mouse = WindowsMouse()
    calls = []
    monkeypatch.setattr(mouse, "move_to", lambda x, y: calls.append(("move", x, y)) or (10, 20))
    monkeypatch.setattr("core.input.time.sleep", lambda seconds: calls.append(("sleep", seconds)))

    class FakeUser32:
        @staticmethod
        def SendInput(count, inputs, size):
            calls.append(("send", count, [item.mi.dwFlags for item in inputs], size))
            return 2

    monkeypatch.setattr("core.input.user32", FakeUser32)
    assert mouse.left_click(10, 20) == (10, 20)
    assert calls[0] == ("move", 10, 20)
    assert calls[1] == ("sleep", 0.03)
    assert calls[2][1:3] == (2, [0x0002, 0x0004])


def test_left_click_fails_if_windows_did_not_accept_both_events(monkeypatch):
    mouse = WindowsMouse()
    monkeypatch.setattr(mouse, "move_to", lambda x, y: (10, 20))
    monkeypatch.setattr("core.input.time.sleep", lambda _: None)

    class FakeUser32:
        @staticmethod
        def SendInput(count, inputs, size):
            return 1

    monkeypatch.setattr("core.input.user32", FakeUser32)
    with pytest.raises(MouseInputError, match="expected 2"):
        mouse.left_click(10, 20)
