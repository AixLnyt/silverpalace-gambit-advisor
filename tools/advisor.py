"""Read-only live tutorial overlay. No mouse/keyboard input is sent.

Run until Ctrl+C:
  python -m tools.advisor
Short smoke run:
  python -m tools.advisor --seconds 3
"""
from __future__ import annotations

import argparse
import json
import time
from collections import deque

from app.growth import GrowthTracker
from app.hand_levels import HandLevelTracker
from app.informants import InformantInventory
from app.overlay import TutorialOverlay
from app.shadow import JsonlLogger
from app.tutorial import TutorialMemory, card_presentation, shop_presentation
from brain.rules import load_items
from brain.shop import advise_shop
from core import winapi
from core.capture import WgcBackend
from core.normalize import Normalizer, Rect
from core.vision.counters import SealDigitLibrary, read_seal_counter
from core.vision.deck import DeckCounterOCR
from core.vision.hand import find_cards
from core.vision.hud import HUDDigitLibrary
from core.vision.shop import (ShopLibrary, read_informant_inventory, read_shop,
                              shop_action_box)
from core.vision.shop_ocr import ShopTitleOCR
from tools.input_probe import game_window
from tools.shadow import ROOT, make_session


def screen_boxes(observation, layout):
    boxes = {}
    if not layout.ok:
        return boxes
    for box in layout.cards:
        p0 = observation.canvas_to_screen(box.x, box.y)
        p1 = observation.canvas_to_screen(box.x + box.w, box.y + box.h)
        boxes[box.index] = (*p0, *p1)
    return boxes


def shop_screen_boxes(observation, state):
    boxes = {}
    for highlight in state.highlights:
        x0, y0, x1, y1 = shop_action_box(observation.canvas, highlight.index)
        p0 = observation.canvas_to_screen(x0, y0)
        p1 = observation.canvas_to_screen(x1, y1)
        boxes[highlight.index] = (*p0, *p1)
    return boxes


def scoring_effects_known(items) -> bool:
    """Recognizing a persistent-growth icon does not reveal its accumulated value."""
    return all(item.get("effects") for item in items)


