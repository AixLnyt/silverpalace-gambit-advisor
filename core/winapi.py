"""Windows 幾何查詢（ctypes）。**尚未在實機驗證**。非 Windows 可安全匯入；呼叫即丟 RuntimeError。
所有回傳矩形皆為 (x, y, w, h) 的虛擬桌面實體像素。"""
from __future__ import annotations

import sys
from dataclasses import dataclass
from typing import Optional

IS_WINDOWS = sys.platform == "win32"

if IS_WINDOWS:
    import ctypes
    from ctypes import wintypes as wt

    user32 = ctypes.WinDLL("user32", use_last_error=True)
    dwmapi = ctypes.WinDLL("dwmapi", use_last_error=True)
    WNDENUMPROC = ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)

    class MONITORINFO(ctypes.Structure):
        _fields_ = [("cbSize", wt.DWORD), ("rcMonitor", wt.RECT),
                    ("rcWork", wt.RECT), ("dwFlags", wt.DWORD)]

    user32.SetProcessDpiAwarenessContext.argtypes = [ctypes.c_void_p]
    user32.SetProcessDpiAwarenessContext.restype = wt.BOOL
    user32.EnumWindows.argtypes = [WNDENUMPROC, wt.LPARAM]
    user32.IsWindowVisible.argtypes = [wt.HWND]
    user32.GetWindowTextLengthW.argtypes = [wt.HWND]
    user32.GetWindowTextW.argtypes = [wt.HWND, wt.LPWSTR, ctypes.c_int]
    user32.GetClientRect.argtypes = [wt.HWND, ctypes.POINTER(wt.RECT)]
    user32.ClientToScreen.argtypes = [wt.HWND, ctypes.POINTER(wt.POINT)]
    user32.GetForegroundWindow.restype = wt.HWND
    user32.MonitorFromWindow.argtypes = [wt.HWND, wt.DWORD]
    user32.MonitorFromWindow.restype = wt.HMONITOR
    user32.GetMonitorInfoW.argtypes = [wt.HMONITOR, ctypes.POINTER(MONITORINFO)]
    user32.GetSystemMetrics.argtypes = [ctypes.c_int]
    dwmapi.DwmGetWindowAttribute.argtypes = [wt.HWND, wt.DWORD, ctypes.c_void_p, wt.DWORD]


def _require():
    if not IS_WINDOWS:
        raise RuntimeError("winapi is Windows-only")


def enable_dpi_awareness() -> bool:
    """PER_MONITOR_AWARE_V2。已設定過時回 False（不代表失敗）。須在建立任何視窗／擷取前呼叫。"""
    _require()
    return bool(user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4)))


def find_windows(title_substr: str) -> list:
    _require()
    out = []

    @WNDENUMPROC
    def cb(hwnd, _lparam):
        if user32.IsWindowVisible(hwnd):
            n = user32.GetWindowTextLengthW(hwnd)
            if n:
                buf = ctypes.create_unicode_buffer(n + 1)
                user32.GetWindowTextW(hwnd, buf, n + 1)
                if title_substr.lower() in buf.value.lower():
                    out.append((int(hwnd), buf.value))
        return True

    user32.EnumWindows(cb, 0)
    return out


def foreground_hwnd() -> int:
    _require()
    return int(user32.GetForegroundWindow() or 0)


def client_rect_screen(hwnd: int) -> tuple:
    _require()
    r, p = wt.RECT(), wt.POINT(0, 0)
    if not user32.GetClientRect(hwnd, ctypes.byref(r)) or not user32.ClientToScreen(hwnd, ctypes.byref(p)):
        raise OSError(ctypes.get_last_error(), "GetClientRect/ClientToScreen failed")
    return (p.x, p.y, r.right - r.left, r.bottom - r.top)


def window_frame_screen(hwnd: int) -> tuple:
    """DWMWA_EXTENDED_FRAME_BOUNDS：不含陰影的實際視窗範圍（WGC 視窗擷取的 frame 原點參考）。"""
    _require()
    r = wt.RECT()
    hr = dwmapi.DwmGetWindowAttribute(hwnd, 9, ctypes.byref(r), ctypes.sizeof(r))
    if hr != 0:
        raise OSError(hr, "DwmGetWindowAttribute failed")
    return (r.left, r.top, r.right - r.left, r.bottom - r.top)


def monitor_rect_of_window(hwnd: int) -> tuple:
    _require()
    hm = user32.MonitorFromWindow(hwnd, 2)          # MONITOR_DEFAULTTONEAREST
    mi = MONITORINFO()
    mi.cbSize = ctypes.sizeof(MONITORINFO)
    if not user32.GetMonitorInfoW(hm, ctypes.byref(mi)):
        raise OSError(ctypes.get_last_error(), "GetMonitorInfoW failed")
    m = mi.rcMonitor
    return (m.left, m.top, m.right - m.left, m.bottom - m.top)


def virtual_desktop_rect() -> tuple:
    _require()
    g = user32.GetSystemMetrics
    return (g(76), g(77), g(78), g(79))             # SM_X/Y/CX/CYVIRTUALSCREEN


@dataclass(frozen=True)
class WindowGeometry:
    hwnd: int
    frame: tuple
    client: tuple
    monitor: tuple
    virtual_desktop: tuple

    @property
    def fullscreen_like(self) -> bool:
        return all(abs(a - b) <= 1 for a, b in zip(self.client, self.monitor))


def query(hwnd: int) -> WindowGeometry:
    return WindowGeometry(hwnd, window_frame_screen(hwnd), client_rect_screen(hwnd),
                          monitor_rect_of_window(hwnd), virtual_desktop_rect())
