"""Minimal Windows mouse input for supervised, single-action probes.

No clicking loop, keyboard hook, timing randomization or background-message input lives
here. The caller is responsible for foreground, content and target validation.
"""
from __future__ import annotations

import sys
import time

IS_WINDOWS = sys.platform == "win32"

if IS_WINDOWS:
    import ctypes
    from ctypes import wintypes as wt

    user32 = ctypes.WinDLL("user32", use_last_error=True)
    user32.SetCursorPos.argtypes = (ctypes.c_int, ctypes.c_int)
    user32.SetCursorPos.restype = wt.BOOL

    class MOUSEINPUT(ctypes.Structure):
        _fields_ = (("dx", wt.LONG), ("dy", wt.LONG),
                    ("mouseData", wt.DWORD), ("dwFlags", wt.DWORD),
                    ("time", wt.DWORD), ("dwExtraInfo", ctypes.POINTER(wt.ULONG)))

    class INPUT(ctypes.Structure):
        _fields_ = (("type", wt.DWORD), ("mi", MOUSEINPUT))

    user32.SendInput.argtypes = (wt.UINT, ctypes.POINTER(INPUT), ctypes.c_int)
    user32.SendInput.restype = wt.UINT


class MouseInputError(RuntimeError):
    pass


class WindowsMouse:
    """Real cursor movement and a left click through Windows input APIs."""

    def move_to(self, x: float, y: float) -> tuple[int, int]:
        if not IS_WINDOWS:
            raise MouseInputError("mouse input requires Windows")
        px, py = round(x), round(y)
        if not user32.SetCursorPos(px, py):
            raise ctypes.WinError(ctypes.get_last_error())
        return px, py

    def left_click(self, x: float, y: float) -> tuple[int, int]:
        px, py = self.move_to(x, y)
        inputs = (INPUT * 2)(
            INPUT(type=0, mi=MOUSEINPUT(dx=0, dy=0, mouseData=0, dwFlags=0x0002,
                                        time=0, dwExtraInfo=None)),
            INPUT(type=0, mi=MOUSEINPUT(dx=0, dy=0, mouseData=0, dwFlags=0x0004,
                                        time=0, dwExtraInfo=None)),
        )
        time.sleep(0.03)
        sent = user32.SendInput(2, inputs, ctypes.sizeof(INPUT))
        if sent != 2:
            raise MouseInputError(f"SendInput returned {sent}, expected 2")
        return px, py
