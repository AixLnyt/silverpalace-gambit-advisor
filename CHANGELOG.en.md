# Changelog

[繁體中文](CHANGELOG.md) | **English**

This file records public feature, documentation and usage changes. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), with Semantic Versioning.

## [Unreleased]

### Added

- Eight-card hand, score/target and play/discard counter recognition for Red Vine duels.
- Read-only play/discard overlay advice for deterministic hands and verified rules.
- Same-round full-hand tracking and rule-invariant sampled discard advice when the exact remaining deck is available.
- Complete desk-side informant/lager catalog, unknown-name OCR and conservative purchase advice.
- Dynamic desk-side reroll-cost recognition and reroll/next-round advice when no purchase is recommended; default lagers no longer require empty informant slots.
- Hand-level tracking for all nine lagers; unique purchases (including an immediate reroll) apply verified upgrades, while ambiguous transitions block only potentially affected hand types.
- 公信之冠 now adds credibility from the complete tracked hand-level sum and fails closed when any level is unknown.
- After an observed purchase, 偏愛之冠 tracks two-pair plays across ordinary rounds and upgrades the fourth play before scoring it.
- Held-icon and seal-use tracking for 火漆收藏家; each consumed seal adds ×0.1 credibility and the multiplier persists across ordinary rounds.
- Held-icon and destroyed-person tracking for 奸細; each destroyed J/Q/K adds ×0.3 credibility, persists across ordinary rounds, and adjusts the expected hand size after confirmed destruction.
- Held-icon and distinct-mark tracking for 全成就者; each exactly consumed mark type adds ×0.3 credibility once, while unknown sources and possible mark removal fail closed.
- Held-icon recognition and unenhanced scoring-card bonuses for 儲君之冠: +3 Chuanwen and +2 credibility each, disabled conservatively after observed card enhancement.
- Tracked play/reroll growth for 雙射、節律、孤行、籠絡、好事之徒 now survives ordinary round boundaries; sales, missed frames and new games still invalidate it.
- Desk-side/duel held-icon recognition, purchase-name tracking and scoring-even-card credibility bonuses for 偶合之冠.
- Held-icon, multi-slot and session-purchase growth scoring for 雙射、節律、孤行之冠; observed plays accumulate values, while restarts, sales and missed transitions still suppress advice.
- Restored the reviewed shop weight for 苦修 and classified 初衷之冠 as resource-only so it no longer blocks card advice.
- Remaining-discard growth for 苦修 and one-play-win growth for 兩面派, driven only by reliable final counters on explicit round progression.
- Straight/three-suit growth for 籠絡 and reroll-cost-tracked Chuanwen/credibility-multiplier growth for 好事之徒, including merged suits and missed-frame fail-closed handling.
- Scoring-odd-card Chuanwen bonuses for 奇巧之冠, plus matching-suit scoring-card credibility bonuses for 霜雪、血薔、金月、長風之冠.
- Hand-type, exact scored-card-count and remaining-discard effects for 孿生、默契、二進、飽和集、窮途之冠、親與愛及順與從.
- Per-scored-K/Q credibility multipliers for 加冕.
- All-played-card scoring for 輻射, merged suit groups for 同盟, and dynamic nine-card readiness for 特權.
- Do not recommend 雙射之冠 or 苦修 in the shop until their required growth state is visible.
- Fixed hand-type bonuses for 鏡中、流淌、同樂、三位之冠 and the distinct-rank bonus for 相衝突集.
- Four-card straights/flushes, one-gap straights, and all-cards-as-persons modifiers.
- Odd, even and person-card retriggers.
- Shop recommendations for five immediate-enhancement seals.
- Hand-level scaling for 高等教育 and profitable-only 溢流 purchases.
- Resource-only informants no longer block play advice.
- Traditional Chinese and English README, status, contributing and changelog documents.
- Project logo and MIT License.

### Fixed

- Retry ambiguous whole-line OCR for short desk-side names in single-word mode, while still requiring a unique catalog match.
- Add the real small-font digit in post-reroll balance 19; all 28 new frames now read balance 19 and reroll cost 5, then recommend next round.
- Add the real small-font digit in balance 16 after buying 孤獨拉格, and fix a readiness-object type error in the card tracker.

### Security

- No mouse or keyboard input; the overlay hides automatically outside the game.
- Card advice stops for incomplete recognition, ambiguous rules or unrecognized/unsupported held informants.
- Internal handoffs, experiment reports, captures and logs are excluded from public releases.
