"""Fixed-position desk-side offer recognition; unknown text fails closed."""
from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

import cv2
import numpy as np

from core.vision.hud import HUDDigitLibrary, _normalize_ink

TITLE_W, TITLE_H = 220, 36
MARKER_ROI = (480, 145, 650, 190)
MARKER_W, MARKER_H = MARKER_ROI[2] - MARKER_ROI[0], MARKER_ROI[3] - MARKER_ROI[1]
TITLE_Y = (292, 514)
TITLE_X_OFFSETS = (-360, 178)
OFFER_Y = ((280, 495), (508, 720))
OFFER_X_OFFSETS = ((-538, -12), (14, 540))
ACTION_X_OFFSETS = {4: (-410, -75), 5: (80, 410)}  # reroll | next round
ACTION_Y = (935, 1000)
HELD_X_OFFSET = (-680, -562)  # first held-informant ticket below the counter
HELD_Y = (250, 307)
HELD_Y_OPTIONS = (HELD_Y, (180, 237))  # desk-side | duel
HELD_Y_PITCH = 64
COUNT_Y_OPTIONS = ((215, 250), (125, 160))
HELD_W = HELD_X_OFFSET[1] - HELD_X_OFFSET[0]
HELD_H = HELD_Y[1] - HELD_Y[0]
HELD_ICON_BOX = (35, 4, 83, 53)  # ignore the shared ticket frame and selection tint
# 奸細 and 強盜 share effectively identical ticket art. Their selected tooltip
# title is the only reliable visual discriminator.
AMBIGUOUS_HELD_NAMES = frozenset({"奸細", "強盜"})
TOOLTIP_VALUE_NAMES = frozenset({
    "奸細", "強盜", "投機者", "博愛", "吞噬之冠", "蟄伏者",
})
HELD_TOOLTIP_X_OFFSETS = (-550, -270)
HELD_TOOLTIP_Y_OFFSETS = (20, 65)
HELD_CURRENT_X_OFFSETS = (-530, -340)
HELD_CURRENT_Y_OFFSETS = (140, 175)


def title_roi(canvas: np.ndarray, slot: int) -> tuple[int, int, int, int]:
    cx = canvas.shape[1] // 2
    row, col = divmod(slot, 2)
    x0 = cx + TITLE_X_OFFSETS[col]
    y0 = TITLE_Y[row]
    return x0, y0, x0 + TITLE_W, y0 + TITLE_H


def offer_box(canvas: np.ndarray, slot: int) -> tuple[int, int, int, int]:
    if not 0 <= slot < 4:
        raise ValueError("shop slot must be between 0 and 3")
    cx = canvas.shape[1] // 2
    row, col = divmod(slot, 2)
    dx0, dx1 = OFFER_X_OFFSETS[col]
    y0, y1 = OFFER_Y[row]
    return cx + dx0, y0, cx + dx1, y1


def shop_action_box(canvas: np.ndarray, index: int) -> tuple[int, int, int, int]:
    if 0 <= index < 4:
        return offer_box(canvas, index)
    if index not in ACTION_X_OFFSETS:
        raise ValueError("shop action index must be between 0 and 5")
    cx = canvas.shape[1] // 2
    dx0, dx1 = ACTION_X_OFFSETS[index]
    y0, y1 = ACTION_Y
    return cx + dx0, y0, cx + dx1, y1


def _ncc(a: np.ndarray, b: np.ndarray, shift: int = 2) -> float:
    if a.shape != b.shape or min(a.shape) <= 2 * shift:
        return 0.0
    padded = cv2.copyMakeBorder(a, shift, shift, shift, shift,
                                cv2.BORDER_CONSTANT, value=0)
    tpl = b[shift:-shift, shift:-shift]
    return float(cv2.matchTemplate(padded, tpl, cv2.TM_CCOEFF_NORMED).max())


