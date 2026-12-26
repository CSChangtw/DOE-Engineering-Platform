---
id: S07
name: mixture-design
version: 1.0.0
category: doe-design
engine: app.doe_engine.mixture
description: 配方設計（mixture）：成分合計固定的比例問題，以及與水膠比等因子的合併設計。研究三種以上成分的比例時使用。
---

# 目的
研究各成分比例的影響。成分合計固定，一個增加時其他必定減少，因此不能當成一般的獨立因子。

# 適用
- 至少三個成分，合計固定，例如水泥、爐石粉、飛灰合計 100%。
- 只有兩個成分時不要用配方設計，把取代率當成連續因子即可。

# 設計
因子型態為 `mixture`，`low`／`high` 是最少與最多用量，單位與 `total` 相同。百分比時 `total` 填 100。

- `design`：
  - `simplex_lattice`（預設）、`simplex_centroid`：成分可以從下限變到其餘全部。
  - `extreme_vertices`：成分有上限，或成分之間有限制時使用。工程配比多半屬於這種。
  - `combined`：同時有水膠比、養護等其他因子時自動採用，因子合計最多 8 個。
- `model`：`linear`、`quadratic`（預設）、`special_cubic`。
- `center_points`：預設 3，用來估計純誤差；`combined` 改用 `runs` 與 `repeats`。
- `degree`：單體格子的階數，1–4，預設 2。
- `interactions`、`criterion`：只用於 `combined`。

# 範例
```json
{"method": "mixture",
 "factors": [{"name": "水泥", "unit": "%", "type": "mixture", "low": 40, "high": 80},
             {"name": "爐石粉", "unit": "%", "type": "mixture", "low": 10, "high": 50},
             {"name": "飛灰", "unit": "%", "type": "mixture", "low": 0, "high": 30}],
 "design_options": {"design": "extreme_vertices", "total": 100}}
```
共 15 次試驗。

與水膠比合併：
```json
{"method": "mixture",
 "factors": [{"name": "水泥", "unit": "%", "type": "mixture", "low": 40, "high": 80},
             {"name": "爐石粉", "unit": "%", "type": "mixture", "low": 10, "high": 50},
             {"name": "飛灰", "unit": "%", "type": "mixture", "low": 0, "high": 30},
             {"name": "水膠比", "low": 0.35, "high": 0.5}],
 "design_options": {"total": 100}}
```
共 16 次試驗。

# 品質檢查
- 上下限必須能湊成總量，否則平台會拒絕。
- 各成分下限的總和接近總量時，可變動的範圍很小，效應不容易看出來，要提醒使用者。

# 分析
- 模型用 `linear`、`quadratic` 或 `special_cubic`，不高於設計時指定的模型。
- 成分係數是其他成分都取最少用量時的預測值，可能是實際做不出來的配方，不可說成「該成分的單獨影響」。看反應值隨比例的變化，而不是係數是否為零。
- 「配方×水膠比」顯著，代表水膠比的影響隨配方改變。
- 不提供駐點與改善方向；找最佳配比請用 propose_optimization。
