# Contributing and commit conventions

[繁體中文](CONTRIBUTING.md) | **English**

## Bilingual and public documentation

- Public documents require corresponding Traditional Chinese and English versions. Every Markdown or changelog addition/change must update both.
- `README.md` is Traditional Chinese and `README.en.md` is English; files under `docs/` follow the same convention.
- `HANDOFF.md`, `reports/`, and `data/OBSERVATIONS.md` are local development material and must not be committed publicly.
- External automation projects belong in the README related-project section. Credit game-data sources under data sources and acknowledgements, with their specific use stated clearly.

## Work status labels

Use these consistently in documentation, work items and progress reports:

- ✅ Done / supported
- 🚧 In progress / under development
- ❌ Unsupported / incomplete

## Commit format

Every local and historical commit uses the following format, with the description in Traditional Chinese:

```text
<type>(<scope>): <繁體中文說明>
```

The optional `scope` identifies a module such as `advisor`, `vision`, `score`, or `ui`; omit it when no clear module applies.

| Type | Meaning | When to use | Example |
|---|---|---|---|
| feat | Feature | New feature or module | feat(sound): 新增鋼琴音效功能 |
| fix | Bug fix | Fix a bug, crash or error | fix(audio): 修復音效播放延遲問題 |
| docs | Documentation | Docs, comments or README | docs: 更新 API 使用說明 |
| style | Style | UI or formatting without behavior changes | style(ui): 調整按鈕配色與間距 |
| refactor | Refactor | Improve structure without changing behavior | refactor(audio): 重構音效管理類別 |
| perf | Performance | Improve speed or reduce resource usage | perf(image): 優化圖片載入速度 |
| test | Tests | Add or modify test cases | test(sound): 新增音效播放單元測試 |
| build | Build | Build process or dependencies | build: 更新 Gradle 版本至 8.0 |
| ci | CI | GitHub Actions or CI/CD | ci: 新增 GitHub Actions 自動測試 |
| chore | Maintenance | Other non-code maintenance | chore: 更新 .gitignore |
| revert | Revert | Revert an earlier commit | revert: 還原 feat(sound) 提交 |
| init | Initialization | Project creation or initial setup | init: 初始化專案架構 |

Do not use English imperative subjects, untyped subjects, or vague messages such as `Update ...`.
