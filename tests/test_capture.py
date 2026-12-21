import numpy as np
import pytest

from core import capture
from core.capture import (AllBackendsBlack, BackendError, CaptureChain, DxcamBackend,
                          Frame, ImageSequenceBackend, MssBackend, WgcBackend,
                          is_black)

BLACK = np.zeros((108, 192, 3), np.uint8)
LIT = np.full((108, 192, 3), 90, np.uint8)


class Fake:
    def __init__(self, name, script):
        self.name, self.script, self.opened, self.closed, self.calls = name, list(script), 0, 0, 0

    def open(self):
        self.opened += 1

    def close(self):
        self.closed += 1

    def grab(self):
        self.calls += 1
        item = self.script.pop(0) if len(self.script) > 1 else self.script[0]
        if isinstance(item, Exception):
            raise item
        return None if item is None else Frame(item.copy())


def chain(*backends, **kw):
    return CaptureChain(backends, sleep=lambda s: None, **kw)


def test_is_black_cases():
    assert is_black(BLACK)
    assert is_black(np.full((1080, 1920, 3), 3, np.uint8))
    hot = np.zeros((1080, 1920, 3), np.uint8)
    hot.reshape(-1, 3)[:10] = 255
    assert is_black(hot)                              # 少量熱點像素仍算黑
    blk = np.zeros((1080, 1920, 3), np.uint8)
    blk[100:110, 100:110] = 255
    assert not is_black(blk)


def test_frame_validates_format():
    with pytest.raises(ValueError):
        Frame(np.zeros((10, 10), np.uint8))
    with pytest.raises(ValueError):
        Frame(np.zeros((10, 10, 4), np.uint8))


def test_healthy_backend_is_sticky_and_opened_once():
    a, b = Fake("a", [LIT]), Fake("b", [LIT])
    c = chain(a, b)
    for _ in range(3):
        assert c.grab().backend == "a"
    assert a.opened == 1 and b.opened == 0 and not c.events


def test_black_run_switches_backend_and_logs():
    a, b = Fake("a", [BLACK]), Fake("b", [LIT])
    c = chain(a, b, black_frames_to_switch=3)
    f = c.grab()
    assert f.backend == "b" and a.calls == 3 and a.closed == 1
    assert [e.kind for e in c.events] == ["switch"] and "black" in c.events[0].detail
    assert c.grab().backend == "b" and a.calls == 3        # 沿用成功的後端


def test_short_black_run_does_not_switch():
    a = Fake("a", [BLACK, BLACK, LIT])
    c = chain(a, Fake("b", [LIT]), black_frames_to_switch=3)
    assert c.grab().backend == "a" and not c.events


def test_all_black_raises_with_last_frame():
    c = chain(Fake("a", [BLACK]), Fake("b", [BLACK]), black_frames_to_switch=2)
    with pytest.raises(AllBackendsBlack) as e:
        c.grab()
    assert e.value.frame is not None and len(e.value.events) == 2


def test_backend_error_switches_immediately():
    a, b = Fake("a", [BackendError("boom")]), Fake("b", [LIT])
    c = chain(a, b)
    assert c.grab().backend == "b"
    assert "error: boom" in c.events[0].detail


def test_stall_switches_after_timeout():
    t = [0.0]

    def clock():
        return t[0]

    def sleep(s):
        t[0] += s

    a, b = Fake("a", [None]), Fake("b", [LIT])
    c = CaptureChain([a, b], clock=clock, sleep=sleep, stall_timeout=0.5, poll_interval=0.1)
    assert c.grab().backend == "b" and "stall" in c.events[0].detail


def test_all_failing_raises_backend_error():
    c = chain(Fake("a", [BackendError("x")]), Fake("b", [BackendError("y")]))
    with pytest.raises(BackendError, match="all backends failed"):
        c.grab()


def test_chain_requires_backends():
    with pytest.raises(ValueError):
        CaptureChain([])


def test_image_sequence_backend_order_paths_and_exhaustion(tmp_path):
    import cv2
    p = tmp_path / "a.png"
    cv2.imwrite(str(p), LIT)
    be = ImageSequenceBackend([BLACK, p], screen_origin=(5, 6))
    be.open()
    f1, f2 = be.grab(), be.grab()
    assert f1.screen_origin == (5, 6) and is_black(f1.image) and not is_black(f2.image)
    assert be.grab() is None
    with pytest.raises(BackendError):
        ImageSequenceBackend([tmp_path / "missing.png"]).grab()


@pytest.mark.skipif(capture.IS_WINDOWS, reason="Windows-only 後端在 Windows 上會真的初始化")
@pytest.mark.parametrize("make", [MssBackend, DxcamBackend,
                                  lambda: WgcBackend(monitor_index=1)])
def test_windows_backends_fail_loudly_elsewhere(make):
    with pytest.raises(BackendError, match="Windows-only"):
        make().open()


def test_wgc_requires_exactly_one_target():
    with pytest.raises(ValueError):
        WgcBackend()
    with pytest.raises(ValueError):
        WgcBackend(window_name="x", monitor_index=1)


def test_winapi_is_import_safe_and_guarded():
    from core import winapi
    if not winapi.IS_WINDOWS:
        with pytest.raises(RuntimeError):
            winapi.find_windows("x")
