"""Build desk-side offer-name templates from the preserved live fixture."""
import json
from pathlib import Path

import cv2

from core.capture import Frame
from core.normalize import Normalizer
from core.vision.shop import (HELD_H, HELD_W, HELD_X_OFFSET, HELD_Y,
                              HELD_Y_OPTIONS, MARKER_H, MARKER_ROI, MARKER_W,
                              TITLE_H, TITLE_W,
                              title_roi)

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT / "tests" / "fixtures" / "vision" / "shop_first.jpg"
LANG = ROOT / "lang" / "zh-Hant"
NAMES = ("二進之冠", "奇巧之冠", "五月拉格", "溢流")


def main():
    image = cv2.imread(str(FIXTURE), cv2.IMREAD_COLOR)
    if image is None:
        raise RuntimeError(f"cannot read {FIXTURE}")
    canvas = Normalizer().observe(Frame(image)).canvas
    directory = LANG / "shop"
    directory.mkdir(parents=True, exist_ok=True)
    manifest_path = LANG / "shop.json"
    manifest = {"shop_titles": {}, "shop_marker": "shop/marker.png"}
    x0, y0, x1, y1 = MARKER_ROI
    marker = cv2.cvtColor(canvas[y0:y1, x0:x1], cv2.COLOR_BGR2GRAY)
    if marker.shape != (MARKER_H, MARKER_W):
        raise RuntimeError("unexpected shop marker shape")
    cv2.imwrite(str(LANG / manifest["shop_marker"]), marker)
    for slot, name in enumerate(NAMES):
        x0, y0, x1, y1 = title_roi(canvas, slot)
        crop = cv2.cvtColor(canvas[y0:y1, x0:x1], cv2.COLOR_BGR2GRAY)
        if crop.shape != (TITLE_H, TITLE_W):
            raise RuntimeError("unexpected shop title shape")
        relative = Path("shop") / f"title_{slot}.png"
        cv2.imwrite(str(LANG / relative), crop)
        manifest["shop_titles"][name] = [relative.as_posix()]
    manifest["shop_held"] = {}
    held_fixture = ROOT / "tests" / "fixtures" / "vision" / "shop_held_crown.jpg"
    if held_fixture.exists():
        held_canvas = Normalizer().observe(
            Frame(cv2.imread(str(held_fixture), cv2.IMREAD_COLOR))).canvas
        cx = held_canvas.shape[1] // 2
        x0, x1 = cx + HELD_X_OFFSET[0], cx + HELD_X_OFFSET[1]
        y0, y1 = HELD_Y
        held = cv2.cvtColor(held_canvas[y0:y1, x0:x1], cv2.COLOR_BGR2GRAY)
        if held.shape != (HELD_H, HELD_W):
            raise RuntimeError("unexpected held-informant template shape")
        relative = Path("shop") / "held_even_steven.png"
        cv2.imwrite(str(LANG / relative), held)
        manifest["shop_held"]["偶合之冠"] = [relative.as_posix()]
    duel_fixture = ROOT / "tests" / "fixtures" / "vision" / "held_informant_round.jpg"
    if duel_fixture.exists() and "偶合之冠" in manifest["shop_held"]:
        duel_canvas = Normalizer().observe(
            Frame(cv2.imread(str(duel_fixture), cv2.IMREAD_COLOR))).canvas
        cx = duel_canvas.shape[1] // 2
        x0, x1 = cx + HELD_X_OFFSET[0], cx + HELD_X_OFFSET[1]
        y0, y1 = HELD_Y_OPTIONS[1]
        held = cv2.cvtColor(duel_canvas[y0:y1, x0:x1], cv2.COLOR_BGR2GRAY)
        if held.shape != (HELD_H, HELD_W):
            raise RuntimeError("unexpected duel held-informant template shape")
        relative = Path("shop") / "held_even_steven_duel.png"
        cv2.imwrite(str(LANG / relative), held)
        manifest["shop_held"]["偶合之冠"].append(relative.as_posix())
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
                             encoding="utf-8")
    print(f"wrote {len(NAMES)} shop title templates -> {directory}")


if __name__ == "__main__":
    main()
