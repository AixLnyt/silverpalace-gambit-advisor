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

    def read_current(self, image: np.ndarray, name: str) -> float | None:
        """Read the serialized value shown by a selected persistent informant."""
        if not self.available or image.size == 0 or name not in {
                "奸細", "強盜", "投機者", "博愛", "吞噬之冠", "蟄伏者"}:
            return None
        key = hashlib.blake2b(name.encode("utf-8") + b"\0" + image.tobytes(),
                              digest_size=16).digest()
        if key in self.cache:
            return self.cache[key]
        value = None
        ok, encoded = cv2.imencode(".png", image)
        if ok:
            try:
                process = subprocess.run(
                    [self.executable, "stdin", "stdout", "-l", "chi_tra+eng",
                     "--psm", "7"], input=encoded.tobytes(), stdout=subprocess.PIPE,
                    stderr=subprocess.DEVNULL, timeout=2, check=False)
            except (OSError, subprocess.SubprocessError):
                process = None
            if process is not None and process.returncode == 0:
                text = process.stdout.decode("utf-8", errors="replace")
                cleaned = re.sub(r"\s+", "", text)
                pattern = r"\+(\d+)" if name == "強盜" else r"[xX×](\d+(?:\.\d+)?)"
                matches = re.findall(pattern, cleaned)
                if len(matches) == 1:
                    value = float(matches[0])
                    if name == "強盜" and value <= 100000 and value % 20 == 0:
                        value = int(value)
                    elif name in {"奸細", "投機者"} and 1 <= value <= 1000:
                        pass
                    elif name in {"博愛", "吞噬之冠", "蟄伏者"} and 1 <= value <= 1000:
                        step = {"博愛": 0.2, "吞噬之冠": 0.1, "蟄伏者": 0.15}[name]
                        steps = (value - 1) / step
                        if abs(steps - round(steps)) > 1e-6:
                            value = None
                    else:
                        value = None
        if len(self.cache) >= 128:
            self.cache.clear()
        self.cache[key] = value
        return value
