# API：專案、因子與設計

基底路徑為 `/api/v1`，互動文件在 `/docs`。除 `/health`、`/capabilities`、`/doe/methods`、`/doe/catalog` 與登入外，都須帶登入權杖，取得方式與角色見 [ACCESS.md](ACCESS.md)。下列範例省略了 `-H "Authorization: Bearer $TOKEN"`。

| Method | 路徑 | 功能 |
|---|---|---|
| POST／GET | `/projects` | 建立／列出專案 |
| GET | `/projects/{project_id}` | 查詢專案 |
| POST／GET | `/projects/{project_id}/factors` | 新增／列出因子 |
| DELETE | `/projects/{project_id}/factors/{factor_id}` | 刪除因子，不影響既有設計 |
| POST／GET | `/projects/{project_id}/constraints` | 新增／列出因子之間的限制 |
| DELETE | `/projects/{project_id}/constraints/{constraint_id}` | 刪除限制，不影響既有設計 |
| GET | `/doe/methods` | 十種方法及可用狀態 |
| GET | `/doe/catalog` | 部分因子的規模與可用的直交表 |
| POST | `/doe/recommend` | 依研究目的推薦方法，不保存；見 [RECOMMENDATION.md](RECOMMENDATION.md) |
| POST | `/designs/preview` | 產生但不保存；以回傳的 `random_seed` 與 `constraints` 保存可得到相同設計 |
| POST | `/designs` | 產生並保存設計 |
| GET | `/designs?project_id=…` | 列出專案的設計（不含矩陣） |
| GET | `/designs/{design_id}` | 查詢設計與矩陣 |
| POST | `/designs/{design_id}/validate` | 檢查保存的設計 |

專案與設計清單可用 `limit`（預設 50，最大 200）與 `offset` 分頁。

試驗數據與統計分析的端點見 `ANALYSIS.md`，AI 助理的端點見 `AGENT.md`。

## 範例

```bash
B=http://127.0.0.1:8000/api/v1; H='content-type: application/json'
curl -X POST $B/projects -H "$H" -d '{"name":"爐石粉混凝土"}'
curl -X POST $B/projects/PRJ-0001/factors -H "$H" -d '{"name":"水膠比","low":0.35,"high":0.50}'
curl -X POST $B/projects/PRJ-0001/factors -H "$H" -d '{"name":"爐石粉取代率","low":0.20,"high":0.60}'
curl -X POST $B/designs -H "$H" -d '{"project_id":"PRJ-0001","method":"ccd","design_options":{"random_seed":20261225}}'
curl -X POST $B/designs/DSN-0001/validate
```

## 規則

- **因子**：連續因子給 `low`／`high`、數值 `levels`，或兩者都給（CCD、BBD 需要 `low`／`high`；全因子優先使用 `levels`）。類別因子給文字 `levels`。配方成分的 `type` 為 `mixture`，給 `low`／`high`。同一專案內名稱不可重複。
- **設計的因子**：`factors` 省略時使用專案的全部因子，也可直接在請求中指定。設計會保存當時的因子副本。
- **限制**：`{"terms": {"爐石粉": 1, "飛灰": 1}, "low": null, "high": 60}`。設計的 `constraints` 省略時使用專案中與所選因子有關的限制，給 `[]` 則不套用；設計會保存副本。限制以因子名稱對應，刪除因子時限制仍保留，重新新增同名因子後恢復作用。
- **`design_options`**：引擎選項加上 `random_seed`，見 `DESIGN_ENGINES.md`。
- **`model_order`**：CCD 與 BBD 只接受 2；其他方法不接受此欄位。
- **不可修改**：設計沒有更新或刪除端點，需要調整時請建立新設計。
- **檢查**：`validate` 依保存的因子、限制、選項與種子重新產生設計，並與保存的試驗逐列比對。

## 錯誤

一律採 SRS 7.7 格式。除 SRS 所列代碼外，另增：

| 代碼 | HTTP | 說明 |
|---|---|---|
| `DOE_AUTH_REQUIRED` | 401 | 未登入，或登入已失效 |
| `DOE_RATE_LIMITED` | 429 | 登入失敗次數過多，見 `Retry-After` |
| `DOE_NOT_FOUND` | 404 | 找不到資料或路徑，或不是該專案的成員 |
| `DOE_CONFLICT` | 409 | 與既有資料衝突，例如同名因子或重複的試體數據 |
| `DOE_SKILL_VERSION_ERROR` | 422 | Skill 版本沒有通過檢查，或與目前的平台不相容 |
| `DOE_NOT_CONFIGURED` | 503 | 伺服器缺少設定，例如報告所需的中文字型或 AI 助理的金鑰 |
| `DOE_INTERNAL_ERROR` | 500 | 未預期的錯誤，可用 `request_id` 對照伺服器紀錄 |

SRS 的 `DOE_PERMISSION_DENIED` 為 403，其餘 DOE 錯誤為 422。

## 尚未實作的 SRS 項目

OAuth 2.0／OIDC、登入以外的流量限制、`Idempotency-Key`、`/doe/recommend`，以及因子的修改。
