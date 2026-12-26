---
id: S01
name: doe-method-selection
version: 1.1.0
category: planning
engine: app.services.recommendation
description: 比較 DOE 方法、選擇選項並提出設計。要決定用哪種試驗設計或要建立設計時使用。
---

# 流程
1. 確認目的：screening 篩選、comparison 比較水準、prediction 建立模型、optimization 找最佳、exploration 初步探索、robustness 提高穩定性。
2. 用 recommend_methods 取得排序、理由與排除原因。分數是固定規則的排序，不是較優的機率。
3. 載入前一、兩名方法的 Skill，依其說明設定選項。
4. 用 preview_design 檢查試驗次數與警告。
5. 用 propose_design 提出一個設計，並說明為什麼選它、代價與替代方案。

使用者已指定方法時，直接載入該方法的 Skill 並預覽；不適合就說明原因並提出替代。

# 方法與對應的 Skill
- `full_factorial`（full-factorial）：看得到全部交互作用，因子多時次數很多。
- `fractional_factorial`（fractional-factorial）：3–10 個二水準因子的篩選；有效應混淆。
- `taguchi`（taguchi）：比較多個水準；假設交互作用不明顯。
- `orthogonal_regression`（orthogonal-regression）：係數互不影響。
- `polynomial_regression`（polynomial-regression）：次數受限、含類別因子或有因子限制。
- `mixture`（mixture-design）：合計固定的成分比例，可加入其他因子。
- `uniform`（uniform-design）：很少試驗做初步探索，不能檢查模型是否合適。
- `rsm`（rsm）：不知道最佳區域在哪裡時分兩階段。
- `bbd`（bbd）：3–7 個連續因子的二次模型，避開所有因子同時極端的組合。
- `ccd`（ccd）：二次模型，可選擇軸點是否超出範圍。

# 共用選項
- `replicates`：整組設計的獨立重複次數，預設 1。每次重複都要重新拌和。
- `blocking`：設為 `"replicate"` 時，每次重複為一個區集，適合分天或分批進行。
- 不要自行關閉隨機化，也不要指定亂數種子，除非使用者要求。

# 必須說明的事
- 設計成立的前提，例如田口法假設交互作用不明顯。
- 中心點或重複點的用途：估計純誤差、檢查失適性。
- 不可以說某方法一定最好。
