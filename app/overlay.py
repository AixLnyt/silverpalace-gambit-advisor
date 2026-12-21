"""Transparent, click-through Tk overlay. It never sends input to the game."""
from __future__ import annotations

import sys


class TutorialOverlay:
    COLORS = {"play": "#35d07f", "discard": "#ff5f6b", "keep": "#f4c95d"}
    TRANSPARENT = "#010101"

    def __init__(self):
        import tkinter as tk

        self.root = tk.Tk()
        self.root.overrideredirect(True)
        self.root.attributes("-topmost", True)
        self.root.configure(bg=self.TRANSPARENT)
        self.canvas = tk.Canvas(self.root, bg=self.TRANSPARENT, highlightthickness=0,
                                borderwidth=0)
        self.canvas.pack(fill="both", expand=True)
        self.geometry = None
        self.render_signature = None
        self.root.update_idletasks()
        self._click_through()
        self.root.attributes("-transparentcolor", self.TRANSPARENT)

    def _click_through(self):
        if sys.platform != "win32":
            return
        import ctypes

        user32 = ctypes.windll.user32
        hwnd = self.root.winfo_id()
        style = user32.GetWindowLongW(hwnd, -20)
        # Mouse transparency + no activation; explicit WS_EX_LAYERED hid Tk's color key.
        user32.SetWindowLongW(hwnd, -20, style | 0x00000020 | 0x08000000)

    def render(self, state, client_rect, boxes: dict):
        box_signature = tuple(sorted(boxes.items())) if state.visible else ()
        signature = (state, tuple(client_rect), box_signature)
        if signature == self.render_signature:
            return
        self.render_signature = signature
        if not state.visible:
            self.root.withdraw()
            self.root.update()
            return
        x, y, w, h = client_rect
        geometry = (w, h, x, y)
        if geometry != self.geometry:
            self.root.geometry(f"{w}x{h}+{x}+{y}")
            self.geometry = geometry
        self.root.deiconify()
        self.root.attributes("-topmost", True)
        self.canvas.delete("all")
        panel_x, panel_y = max(14, w - 424), max(14, int(h * 0.30))
        self.canvas.create_rectangle(panel_x, panel_y, panel_x + 396, panel_y + 146,
                                     fill="#101820", outline="#d8dee9", width=2)
        self.canvas.create_text(panel_x + 14, panel_y + 14, anchor="nw", text=state.text,
                                fill="#ffffff", width=350,
                                font=("Microsoft JhengHei UI", 14, "bold"))
        for highlight in state.highlights:
            box = boxes.get(highlight.index)
            if box is None:
                continue
            sx0, sy0, sx1, sy1 = box
            x0, y0, x1, y1 = sx0 - x, sy0 - y, sx1 - x, sy1 - y
            color = self.COLORS[highlight.role]
            self.canvas.create_rectangle(x0, y0, x1, y1, outline=color, width=5)
            self.canvas.create_rectangle(x0, max(0, y0 - 32), x0 + 72, y0,
                                         fill=color, outline=color)
            self.canvas.create_text(x0 + 6, max(0, y0 - 30), anchor="nw",
                                    text=highlight.label, fill="#101820",
                                    font=("Microsoft JhengHei UI", 13, "bold"))
        self.root.update()

    def close(self):
        if self.root is not None:
            self.root.destroy()
            self.root = None
