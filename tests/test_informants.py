from app.informants import InformantInventory
from core.vision.shop import ShopOffer, ShopReading
from brain.rules import load_items, load_rules
from tools.advisor import scoring_effects_known


def reading(names, used, held=()):
    offers = tuple(ShopOffer(slot, name, 3 if name is not None else None)
                   for slot, name in enumerate(names))
    return ShopReading("ok", offers, 20, used, 5, 4, tuple(held))


def test_purchase_is_inferred_only_from_one_disappearing_offer():
    inventory = InformantInventory()
    before = reading(("奇巧之冠", "溢流", None, None), 0)
    assert inventory.observe(before) == () and inventory.complete
    after = reading((None, "溢流", None, None), 1)
    assert inventory.observe(after) == ("奇巧之冠",)
    assert inventory.complete
    # A transient title OCR gap does not discard the confirmed held name.
    assert inventory.observe(reading((None, None, None, None), 1)) == ("奇巧之冠",)


def test_initial_nonempty_and_multi_offer_changes_fail_closed():
    inventory = InformantInventory()
    assert inventory.observe(reading((None,) * 4, 1)) == ()
    assert not inventory.complete
    inventory = InformantInventory()
    inventory.observe(reading(("奇巧之冠", "溢流", None, None), 0))
    inventory.observe(reading((None, None, None, None), 1))
    assert not inventory.complete and inventory.observe(reading((None,) * 4, 1)) == ()


def test_duel_counter_requires_a_known_name_after_restart():
    inventory = InformantInventory()
    assert inventory.observe_duel(1, ()) == () and not inventory.complete
    assert inventory.observe_duel(1, ("偶合之冠",)) == ("偶合之冠",)
    assert inventory.complete


def test_recognized_growth_crowns_remain_fail_closed_for_scoring():
    items = load_items(load_rules())
    assert not scoring_effects_known(({"effects": []},))
    assert scoring_effects_known((items["even_steven"], items["trade"]))


def test_exact_icon_recovers_inventory_and_empty_counter_clears_it():
    inventory = InformantInventory()
    assert inventory.observe(reading((None,) * 4, 1, ("偶合之冠",))) == ("偶合之冠",)
    assert inventory.complete
    assert inventory.observe(reading((None,) * 4, 0)) == ()
    assert inventory.complete
