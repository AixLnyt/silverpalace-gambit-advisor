# 貢獻與提交規範

**繁體中文** | [English](CONTRIBUTING.en.md)

## 雙語與公開文件

- 對外文件需同時提供繁體中文與英文對應版本；新增或修改 Markdown、Changelog 時必須同步更新。
- `README.md` 為繁中版，`README.en.md` 為英文版；`docs/` 內採相同命名方式。
- `HANDOFF.md`、`reports/`、`data/OBSERVATIONS.md` 是本機開發資料，不提交公開 repo。
- 外部自動化專案集中列於 README 的相關專案說明；遊戲資料來源則在資料來源與致謝具名感謝並標示用途。

## 工作狀態標記

文件、工作項目與進度報告統一使用：

- ✅ 已完成／支援
- 🚧 開發中／施工中
- ❌ 不支援／未完成

## Commit 格式

所有本機與歷史 commit 一律使用以下格式，說明文字使用繁體中文：

```text
<type>(<scope>): <中文說明>
```

`scope` 可依模組選用，例如 `advisor`、`vision`、`score`、`ui`；沒有明確模組時省略。

| Type | 中文說明 | 使用時機 | 範例 |
|------|---------|----------|------|
| feat | 新功能 | 新增功能、新增模組 | feat(sound): 新增鋼琴音效功能 |
| fix | 修復錯誤 | 修正 bug、閃退、錯誤 | fix(audio): 修復音效播放延遲問題 |
| docs | 文件 | 更新文件、註解、README | docs: 更新 API 使用說明 |
| style | 格式/樣式 | UI 調整、程式碼格式化、不影響功能的修改 | style(ui): 調整按鈕配色與間距 |
| refactor | 重構 | 改善程式架構但不改變功能 | refactor(audio): 重構音效管理類別 |
| perf | 效能優化 | 提升執行效率、降低資源消耗 | perf(image): 優化圖片載入速度 |
| test | 測試 | 新增或修改測試案例 | test(sound): 新增音效播放單元測試 |
| build | 建置系統 | 修改建置流程、相依套件 | build: 更新 Gradle 版本至 8.0 |
| ci | 持續整合 | CI/CD 相關設定 | ci: 新增 GitHub Actions 自動測試 |
| chore | 雜項 | 其他不影響程式碼的修改 | chore: 更新 .gitignore |
| revert | 還原 | 還原先前的提交 | revert: 還原 feat(sound) 提交 |
| init | 初始化 | 專案建立、初始設定 | init: 初始化專案架構 |

不要再用英文命令式標題、無 type 標題或 `Update ...` 這類無法辨識用途的提交說明。
