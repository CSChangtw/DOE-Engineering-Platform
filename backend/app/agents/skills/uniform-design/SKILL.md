---
id: S08
name: uniform-design
version: 1.0.0
category: doe-design
engine: app.doe_engine.uniform
description: 均勻設計（uniform）的次數、U 表來源與限制。因子水準多、只能做很少試驗的初步探索時使用。
---

# 目的
讓試驗點均勻散布在整個範圍，用很少的次數初步了解趨勢。

# 適用
- 2–8 個因子，水準多，或反應可能不是簡單的二次曲面。
- 初步探索，之後會再做較完整的設計。

# 限制
- 不保證正交，因子之間可能有相關，係數較難分開。
- 預設沒有重複點，不能估計純誤差，也不能檢定失適性。需要時設 `replicates` 為 2。
- 次數少時容易過度貼合：模型項數要明顯少於試驗次數。

# 選項
- `runs`：4–100，至少為因子數 + 2；預設為因子數的 3 倍，至少 6 次。
- `construction`：`auto`（預設）、`u_table`、`u_star`、`optimized`。
  只有前兩種 U 表構造可以稱為 U 表；`optimized` 是電腦搜尋的結果，**不可稱為標準 U 表**。有因子限制時也由搜尋產生。

# 範例
```json
{"method": "uniform",
 "factors": [{"name": "水膠比", "low": 0.3, "high": 0.5},
             {"name": "爐石粉", "unit": "%", "low": 0, "high": 60},
             {"name": "強塑劑", "unit": "%", "low": 0.5, "high": 2}],
 "design_options": {"runs": 12}}
```
共 12 次試驗。

# 分析
- 先用 `linear` 且不含交互作用；次數足夠才加入交互作用或二次項。
- 以 predicted_r2 判斷預測能力，不看 r2。
- 結果當作縮小範圍的線索，再提出 rsm、ccd 或 bbd 等後續設計。