def run(args) -> int:
    winapi.enable_dpi_awareness()
    hwnd, title = game_window()
    backend = WgcBackend(window_name=title,
                         origin_provider=lambda: winapi.window_frame_screen(hwnd)[:2])
    normalizer = Normalizer()
    session = make_session()
    session.tutorial = True
    session.settle = True
    session.require_idle_panel = True
    hand_names = {key: value["name"] for key, value in session.rules["hands"].items()}
    shop_titles = ShopLibrary.load(ROOT / "lang" / "zh-Hant")
    shop_ocr = ShopTitleOCR(shop_titles.catalog_names)
    shop_digits = HUDDigitLibrary.load(ROOT / "lang" / "zh-Hant")
    seal_digits = SealDigitLibrary.load(ROOT / "lang" / "zh-Hant")
    canvases = deque(maxlen=3)
    overlay = TutorialOverlay()
    presentation = TutorialMemory()
    logger = JsonlLogger(args.log)
    started = time.monotonic()
    last_log_signature = None
    last_console_signature = None
    informants_uncertain = False
    inventory = InformantInventory()
    growth = GrowthTracker()
    deck_ocr = DeckCounterOCR()
    hand_levels = HandLevelTracker()
    item_by_name = {item["name"]: item for item in load_items(session.rules).values()}
    held_items = ()
    try:
        backend.open()
        while args.seconds <= 0 or time.monotonic() - started < args.seconds:
            frame = backend.grab()
            if frame is None:
                overlay.root.update()
                time.sleep(0.08)
                continue
            geometry = winapi.query(hwnd)
            observation = normalizer.observe(
                frame, os_client_rect_screen=Rect(*geometry.client))
            canvases.append(observation.canvas)
            tooltip_values = {}
            shop = read_shop(observation.canvas, shop_titles, shop_digits,
                             ocr=shop_ocr, growth_values=tooltip_values)
            if shop.is_shop:
                # Clear card-side temporal readiness while on the shop screen.
                session.analyze([], None, {"kind": "advisor", "window_title": title})
                hand_levels.observe(shop)
                decision = advise_shop(shop)
                held_names = inventory.observe(shop)
                held_items = tuple(item_by_name[name] for name in held_names
                                   if name in item_by_name)
                growth.observe_shop(shop, held_names)
                growth.observe_tooltip_values(tooltip_values)
                held_items = growth.apply(held_names, held_items, session.rules)
                informants_uncertain = (not inventory.complete
                                        or len(held_items) != len(held_names)
                                        or not scoring_effects_known(held_items))
                if informants_uncertain:
                    growth.invalidate()
                state = shop_presentation(decision)
                boxes = shop_screen_boxes(observation, state)
                signature_items = [(offer.name, offer.cost) for offer in shop.offers]
                signature_items += [("money", shop.money), ("used", shop.informants_used)]
                state, boxes = presentation.update(
                    state, signature_items, boxes, time.monotonic(),
                    game_foreground=winapi.foreground_hwnd() == hwnd)
                overlay.render(state, geometry.client, boxes)
                console_signature = json.dumps({
                    "shop": signature_items, "decision": decision.__dict__,
                }, ensure_ascii=False, sort_keys=True)
                if console_signature != last_console_signature:
                    print(json.dumps({"shop": True, "advice": decision.explanation,
                                      "status": decision.status}, ensure_ascii=False))
                    last_console_signature = console_signature
                time.sleep(0.08)
                continue
            hand_levels.leave_shop()
            growth.leave_shop()
            if len(canvases) < 3:
                overlay.root.update()
                continue
            used, _, icon_names = read_informant_inventory(
                observation.canvas, shop_titles, shop_digits, ocr=shop_ocr,
                growth_values=tooltip_values)
            held_names = inventory.observe_duel(used, icon_names)
            held_items = tuple(item_by_name[name] for name in held_names
                               if name in item_by_name)
            growth.observe_held(used, held_names)
            growth.observe_tooltip_values(tooltip_values)
            growth.observe_seal_counter(read_seal_counter(observation.canvas, seal_digits))
            if {"混沌之冠", "刺客", "博愛"} & set(held_names):
                growth.observe_deck_total(deck_ocr.read(observation.canvas))
            held_items = growth.apply(held_names, held_items, session.rules)
            informants_uncertain = (used is not None and
                                    (not inventory.complete
                                     or len(held_items) != len(held_names)
                                     or not scoring_effects_known(held_items)))
            if informants_uncertain:
                growth.invalidate()
            record = session.analyze(list(canvases), None, {
                "kind": "advisor", "window_title": title,
                "informants": list(held_names)}, informants=held_items,
                hand_levels=hand_levels.levels,
                two_pair_play_count=growth.hand_level_play_count(held_names, "TWO_PAIR"))
            if hand_levels.observe_turn(record["context"]):
                growth.invalidate(new_game=True)
                held_items = growth.apply(held_names, held_items, session.rules)
                record = session.analyze(list(canvases), None, {
                    "kind": "advisor", "window_title": title,
                    "informants": list(held_names)}, informants=held_items,
                    hand_levels=hand_levels.levels,
                    two_pair_play_count=growth.hand_level_play_count(held_names, "TWO_PAIR"))
            if hand_levels.observe_panel(record, session.rules, held_items):
                record = session.analyze(list(canvases), None, {
                    "kind": "advisor", "window_title": title,
                    "informants": list(held_names)}, informants=held_items,
                    hand_levels=hand_levels.levels,
                    two_pair_play_count=growth.hand_level_play_count(held_names, "TWO_PAIR"))
            if growth.observe_play(record["tracking"], session.rules, held_items):
                held_items = growth.apply(held_names, held_items, session.rules)
                informants_uncertain = (len(held_items) != len(held_names)
                                        or not scoring_effects_known(held_items))
                record = session.analyze(list(canvases), None, {
                    "kind": "advisor", "window_title": title,
                    "informants": list(held_names)}, informants=held_items,
                    hand_levels=hand_levels.levels,
                    two_pair_play_count=growth.hand_level_play_count(held_names, "TWO_PAIR"))
            state = card_presentation(record, hand_names, informants_uncertain)
            layout = find_cards(observation.canvas)
            state, boxes = presentation.update(
                state, record["hand"]["cards"], screen_boxes(observation, layout),
                time.monotonic(), game_foreground=winapi.foreground_hwnd() == hwnd)
            overlay.render(state, geometry.client, boxes)
            log_signature = json.dumps({
                "cards": record["hand"]["cards"], "decision": record["decision"],
                "hud": record["hud"], "counters": record["counters"],
            }, ensure_ascii=False, sort_keys=True)
            if log_signature != last_log_signature:
                logger.write(record)
                last_log_signature = log_signature
            console_signature = json.dumps(record["decision"], sort_keys=True)
            if console_signature != last_console_signature:
                localized = card_presentation(record, hand_names, informants_uncertain)
                fallback = ("blocked_informants" if informants_uncertain
                            else record["decision"]["status"])
                print(json.dumps({
                    "hand_complete": record["hand"]["complete"],
                    "advice": localized.text or fallback,
                }, ensure_ascii=False))
                last_console_signature = console_signature
            time.sleep(0.08)
        return 0
    finally:
        backend.close()
        overlay.close()


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--seconds", type=float, default=0)
    parser.add_argument("--log", default=str(ROOT / "logs" / "advisor.jsonl"))
    args = parser.parse_args(argv)
    if args.seconds < 0:
        parser.error("--seconds must be >= 0")
    try:
        return run(args)
    except (RuntimeError, ValueError, OSError) as exc:
        print(json.dumps({"status": "error", "error": str(exc)}, ensure_ascii=False))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
