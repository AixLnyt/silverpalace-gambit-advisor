import json
from copy import deepcopy
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEFAULTS = json.loads((ROOT / "data" / "rules.json").read_text(encoding="utf-8"))

from brain.schema import (ENUMS, RENAMED_VARIANTS, prepare_items,  # noqa: E402
                          validate_rules)


def load_rules(**overrides) -> dict:
    r = deepcopy(DEFAULTS)
    validate_rules(r)
    for old, new in RENAMED_VARIANTS.items():
        if old in overrides:
            raise KeyError(f"variant {old!r} was renamed to {new!r}")
    if bad := set(overrides) - set(r["variants"]):
        raise KeyError(f"unknown variants: {sorted(bad)}")
    r["variants"].update(overrides)
    for k, allowed in ENUMS.items():
        if r["variants"][k] not in allowed:
            raise ValueError(f"{k}={r['variants'][k]!r} not in {allowed}")
    return r


def load_items(rules: dict) -> dict:
    data = json.loads((ROOT / "data" / "items.json").read_text(encoding="utf-8"))
    data = prepare_items(data, rules)
    return {i["id"]: i for i in data["informants"]}