class ShopLibrary:
    def __init__(self):
        self.titles: dict[str, list[np.ndarray]] = {}
        self.catalog_names: set[str] = set()
        self.marker: Optional[np.ndarray] = None
        self.held: dict[str, list[np.ndarray]] = {}

    def add_title(self, name: str, image: np.ndarray):
        if image.shape != (TITLE_H, TITLE_W):
            raise ValueError("wrong shop title template shape")
        self.titles.setdefault(name, []).append(image.astype(np.float32))

    def classify_title(self, image: np.ndarray, *, min_score=0.82,
                       min_margin=0.08) -> tuple[Optional[str], float, float]:
        scores = []
        for name, examples in self.titles.items():
            if examples:
                scores.append((max(_ncc(image, ex) for ex in examples), name))
        if not scores:
            return None, 0.0, 0.0
        scores.sort(reverse=True)
        best, second = scores[0][0], scores[1][0] if len(scores) > 1 else 0.0
        name = scores[0][1] if best >= min_score and best - second >= min_margin else None
        return name, best, best - second

    def is_shop_marker(self, canvas: np.ndarray) -> bool:
        if self.marker is None or canvas.ndim != 3:
            return False
        x0, y0, x1, y1 = MARKER_ROI
        if canvas.shape[0] < y1 or canvas.shape[1] < x1:
            return False
        crop = cv2.cvtColor(canvas[y0:y1, x0:x1], cv2.COLOR_BGR2GRAY)
        gray = crop.astype(np.float32) / 255.0
        return _ncc(gray, self.marker) >= 0.72

    def classify_held(self, canvas: np.ndarray, slot: int = 0) -> Optional[str]:
        if not self.held or canvas.ndim != 3 or not 0 <= slot < 5:
            return None
        cx = canvas.shape[1] // 2
        x0, x1 = cx + HELD_X_OFFSET[0], cx + HELD_X_OFFSET[1]
        if x0 < 0 or x1 > canvas.shape[1]:
            return None
        for base_y0, base_y1 in HELD_Y_OPTIONS:
            y0, y1 = (base_y0 + slot * HELD_Y_PITCH,
                      base_y1 + slot * HELD_Y_PITCH)
            if y1 > canvas.shape[0]:
                continue
            gray = cv2.cvtColor(canvas[y0:y1, x0:x1],
                                cv2.COLOR_BGR2GRAY).astype(np.float32) / 255.0
            ix0, iy0, ix1, iy1 = HELD_ICON_BOX
            gray = gray[iy0:iy1, ix0:ix1]
            scores = [(max(_ncc(gray, ex, shift=1) for ex in examples), name)
                      for name, examples in self.held.items() if examples]
            if not scores:
                continue
            scores.sort(reverse=True)
            best = scores[0][0]
            second = scores[1][0] if len(scores) > 1 else 0.0
            shared_pair = (scores[0][1] in AMBIGUOUS_HELD_NAMES
                           and len(scores) > 1
                           and scores[1][1] in AMBIGUOUS_HELD_NAMES)
            if best >= 0.90 and (best - second >= 0.08 or shared_pair):
                return scores[0][1]
        return None

    @classmethod
    def load(cls, root: Path) -> "ShopLibrary":
        root = Path(root)
        manifest = json.loads((root / "shop.json").read_text(encoding="utf-8"))
        lib = cls()
        catalog_path = root / "shop_catalog.json"
        if catalog_path.exists():
            catalog = json.loads(catalog_path.read_text(encoding="utf-8"))
            lib.catalog_names = {item["name"] for item in catalog.get("items", [])}
        marker_file = manifest.get("shop_marker")
        if marker_file:
            marker = cv2.imread(str(root / marker_file), cv2.IMREAD_GRAYSCALE)
            if marker is None or marker.shape != (MARKER_H, MARKER_W):
                raise ValueError("missing or invalid shop marker template")
            lib.marker = marker.astype(np.float32) / 255.0
        for name, files in manifest.get("shop_titles", {}).items():
            for filename in files:
                image = cv2.imread(str(root / filename), cv2.IMREAD_GRAYSCALE)
                if image is None:
                    raise ValueError(f"missing shop title template {filename}")
                lib.add_title(name, image.astype(np.float32) / 255.0)
        for name, files in manifest.get("shop_held", {}).items():
            for filename in files:
                image = cv2.imread(str(root / filename), cv2.IMREAD_GRAYSCALE)
                if image is None or image.shape != (HELD_H, HELD_W):
                    raise ValueError(f"missing or invalid held template {filename}")
                ix0, iy0, ix1, iy1 = HELD_ICON_BOX
                icon = image[iy0:iy1, ix0:ix1]
                lib.held.setdefault(name, []).append(icon.astype(np.float32) / 255.0)
        return lib


