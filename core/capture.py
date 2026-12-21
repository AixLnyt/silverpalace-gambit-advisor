"""擷取後端與自動切換。P0 最小只讀鏈：不送任何輸入、不碰遊戲狀態。

可在任何平台測試：Frame、is_black、CaptureChain、ImageSequenceBackend。
Windows 後端（WGC／DXGI／GDI）採延遲匯入，**尚未在實機驗證**，且第三方套件的
API 是依記憶撰寫，版本不符時會以 BackendError 明確失敗，而不是靜默出錯。
"""
from __future__ import annotations

import logging
import sys
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Optional, Protocol, Sequence

import numpy as np

log = logging.getLogger("capture")
IS_WINDOWS = sys.platform == "win32"


class BackendError(RuntimeError):
    pass


class AllBackendsBlack(RuntimeError):
    """所有後端都連續回黑畫面。frame 為最後一張黑畫面；亦可能只是遊戲真的全黑（載入中）。"""

    def __init__(self, msg, frame=None, events=()):
        super().__init__(msg)
        self.frame = frame
        self.events = list(events)


@dataclass
class Frame:
    image: np.ndarray                       # HxWx3 uint8, BGR
    screen_origin: tuple = (0, 0)           # frame (0,0) 的虛擬桌面實體像素座標
    backend: str = ""
    ts: float = field(default_factory=time.monotonic)

    def __post_init__(self):
        im = self.image
        if im.ndim != 3 or im.shape[2] != 3 or im.dtype != np.uint8:
            raise ValueError("Frame.image must be HxWx3 uint8 (BGR)")

    @property
    def size(self):
        h, w = self.image.shape[:2]
        return (w, h)


def is_black(img: np.ndarray, peak_thr: int = 16, min_pixels: int = 16) -> bool:
    """整片黑：亮度超過門檻的像素數低於 max(min_pixels, 總數×1e-5)。容許少量熱點像素。"""
    peak = img.max(axis=2)
    return int(np.count_nonzero(peak > peak_thr)) < max(min_pixels, int(peak.size * 1e-5))


class CaptureBackend(Protocol):
    name: str

    def open(self) -> None: ...
    def grab(self) -> Optional[Frame]: ...      # 無新幀回 None；失敗丟 BackendError
    def close(self) -> None: ...


@dataclass(frozen=True)
class Event:
    ts: float
    kind: str
    backend: str
    detail: str = ""


class CaptureChain:
    """依序嘗試後端；連續黑畫面、停滯或錯誤時切換並記錄。成功的後端會一直沿用。"""

    def __init__(self, backends: Sequence[CaptureBackend], *,
                 black_frames_to_switch: int = 3, stall_timeout: float = 1.0,
                 poll_interval: float = 0.02,
                 clock: Callable[[], float] = time.monotonic,
                 sleep: Callable[[float], None] = time.sleep):
        if not backends:
            raise ValueError("need at least one backend")
        self.backends = list(backends)
        self.index = 0
        self.events: list[Event] = []
        self.black_frames_to_switch = black_frames_to_switch
        self.stall_timeout = stall_timeout
        self.poll_interval = poll_interval
        self._clock, self._sleep = clock, sleep
        self._opened: set[int] = set()

    @property
    def current(self) -> CaptureBackend:
        return self.backends[self.index]

    def _event(self, kind: str, detail: str = "", backend: str = ""):
        ev = Event(self._clock(), kind, backend or self.current.name, detail)
        self.events.append(ev)
        log.warning("capture %s [%s] %s", kind, ev.backend, detail)

    def _ensure_open(self):
        if self.index not in self._opened:
            self.current.open()
            self._opened.add(self.index)

    def _switch(self, reason: str):
        old = self.current
        try:
            old.close()
        except Exception as e:                   # noqa: BLE001
            log.warning("close failed on %s: %s", old.name, e)
        self._opened.discard(self.index)
        self.index = (self.index + 1) % len(self.backends)
        self._event("switch", f"from {old.name}: {reason}", backend=old.name)

    def _try_current(self):
        """(frame, None)=成功；(黑畫面, 'black')；(None, 原因)=停滯。錯誤以 BackendError 外拋。"""
        b = self.current
        deadline = self._clock() + self.stall_timeout
        black_run, last_black = 0, None
        while True:
            f = b.grab()
            if f is None:
                if self._clock() >= deadline:
                    return None, f"stall: no frame within {self.stall_timeout}s"
                self._sleep(self.poll_interval)
                continue
            deadline = self._clock() + self.stall_timeout
            if not f.backend:
                f.backend = b.name
            if is_black(f.image):
                black_run += 1
                last_black = f
                if black_run >= self.black_frames_to_switch:
                    return last_black, "black"
                self._sleep(self.poll_interval)
                continue
            return f, None

    def grab(self) -> Frame:
        last_black = None
        for _ in range(len(self.backends)):
            try:
                self._ensure_open()
                frame, reason = self._try_current()
            except BackendError as e:
                frame, reason = None, f"error: {e}"
            if reason is None:
                return frame
            if reason == "black":
                last_black = frame
            self._switch(reason)
        if last_black is not None:
            raise AllBackendsBlack("all backends returned black frames",
                                   last_black, self.events)
        raise BackendError("all backends failed: "
                           + "; ".join(e.detail for e in self.events[-len(self.backends):]))

    def close(self):
        for i in sorted(self._opened):
            try:
                self.backends[i].close()
            except Exception as e:               # noqa: BLE001
                log.warning("close failed: %s", e)
        self._opened.clear()


