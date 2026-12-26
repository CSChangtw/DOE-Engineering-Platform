# 多目標最佳化

以保存的分析模型與使用者公式，在試驗過的範圍內尋找整體最好的因子組合。

| 方法 | 路徑 | 說明 |
|---|---|---|
| POST | `/optimization` | 執行並保存最佳化 |
| GET | `/optimization?design_id=…` | 列出設計的最佳化 |
| GET | `/optimization/{id}` | 讀取結果 |
| POST | `/optimization/{id}/evaluate` | 試算其他因子組合，不會保存 |

```json
{
  "design_id": "DSN-0001",
  "criteria": [
    {"analysis_id": "ANL-0001", "goal": "maximize", "low": 42, "high": 56, "importance": 3},
    {"analysis_id": "ANL-0002", "goal": "range", "low": 16, "high": 22},
    {"name": "材料成本", "formula": "165 / [水膠比] * 2.8 + 40 * [強塑劑]", "goal": "minimize", "low": 1000, "high": 1600}
  ],
  "factor_limits": {"水膠比": {"low": 0.35}},
  "confirmation_batches": 3
}
```

## 滿意度（Derringer-Suich）

| `goal` | 滿意度 |
|---|---|
| `maximize` | `low` 以下為 0，`high` 以上為 1，中間線性 |
| `minimize` | `low` 以下為 1，`high` 以上為 0，中間線性 |
| `target` | 在 `target` 為 1，到 `low` 與 `high` 降為 0 |
| `range` | 硬性限制，不計入滿意度 |

整體滿意度為各目標滿意度依 `importance` 加權的幾何平均。任何目標超出可接受範圍，該組合就不採用；找不到可用組合時回傳 `DOE_INFEASIBLE_DESIGN` 與最接近的結果，不會自動放寬條件。

## 搜尋

- 範圍限於因子試驗過的上下限，且離中心不超過最遠的試驗點，避免外插。多個模型的範圍不同時取交集。
- 類別因子逐一檢查各水準組合：先以 Sobol 點篩選，再以差分演化與 Nelder-Mead 細算最有希望的 4 組。
- 配方設計的每個組合，各成分合計都等於設計的總量；試算時合計不符會被拒絕。
- 亂數種子固定，同樣的輸入會得到同樣的結果。
- Pareto 前緣為近似解，最多 60 點，只含符合所有要求的組合。

## 不確定性

各模型項目提供三種 95% 區間：平均值的信賴區間、單一新拌次的預測區間、`confirmation_batches` 個獨立拌次平均值的預測區間。區間只反映模型內的隨機誤差，不含模型形式錯誤，也未對多個項目同時成立做校正。公式項目視為確定值，沒有區間。

單一拌次的預測區間超出可接受界限時會提出警告。此時預測值雖然符合，實際拌和仍可能不合格。

## 公式

因子名稱加中括號，使用實際值；可用數值、`+ - * / **` 與括號。只能使用連續因子，不會當成程式執行。

計算方法與 R 比對的項目見 `backend/tests/reference/`；最佳解另與格點暴力搜尋比對。
