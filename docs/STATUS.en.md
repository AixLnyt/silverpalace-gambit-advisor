# Current status and limitations

[繁體中文](STATUS.md) | **English**

[← Back to project home](../README.en.md)

Updated: 2026-12-22. This page summarizes user-facing status. Detailed vision experiments, development handoffs and raw observations remain local and are not published in the public repository.

## Verification

- Full suite: **486 passed, 5 skipped, 2 xfailed**.
- Two xfails: FIVE／FLUSH_FIVE still lack real observations.
- Original desk-side recording: all 28/28 frames read four offers, prices, 57 currency and 0/5 informants correctly, retaining the 二進之冠 recommendation.
- Live gameplay verified play/discard rectangles, click-through behavior, foreground-based hiding and the Chinese explanation panel.

## Verified scope

- Windows, Traditional Chinese and the fixed eight-card layout.
- WGC game capture; existing layouts at 2560×1440 and 3440×1440.
- Hand, HUD score/target, play/discard counters, shop offers and prices.
- Play/discard advice whose result is invariant across every still-possible rule.
- Conservative purchase advice with an empty informant inventory; purchases and round transitions remain manual.

## Remaining work

1. Held-informant recognition, run-state tracking and item-effect scoring.
2. More hand sizes, selection layouts, resolutions and game languages.
3. Real cases for rare hands, special scoring rules and remaining items.
4. Reroll, next-round and nonempty-inventory purchase strategies.
5. Automatic clicking and play are not current project goals.

## Safety boundary

Card advice stops when recognition is incomplete, rule results are uncertain or held informants are detected. Shop OCR runs only after an independent shop marker matches and image templates do not recognize a title. No purchase is recommended unless the title has a unique catalog match.

External data and pinned commits are listed only in the [differences and reference-scope table](../README.en.md#differences-from-other-projects).
