# Skills

17 個 Skill 的 `SKILL.md` 在 `backend/app/agents/skills/`，隨後端一起發布；清單與規則見 `documentation/AGENT.md`。

- `SKILL.md`：方法知識、適用條件、必要輸入、限制與工作流程。新增時可複製 `_template/SKILL.md`。
- 計算程式在 `backend/app/doe_engine/`、`statistics/` 與 `optimization/`，不放在 Skill 內；禁止以 AI 文字推算數值結果。
- 系統管理員可在網頁發布自訂版本，見 `documentation/AGENT.md`。
- 測試在 `backend/tests/`，包含 Skill 範例與引擎是否一致。

方法 Skill 與材料領域 Skill 分離；混凝土材料知識集中在 `concrete-materials`。
