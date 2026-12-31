from dataclasses import replace
from pathlib import Path

import cv2
import numpy as np
import pytest

from app.hand_levels import HandLevelTracker
from app.tutorial import shop_presentation
from brain.shop import advise_shop
from core.capture import Frame
from core.normalize import Normalizer
from core.vision.hud import HUDDigitLibrary
from core.vision.shop import (HELD_X_OFFSET, HELD_Y_OPTIONS, HELD_Y_PITCH,
                              ShopLibrary, offer_box, read_informant_inventory,
                              read_shop, shop_action_box)
from core.vision.shop_ocr import ShopTitleOCR, match_shop_title

ROOT = Path(__file__).resolve().parents[1]
LANG = ROOT / "lang" / "zh-Hant"
FIXTURE = ROOT / "tests" / "fixtures" / "vision" / "shop_first.jpg"
AFTER_REROLL = ROOT / "tests" / "fixtures" / "vision" / "shop_after_reroll.jpg"
AFTER_LAGER = ROOT / "tests" / "fixtures" / "vision" / "shop_after_lager.jpg"
BEFORE_LAGER = ROOT / "tests" / "fixtures" / "vision" / "shop_before_lager.jpg"
HELD_CROWN = ROOT / "tests" / "fixtures" / "vision" / "shop_held_crown.jpg"
HELD_ROUND = ROOT / "tests" / "fixtures" / "vision" / "held_informant_round.jpg"


def load_fixture(path=FIXTURE):
    image = cv2.imread(str(path), cv2.IMREAD_COLOR)
    return Normalizer().observe(Frame(image)).canvas


def read(canvas):
    return read_shop(canvas, ShopLibrary.load(LANG), HUDDigitLibrary.load(LANG))


def test_live_shop_reads_all_offers_prices_money_and_empty_informant_slots():
    reading = read(load_fixture())
    assert reading.is_shop
    assert [offer.name for offer in reading.offers] == ["二進之冠", "奇巧之冠", "五月拉格", "溢流"]
    assert [offer.cost for offer in reading.offers] == [4, 4, 3, 4]
    assert (reading.money, reading.informants_used, reading.informant_slots) == (57, 0, 5)
    assert reading.reroll_cost == 4
    decision = advise_shop(reading)
    assert (decision.status, decision.kind, decision.index, decision.name) == (
        "ok", "buy", 0, "二進之冠")
    state = shop_presentation(decision)
    assert state.visible and state.highlights[0].role == "play"
    assert state.highlights[0].label == "買 1"
    assert "二進之冠" in state.text


def test_after_reroll_money_19_and_cost_5_recommend_next_round():
    reading = read(load_fixture(AFTER_REROLL))
    assert reading.money == 19 and reading.reroll_cost == 5
    assert (reading.informants_used, reading.informant_slots) == (0, 5)
    decision = advise_shop(reading)
    assert decision.status == "ok" and decision.kind == "next"
    assert shop_presentation(decision).highlights[0].label == "下一回合"


def test_after_immediate_lager_money_16_still_has_empty_inventory():
    reading = read(load_fixture(AFTER_LAGER))
    assert reading.money == 16 and reading.reroll_cost == 5
    assert (reading.informants_used, reading.informant_slots) == (0, 5)
    assert advise_shop(reading).kind == "next"


def test_real_ambiguous_lager_purchase_and_reroll_fails_closed():
    levels = HandLevelTracker()
    canvas = load_fixture(BEFORE_LAGER)
    library = ShopLibrary.load(LANG)
    before = read_shop(canvas, library, HUDDigitLibrary.load(LANG),
                       ocr=ShopTitleOCR(library.catalog_names))
    after = read(load_fixture(AFTER_LAGER))
    assert [offer.name for offer in before.offers] == ["孤獨拉格", "生息", "孤獨拉格", "衰變"]
    assert levels.observe(before)["HIGH"] == 1
    # 衰變 has the same price, so money and reroll cost do not prove which was bought.
    assert levels.observe(after)["HIGH"] is None
    assert levels.observe(after)["HIGH"] is None
    assert levels.levels["PAIR"] == levels.levels["TWO_PAIR"] == 1


