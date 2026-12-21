"""Supervised single-card mouse probe. No autoplay loop or keyboard input.

Move to a stable card:
  python -m tools.input_probe --card-index 0
Select that card once and verify its raised position:
  python -m tools.input_probe --card-index 0 --click
"""
from __future__ import annotations

import argparse
import json
import time
from collections import deque
from datetime import datetime, timezone
from pathlib import Path

from core import winapi
from core.capture import WgcBackend
from core.input import WindowsMouse
from core.normalize import Normalizer, Rect
from core.vision.hand import find_cards
from core.vision.reader import read_hand
from tools.shadow import make_session

ROOT = Path(__file__).resolve().parents[1]
LOG = ROOT / "logs" / "input_probe.jsonl"


def card_center(layout, index: int) -> tuple[float, float]:
    if not layout.ok:
        raise ValueError("card layout is not usable")
    if index < 0 or index >= len(layout.cards):
        raise ValueError(f"card index {index} outside 0..{len(layout.cards) - 1}")
    box = layout.cards[index]
    if box.index != index:
        raise ValueError("card layout indices are not contiguous")
    return box.x + box.w / 2, box.y + box.h / 2


def game_window():
    windows = [(hwnd, title) for hwnd, title in winapi.find_windows("SilverPalace")
               if title.strip().casefold() == "silverpalace"]
    if len(windows) != 1:
        raise RuntimeError(f"expected one exact SilverPalace window, found {len(windows)}")
    return windows[0]


def write_event(data: dict) -> None:
    LOG.parent.mkdir(parents=True, exist_ok=True)
    data = {"timestamp": datetime.now(timezone.utc).isoformat(), **data}
    with LOG.open("a", encoding="utf-8") as stream:
        stream.write(json.dumps(data, ensure_ascii=False, separators=(",", ":")) + "\n")


def point_inside(point, rect) -> bool:
    x, y = point
    rx, ry, rw, rh = rect
    return rx <= x < rx + rw and ry <= y < ry + rh


def run(args) -> int:
    winapi.enable_dpi_awareness()
    hwnd, title = game_window()
    backend = WgcBackend(window_name=title,
                         origin_provider=lambda: winapi.window_frame_screen(hwnd)[:2])
    normalizer = Normalizer()
    session = make_session()
    session.settle = True
    canvases = deque(maxlen=3)
    mouse = WindowsMouse()
    expected_card = None
    canvas_point = None
    screen_point = None
    clicked = False
    deadline = time.monotonic() + args.timeout
    try:
        backend.open()
        while time.monotonic() < deadline:
            frame = backend.grab()
            if frame is None:
                time.sleep(0.02)
                continue
            geometry = winapi.query(hwnd)
            observation = normalizer.observe(
                frame, os_client_rect_screen=Rect(*geometry.client))
            canvases.append(observation.canvas)
            if len(canvases) < 3:
                continue
            if not clicked:
                record = session.analyze(list(canvases), None, {
                    "kind": "input_probe", "window_title": title})
                readiness = record.get("readiness")
                if not readiness or not readiness.get("ready"):
                    continue
                layout = find_cards(observation.canvas)
                canvas_point = card_center(layout, args.card_index)
                screen_point = observation.canvas_to_screen(*canvas_point)
                if winapi.foreground_hwnd() != hwnd:
                    raise RuntimeError("game must be foreground immediately before mouse input")
                if not point_inside(screen_point, geometry.client):
                    raise RuntimeError("mapped card centre is outside the game client")
                expected_card = tuple(record["hand"]["cards"][args.card_index])
                mouse.move_to(*screen_point)
                write_event({"action": "move", "card_index": args.card_index,
                             "card": expected_card, "canvas_point": canvas_point,
                             "screen_point": screen_point, "window_title": title})
                print(json.dumps({"status": "moved", "card_index": args.card_index,
                                  "card": expected_card, "screen_point": screen_point},
                                 ensure_ascii=False))
                if not args.click:
                    return 0
                mouse.left_click(*screen_point)
                clicked = True
                canvases.clear()
                deadline = time.monotonic() + args.timeout
                write_event({"action": "click", "card_index": args.card_index,
                             "card": expected_card, "canvas_point": canvas_point,
                             "screen_point": screen_point, "window_title": title})
                continue

            layout = find_cards(observation.canvas)
            if not layout.ok or args.card_index >= len(layout.cards):
                continue
            lifted = [box.index for box in layout.cards if box.lifted]
            if lifted != [args.card_index]:
                continue
            reading = read_hand(observation.canvas, session.rank_lib)
            card = reading.cards[args.card_index]
            if (card.rank, card.suit) != expected_card:
                raise RuntimeError("raised card identity differs from the pre-click hand")
            write_event({"action": "verified_selection", "card_index": args.card_index,
                         "card": expected_card, "window_title": title})
            print(json.dumps({"status": "selected", "card_index": args.card_index,
                              "card": expected_card, "lifted": lifted}, ensure_ascii=False))
            return 0
        status = "click_unverified" if clicked else "not_ready"
        write_event({"action": status, "card_index": args.card_index,
                     "clicked": clicked, "window_title": title})
        print(json.dumps({"status": status, "clicked": clicked}, ensure_ascii=False))
        return 2
    finally:
        backend.close()


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--card-index", type=int, required=True)
    parser.add_argument("--click", action="store_true")
    parser.add_argument("--timeout", type=float, default=5.0)
    args = parser.parse_args(argv)
    if not 0 <= args.card_index <= 7:
        parser.error("--card-index must be between 0 and 7")
    if args.timeout <= 0:
        parser.error("--timeout must be positive")
    try:
        return run(args)
    except (RuntimeError, ValueError, OSError) as exc:
        write_event({"action": "error", "card_index": args.card_index,
                     "error": str(exc), "error_type": type(exc).__name__})
        print(json.dumps({"status": "error", "error": str(exc)}, ensure_ascii=False))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())