# ------------------------------------------------------------ 離線後端
class ImageSequenceBackend:
    """離線重播／測試用。items 可為 ndarray 或圖檔路徑。"""
    name = "sequence"

    def __init__(self, items, *, screen_origin=(0, 0), loop=False):
        self._items, self._origin, self._loop = list(items), screen_origin, loop
        self._i = 0

    def open(self):
        self._i = 0

    def grab(self):
        if self._i >= len(self._items):
            if not self._loop or not self._items:
                return None
            self._i = 0
        it = self._items[self._i]
        self._i += 1
        if isinstance(it, (str, Path)):
            import cv2
            img = cv2.imread(str(it), cv2.IMREAD_COLOR)
            if img is None:
                raise BackendError(f"cannot read image {it}")
        else:
            img = it
        return Frame(img, self._origin, self.name)

    def close(self):
        pass


# ------------------------------------------------------------ Windows 後端（未實機驗證）
def _need_windows(name):
    if not IS_WINDOWS:
        raise BackendError(f"{name} backend is Windows-only")


class MssBackend:
    """GDI 螢幕 BitBlt（mss）。擷取的是已合成的螢幕像素：獨佔全螢幕時預期為黑。UNTESTED"""
    name = "mss-gdi"

    def __init__(self, region_provider: Optional[Callable[[], dict]] = None, monitor: int = 1):
        self._provider, self._monitor, self._sct = region_provider, monitor, None

    def open(self):
        _need_windows(self.name)
        try:
            import mss
        except ImportError as e:
            raise BackendError(f"mss not installed: {e}") from e
        self._sct = mss.mss()

    def grab(self):
        try:
            region = self._provider() if self._provider else self._sct.monitors[self._monitor]
            shot = self._sct.grab(region)
            img = np.ascontiguousarray(np.asarray(shot)[:, :, :3])   # BGRA → BGR
        except Exception as e:                                         # noqa: BLE001
            raise BackendError(f"mss grab failed: {e}") from e
        return Frame(img, (region["left"], region["top"]), self.name)

    def close(self):
        if self._sct:
            self._sct.close()
            self._sct = None


class DxcamBackend:
    """DXGI Desktop Duplication（dxcam），整個輸出。UNTESTED"""
    name = "dxgi-dxcam"

    def __init__(self, output_idx: int = 0,
                 output_origin_provider: Optional[Callable[[], tuple]] = None):
        self._idx, self._origin, self._cam = output_idx, output_origin_provider, None

    def open(self):
        _need_windows(self.name)
        try:
            import dxcam
            self._cam = dxcam.create(output_idx=self._idx, output_color="BGR")
        except Exception as e:                                         # noqa: BLE001
            raise BackendError(f"dxcam init failed: {e}") from e

    def grab(self):
        try:
            img = self._cam.grab()
        except Exception as e:                                         # noqa: BLE001
            raise BackendError(f"dxcam grab failed: {e}") from e
        if img is None:
            return None
        origin = self._origin() if self._origin else (0, 0)
        return Frame(np.ascontiguousarray(img), tuple(origin), self.name)

    def close(self):
        if self._cam is not None:
            try:
                self._cam.release()
            finally:
                self._cam = None


class WgcBackend:
    """Windows Graphics Capture（windows-capture 套件，callback 轉最新幀）。UNTESTED

    此套件 API 依記憶撰寫（WindowsCapture、@event on_frame_arrived、start_free_threaded）；
    版本不符會得到明確的 BackendError。window_name 與 monitor_index 擇一。"""
    name = "wgc"

    def __init__(self, *, window_name: Optional[str] = None,
                 monitor_index: Optional[int] = None,
                 origin_provider: Optional[Callable[[], tuple]] = None):
        if (window_name is None) == (monitor_index is None):
            raise ValueError("give exactly one of window_name / monitor_index")
        self._win, self._mon, self._origin = window_name, monitor_index, origin_provider
        self._lock = threading.Lock()
        self._latest, self._seq, self._last, self._control = None, 0, 0, None
        self._closed = False

    def open(self):
        _need_windows(self.name)
        try:
            from windows_capture import WindowsCapture
            cap = WindowsCapture(cursor_capture=False, draw_border=False,
                                 monitor_index=self._mon, window_name=self._win)

            @cap.event
            def on_frame_arrived(frame, control):                     # noqa: ANN001
                buf = np.ascontiguousarray(frame.frame_buffer[:, :, :3]).copy()
                with self._lock:
                    self._latest, self._seq = buf, self._seq + 1

            @cap.event
            def on_closed():
                self._closed = True

            self._control = cap.start_free_threaded()
        except Exception as e:                                         # noqa: BLE001
            raise BackendError(f"windows-capture init failed (API mismatch?): {e}") from e

    def grab(self):
        if self._closed:
            raise BackendError("capture session closed by the OS")
        with self._lock:
            if self._seq == self._last or self._latest is None:
                return None
            self._last, img = self._seq, self._latest
        origin = self._origin() if self._origin else (0, 0)
        return Frame(img, tuple(origin), self.name)

    def close(self):
        if self._control is not None:
            try:
                self._control.stop()
            finally:
                self._control = None
