<p align="center">
  <img src="docs/assets/logo.png" width="220" alt="白銀之城：紅藤秘弈顧問">
</p>

<h1 align="center">白銀之城：紅藤秘弈顧問<br>Silver Palace Gambit Advisor</h1>

<p align="center">
  《白銀之城》「紅藤秘弈」的唯讀即時顧問：辨識手牌與牌局數值，以透明覆層提示出牌、棄牌及已審核的桌邊購買建議，所有操作仍由玩家完成。
</p>

<p align="center">
  Read-only live advisor for Silver Palace's Red Vine duel: visual play, discard and reviewed shop suggestions without controlling the game.
</p>

<p align="center">
  <img alt="platform" src="https://img.shields.io/badge/platform-Windows-0078D6">
  <img alt="language" src="https://img.shields.io/badge/Python-3-3776AB">
  <img alt="docs" src="https://img.shields.io/badge/docs-zh--TW%20%7C%20EN-blue">
  <img alt="status" src="https://img.shields.io/badge/status-WIP-D96D2B">
  <img alt="license" src="https://img.shields.io/badge/license-MIT-4C9A2A">
</p>

<p align="center">
  <b>繁體中文</b> | <a href="README.en.md">English</a>
</p>

<p align="center">
  <sub>非官方工具・唯讀畫面辨識・不自動點擊・規則與知情者效果仍在逐步驗證</sub>
</p>

> [!WARNING]
> 本專案與遊戲官方無關。雖然不讀寫記憶體、不注入遊戲，也不代替玩家操作，畫面擷取與覆層是否完全符合官方規範仍請自行判斷，使用風險自負。遊戲更新可能造成辨識失效。

## 目錄

