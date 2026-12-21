import ctypes
import sys

import pytest

from app.overlay import TutorialOverlay
from app.tutorial import TutorialState


@pytest.mark.skipif(sys.platform != "win32", reason="Windows extended window style")
def test_overlay_style_and_static_rendering():
    overlay = TutorialOverlay()
    try:
        style = ctypes.windll.user32.GetWindowLongW(overlay.root.winfo_id(), -20)
        assert style & 0x00000020  # WS_EX_TRANSPARENT: mouse input passes through.
        assert style & 0x08000000  # WS_EX_NOACTIVATE: card clicks keep the game foreground.
        assert not style & 0x00080000  # Explicit LAYERED hid the transparent Tk layer.

        offscreen = (100, 100, 500, 500)
        overlay.render(TutorialState(True, "unchanged"), offscreen, {})
        first_items = overlay.canvas.find_all()
        overlay.render(TutorialState(True, "unchanged"), offscreen, {})
        assert overlay.canvas.find_all() == first_items
        long_text = "建議棄牌：第 1、2、3、4、7 張\n牌面：A、Q、8、7、4\n保留 一對"
        overlay.render(TutorialState(True, long_text), (100, 100, 500, 500), {})
        assert overlay.canvas.find_all() != first_items
        text_bounds = overlay.canvas.bbox(overlay.canvas.find_all()[1])
        panel_x, panel_y = 500 - 424, int(500 * 0.30)
        assert text_bounds[0] >= panel_x and text_bounds[1] >= panel_y
        assert text_bounds[2] <= panel_x + 396 and text_bounds[3] <= panel_y + 146
    finally:
        overlay.close()