def test_held_even_steven_icon_and_inventory_are_recognized():
    reading = read(load_fixture(HELD_CROWN))
    assert reading.money == 12 and reading.reroll_cost == 5
    assert (reading.informants_used, reading.informant_slots) == (1, 5)
    assert reading.held_informants == ("偶合之冠",)


def test_duel_counter_and_held_icon_survive_advisor_restart():
    canvas = load_fixture(HELD_ROUND)
    used, slots, held = read_informant_inventory(
        canvas, ShopLibrary.load(LANG), HUDDigitLibrary.load(LANG))
    assert (used, slots, held) == (1, 5, ("偶合之冠",))


def test_all_growth_crown_icons_are_recognized_in_multiple_inventory_slots():
    library = ShopLibrary.load(LANG)
    names_files = (("雙射之冠", "held_double_shot.png"),
                   ("節律之冠", "held_rhythm.png"),
                   ("孤行之冠", "held_solitary.png"))
    for base_y, _ in HELD_Y_OPTIONS:
        canvas = np.zeros((1080, 1920, 3), np.uint8)
        x0 = canvas.shape[1] // 2 + HELD_X_OFFSET[0]
        for slot, (_, filename) in enumerate(names_files):
            image = cv2.imread(str(LANG / "shop" / filename), cv2.IMREAD_COLOR)
            y0 = base_y + slot * HELD_Y_PITCH
            canvas[y0:y0 + image.shape[0], x0:x0 + image.shape[1]] = image
        for slot, (name, filename) in enumerate(names_files):
            assert library.classify_held(canvas, slot) == name
            idle = cv2.imread(str(LANG / "shop" / filename.replace(".png", "_idle.png")),
                              cv2.IMREAD_COLOR)
            y0 = base_y + 4 * HELD_Y_PITCH
            canvas[y0:y0 + idle.shape[0], x0:x0 + idle.shape[1]] = idle
            assert library.classify_held(canvas, 4) == name
        assert library.classify_held(canvas, 3) is None


def test_seal_collector_held_icon_is_recognized_in_duel_and_shop_slots():
    library = ShopLibrary.load(LANG)
    image = cv2.imread(str(LANG / "shop" / "held_use_item.png"), cv2.IMREAD_COLOR)
    for base_y, _ in HELD_Y_OPTIONS:
        canvas = np.zeros((1080, 1920, 3), np.uint8)
        x0 = canvas.shape[1] // 2 + HELD_X_OFFSET[0]
        y0 = base_y + 2 * HELD_Y_PITCH
        canvas[y0:y0 + image.shape[0], x0:x0 + image.shape[1]] = image
        assert library.classify_held(canvas, 2) == "火漆收藏家"


def test_heir_crown_held_icon_is_recognized_in_duel_and_shop_slots():
    library = ShopLibrary.load(LANG)
    image = cv2.imread(str(LANG / "shop" / "held_heir.png"), cv2.IMREAD_COLOR)
    for base_y, _ in HELD_Y_OPTIONS:
        canvas = np.zeros((1080, 1920, 3), np.uint8)
        x0 = canvas.shape[1] // 2 + HELD_X_OFFSET[0]
        y0 = base_y + 2 * HELD_Y_PITCH
        canvas[y0:y0 + image.shape[0], x0:x0 + image.shape[1]] = image
        assert library.classify_held(canvas, 2) == "儲君之冠"


def test_spy_held_icon_is_recognized_in_duel_and_shop_slots():
    library = ShopLibrary.load(LANG)
    image = cv2.imread(str(LANG / "shop" / "held_spy.png"), cv2.IMREAD_COLOR)
    for base_y, _ in HELD_Y_OPTIONS:
        canvas = np.zeros((1080, 1920, 3), np.uint8)
        x0 = canvas.shape[1] // 2 + HELD_X_OFFSET[0]
        y0 = base_y + 2 * HELD_Y_PITCH
        canvas[y0:y0 + image.shape[0], x0:x0 + image.shape[1]] = image
        assert library.classify_held(canvas, 2) == "奸細"


