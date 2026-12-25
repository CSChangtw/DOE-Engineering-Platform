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
- `model.type`：`linear` 或 `quadratic`；`include_interactions` 加入所有二因子交互作用。二次項只用於連續因子，且至少需要三個水準。
- 各模型項為調整後（Type III）平方和，在其他項都存在時檢定。
- 設計有區集時，模型先扣除區集差異，R²、調整 R² 與預測 R² 都以扣除後的變異計算。
- AIC 與 BIC 把誤差變異數計為一個參數，與 R 相同。
- 交叉驗證為逐一排除一個拌次。設計有重複點時，相同條件的其他拌次仍在模型中，因此對全新條件的預測能力可能較樂觀。
- 診斷含 Shapiro-Wilk 常態性、Breusch-Pagan 等變異性、槓桿值、標準化殘差與 Cook 距離；`diagnostics.observations` 的順序與 `data` 相同。樣本少時這些檢定的檢出力很低，不顯著不代表假設成立。

## 追溯

每次分析保存請求內容、所用的每筆數據及編號、數據雜湊、演算法與套件版本。更正數據後請重新分析；舊分析不會改變。

## 驗證依據

`backend/tests/reference/reference.R` 以 R 內建函式計算參考值，測試要求相對誤差在 1e-7 以內，涵蓋係數、標準誤、p 值、信賴區間、ANOVA、失適性、VIF、AIC／BIC、預測 R² 與各項診斷：

- ChemReact：兩區集中央合成設計，出自 Myers、Montgomery 與 Anderson-Cook（2009）表 7.6。
- 不平衡的類別 × 連續因子設計（自編數據）。
