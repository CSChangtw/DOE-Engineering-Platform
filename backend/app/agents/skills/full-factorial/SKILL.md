---
id: S02
name: full-factorial
version: 1.0.0
category: doe-design
engine: app.doe_engine.full_factorial
description: 全因子設計（full_factorial）的選項、試驗次數與解讀。要用全因子設計時使用。
---

# 目的
試驗所有因子水準的組合，看得到全部主效應與交互作用。

# 適用
- 因子少（通常 2–4 個），而且交互作用是研究重點。
- 可混用連續與類別因子，各因子水準數可以不同。

# 不適用
- 因子多時次數暴增：5 個二水準因子要 32 次，3 個五水準因子要 125 次。改用部分因子、田口或多項式迴歸設計。
- 連續因子只有兩個水準時看不到曲率。

# 選項
只有共用選項。連續因子給 `low`／`high` 就是兩個水準；要三個以上就給 `levels`。

# 範例
```json
{"method": "full_factorial",
 "factors": [{"name": "水膠比", "levels": [0.35, 0.4, 0.45]},
             {"name": "養護", "type": "categorical", "levels": ["水養", "蒸養"]}],
 "design_options": {"replicates": 2}}
```
共 12 次試驗。

# 品質檢查
- `replicates` 為 1 時沒有純誤差，不能檢定失適性；含全部交互作用的模型也可能沒有誤差自由度。至少重複兩次較穩妥。
- 重複是重新拌和的獨立拌次，不是同一盤多做試體。

# 分析
- 二水準用 `linear` 加交互作用；連續因子有三個以上水準才可用 `quadratic`。
- 交互作用顯著時，要說明一個因子在另一個因子各水準下的影響，不可只講主效應。