def test_robber_shared_ticket_icon_requires_tooltip_disambiguation():
    library = ShopLibrary.load(LANG)
    digits = HUDDigitLibrary.load(LANG)
    canvas = load_fixture(ROOT / "tests" / "fixtures" / "vision" / "held_robber.jpg")
    assert read_informant_inventory(canvas, library, digits) == (1, 5, ())
    ocr = ShopTitleOCR({"奸細", "強盜"})
    if not ocr.available:
        pytest.skip("optional tesseract OCR is not installed")
    values = {}
    assert read_informant_inventory(canvas, library, digits, ocr=ocr,
                                    growth_values=values) == (1, 5, ("強盜",))
    assert values == {"強盜": 0}


def test_gambler_held_icon_is_recognized_in_duel_and_shop_slots():
    library = ShopLibrary.load(LANG)
    image = cv2.imread(str(LANG / "shop" / "held_gambler.png"), cv2.IMREAD_COLOR)
    for base_y, _ in HELD_Y_OPTIONS:
        canvas = np.zeros((1080, 1920, 3), np.uint8)
        x0 = canvas.shape[1] // 2 + HELD_X_OFFSET[0]
        y0 = base_y + 2 * HELD_Y_PITCH
        canvas[y0:y0 + image.shape[0], x0:x0 + image.shape[1]] = image
        assert library.classify_held(canvas, 2) == "投機者"


def test_mark_variety_held_icon_is_recognized_in_duel_and_shop_slots():
    library = ShopLibrary.load(LANG)
    image = cv2.imread(str(LANG / "shop" / "held_mark_variety.png"), cv2.IMREAD_COLOR)
    for base_y, _ in HELD_Y_OPTIONS:
        canvas = np.zeros((1080, 1920, 3), np.uint8)
        x0 = canvas.shape[1] // 2 + HELD_X_OFFSET[0]
        y0 = base_y + 2 * HELD_Y_PITCH
        canvas[y0:y0 + image.shape[0], x0:x0 + image.shape[1]] = image
        assert library.classify_held(canvas, 2) == "全成就者"


def test_magic_crown_held_icon_is_recognized_in_duel_and_shop_slots():
    library = ShopLibrary.load(LANG)
    for fixture in ("held_magic_crown.jpg", "held_magic_crown_idle.jpg"):
        canvas = load_fixture(ROOT / "tests" / "fixtures" / "vision" / fixture)
        assert read_informant_inventory(
            canvas, library, HUDDigitLibrary.load(LANG)) == (1, 5, ("獨角之冠",))
    image = cv2.imread(str(LANG / "shop" / "held_magic.png"), cv2.IMREAD_COLOR)
    for base_y, _ in HELD_Y_OPTIONS:
        canvas = np.zeros((1080, 1920, 3), np.uint8)
        x0 = canvas.shape[1] // 2 + HELD_X_OFFSET[0]
        y0 = base_y + 2 * HELD_Y_PITCH
        canvas[y0:y0 + image.shape[0], x0:x0 + image.shape[1]] = image
        assert library.classify_held(canvas, 2) == "獨角之冠"


def test_non_shop_and_occluded_titles_fail_closed():
    hand = load_fixture(ROOT / "tests" / "fixtures" / "vision" / "full_score_pair6.jpg")
    assert not read(hand).is_shop
    assert not read(np.zeros((1080, 2580, 3), np.uint8)).is_shop
    canvas = load_fixture()
    from core.vision.shop import title_roi
    for slot in range(4):
        x0, y0, x1, y1 = title_roi(canvas, slot)
        canvas[y0:y1, x0:x1] = 0
    reading = read(canvas)
    assert reading.is_shop  # The independent shop header is still visible.
    assert [offer.name for offer in reading.offers] == [None] * 4
    decision = advise_shop(reading)
    assert decision.status == "ok" and decision.kind == "reroll"
    assert shop_presentation(decision).highlights[0].label == "更換"


