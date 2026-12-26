---
id: S11
name: ccd
version: 1.0.0
category: doe-design
engine: app.doe_engine.central_composite
description: 中央合成設計（ccd）的軸點、中心點與試驗次數。2 個以上連續因子建立二次模型時使用。
---

# 目的
由因子點、軸點與中心點組成，用來建立二次模型並檢查失適性。

# 適用
2–8 個連續因子，要預測或找最佳點，且範圍大致已知。5 個以上因子次數很多，先篩選。

# 軸點
- `alpha`：
  - `rotatable`（預設）：各方向的預測精度相同，軸點超出 `low`／`high`。
  - `spherical`：軸點與因子點離中心等距，也會超出。
  - `face`：軸點在 `low`／`high` 上，每個因子只有三個水準，不會超出，數字也好配料。
- `scaling`：`circumscribed`（預設）或 `inscribed`。後者把整個設計縮進範圍內。

先用 preview_design 看軸點的實際值。超出材料或施工極限時，選 `face` 或 `inscribed`；使用者有明確極限時，請填因子的 `limit_min`／`limit_max`。

# 其他選項
- `center_points`：預設 5，用來估計純誤差與檢查失適性；次數受限時至少保留 3。
- `fraction`：5–8 個因子可用 1，8 個因子另可用 2。

| 因子數 | 試驗次數 |
|---|---|
| 2 | 13 |
| 3 | 19 |
| 4 | 29 |
| 5 | 47 |

5 個因子用 `fraction` 1 時是 31 次。

# 範例
```json
{"method": "ccd",
 "factors": [{"name": "水膠比", "low": 0.35, "high": 0.5},
             {"name": "爐石粉", "unit": "%", "low": 20, "high": 60},
             {"name": "強塑劑", "unit": "%", "low": 0.6, "high": 1.4}],
 "design_options": {"alpha": "face", "center_points": 5}}
```
共 19 次試驗。

# 分析
- 用 `quadratic`。`canonical` 的讀法見 rsm。
- 軸點常是不好配料的數字。實際拌和的配比不同時，請使用者登錄實際配比，分析會採用。
- 有因子限制時，只要一個試驗點不符合就會被拒絕，改用 polynomial_regression。
