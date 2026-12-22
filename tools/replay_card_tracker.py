"""Replay Shadow JSONL through the conservative same-round card tracker."""
from __future__ import annotations

import argparse
import json
from collections import Counter
from pathlib import Path

from app.card_tracker import RoundCardTracker, _stable_observation
from brain.rules import load_rules


def replay(rows, rules=None) -> dict:
    rules = rules or load_rules()
    tracker = RoundCardTracker(rules)
    stats = Counter()
    reasons = Counter()
    unavailable = []
    for index, row in enumerate(rows):
        stable = _stable_observation(row, tracker.hand_size) is not None
        result = tracker.observe(row)
        if not stable:
            continue
        stats["stable"] += 1
        stats[result.status] += 1
        reasons[result.reason] += 1
        stats["max_seen"] = max(stats["max_seen"], len(result.seen))
        if result.status == "unavailable" and len(unavailable) < 30:
            unavailable.append({"index": index, "reason": result.reason,
                                "round_id": result.round_id,
                                "context": row.get("context")})
    stats["rounds"] = tracker.round_id
    return {"records": len(rows), "stats": dict(stats),
            "reasons": dict(reasons), "unavailable": unavailable}


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("log", nargs="+")
    args = parser.parse_args(argv)
    for name in args.log:
        lines = Path(name).read_text(encoding="utf-8").splitlines()
        rows = [json.loads(line) for line in lines if line.strip()]
        print(json.dumps({"log": name, **replay(rows)}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