def _held_informant_names(canvas: np.ndarray, titles: ShopLibrary, used: int,
                          ocr=None, growth_values=None) -> tuple[str, ...]:
    names = []
    cx = canvas.shape[1] // 2
    for slot in range(min(used, 5)):
        name = titles.classify_held(canvas, slot)
        if name in AMBIGUOUS_HELD_NAMES:
            confirmed = None
            if ocr is not None:
                for base_y, _ in HELD_Y_OPTIONS:
                    dy0, dy1 = HELD_TOOLTIP_Y_OFFSETS
                    dx0, dx1 = HELD_TOOLTIP_X_OFFSETS
                    y0 = base_y + slot * HELD_Y_PITCH + dy0
                    y1 = base_y + slot * HELD_Y_PITCH + dy1
                    title = ocr.read(canvas[y0:y1, cx + dx0:cx + dx1])
                    if title in AMBIGUOUS_HELD_NAMES:
                        confirmed = title
                        if growth_values is not None:
                            dy0, dy1 = HELD_CURRENT_Y_OFFSETS
                            dx0, dx1 = HELD_CURRENT_X_OFFSETS
                            y0 = base_y + slot * HELD_Y_PITCH + dy0
                            y1 = base_y + slot * HELD_Y_PITCH + dy1
                            value = ocr.read_current(
                                canvas[y0:y1, cx + dx0:cx + dx1], title)
                            if value is not None:
                                growth_values[title] = value
                        break
            name = confirmed
        if (name in TOOLTIP_VALUE_NAMES and name not in AMBIGUOUS_HELD_NAMES
                and growth_values is not None and ocr is not None):
            for base_y, _ in HELD_Y_OPTIONS:
                dy0, dy1 = HELD_CURRENT_Y_OFFSETS
                dx0, dx1 = HELD_CURRENT_X_OFFSETS
                y0 = base_y + slot * HELD_Y_PITCH + dy0
                y1 = base_y + slot * HELD_Y_PITCH + dy1
                value = ocr.read_current(canvas[y0:y1, cx + dx0:cx + dx1], name)
                if value is not None:
                    growth_values[name] = value
                    break
        if name is not None:
            names.append(name)
    return tuple(names)


def _bright_ink(region: np.ndarray) -> Optional[np.ndarray]:
    gray = cv2.cvtColor(region, cv2.COLOR_BGR2GRAY).astype(np.float32)
    background = float(np.median(gray))
    high = float(np.percentile(gray, 99))
    if high - background < 45:
        return None
    return np.clip((gray - background) / (high - background), 0, 1)


def _read_digits(region: np.ndarray, lib: HUDDigitLibrary, *, x_min=0,
                 x_max=None, min_h=10, max_h=22) -> Optional[int]:
    ink = _bright_ink(region)
    if ink is None:
        return None
    x_max = region.shape[1] if x_max is None else min(x_max, region.shape[1])
    mask = np.uint8(ink > 0.18)
    count, _, stats, _ = cv2.connectedComponentsWithStats(mask, connectivity=8)
    digits = []
    for i in range(1, count):
        x, y, w, h, area = (int(v) for v in stats[i])
        if x < x_min or x + w > x_max or not min_h <= h <= max_h or w < 4 or area < 10:
            continue
        glyph = _normalize_ink(ink[max(0, y - 1):y + h + 1,
                                   max(0, x - 1):x + w + 1])
        if glyph is None:
            return None
        result = lib.classify(glyph)
        if result.best is None or result.score < 0.78 or result.margin < 0.04:
            return None
        digits.append((x, result.best))
    if not digits:
        return None
    return int("".join(str(d) for _, d in sorted(digits)))


