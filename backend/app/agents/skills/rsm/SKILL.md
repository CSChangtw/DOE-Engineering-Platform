---
id: S09
name: rsm
version: 1.0.0
category: doe-design
engine: app.doe_engine.response_surface
description: 反應曲面法（rsm）的兩階段流程：先找改善方向，再找最佳點。還不知道最佳區域在哪裡時使用。
---

# 目的
分兩階段接近最佳條件：第一階段用少量試驗判斷往哪裡走，第二階段在最佳點附近建立二次模型。

# 適用
2–8 個連續因子。有類別因子時，先固定類別再做，或改用 polynomial_regression。

# 選項
- `stage`：
  - `first_order`：二水準設計加中心點（`center_points` 預設 4）。
  - `second_order`（預設）：二次設計。
- `design`（只用於第二階段）：`ccd`（預設，可旋轉，軸點會超出 `low`／`high`）、`ccd_face`（面心，不超出）、`bbd`（3–7 個因子）。
- `fraction`、`scaling`：同 ccd。

# 範例
```json
{"method": "rsm",
 "factors": [{"name": "水膠比", "low": 0.4, "high": 0.46},
             {"name": "強塑劑", "unit": "%", "low": 0.8, "high": 1.2}],
 "design_options": {"stage": "first_order"}}
```
共 8 次試驗。

# 流程
1. 最佳區域未知：提出 `first_order`，範圍取目前常用條件附近。
2. 用 `linear` 分析。失適性（曲率）不顯著時，看結果的 `steepest`：依步驟試拌，直到反應不再改善。`inside` 為 false 的點是外插，只是試拌建議，不是預測保證。
3. 曲率顯著，或試拌已不再改善：表示接近最佳區域，以該處為中心提出 `second_order`。因子範圍改變時，請使用者在專案刪除舊因子後，再提出新範圍的因子；已保存的設計不受影響。
4. 用 `quadratic` 分析，看 `canonical`：
   - `maximum`／`minimum` 且 `inside` 為 true：駐點就是範圍內的最高或最低點。
   - `saddle`：不是最佳點。
   - `inside` 為 false：最佳條件可能在範圍外，不可把駐點當成建議配比。
   - `ridge`：沿某個方向變化很小，有多種條件結果相近，可以依成本挑選。
5. 有規格或多個目標時，用 propose_optimization，最後做確認試驗。

已知最佳區域時不需要第一階段，直接用第二階段、ccd 或 bbd。
