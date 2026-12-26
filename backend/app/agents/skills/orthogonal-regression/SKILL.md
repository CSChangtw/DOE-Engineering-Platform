---
id: S05
name: orthogonal-regression
version: 1.0.0
category: doe-design
engine: app.doe_engine.orthogonal_regression
description: 迴歸正交設計（orthogonal_regression）的階數、軸點與正交性。希望各迴歸係數互不影響時使用。
---

# 目的
讓一次或二次迴歸模型的各項互相正交，使每個係數的估計不受其他項影響。

# 適用
- 2–8 個連續因子，主要目的是估計與比較係數。
- 範圍明確，而且各組合都做得出來。

# 不適用
- 有類別因子或因子之間的限制：改用 polynomial_regression。
- 主要目的是在整個範圍均勻預測：ccd 的可旋轉設計較適合。

# 選項
- `order`：1 為一次（二水準加中心點）；2（預設）為二次（因子點、軸點、中心點）。
- `center_points`：預設 3。
- `scaling`：`inscribed`（二次的預設）最外側就是 `low`／`high`，不會超出；`circumscribed` 的軸點會超出。只用於二次。
- `fraction`：因子多時減少因子點。

二次設計的試驗次數（預設選項）：

| 因子數 | 試驗次數 |
|---|---|
| 2 | 11 |
| 3 | 17 |
| 4 | 27 |
| 5 | 29 |
| 6 | 47 |

# 範例
```json
{"method": "orthogonal_regression",
 "factors": [{"name": "水膠比", "low": 0.35, "high": 0.5},
             {"name": "爐石粉", "unit": "%", "low": 20, "high": 60}],
 "design_options": {"order": 1, "center_points": 3}}
```
共 7 次試驗。

# 品質檢查與分析
- 正交性由平台檢查並保存；登錄的實際配比與設計不同，或試驗沒有做完時，正交性會降低，請看分析結果的 VIF。
- 一次設計用 `linear`，二次設計用 `quadratic`。一次設計的失適性顯著時，建議改做二次設計。
- 係數以編碼值計算，不可直接代入實際單位。
- 正交只代表係數容易分開，不代表模型正確或預測準確。
