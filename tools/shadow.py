"""Dry-run only: capture -> normalize -> hand/panel -> LIVE decision -> JSONL.

Offline stable read (pass the same frame three times if desired):
  python -m tools.shadow --image a.png --image a.png --image a.png
Live one-shot:
  python -m tools.shadow --title SilverPalace
Live follow for N seconds (Ctrl+C also stops):
  python -m tools.shadow --title SilverPalace --seconds 300

No mouse or keyboard input is ever sent. LIVE decisions need all four context
options; otherwise the log explicitly says missing_context.
"""
from __future__ import annotations

import argparse
import json
import time
from collections import deque
from pathlib import Path

import cv2

from app.shadow import JsonlLogger, ShadowSession
from brain.live_policy import TurnContext
from brain.rules import load_rules
from core.capture import (AllBackendsBlack, BackendError, CaptureChain, DxcamBackend,
                          Frame, MssBackend, WgcBackend)
from core.normalize import Normalizer, Rect
from core.vision.counters import CounterDigitLibrary
from core.vision.hud import HUDDigitLibrary
from core.vision.panel import DigitLibrary
from core.vision.rank import RankLibrary

ROOT = Path(__file__).resolve().parents[1]


def make_session() -> ShadowSession:
    return ShadowSession(load_rules(), RankLibrary.load(ROOT / "lang" / "zh-Hant"),
                         DigitLibrary.load(ROOT / "lang" / "zh-Hant"),
                         HUDDigitLibrary.load(ROOT / "lang" / "zh-Hant"),
                         CounterDigitLibrary.load(ROOT / "lang" / "zh-Hant"))


def make_context(args) -> TurnContext | None:
    values = [args.target, args.total, args.plays_left, args.discards_left]
    if all(value is None for value in values):
        return None
    if any(value is None for value in values):
        raise ValueError("--target/--total/--plays-left/--discards-left must be given together")
    return TurnContext(*values)


def emit(session, logger, canvases, context, source):
    record = session.analyze(canvases, context, source)
    logger.write(record)
    print(json.dumps({"hand": {"complete": record["hand"]["complete"],
                                "n_cards": record["hand"]["n_cards"]},
                      "panel": None if record["panel"] is None else record["panel"]["status"],
                      "hud": None if record["hud"] is None else record["hud"]["status"],
                       "counters": None if record["counters"] is None else record["counters"]["status"],
                      "decision": record["decision"]}, ensure_ascii=False))
    return record


def run_images(args, session, logger, context) -> int:
    canvases = []
    for name in args.image:
        image = cv2.imread(name, cv2.IMREAD_COLOR)
        if image is None:
            raise ValueError(f"cannot read image: {name}")
        canvases.append(Normalizer().observe(Frame(image, backend="image")).canvas)
    record = emit(session, logger, canvases, context,
                  {"kind": "image", "files": [Path(x).name for x in args.image]})
    return 0 if record["hand"]["complete"] else 2


def live_chain(args, hwnd, title, winapi):
    def client_region():
        x, y, w, h = winapi.client_rect_screen(hwnd)
        return {"left": x, "top": y, "width": w, "height": h}

    makers = {
        "wgc": lambda: WgcBackend(
            window_name=title,
            origin_provider=lambda: winapi.window_frame_screen(hwnd)[:2]),
        "dxcam": lambda: DxcamBackend(
            output_origin_provider=lambda: winapi.monitor_rect_of_window(hwnd)[:2]),
        "mss": lambda: MssBackend(region_provider=client_region),
    }
    order = ["wgc", "dxcam", "mss"] if args.backend == "auto" else [args.backend]
    return CaptureChain([makers[name]() for name in order])


def run_live(args, session, logger, context) -> int:
    # Live observations must also be stable across successive analyze() calls;
    # offline image checks intentionally keep the default single-observation mode.
    session.settle = True
    session._prev_signature = None
    from core import winapi
    if not winapi.IS_WINDOWS:
        raise ValueError("live shadow requires Windows")
    winapi.enable_dpi_awareness()
    windows = winapi.find_windows(args.title)
    if not windows:
        raise ValueError(f"no visible window title contains {args.title!r}")
    hwnd, title = max(windows, key=lambda w: winapi.client_rect_screen(w[0])[2]
                      * winapi.client_rect_screen(w[0])[3])
    chain = live_chain(args, hwnd, title, winapi)
    normalizer = Normalizer()
    canvases = deque(maxlen=max(3, args.frames))
    started = time.monotonic()
    last_log = float("-inf")
    observations = 0
    try:
        while True:
            try:
                frame = chain.grab()
            except (AllBackendsBlack, BackendError) as exc:
                record = session.analyze([], context, {
                    "kind": "live", "window_title": title,
                    "error": str(exc), "error_type": type(exc).__name__,
                })
                record["decision"] = {"status": "capture_error", "kind": "none",
                                      "reason": str(exc)}
                logger.write(record)
                if args.seconds <= 0:
                    return 2
                break
            geometry = winapi.query(hwnd)
            observation = normalizer.observe(
                frame, os_client_rect_screen=Rect(*geometry.client))
            canvases.append(observation.canvas)
            if len(canvases) < args.frames:
                continue
            now = time.monotonic()
            if now - last_log >= args.log_interval:
                emit(session, logger, list(canvases), context, {
                    "kind": "live", "window_title": title, "backend": frame.backend,
                    "frame_size": list(frame.size),
                    "foreground_is_game": winapi.foreground_hwnd() == hwnd,
                })
                last_log = now
                observations += 1
            if args.seconds <= 0 and observations >= 1:
                break
            if args.seconds > 0 and now - started >= args.seconds:
                break
    except KeyboardInterrupt:
        pass
    finally:
        chain.close()
    return 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--image", action="append")
    group.add_argument("--title")
    parser.add_argument("--backend", default="auto", choices=["auto", "wgc", "dxcam", "mss"])
    parser.add_argument("--frames", type=int, default=3)
    parser.add_argument("--seconds", type=float, default=0)
    parser.add_argument("--log-interval", type=float, default=1.0)
    parser.add_argument("--log", default=str(ROOT / "logs" / "shadow.jsonl"))
    parser.add_argument("--target", type=int)
    parser.add_argument("--total", type=int)
    parser.add_argument("--plays-left", type=int)
    parser.add_argument("--discards-left", type=int)
    args = parser.parse_args(argv)
    if args.frames < 1 or args.frames > 3:
        parser.error("--frames must be between 1 and 3")
    if args.seconds < 0 or args.log_interval <= 0:
        parser.error("--seconds must be >= 0 and --log-interval > 0")
    try:
        context = make_context(args)
        session, logger = make_session(), JsonlLogger(args.log)
        if args.image:
            return run_images(args, session, logger, context)
        return run_live(args, session, logger, context)
    except ValueError as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    raise SystemExit(main())
