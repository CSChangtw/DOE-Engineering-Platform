---
id: S14
name: optimization
version: 1.1.0
category: optimization
engine: app.services.optimization
description: 設定單目標或多目標最佳化、解讀建議配比並提醒做確認試驗。已有分析結果且要找最佳條件時使用。
---

# 前提
所用的分析須可信。`interpretation.level` 為 `not_usable` 時不要提出最佳化，先說明原因與補救方式；為 `caution` 時提出，但要說明風險。

# 設定
- 每個反應值選一個分析，或用公式計算成本、碳排。公式以中括號引用因子，例如 `165 / [水膠比] * 2.8`。單價與排放係數必須由使用者提供，不可自行假設。
- `maximize`：`low` 是最低可接受值，`high` 是達到後就完全滿意的值。
- `minimize`：`low` 是達到後就完全滿意的值，`high` 是最高可接受值。
- `target`：給 `low`、`target`、`high`。
- `range`：只當限制，給 `low` 或 `high`。
- 「可接受」的值是硬性要求，須來自使用者的規格。沒有規格時先詢問。
- `importance` 預設都是 1。

# 解讀
1. 說明建議配比、各項預測值與區間，並標明是「模型預測值」，不是實測值。
2. `batch_interval` 是單一新拌次的範圍；預測值剛好壓在規格上時，約有一半的拌次不合格。
3. 說明目標之間的取捨，以及是否落在試驗範圍邊緣。
4. 需要好配料的數字時，用 predict_settings 檢查調整後的配比。
5. 提醒以建議配比重新拌和做確認試驗；通過之前不可稱為已驗證。使用者要進行時，載入 model-validation，用 propose_confirmation 建立。
