# Agent Architecture

程式在 `backend/app/agents/`，說明見 `documentation/AGENT.md`。

- `master_agent.py`：對話迴圈、用量上限、提案的確認與執行。
- `tools.py`：可讀取的資料與可提出的動作。
- `instructions.py`：固定指示與版本。
- `skills/`：各 Skill 的 `SKILL.md`。

## 邊界
Agent 不直接計算 ANOVA、迴歸係數、設計矩陣或最佳化數值；所有數值結果由已測試的 Python 引擎產生。Agent 也不能直接寫入資料，只能提出由使用者確認的動作。
