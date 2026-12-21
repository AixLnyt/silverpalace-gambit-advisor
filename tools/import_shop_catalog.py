"""Import the reviewed SilverPalace_Data desk-side item catalog.

The source revision is pinned so names, descriptions, prices and effect
parameters can be reproduced without depending on the remote branch moving.
"""
from __future__ import annotations

import json
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "lang" / "zh-Hant" / "shop_catalog.json"
REPOSITORY = "https://github.com/alt3ri/SilverPalace_Data"
COMMIT = "4d0e8c8915aa4e571c1daaea369494e05bf82687"
BASE = f"https://raw.githubusercontent.com/alt3ri/SilverPalace_Data/{COMMIT}"
TABLES = {
    "informant": "p_balatrojokerstable.json",
    "seal": "p_balatrotarotstable.json",
    "lager": "p_balatroplanetstable.json",
}


def download(path: str):
    request = urllib.request.Request(f"{BASE}/{path}", headers={"User-Agent": "Cline"})
    with urllib.request.urlopen(request, timeout=30) as response:
        return json.load(response)


def main():
    text = download("TextMaps/zhtw.json")
    items = []
    for kind, filename in TABLES.items():
        rows = download(f"BinData/{filename}")
        for row in rows:
            name = text.get(str(row["CardName"]))
            description = text.get(str(row["DescID"]))
            if not name or not description:
                raise RuntimeError(f"missing localized shop text: {kind} {row['ID']}")
            items.append({"kind": kind, **row, "name": name, "description": description})
    payload = {
        "source": {
            "repository": REPOSITORY,
            "commit": COMMIT,
            "game_version": "1.0.1.0",
            "resource_version": "1.0.1.6",
        },
        "items": items,
    }
    OUTPUT.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
                      encoding="utf-8")
    counts = {kind: sum(item["kind"] == kind for item in items) for kind in TABLES}
    print(f"wrote {len(items)} shop items {counts} -> {OUTPUT}")


if __name__ == "__main__":
    main()
