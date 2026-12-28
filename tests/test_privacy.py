from pathlib import Path

import cv2
import numpy as np


def test_full_screenshot_fixtures_hide_bottom_left_uid():
    """Full game screenshots must not publish the player's bottom-left UID."""
    fixture_root = Path(__file__).parent / "fixtures"
    checked = 0
    for path in fixture_root.rglob("*"):
        if path.suffix.lower() not in {".png", ".jpg", ".jpeg", ".bmp", ".webp"}:
            continue
        image = cv2.imread(str(path))
        if image is None:
            continue
        height, width = image.shape[:2]
        if width < 1200 or height < 700 or width / height < 1.5:
            continue
        checked += 1
        mask_width = max(240, width // 8)
        mask_height = max(40, height // 24)
        uid_area = image[height - mask_height : height, 0:mask_width]
        assert np.mean(uid_area) < 1.0, (
            f"{path.name} contains an unmasked bottom-left UID area; "
            "black out this area before committing the screenshot"
        )
    assert checked >= 1
