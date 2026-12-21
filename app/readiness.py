"""決策前的就緒檢查（純函式，無 I/O）。

`HandVote.complete` 只表示「每格都讀到點數與花色且多幀一致」。它不代表：
  - 讀數經過獨立確認（兩個視角一致）           → HandVote.confirmed
  - 手牌張數是完整的（出牌後、補牌前會短暫少牌） → expected_hand_size
  - 沒有牌正被選取、畫面沒有在動畫中              → lifted／面板
  - HUD、按鈕計數在幾幀之間一致、且與上一次觀察相同 → 跨幀一致與 settle
實測依據：shadow 日誌 #288、#303 兩筆 6 張牌，frames_used=3/3、complete=True，
此時 HUD 分數已更新、新牌尚未補上。
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Readiness:
    ready: bool
    reasons: tuple = ()


def _disagree(frames, key) -> bool:
    keys = [key(f) for f in frames if f is not None]
    return any(k != keys[0] for k in keys[1:])


def assess_readiness(vote, *, hud_frames=(), counter_frames=(), panel=None,
                     expected_hand_size=8, previous_signature=None, settle=False,
                     require_idle_panel=False):
    """回傳 (Readiness, signature)。signature 由呼叫端保存，下一次觀察時傳回 previous_signature。

    HUD／計數器「不存在」不在這裡處理（那是 missing_context 的職責）；
    這裡只檢查它們在幀與幀之間是否**互相矛盾**。"""
    reasons = []
    if not vote.confirmed:
        bad = [i for i, s in enumerate(vote.slots) if not s.confirmed]
        reasons.append(f"cards not independently confirmed: slots {bad}")
    if expected_hand_size is not None and vote.n_cards != expected_hand_size:
        reasons.append(f"hand has {vote.n_cards} cards, expected {expected_hand_size}")
    if any(s.lifted for s in vote.slots):
        reasons.append("cards are currently selected (raised)")
    if hud_frames and _disagree(hud_frames, lambda f: (f.status, f.my_score, f.target)):
        reasons.append("hud differs across frames")
    if counter_frames and _disagree(counter_frames,
                                    lambda f: (f.status, f.plays_left, f.discards_left)):
        reasons.append("counters differ across frames")
    if require_idle_panel and panel is not None and panel.status != "no_panel":
        reasons.append(f"central panel is active ({panel.status})")
    h = hud_frames[-1] if hud_frames else None
    c = counter_frames[-1] if counter_frames else None
    sig = (tuple(vote.cards),
           None if h is None else (h.my_score, h.target),
           None if c is None else (c.plays_left, c.discards_left))
    if settle and previous_signature != sig:
        reasons.append("not settled: first observation, or the state changed since the previous one")
    return Readiness(not reasons, tuple(reasons)), sig
