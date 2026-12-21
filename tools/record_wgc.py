"""Short read-only WGC recording for transient game UI and scoring animations."""
from __future__ import annotations

import argparse
import time
from pathlib import Path

import cv2

from core.capture import WgcBackend
from core import winapi


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--title", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--seconds", type=float, default=12.0)
    args = parser.parse_args(argv)
    if args.seconds <= 0:
        parser.error("--seconds must be positive")

    winapi.enable_dpi_awareness()
    windows = winapi.find_windows(args.title)
    if not windows:
        parser.error(f"no visible window title contains {args.title!r}")
    hwnd, title = max(windows, key=lambda w: winapi.client_rect_screen(w[0])[2]
                      * winapi.client_rect_screen(w[0])[3])
    backend = WgcBackend(
        window_name=title,
        origin_provider=lambda: winapi.window_frame_screen(hwnd)[:2],
    )
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    started = time.monotonic()
    count = 0
    backend.open()
    try:
        while time.monotonic() - started < args.seconds:
            frame = backend.grab()
            if frame is None:
                time.sleep(0.005)
                continue
            elapsed = time.monotonic() - started
            path = out / f"frame_{count:05d}_{elapsed:.3f}.jpg"
            if not cv2.imwrite(str(path), frame.image,
                               [cv2.IMWRITE_JPEG_QUALITY, 92]):
                raise RuntimeError(f"failed to write {path}")
            count += 1
    finally:
        backend.close()
    print(f"recorded {count} frames -> {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