def read_informant_inventory(canvas: np.ndarray, titles: ShopLibrary,
                             digits: HUDDigitLibrary, *, ocr=None, growth_values=None):
    """Read the held counter in either desk-side or duel position."""
    if canvas.ndim != 3:
        return None, None, ()
    cx = canvas.shape[1] // 2
    for y0, y1 in COUNT_Y_OPTIONS:
        region = canvas[y0:y1, cx - 680:cx - 580]
        used = _read_digits(region, digits, x_min=50, x_max=70)
        slots = _read_digits(region, digits, x_min=76, x_max=98)
        if used is not None and slots is not None:
            held_names = _held_informant_names(canvas, titles, used, ocr, growth_values)
            return used, slots, held_names
    return None, None, ()


@dataclass(frozen=True)
class ShopOffer:
    slot: int
    name: Optional[str]
    cost: Optional[int]


@dataclass(frozen=True)
class ShopReading:
    status: str                       # "ok" | "no_shop"
    offers: tuple[ShopOffer, ...]
    money: Optional[int]
    informants_used: Optional[int]
    informant_slots: Optional[int]
    reroll_cost: Optional[int]
    held_informants: tuple[str, ...] = ()

    @property
    def is_shop(self):
        return self.status == "ok"


def read_shop(canvas: np.ndarray, titles: ShopLibrary, digits: HUDDigitLibrary,
              *, min_score=0.82, min_margin=0.08, ocr=None,
              growth_values=None) -> ShopReading:
    if canvas.ndim != 3 or canvas.shape[0] < 720:
        return ShopReading("no_shop", (), None, None, None, None)
    names = []
    title_crops = []
    for slot in range(4):
        x0, y0, x1, y1 = title_roi(canvas, slot)
        if x0 < 0 or x1 > canvas.shape[1]:
            return ShopReading("no_shop", (), None, None, None, None)
        crop = canvas[y0:y1, x0:x1]
        title_crops.append(crop)
        gray = cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY).astype(np.float32) / 255.0
        name, _, _ = titles.classify_title(gray, min_score=min_score,
                                           min_margin=min_margin)
        names.append(name)
    marker_found = titles.is_shop_marker(canvas)
    if not any(names) and not marker_found:
        return ShopReading("no_shop", (), None, None, None, None)
    if ocr is not None:
        for slot, name in enumerate(names):
            if name is None:
                names[slot] = ocr.read(title_crops[slot])

    cx = canvas.shape[1] // 2
    money = _read_digits(canvas[45:90, 340:420], digits)
    count_region = canvas[215:250, cx - 680:cx - 580]
    used = _read_digits(count_region, digits, x_min=50, x_max=70)
    slots = _read_digits(count_region, digits, x_min=76, x_max=98)
    reroll_cost = _read_digits(canvas[940:990, cx - 360:cx - 280], digits,
                               min_h=10, max_h=22)
    held_informants = _held_informant_names(canvas, titles, used or 0, ocr,
                                            growth_values)
    offers = []
    for slot, name in enumerate(names):
        cost = None
        if name is not None:
            x0, y0, x1, y1 = offer_box(canvas, slot)
            offer = canvas[y0:y1, x0:x1]
            h, w = offer.shape[:2]
            price = offer[int(h * .78):h, int(w * .70):int(w * .93)]
            cost = _read_digits(price, digits, x_min=20, x_max=60,
                                min_h=12, max_h=18)
        offers.append(ShopOffer(slot, name, cost))
    return ShopReading("ok", tuple(offers), money, used, slots, reroll_cost,
                       held_informants)

