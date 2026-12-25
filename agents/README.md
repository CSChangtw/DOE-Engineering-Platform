# Agent Architecture

## DOE Master Agent
- 解析研究問題與實驗目標。
- 確認反應值、因子、水準、限制及可用資源。
- 建議方法並說明理由與限制。
- 編排 Skills 與 Python 工具呼叫。
- 彙整結果，標示不確定性與需要人工核准的步驟。

## 邊界
Agent 不直接計算 ANOVA、迴歸係數、設計矩陣或最佳化數值；所有數值結果由已測試的 Python 引擎產生。
