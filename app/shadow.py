"""Read-only recognize -> LIVE decide -> JSONL shadow pipeline."""
from __future__ import annotations

import json
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path

from app.card_tracker import RoundCardTracker
from app.readiness import assess_readiness
from brain.advisor import advise
from brain.effects import hand_size
from brain.live_policy import TurnContext, choose_action
from brain.score import Card
from core.vision.counters import CounterDigitLibrary, read_counters
from core.vision.hud import HUDDigitLibrary, read_hud
from core.vision.panel import DigitLibrary, read_panel
from core.vision.rank import RankLibrary
from core.vision.reader import read_hand
from core.vision.vote import vote_hand


class ShadowSession:
    def __init__(self, rules: dict, rank_lib: RankLibrary, digit_lib: DigitLibrary,
                 hud_lib: HUDDigitLibrary, counter_lib: CounterDigitLibrary, *,
                 expected_hand_size: int | None = 8, settle: bool = False,
                 require_idle_panel: bool = False, tutorial: bool = False):
        # expected_hand_size：決策輸入必須是完整手牌（出牌後、補牌前會短暫少牌）；
        #   持有「手牌上限」類知情者時會依其效果動態調整。
        # settle：要求連續兩次 analyze() 的手牌、HUD、計數完全相同才放行（即時迴圈請開啟）。
        # require_idle_panel：中央面板有數字（選牌預覽或計分動畫）時不放行。
        self.expected_hand_size = expected_hand_size
        self.settle = settle
        self.require_idle_panel = require_idle_panel
        self.tutorial = tutorial
        self._advice_key = None
        self._advice = None
        self._prev_signature = None
        self._card_tracker = RoundCardTracker(rules)
        self.rules = rules
        self.rank_lib = rank_lib
        self.digit_lib = digit_lib
        self.hud_lib = hud_lib
        self.counter_lib = counter_lib

    def analyze(self, canvases, context: TurnContext | None = None,
                source: dict | None = None, *, informants=(), hand_levels=None,
                 two_pair_play_count=None) -> dict:
        informants = tuple(informants)
        readings = [read_hand(canvas, self.rank_lib) for canvas in canvases]
        vote = vote_hand(readings)
        panel_frames = [read_panel(c, self.digit_lib) for c in canvases]
        hud_frames = [read_hud(c, self.hud_lib) for c in canvases]
        counter_frames = [read_counters(c, self.counter_lib) for c in canvases]
        panel = panel_frames[-1] if panel_frames else None
        hud = hud_frames[-1] if hud_frames else None
        counters = counter_frames[-1] if counter_frames else None
        if context is None and ((hud is not None and (hud.my_score is not None
                                                      or hud.target is not None))
                                or (counters is not None and counters.status != "no_counters")):
            context = TurnContext(
                target=None if hud is None else hud.target,
                total=None if hud is None else hud.my_score,
                plays_left=None if counters is None else counters.plays_left,
                discards_left=None if counters is None else counters.discards_left)
        hand_data = {
            "stable": vote.stable, "complete": vote.complete, "confirmed": vote.confirmed,
            "n_cards": vote.n_cards, "frames_used": vote.frames_used,
            "frames_total": vote.frames_total, "notes": list(vote.notes),
            "cards": vote.cards if vote.complete else [],
            "slots": [asdict(slot) for slot in vote.slots],
        }
        readiness = None
        tracking = None
        reached_readiness = False
        if not canvases:
            decision = {"status": "no_frame", "kind": "none", "reason": "no canvas"}
        elif not vote.complete:
            decision = {"status": "incomplete_hand", "kind": "none",
                        "reason": "stable complete hand required"}
        elif context is None or any(getattr(context, name) is None for name in
                                    ("target", "total", "plays_left", "discards_left")):
            decision = {"status": "missing_context", "kind": "none",
                        "reason": "target/total/plays_left/discards_left are not observed"}
        else:
            reached_readiness = True
            expected_size = hand_size(self._card_tracker.expected_hand_size, informants)
            if vote.n_cards == hand_size(self._card_tracker.hand_size, informants):
                # A round reset may restore the original hand size immediately.
                expected_size = vote.n_cards
            readiness, self._prev_signature = assess_readiness(
                vote, hud_frames=hud_frames, counter_frames=counter_frames, panel=panel,
                expected_hand_size=expected_size,
                previous_signature=self._prev_signature, settle=self.settle,
                require_idle_panel=self.require_idle_panel)
            if not readiness.ready:
                decision = {"status": "not_ready", "kind": "none",
                            "reason": "; ".join(readiness.reasons)}
            else:
                tracking = self._card_tracker.observe({
                    "hand": hand_data,
                    "readiness": {"ready": readiness.ready},
                    "context": asdict(context),
                    "panel": None if panel is None else {"status": panel.status}})
                cards = [Card(rank, suit) for rank, suit in vote.cards]
                if self.tutorial:
                    informants = tuple(informants)
                    advice_key = (tuple(vote.cards), context,
                                  tracking.round_id, tracking.status,
                                  tuple((item.get("id"), json.dumps(item.get("effects"), sort_keys=True))
                                        for item in informants),
                                  None if hand_levels is None else tuple(sorted(hand_levels.items())),
                                  two_pair_play_count)
                    if advice_key != self._advice_key:
                        self._advice_key = advice_key
                        kwargs = {"remaining": tracking.remaining}
                        if informants:
                            kwargs["informants"] = informants
                        if hand_levels is not None:
                            kwargs["hand_levels"] = hand_levels
                        if two_pair_play_count is not None:
                            kwargs["two_pair_play_count"] = two_pair_play_count
                        self._advice = advise(cards, self.rules, context, **kwargs)
                    advice = self._advice
                    decision = asdict(advice)
                    decision["explanation"] = advice.explanation
                else:
                    decision = asdict(choose_action(cards, self.rules, context))
                decision["indices"] = list(decision["indices"])
                if "core_indices" in decision:
                    decision["core_indices"] = list(decision["core_indices"])
        if not reached_readiness:
            self._prev_signature = None            # settle 要求「連續」觀察，中斷就重來
        if tracking is None:
            tracking = self._card_tracker.observe({
                "hand": hand_data,
                "readiness": None if readiness is None else {"ready": readiness.ready},
                "context": None if context is None else asdict(context),
                "panel": None if panel is None else {"status": panel.status},
            })
        return {
            "schema_version": 3,
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "dry_run": True,
            "source": dict(source or {}),
            "hand": hand_data,
            "panel": None if panel is None else {
                "status": panel.status,
                "raw_chuanwen": panel.raw_chuanwen,
                "raw_credibility": panel.raw_credibility,
                "left_score": panel.left.score, "left_margin": panel.left.margin,
                "right_score": panel.right.score, "right_margin": panel.right.margin,
            },
            "hud": None if hud is None else {
                "status": hud.status, "my_score": hud.my_score, "target": hud.target,
                "my_confidence": hud.my.score, "my_margin": hud.my.margin,
                "target_confidence": hud.target_reading.score,
                "target_margin": hud.target_reading.margin,
            },
            "counters": None if counters is None else {
                "status": counters.status,
                "plays_left": counters.plays_left,
                "discards_left": counters.discards_left,
                "play_confidence": counters.play.score,
                "play_margin": counters.play.margin,
                "discard_confidence": counters.discard.score,
                "discard_margin": counters.discard.margin,
            },
            "readiness": None if readiness is None else {
                "ready": readiness.ready, "reasons": list(readiness.reasons)},
            "context": None if context is None else asdict(context),
            "tracking": {"status": tracking.status, "round_id": tracking.round_id,
                         "seen": len(tracking.seen),
                         "remaining": None if tracking.remaining is None
                         else len(tracking.remaining), "reason": tracking.reason,
                         "played": [tuple(card) for card in tracking.played],
                         "destroyed": [(card.rank, card.suit) for card in tracking.destroyed]},
            "decision": decision,
        }


class JsonlLogger:
    def __init__(self, path):
        self.path = Path(path)

    def write(self, record: dict) -> None:
        if not record.get("dry_run"):
            raise ValueError("shadow logger accepts dry-run records only")
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open("a", encoding="utf-8") as stream:
            stream.write(json.dumps(record, ensure_ascii=False, separators=(",", ":")) + "\n")
            stream.flush()