def test_unknown_titles_can_use_catalog_constrained_ocr():
    canvas = load_fixture()
    from core.vision.shop import title_roi
    for slot in range(4):
        x0, y0, x1, y1 = title_roi(canvas, slot)
        canvas[y0:y1, x0:x1] = 0

    class FakeOCR:
        def __init__(self):
            self.names = iter(("二進之冠", "奇巧之冠", "五月拉格", "溢流"))

        def read(self, image):
            return next(self.names)

    reading = read_shop(canvas, ShopLibrary.load(LANG), HUDDigitLibrary.load(LANG),
                        ocr=FakeOCR())
    assert [offer.name for offer in reading.offers] == ["二進之冠", "奇巧之冠", "五月拉格", "溢流"]


def test_ocr_retries_single_word_mode_after_an_ambiguous_line_read(monkeypatch):
    from core.vision.shop_ocr import ShopTitleOCR

    calls = []

    class Completed:
        returncode = 0

        def __init__(self, text):
            self.stdout = text.encode("utf-8")

    def fake_run(command, **kwargs):
        psm = command[command.index("--psm") + 1]
        calls.append(psm)
        return Completed("衣變" if psm == "7" else "衰變")

    monkeypatch.setattr("core.vision.shop_ocr.subprocess.run", fake_run)
    ocr = ShopTitleOCR({"衰變", "裂變", "嬗變"}, executable="tesseract")
    assert ocr.read(np.zeros((36, 220, 3), np.uint8)) == "衰變"
    assert calls == ["7", "8"]


@pytest.mark.parametrize(("name", "text", "expected"), [
    ("博愛", "×1.4", 1.4),
    ("博愛", "×1.3", None),
    ("吞噬之冠", "×1.2", 1.2),
    ("吞噬之冠", "×1.15", None),
    ("蟄伏者", "×1.3", 1.3),
    ("蟄伏者", "×1.2", None),
])
def test_new_dynamic_informants_read_current_tooltip_multiplier(
        monkeypatch, name, text, expected):
    class Completed:
        returncode = 0
        stdout = text.encode("utf-8")

    monkeypatch.setattr("core.vision.shop_ocr.subprocess.run",
                        lambda *args, **kwargs: Completed())
    ocr = ShopTitleOCR({name}, executable="tesseract")
    assert ocr.read_current(np.zeros((35, 190, 3), np.uint8), name) == expected


def test_live_stone_crown_held_icon_is_recognized():
    import cv2
    from tests import vision_fixtures as V
    image = cv2.imread(str(V.FIX / "live_stone_hand.jpg"))
    assert read_informant_inventory(image, ShopLibrary.load(LANG),
                                    HUDDigitLibrary.load(LANG)) == (1, 5, ("混沌之冠",))


def test_catalog_has_all_effect_records_and_ocr_repairs_only_unique_near_matches():
    import json
    catalog = json.loads((LANG / "shop_catalog.json").read_text(encoding="utf-8"))
    items = catalog["items"]
    assert len(items) == 99
    assert sum(item["kind"] == "informant" for item in items) == 72
    assert sum(item["kind"] == "seal" for item in items) == 18
    assert sum(item["kind"] == "lager" for item in items) == 9
    names = {item["name"] for item in items}
    assert match_shop_title("灌流", names) == "溢流"
    assert match_shop_title("五月拉格", names) == "五月拉格"
    assert match_shop_title("完全無關的文字", names) is None
    assert match_shop_title("某變", names) is None  # Ambiguous one-edit matches fail closed.
    duality = next(item for item in items if item["name"] == "二進之冠")
    assert duality["Param"] == ["2", "15"]


def test_jpeg_degradation_still_reads_the_live_shop():
    image = cv2.imread(str(FIXTURE), cv2.IMREAD_COLOR)
    ok, encoded = cv2.imencode(".jpg", image, [cv2.IMWRITE_JPEG_QUALITY, 25])
    assert ok
    degraded = cv2.imdecode(encoded, cv2.IMREAD_COLOR)
    canvas = Normalizer().observe(Frame(degraded)).canvas
    reading = read(canvas)
    assert [offer.name for offer in reading.offers] == ["二進之冠", "奇巧之冠", "五月拉格", "溢流"]
    assert advise_shop(reading).index == 0


