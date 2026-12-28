"""Conservative desk-side service recommendations.

Weights come from the reviewed external candidate model and are limited to
informants whose current Lua effects were also checked. They guide only the
first purchase into a confirmed empty inventory. Held scoring is integrated only
for specifically recognized/evaluated items; unknown identities still fail closed.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

from core.vision.shop import ShopReading

SHOP_WEIGHTS = {
    "節儉": 14,
    "二進之冠": 13,
    "加冕": 13,
    "苦修": 13,
    "同盟": 12,
    "雙射之冠": 12,
    "儲君之冠": 10,
    "窮途之冠": 12,
    "孿生之冠": 11,
    "最後一戰": 10,
    "飽和集": 10,
    "同謀": 10,
    "輻射": 9,
    "親與愛": 9,
    "特權": 9,
    "上流階層": 9,
    "順與從": 8,
    "雙子之冠": 8,
    "默契之冠": 8,
    # With no hand-history evidence, the reviewed lager filter defaults to
    # pair and two-pair upgrades rather than the other seven hand types.
    "琥珀拉格": 8,
    "雙料拉格": 8,
    # Immediate card enhancements; unlike informants they do not use informant slots.
    "賦權": 10,
    "升格": 10,
    "威懾": 10,
    "矯飾": 11,
    "取悅": 12,
}
MIN_WEIGHT = 8
LOW_PRIORITY_RESERVE = 5
REROLL_MIN_MONEY = 23  # Reviewed external shop strategy threshold.
REROLL_INDEX = 4
NEXT_ROUND_INDEX = 5
LAGER_NAMES = frozenset({"琥珀拉格", "雙料拉格"})
SEAL_NAMES = frozenset({"賦權", "升格", "威懾", "矯飾", "取悅", "溢流"})


@dataclass(frozen=True)
class ShopDecision:
    status: str
    kind: str
    index: Optional[int]
    name: Optional[str]
    cost: Optional[int]
    explanation: str


def advise_shop(reading: ShopReading) -> ShopDecision:
    if not reading.is_shop:
        return ShopDecision("no_shop", "none", None, None, None, "")
    if (reading.money is None or reading.informants_used is None
            or reading.informant_slots is None):
        return ShopDecision("blocked_context", "none", None, None, None,
                            "桌邊服務｜金額或知情者欄位尚未確認")
    candidates = []
    for offer in reading.offers:
        weight = SHOP_WEIGHTS.get(offer.name or "", 0)
        # Hermit-style money doubling is profitable even at its unknown cap only
        # when the currently visible money exceeds twice the purchase price.
        if offer.name == "溢流" and offer.cost is not None:
            weight = 8 if reading.money > 2 * offer.cost else 0
        if weight < MIN_WEIGHT or offer.cost is None:
            continue
        # Inventory names are not recognized yet. Until then, recommend an
        # informant only into a confirmed empty inventory, never a duplicate.
        # Lagers are permanent hand upgrades and do not consume these slots.
        no_informant_slot = offer.name in LAGER_NAMES | SEAL_NAMES
        if reading.informants_used != 0 and not no_informant_slot:
            continue
        if reading.informants_used >= reading.informant_slots and not no_informant_slot:
            continue
        if not 1 <= offer.cost <= reading.money:
            continue
        if weight < 10 and reading.money - offer.cost < LOW_PRIORITY_RESERVE:
            continue
        candidates.append((weight, offer))
    if not candidates:
        if reading.informants_used == 0:
            if reading.money < REROLL_MIN_MONEY:
                return ShopDecision(
                    "ok", "next", NEXT_ROUND_INDEX, "下一回合", None,
                    "桌邊服務｜目前無建議項目，保留線索進下一回合")
            if (reading.reroll_cost is not None
                    and 1 <= reading.reroll_cost <= reading.money):
                return ShopDecision(
                    "ok", "reroll", REROLL_INDEX, "更換商品", reading.reroll_cost,
                    f"桌邊服務｜建議更換商品（{reading.reroll_cost} 線索）")
        return ShopDecision("no_recommendation", "none", None, None, None,
                            "桌邊服務｜目前無建議購買項目")
    _, offer = max(candidates, key=lambda item: (item[0], -item[1].slot))
    return ShopDecision("ok", "buy", offer.slot, offer.name, offer.cost,
                        f"桌邊服務｜建議購買：{offer.name}（{offer.cost} 線索）")
