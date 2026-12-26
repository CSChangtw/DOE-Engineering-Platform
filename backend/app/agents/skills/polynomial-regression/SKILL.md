---
id: S06
name: polynomial-regression
version: 1.0.0
category: doe-design
engine: app.doe_engine.optimal
description: 多項式迴歸設計（polynomial_regression）的模型階數、D／I 準則與次數。次數受限、含類別因子或有因子限制時使用。
---

# 目的
先決定要配適的多項式模型，再由電腦挑選最適合估計該模型的試驗點。

# 適用
- 1–8 個因子，可混用連續與類別。
- 試驗次數受限，或因子之間有限制，標準設計放不進去。
- 需要三次模型。

# 限制
- 設計只對指定的模型最佳。模型選錯，試驗點可能不足以看出來，所以要保留重複點。
- 搜尋得到的是找到的最佳解，不保證是全域最佳，也不保證正交。

# 選項
- `model`：`linear`、`quadratic`（預設）、`cubic`。
- `interactions`：預設 true。
- `criterion`：`D`（預設）使係數估計最準；`I` 使整個範圍的平均預測誤差最小，以預測或最佳化為目的時選它。
- `runs`：總次數（含重複點），預設為模型項數 + 3 + `repeats`。
- `repeats`：預設 3，用來估計純誤差。使用者要求減少次數時，優先檢討模型，不要先拿掉重複點。
- `candidate_levels`：每個連續因子的候選水準數，預設 3，三次模型為 5。

全為連續因子、二次模型加交互作用時的預設次數：

| 因子數 | 試驗次數 |
|---|---|
| 2 | 12 |
| 3 | 16 |
| 4 | 21 |
| 5 | 27 |
| 6 | 34 |

# 範例
```json
{"method": "polynomial_regression",
 "factors": [{"name": "水膠比", "low": 0.35, "high": 0.5},
             {"name": "爐石粉", "unit": "%", "low": 20, "high": 60},
             {"name": "養護", "type": "categorical", "levels": ["水養", "蒸養"]}],
 "design_options": {"model": "quadratic", "criterion": "I", "runs": 18}}
```
共 18 次試驗。

# 分析
分析模型與設計時指定的模型一致。要用更高階的模型，須先確認試驗點足夠；平台會拒絕無法估計的模型。