- [功能與進度](#功能與進度)
- [快速開始](#快速開始)
- [使用方式](#使用方式)
- [專案結構](#專案結構)
- [文件](#文件)
- [相關專案說明](#相關專案說明)
- [開發與測試](#開發與測試)
- [資料來源與致謝](#資料來源與致謝)
- [免責聲明](#免責聲明)
- [授權](#授權)

## 功能與進度

✅ 已完成／支援　🚧 開發中或僅部分支援　❌ 尚未支援

| 功能 | 說明 | 狀態 |
|---|---|---|
| 手牌與牌局辨識 | 辨識八張手牌、目前／目標分數、出牌與棄牌次數 | ✅ |
| 出牌／棄牌建議 | 綠框表示打出、紅框表示棄掉、黃框表示保留的牌型核心 | 🚧 僅確定型牌與已驗證規則 |
| 桌邊服務 | 辨識四個知情者／拉格選項、秘密線索價格、目前秘密線索數量與知情者欄位；未知名稱使用目錄約束 OCR | ✅ 繁中固定版面 |
| 購買建議 | 對 19 名已核對效果的知情者及兩種預設拉格提供保守建議；拉格不受知情者欄位占用限制 | 🚧 保守優先順序 |
| 更換／下一回合 | 無可買項目時依 23 線索門檻與動態更換成本提供建議 | ✅ 固定繁中版面 |
| 安全降級 | 辨識不完整、規則分歧或持有未辨識／未支援的知情者時停止牌面標記 | ✅ |
| 唯讀覆層 | 點擊穿透、離開遊戲自動隱藏，不傳送滑鼠或鍵盤輸入 | ✅ |
| 持有知情者計分 | 已支援偶合之冠的持有辨識、跨畫面恢復與偶數計分牌加成 | 🚧 其餘知情者待真實樣本 |
| 自動出牌／購買 | 本專案定位為教學顧問，不是自動操作腳本 | ❌ |

## 快速開始

需求：Windows、Python 3、PC 版《白銀之城》，遊戲視窗標題必須是 `SilverPalace`。目前以繁體中文介面及已驗證的八張手牌版面為主。

```powershell
git clone https://github.com/AixLnyt/silverpalace-gambit-advisor.git
cd silverpalace-gambit-advisor
py -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt -r requirements-win.txt
.\.venv\Scripts\python.exe -m tools.advisor
```

桌邊服務中知情者／拉格的未知名稱可選用 Tesseract `chi_tra` OCR；未安裝時會安全降級，不影響原有圖像模板辨識。

## 使用方式

1. 啟動遊戲與顧問，回到紅藤秘弈手牌或桌邊服務畫面。
2. 依覆層顏色查看建議，並由自己完成出牌、棄牌、購買及換局。
3. 沒有標記代表目前資料不足或結果仍受未驗證規則影響，不是要求等待自動操作。
4. 按 `Ctrl+C` 結束；切到其他視窗時覆層會自動隱藏。

顧問會比較所有仍可能的規則組合，只有牌型、分數與最佳選擇一致時才給出牌面建議。完整同回合追蹤能提供剩餘牌庫時，棄牌也會使用跨規則一致的取樣結果；追蹤中斷或不一致就回到原策略。購買後因尚未追蹤持有知情者，本次程式的牌面建議會暫停，避免顯示忽略知情者效果的錯誤分數。

## 專案結構

```text
.
├── app/               Tk 透明覆層與桌邊執行流程
├── brain/             牌型、計分、規則列舉與購買決策
├── core/              畫面擷取、標準化及手牌／HUD／商店辨識
├── lang/zh-Hant/      圖像模板、規則資料與完整知情者／拉格目錄
├── tests/             單元測試、錄製回放與視覺 fixtures
├── tools/             Advisor、校準、模板與目錄工具
├── docs/              雙語公開文件與專案素材
├── requirements*.txt  Python 與 Windows 擷取相依套件
└── LICENSE            MIT 授權
```

## 文件

| 文件 | 內容 |
|---|---|
| [目前狀態與限制](docs/STATUS.md)（[English](docs/STATUS.en.md)） | 支援範圍、驗證結果及後續整合門檻 |
| [更新紀錄](CHANGELOG.md)（[English](CHANGELOG.en.md)） | 對外功能與文件變更 |
| [貢獻與提交規範](CONTRIBUTING.md)（[English](CONTRIBUTING.en.md)） | 雙語文件、狀態標記與 commit 格式 |

## 相關專案說明

- [Gloaming02/silverpalace-auto](https://github.com/Gloaming02/silverpalace-auto) 是 Gloaming02 開發的紅藤秘弈自動操作專案，包含出牌、棄牌、購買、重試與策略模擬。本專案以固定版本 `4adeadae` 核對部分知情者效果與購買權重，沒有採用其自動操作流程。

## 開發與測試

```powershell
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m tools.advisor --seconds 3
```

目前完整結果：**486 passed、5 skipped、2 xfailed**。兩個 xfail 對應尚缺真實資料的 FIVE／FLUSH_FIVE 牌型；細節見[目前狀態與限制](docs/STATUS.md)。

## 資料來源與致謝

- 牌局畫面、分數與操作結果來自作者自己的實機遊戲觀察及錄製回放。
- 感謝 [alt3ri/SilverPalace_Data](https://github.com/alt3ri/SilverPalace_Data) 提供遊戲資料與效果資源。本專案以固定版本 `4d0e8c8915aa4e571c1daaea369494e05bf82687` 核對桌邊服務中知情者／拉格的名稱、秘密線索價格及效果。
- 感謝所有協助確認遊戲規則、回報辨識問題與改善雙語文件的使用者。

## 免責聲明

這是玩家自製的非官方工具，與《白銀之城》開發商及發行商無關。專案不保證所有牌局、商品、解析度或遊戲版本都能正確辨識，也不保證第三方畫面工具一定符合官方規範。請自行判斷並承擔使用風險；如官方要求，將配合調整或下架。

## 授權

本專案以 [MIT License](LICENSE) 授權。遊戲名稱、商標、角色、卡牌與相關素材的權利屬於其權利人，不在本授權範圍內。
