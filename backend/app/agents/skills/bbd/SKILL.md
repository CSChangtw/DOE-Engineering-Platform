---
id: S10
name: bbd
version: 1.0.0
category: doe-design
engine: app.doe_engine.box_behnken
description: Box-Behnken 設計（bbd）的適用條件與試驗次數。3–7 個連續因子建立二次模型，且不想試驗極端組合時使用。
---

# 目的
以三個水準建立二次模型，試驗點落在各邊中點與中心，不會出現所有因子同時極端的組合。

# 適用
- 3–7 個連續因子。
- 角落的組合做不出來或有風險，例如低水膠比同時最低強塑劑。
- 不希望試驗點超出 `low`／`high`。

# 不適用
- 關心角落的結果：角落沒有試驗過，預測誤差較大，改用 ccd 面心設計。
- 只有兩個因子：改用 ccd。
- 想先做一次模型再逐步擴充：改用 rsm 或 ccd。

# 選項
`center_points` 預設 3，用來估計純誤差。

| 因子數 | 試驗次數 |
|---|---|
| 3 | 15 |
| 4 | 27 |
| 5 | 43 |
| 6 | 51 |
| 7 | 59 |

# 範例
```json
{"method": "bbd",
 "factors": [{"name": "水膠比", "low": 0.35, "high": 0.5},
             {"name": "爐石粉", "unit": "%", "low": 20, "high": 60},
             {"name": "強塑劑", "unit": "%", "low": 0.6, "high": 1.4}],
 "design_options": {"center_points": 3}}
```
共 15 次試驗。

# 分析
- 用 `quadratic`。`canonical` 的讀法見 rsm。
- 最佳化的建議落在角落附近時要提醒：平台的搜尋範圍不超過最遠的試驗點，但該處仍沒有試驗過。
- 有因子限制時，只要一個試驗點不符合就會被拒絕，改用 polynomial_regression。
