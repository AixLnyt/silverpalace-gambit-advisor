<p align="center">
  <img src="docs/assets/logo.png" width="220" alt="Silver Palace Gambit Advisor">
</p>

<h1 align="center">Silver Palace Gambit Advisor<br>白銀之城：紅藤秘弈顧問</h1>

<p align="center">
  A read-only live advisor for Silver Palace's Red Vine duel. It recognizes cards and duel values, then uses a transparent overlay for play, discard and reviewed shop suggestions. The player performs every action.
</p>

<p align="center">
  《白銀之城》「紅藤秘弈」唯讀即時顧問：提供出牌、棄牌與已審核的購買提示，不自動控制遊戲。
</p>

<p align="center">
  <img alt="platform" src="https://img.shields.io/badge/platform-Windows-0078D6">
  <img alt="language" src="https://img.shields.io/badge/Python-3-3776AB">
  <img alt="docs" src="https://img.shields.io/badge/docs-zh--TW%20%7C%20EN-blue">
  <img alt="status" src="https://img.shields.io/badge/status-WIP-D96D2B">
  <img alt="license" src="https://img.shields.io/badge/license-MIT-4C9A2A">
</p>

<p align="center">
  <a href="README.md">繁體中文</a> | <b>English</b>
</p>

<p align="center">
  <sub>Unofficial • read-only screen recognition • no automatic clicks • rules and informant effects remain under validation</sub>
</p>

> [!WARNING]
> This project is not affiliated with the game publisher. It does not access game memory, inject code or perform actions for the player, but you must decide whether screen capture and overlays comply with the game's rules and use it at your own risk. Game updates may break recognition.

## Contents

- [Features and progress](#features-and-progress)
- [Quick start](#quick-start)
- [Usage](#usage)
- [Project layout](#project-layout)
- [Documentation](#documentation)
- [Related project](#related-project)
- [Development and tests](#development-and-tests)
- [Data sources and acknowledgements](#data-sources-and-acknowledgements)
- [Disclaimer](#disclaimer)
- [License](#license)

## Features and progress

✅ Done / supported　🚧 In progress or partial　❌ Not supported

| Feature | Description | Status |
|---|---|---|
| Card and duel recognition | Eight-card hand, current/target score, and play/discard counters | ✅ |
| Play/discard advice | Green to play, red to discard, yellow for the scoring core to keep | 🚧 Deterministic hands and verified rules only |
| Desk-side service | Four informant/lager options, Secret Clue prices, current Secret Clue balance and informant capacity; catalog-constrained OCR for unknown names | ✅ Fixed Traditional Chinese layout |
| Purchase advice | Conservative advice for 19 effect-reviewed informants and two default lagers; lagers do not require empty informant slots | 🚧 Conservative priorities |
| Reroll/next round | Uses the 23-clue threshold and dynamic reroll cost when no purchase is recommended | ✅ Fixed Traditional Chinese layout |
| Fail-closed behavior | No card markers for incomplete recognition, ambiguous rules or unrecognized/unsupported held informants | ✅ |
| Read-only overlay | Click-through, hidden outside the game, no mouse or keyboard input | ✅ |
| Held-informant scoring | Held recognition, cross-screen recovery and scoring-even-card bonuses for 偶合之冠 | 🚧 Other informants need real samples |
| Automatic play/purchases | This is a teaching advisor, not an automation script | ❌ |

## Quick start

Requirements: Windows, Python 3, PC Silver Palace, and a game window titled exactly `SilverPalace`. The current focus is the Traditional Chinese UI and verified eight-card layout.

```powershell
git clone https://github.com/AixLnyt/silverpalace-gambit-advisor.git
cd silverpalace-gambit-advisor
py -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt -r requirements-win.txt
.\.venv\Scripts\python.exe -m tools.advisor
```

Unknown informant/lager names in desk-side service can optionally use Tesseract `chi_tra` OCR. Without it, recognition fails closed and existing image templates continue to work.

## Usage

1. Start the game and advisor, then return to a Red Vine hand or desk-side service screen.
2. Follow the overlay colors and perform every play, discard, purchase and round transition yourself.
3. No marker means the observation is incomplete or the result depends on unverified rules; it does not mean an automatic action is pending.
4. Press `Ctrl+C` to stop. The overlay hides when another window is active.

The advisor compares every still-possible rule assignment and offers card advice only when the hand type, score and best action agree. With an exact remaining deck from complete same-round tracking, discard advice also uses rule-invariant sampling; interrupted or inconsistent tracking falls back to the original strategy. After a purchase, card advice pauses for that process because held informants are not tracked yet; this avoids scores that ignore informant effects.

## Project layout

```text
.
├── app/               Tk transparent overlay and desk-side runtime
├── brain/             Hands, scoring, rule enumeration and shop decisions
├── core/              Capture, normalization and card/HUD/shop vision
├── lang/zh-Hant/      Image templates, rules and complete informant/lager catalog
├── tests/             Unit tests, recorded replays and visual fixtures
├── tools/             Advisor, calibration, template and catalog utilities
├── docs/              Bilingual public docs and project assets
├── requirements*.txt  Python and Windows capture dependencies
└── LICENSE            MIT License
```

## Documentation

| Document | Contents |
|---|---|
| [Current status and limitations](docs/STATUS.en.md) ([繁體中文](docs/STATUS.md)) | Support, verification results and integration gates |
| [Changelog](CHANGELOG.en.md) ([繁體中文](CHANGELOG.md)) | Public feature and documentation changes |
| [Contributing and commits](CONTRIBUTING.en.md) ([繁體中文](CONTRIBUTING.md)) | Bilingual docs, status labels and commit format |

## Related project

- [Gloaming02/silverpalace-auto](https://github.com/Gloaming02/silverpalace-auto) is Gloaming02's Red Vine automation project, with automatic play, discard, purchases, retries and strategy simulation. This project checked selected informant effects and purchase weights against pinned commit `4adeadae`; it does not use that project's automation flow.

## Development and tests

```powershell
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m tools.advisor --seconds 3
```

Current full result: **486 passed, 5 skipped, 2 xfailed**. The two xfails cover FIVE／FLUSH_FIVE hands that still lack real observations; see [current status and limitations](docs/STATUS.en.md).

## Data sources and acknowledgements

- Duel frames, scores and action results come from the author's own live observations and recorded replays.
- Thanks to [alt3ri/SilverPalace_Data](https://github.com/alt3ri/SilverPalace_Data) for its game data and effect resources. This project uses the pinned commit `4d0e8c8915aa4e571c1daaea369494e05bf82687` to check the names, Secret Clue prices and effects of informants and lagers in desk-side service.
- Thanks to everyone who helps verify game rules, report recognition issues and improve the bilingual documentation.

## Disclaimer

This is an unofficial player-made tool, unaffiliated with Silver Palace's developer or publisher. It does not guarantee correct recognition for every duel, item, resolution or game version, nor that third-party screen tools comply with every official rule. Use it at your own risk. The project will be adjusted or removed if requested by the rights holders.

## License

Released under the [MIT License](LICENSE). Rights to the game name, trademarks, characters, cards and related assets belong to their respective owners and are not covered by this license.
