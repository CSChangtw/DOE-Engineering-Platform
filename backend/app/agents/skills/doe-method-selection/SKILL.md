---
id: S01
name: doe-method-selection
version: 1.0.0
description: 比較 DOE 方法、選擇選項並提出設計。要決定用哪種試驗設計或要建立設計時使用。
---

# 流程
1. 確認目的：screening 篩選、comparison 比較水準、prediction 建立模型、optimization 找最佳、exploration 初步探索、robustness 提高穩定性。
2. 用 recommend_methods 取得排序、理由與排除原因。分數是固定規則的排序，不是較優的機率。
3. 用 preview_design 檢查前一、兩名的試驗次數與警告。
4. 用 propose_design 提出一個設計，並說明為什麼選它、代價與替代方案。

使用者已指定方法時直接預覽；不適合就說明原因並提出替代。

# 方法與選項
- `full_factorial`：看得到全部交互作用，因子多時次數很多。
- `fractional_factorial`（`fraction`、`center_points`）：3–10 個二水準因子的篩選；有效應混淆。
- `taguchi`（`array`）：比較多個水準；假設交互作用不明顯。
- `orthogonal_regression`（`order`、`center_points`）：係數互不影響。
- `polynomial_regression`（`model`、`interactions`、`criterion`、`runs`、`repeats`）：次數受限、含類別因子或有因子限制。
- `mixture`（`total`、`design`、`model`、`runs`）：配方成分，可加入其他因子。
- `uniform`（`runs`）：很少試驗做初步探索，不能檢查模型是否合適。
- `rsm`（`stage`）：不知道最佳區域在哪裡時分兩階段。
- `bbd`（`center_points`）：3–7 個連續因子的二次模型，避開所有因子同時極端的組合。
- `ccd`（`center_points`、`alpha`）：二次模型。軸點會超出 low／high，做不出來時用 `alpha: "face"`。

每個方法都可用 `replicates`（整組重複次數）。

# 必須說明的事
- 設計成立的前提，例如田口法假設交互作用不明顯。
- 中心點或重複點的用途：估計純誤差、檢查失適性。
- 不可以說某方法一定最好。
