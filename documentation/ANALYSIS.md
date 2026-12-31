# 試驗數據與統計分析

## 資料層級

設計的試驗組合（`run_order`）→ 試驗紀錄 → 獨立拌次（`batch`）→ 試體（`specimen`）→ 量測值。

**分析單位是拌次。** 同一拌次的試體先取平均，不會當成獨立重複；13 個拌次各 3 個試體，分析的觀測數是 13，不是 39。純誤差只來自相同條件下的不同拌次。

請勿把同一拌次的試體填成不同拌次編號，系統無法分辨，且會低估誤差。

## 端點（`/api/v1`）

| Method | 路徑 | 功能 |
|---|---|---|
| POST／GET | `/experiments` | 登錄試驗日期與備註／列出設計的試驗紀錄 |
| POST | `/responses/import` | 匯入一種反應值、一個齡期的數據 |
| GET | `/responses?design_id=…` | 查詢數據；可加 `response`、`age_days`、`include_superseded=true` |
| POST | `/responses/{id}/corrections` | 更正數據，須附原因 |
| GET | `/designs/{id}/worksheet?batches=1&specimens=3` | 下載 Excel 表單 |
| POST | `/designs/{id}/worksheet/read` | 檢查填好的表單並回傳數據，不會保存；請求內容為 .xlsx 檔 |
| POST | `/analysis` | 執行並保存分析 |
| POST | `/analysis/{id}/surface` | 兩個連續因子的模型預測值，供反應曲面圖使用 |
| GET | `/analysis?design_id=…`、`/analysis/{id}` | 查詢分析 |

```json
POST /responses/import
{"design_id": "DSN-0001", "response": "compressive_strength", "unit": "MPa", "age_days": 28,
 "rows": [{"run_order": 1, "batch": "B1", "specimen": "S1", "value": 42.5}]}

POST /analysis
{"design_id": "DSN-0001", "response": "compressive_strength", "age_days": 28,
 "model": {"type": "quadratic", "include_interactions": true}}
```

- 匯入是全有或全無；重複的試體數據會被拒絕。缺少的試驗紀錄、拌次與試體會自動建立。需要登錄日期時，請先呼叫 `/experiments`。
- 原始數據只能新增。更正會產生新版本，舊版本保留，分析採用最新版本。
- 排除異常數據須在分析請求的 `exclude` 逐筆註明原因；系統只提出警告，不會自動刪除。

## 分析方法

- 最小平方法。連續因子用編碼值，換算為 `實際值 = center + unit × 編碼值`，見 `result.coding`；類別因子與區集採總和為零編碼。
- `model.type`：`linear`、`quadratic` 或 `cubic`（各連續因子再加三次項，至少需要四個水準）；`include_interactions` 加入所有二因子交互作用。二次項只用於連續因子，且至少需要三個水準。
- 各模型項為調整後（Type III）平方和，在其他項都存在時檢定。
- 設計有區集時，模型先扣除區集差異，R²、調整 R² 與預測 R² 都以扣除後的變異計算。
- AIC 與 BIC 把誤差變異數計為一個參數，與 R 相同。
- 交叉驗證為逐一排除一個拌次。設計有重複點時，相同條件的其他拌次仍在模型中，因此對全新條件的預測能力可能較樂觀。
- 診斷含 Shapiro-Wilk 常態性、Breusch-Pagan 等變異性、槓桿值、標準化殘差與 Cook 距離；`diagnostics.observations` 的順序與 `data` 相同。樣本少時這些檢定的檢出力很低，不顯著不代表假設成立。

## 結果解讀

`GET /analysis/{analysis_id}/interpretation` 以固定規則產生白話解讀，見 [INTERPRETATION.md](INTERPRETATION.md)。

## 配方與製程合併

- 模型為 Scheffé 配方項加上其他因子。`include_interactions` 為 true 時，其他因子以「成分×因子」的形式加入；因為成分合計為 1，這已包含該因子本身的影響。只能全部納入或不納入。
- 變異數分析中，因子的列（例如「水膠比」）檢定它在所有配方下的影響；「配方×水膠比」檢定這個影響是否隨配方改變。兩列的平方和有重疊，不可相加。
- 「成分×因子」的係數是該成分用量最多時，那個因子的影響，可能落在成分上限之外。VIF 對這類模型沒有意義，因此不提供。
- 反應曲面的兩軸可以是成分或其他因子，都由一個成分補足總量。不提供駐點分析與最陡路徑，請用最佳化。

