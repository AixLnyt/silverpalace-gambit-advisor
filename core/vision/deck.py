"""Read only the duel deck counter's total (the n/m denominator)."""
from __future__ import annotations

import hashlib
import re
import shutil
import subprocess

import cv2
import numpy as np

# Normalized 2580x1080 canvas. The counter is below the right-hand card back.
DECK_COUNTER_BOX = (1870, 985, 1980, 1040)


class DeckCounterOCR:
    """Bounded numeric OCR used only while 混沌之冠 needs the deck total."""

    def __init__(self, executable: str | None = None):
        self.executable = executable or shutil.which("tesseract")
        self.cache = {}

    def read(self, canvas: np.ndarray) -> int | None:
        if not self.executable:
            return None
        x0, y0, x1, y1 = DECK_COUNTER_BOX
        crop = canvas[y0:y1, x0:x1]
        if crop.size == 0:
            return None
        key = hashlib.blake2b(crop.tobytes(), digest_size=16).digest()
        if key in self.cache:
            return self.cache[key]
        crop = cv2.resize(crop, None, fx=4, fy=4, interpolation=cv2.INTER_CUBIC)
        ok, encoded = cv2.imencode(".png", crop)
        result = None
        if ok:
            try:
                process = subprocess.run(
                    [self.executable, "stdin", "stdout", "-l", "eng", "--psm", "6",
                     "-c", "tessedit_char_whitelist=0123456789/"],
                    input=encoded.tobytes(), stdout=subprocess.PIPE,
                    stderr=subprocess.DEVNULL, timeout=2, check=False)
            except (OSError, subprocess.SubprocessError):
                process = None
            if process is not None and process.returncode == 0:
                text = process.stdout.decode("ascii", errors="replace")
                match = re.search(r"(?<!\d)(\d{1,3})\s*/\s*(\d{1,3})(?!\d)", text)
                if match:
                    remaining, total = map(int, match.groups())
                    if 0 <= remaining <= total <= 200:
                        result = total
        if len(self.cache) >= 128:
            self.cache.clear()
        self.cache[key] = result
        return result
