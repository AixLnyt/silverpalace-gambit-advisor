"""Optional Tesseract fallback constrained to the reviewed shop catalog."""
from __future__ import annotations

import hashlib
import re
import shutil
import subprocess

import cv2
import numpy as np


def edit_distance(a: str, b: str) -> int:
    previous = list(range(len(b) + 1))
    for i, char_a in enumerate(a, 1):
        current = [i]
        for j, char_b in enumerate(b, 1):
            current.append(min(current[-1] + 1, previous[j] + 1,
                               previous[j - 1] + (char_a != char_b)))
        previous = current
    return previous[-1]


def match_shop_title(text: str, names: set[str]) -> str | None:
    cleaned = re.sub(r"\s+", "", text)
    if cleaned in names:
        return cleaned
    if len(cleaned) < 2:
        return None
    ranked = sorted((edit_distance(cleaned, name), name) for name in names)
    if not ranked or ranked[0][0] > 1:
        return None
    if len(ranked) > 1 and ranked[1][0] == ranked[0][0]:
        return None
    return ranked[0][1]


class ShopTitleOCR:
    """Read only unknown shop titles; results are cached by exact crop pixels."""

    def __init__(self, names: set[str], executable: str | None = None):
        self.names = frozenset(names)
        self.executable = executable or shutil.which("tesseract")
        self.cache = {}

    @property
    def available(self):
        return bool(self.executable and self.names)

    def read(self, image: np.ndarray) -> str | None:
        if not self.available or image.size == 0:
            return None
        key = hashlib.blake2b(image.tobytes(), digest_size=16).digest()
        if key in self.cache:
            return self.cache[key]
        ok, encoded = cv2.imencode(".png", image)
        result = None
        if ok:
            # PSM 7 handles full offer names, but can merge strokes in short names.
            # Retry an unmatched/ambiguous result as a single word (PSM 8) rather
            # than accepting one of several equidistant catalog names.
            for psm in ("7", "8"):
                try:
                    process = subprocess.run(
                        [self.executable, "stdin", "stdout", "-l", "chi_tra",
                         "--psm", psm],
                        input=encoded.tobytes(), stdout=subprocess.PIPE,
                        stderr=subprocess.DEVNULL, timeout=2, check=False)
                except (OSError, subprocess.SubprocessError):
                    continue
                if process.returncode == 0:
                    text = process.stdout.decode("utf-8", errors="replace")
                    result = match_shop_title(text, self.names)
                    if result is not None:
                        break
        if len(self.cache) >= 128:
            self.cache.clear()
        self.cache[key] = result
        return result
