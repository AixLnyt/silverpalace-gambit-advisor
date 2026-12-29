# Current status and limitations

[繁體中文](STATUS.md) | **English**

[← Back to project home](../README.en.md)

Updated: 2026-12-29. This page summarizes user-facing status. Detailed vision experiments, development handoffs and raw observations remain local and are not published in the public repository.

## Verification

- Full suite: **621 passed, 5 skipped, 2 xfailed**.
- Two xfails: FIVE／FLUSH_FIVE still lack real observations.
- Same-round tracking remained available for all 1,689 stable replay observations. Five of six unique discard decisions adopted rule-invariant sampled indices; one retained its original advice.
- All 28/28 latest desk-side frames read reroll cost 4 and recommend reroll; the read-only live advisor displayed the same recommendation. A second 28/28 post-reroll set reads balance 19 and cost 5, then recommends next round.
- After purchasing 偶合之冠, all 72 desk-side and 60 duel frames read its held name and 1/5 inventory. The name survives an advisor restart; live advice correctly selected J/J/7/7 two pair for 148.
- Original desk-side recording: all 28/28 frames read four informant/lager options, their Secret Clue prices, the current balance of 57 Secret Clues and 0/5 informants correctly, retaining the 二進之冠 recommendation.
- Second desk-side recording: all 28/28 frames read 孤獨拉格, 生息 and 衰變, their prices, 23 Secret Clues and the 0/5 informant inventory correctly.
- Live gameplay verified play/discard rectangles, click-through behavior, foreground-based hiding and the Chinese explanation panel.

## Verified scope

- Windows, Traditional Chinese and the fixed eight-card layout.
- WGC game capture; existing layouts at 2560×1440 and 3440×1440.
- Hand, HUD score/target, play/discard counters, desk-side informants/lagers and their Secret Clue prices.
- Play/discard advice whose result is invariant across every still-possible rule.
- Conservative purchase advice with an empty informant inventory; purchases and round transitions remain manual.
- Held-icon recognition, cross-screen inventory recovery and +4 credibility per scoring even card for 偶合之冠.
- Held-icon, multi-slot and observed-session-purchase growth scoring for 雙射、節律、孤行之冠; restarts, sales and missed plays restore fail-closed behavior.
- Same-suit straight growth for 籠絡 and reroll-driven dual-attribute growth for 好事之徒, including purchase inference, merged suits and reroll-cost gap handling.
- Remaining-discard multiplier growth and restored shop advice for 苦修, plus one-play-win multiplier growth for 兩面派, using final counters only after reliable, explicit round progression.
- 初衷之冠 only affects secret clues and is now classified as resource-only rather than blocking scoring.
- Purchase inference and per-hand scoring for all nine lagers; only unique purchases upgrade a hand, while ambiguous transitions or unresolved shop exits block potentially affected hands.
- 公信之冠 scoring uses the complete tracked hand-level sum and fails closed if any level is unknown.
- After an observed purchase, 偏愛之冠 tracks two-pair plays across ordinary rounds and upgrades the fourth play before scoring it.
- Tracked play/reroll growth for 雙射、節律、孤行、籠絡、好事之徒 survives ordinary rounds; sales, missed frames and new games still invalidate it.
- Held-icon recognition and ×0.1-per-seal growth for 火漆收藏家, including transient OCR gaps and persistence across ordinary rounds.
- 奸細 gains ×0.3 credibility per exactly observed destroyed J/Q/K. A real 衰變 recording confirmed K changing ×1→×1.3; growth persists across ordinary rounds and repeated partial-hand frames do not count twice.
- 全成就者 gains ×0.3 credibility per distinct current-deck mark type. Exact seal purchases and uses update the type set without double-counting; destruction and unknown uses fail closed.
- 儲君之冠 adds +3 Chuanwen and +2 credibility per unenhanced scoring card. A real level-2 Q/Q/9/9 two-pair recording scored the predicted 1320; observed card enhancement disables the bonus.

## Remaining work

1. Held-icon recognition, run-state tracking and effect scoring for the remaining informants.
2. More hand sizes, selection layouts, resolutions and game languages.
3. Real cases for rare hands, special scoring rules and remaining informants/lagers.
4. Additional nonempty-inventory purchase policies.
5. Automatic clicking and play are not current project goals.

## Safety boundary

Card advice stops when recognition is incomplete, rule results are uncertain, or unrecognized/unsupported held informants are detected. Desk-side OCR runs only after an independent screen marker matches and image templates do not recognize a name. No purchase is recommended unless the name has a unique informant/lager catalog match.

External projects and data sources are listed respectively under [related project](../README.en.md#related-project) and [data sources and acknowledgements](../README.en.md#data-sources-and-acknowledgements).