def test_shop_policy_blocks_missing_context_duplicates_and_unaffordable_offers():
    reading = read(load_fixture())
    assert advise_shop(replace(reading, money=None)).status == "blocked_context"
    informant_only = tuple(replace(offer, name="其他商品") if offer.name == "溢流" else offer
                           for offer in reading.offers)
    assert advise_shop(replace(reading, offers=informant_only, informants_used=1)).status == "no_recommendation"
    assert advise_shop(replace(reading, offers=informant_only, informants_used=5)).status == "no_recommendation"
    insufficient = advise_shop(replace(reading, money=3))
    assert insufficient.kind == "next" and insufficient.index == 5
    assert shop_presentation(insufficient).highlights[0].label == "下一回合"
    offers = tuple(replace(offer, name="其他商品") for offer in reading.offers)
    reroll = advise_shop(replace(reading, offers=offers, money=23))
    assert reroll.kind == "reroll" and reroll.index == 4 and reroll.cost == 4
    assert advise_shop(replace(reading, offers=offers, reroll_cost=None)).status == "no_recommendation"
    assert advise_shop(replace(reading, offers=offers, money=22)).kind == "next"


@pytest.mark.parametrize("name", [
    "節儉", "加冕", "苦修", "雙射之冠", "同盟", "窮途之冠", "孿生之冠",
    "最後一戰", "飽和集", "同謀", "輻射", "親與愛", "特權", "上流階層",
    "順與從", "雙子之冠", "默契之冠", "琥珀拉格", "雙料拉格",
])
def test_reviewed_catalog_offers_are_purchasable_into_empty_inventory(name):
    reading = read(load_fixture())
    offers = (replace(reading.offers[0], name=name), *reading.offers[1:])
    decision = advise_shop(replace(reading, offers=offers))
    assert (decision.status, decision.kind, decision.index, decision.name) == (
        "ok", "buy", 0, name)


def test_default_lagers_remain_purchasable_with_nonempty_informant_slots():
    reading = read(load_fixture())
    for name in ("琥珀拉格", "雙料拉格", "賦權", "升格", "威懾", "矯飾", "取悅"):
        offers = (replace(reading.offers[0], name=name, cost=3), *reading.offers[1:])
        for used in (1, 5):
            decision = advise_shop(replace(
                reading, offers=offers, informants_used=used, money=10))
            assert decision.kind == "buy" and decision.name == name


def test_money_doubling_seal_requires_positive_net_gain():
    reading = read(load_fixture())
    offers = (replace(reading.offers[0], name="溢流", cost=4), *reading.offers[1:])
    profitable = replace(reading, offers=offers, informants_used=5, money=57)
    assert advise_shop(profitable).kind == "buy"
    assert advise_shop(replace(profitable, money=8)).kind != "buy"


def test_shop_policy_uses_reviewed_priority_and_low_priority_reserve():
    reading = read(load_fixture())
    offers = tuple(replace(offer, name=name) for offer, name in zip(
        reading.offers, ("儲君之冠", "節律之冠", "二進之冠", "其他商品")))
    prioritized = replace(reading, offers=offers)
    assert advise_shop(prioritized).index == 2

    cheap = tuple(replace(offer, name="順與從", cost=5)
                  for offer in reading.offers[:1]) + tuple(
                      replace(offer, name="其他商品") if offer.name == "溢流" else offer
                      for offer in reading.offers[1:])
    assert advise_shop(replace(reading, offers=cheap, money=9)).kind == "next"
    assert advise_shop(replace(reading, offers=cheap, money=10)).index == 0


def test_offer_boxes_follow_the_normalized_canvas_centre():
    canvas = np.zeros((1080, 1920, 3), np.uint8)
    assert offer_box(canvas, 0) == (422, 280, 948, 495)
    assert offer_box(canvas, 3) == (974, 508, 1500, 720)
    assert shop_action_box(canvas, 4) == (550, 935, 885, 1000)
    assert shop_action_box(canvas, 5) == (1040, 935, 1370, 1000)