## 駐點與最陡路徑

- 二次模型的 `result.canonical`：曲面斜率為零的位置、預測值、特徵值與主軸方向。`nature` 為 `maximum`、`minimum` 或 `saddle`；`inside` 為 false 時位於試驗範圍外；`ridge` 表示最小特徵值不到最大者的 5%。
- 一次模型的 `result.steepest`：從中心沿最陡方向上升與下降，每步讓影響最大的因子改變 0.5 個編碼單位，最多 6 步。`inside` 為 false 的點是外插。遇到因子的 `limit_min`／`limit_max` 就停止；試驗範圍不含負值的因子也不會走到負值。
- 設計有因子之間的限制時，結果會保存在 `result.constraints`：最陡路徑遇到限制就停止，不符合限制的駐點視為在範圍外，反應曲面在不符合處留白。中心點不符合限制時不提供最陡路徑。
- 含交互作用時，最陡方向以中心點為準。
- 兩者都是模型預測值。類別因子與連續因子有交互作用時，各類別的曲面不同，因此不提供（值為 null）。

## 部分因子與直交表

- `model.interactions` 可指定要納入的交互作用，例如 `[["水膠比", "爐石粉"]]`；省略時納入全部。
- 互相混淆的效應同時放入模型會被拒絕，錯誤訊息會列出無法分辨的項目。只納入其中一個時，係數其實是整組效應的總和，結果會附上警告。

## 配方設計

- 使用沒有截距的 Scheffé 模型。`model.type` 另可用 `special_cubic`。
- 成分的係數是其他成分都取最少用量時的預測值，不單獨檢定；ANOVA 以「線性混合」檢定各成分是否有差異。
- 登錄的實際配比合計與總量相差須在 0.5% 以內，分析時按比例換算成總量。
- 曲面圖以 `balance` 指定補足總量的成分，不可行的配方不提供預測。

## S/N 比分析（田口法）

| Method | 路徑（`/api/v1`） | 功能 |
|---|---|---|
| POST | `/signal-to-noise` | 執行並保存；`goal` 為 `larger`、`smaller` 或 `nominal` |
| GET | `/signal-to-noise?design_id=…`、`/signal-to-noise/{id}` | 查詢 |

| 特性 | S/N 比（dB） |
|---|---|
| 望大 | −10 log₁₀(平均(1/y²))，數據須大於 0 |
| 望小 | −10 log₁₀(平均(y²))，數據不可為負 |
| 望目 | 10 log₁₀(ȳ²/s²)，每個組合至少兩筆數據 |

- 用於 D01、D02、D03，以及水準平衡的登錄試驗（D00）。中心點不列入。
- 類別因子的水準依因子設定的順序排列。
- `factors[].ties` 列出並列最高的水準，只有一個最佳時為空；全部並列表示沒有差異。變異量相同的因子排名相同。有並列時，建議組合優先採用實際試驗過的組合。
- 每個組合都有兩個以上拌次時，以拌次平均值計算；否則以同組合的各試體計算並提出警告，因為試體間的變異不含拌次間的變異。
- 只估計主效應，預測組合假設因子之間沒有明顯交互作用。缺少任何試驗組合時會拒絕分析。
- 以設計值計算，不使用登錄的實際配比。

## 追溯

每次分析保存請求內容、所用的每筆數據及編號、數據雜湊、演算法與套件版本。更正數據後請重新分析；舊分析不會改變。

## 驗證依據

`backend/tests/reference/reference.R` 以 R 內建函式計算參考值，測試要求相對誤差在 1e-7 以內，涵蓋係數、標準誤、p 值、信賴區間、ANOVA、失適性、VIF、AIC／BIC、預測 R² 與各項診斷：

- ChemReact：兩區集中央合成設計，出自 Myers、Montgomery 與 Anderson-Cook（2009，第 3 版）表 7.6。
- 不平衡的類別 × 連續因子設計（自編數據）。
- 單因子三次項加類別因子的多項式迴歸（自編數據）。
- ChemReact 的駐點與特徵值，並與 R 套件 rsm 說明文件公布的特徵值一致。
- 紗線伸長率：{3,2} 單體格子配方設計，係數與 Cornell（2002）發表的結果一致。
- 分兩區集的特殊三次配方模型（自編數據）。
- L9 的三種 S/N 比、變異數分析與最佳組合預測（自編數據）。
