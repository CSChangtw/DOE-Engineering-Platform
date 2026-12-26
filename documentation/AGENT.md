# AI 助理（DOE Master Agent）

用自然語言規劃試驗、選擇方法、解讀分析與尋找配比。沒有設定時，平台其他功能不受影響。

## 啟用

1. 在 [Claude Console](https://platform.claude.com/) 建立 API 金鑰，並在該處設定每月花費上限。
2. 在 `.env` 填入：
   ```
   ANTHROPIC_API_KEY=您的金鑰
   AGENT_MODEL=模型代號
   ```
   模型代號見 [官方模型列表](https://platform.claude.com/docs/en/about-claude/models/overview)。請選用支援 adaptive thinking、`effort` 與伺服器端 `fallbacks` 的模型。
3. 執行 `docker compose up -d`。伺服器須能連到 `api.anthropic.com`。

`AGENT_MONTHLY_TOKENS`（預設 3000000）為每個日曆月的用量上限，計算輸入、寫入快取與輸出的 token，不含便宜很多的快取讀取。達到上限後停止回答。同時進行的對話可能略微超過，實際費用以 Console 為準。

金鑰只放在 `.env`，不要提交到 Git。

## 傳送到外部的資料

| 會傳送 | 不會傳送 |
|---|---|
| 使用者輸入的訊息（包括您寫在訊息中的實測值）與同一段對話的內容 | 帳號、人員姓名 |
| 專案名稱與說明、因子、限制 | 平台中個別試體的量測值 |
| 設計內容、量測項目名稱、拌次與試體數量 | 其他專案的資料 |
| 分析與最佳化的計算結果（係數、平均值、檢定、異常拌次的說明等） | 報告檔案、備份 |

只在使用者發問，或確認提案後接續回答時傳送。資料保存期限依 AI 服務的條款；部分模型要求保存 30 天。專案若有保密約定，請先確認是否允許。

## 權限與安全

- **AI 只能讀取，不能寫入。** 它的工具以發問者的身分執行，且只有檢視權限，範圍限於該專案。
- **寫入一律由人確認。** 提案先經平台檢查並保存完整內容；使用者按下確認後，由平台以使用者自己的權限執行同一份內容，並記入操作紀錄（`agent_confirm`）。
- **不能輸入設計的試驗數據，也不能更正、刪除或排除任何數據。** 唯一可以代為登錄的是確認試驗的實測值與實際配比。
- **實測值只能來自使用者。** 提案中的每個數值都由平台與使用者在該對話輸入的文字比對，不存在或使用次數較多時拒絕，因此 AI 無法換算、推估或補值。平台只核對數值本身，**拌次、試體與量測項目是否對應正確，請在確認前逐一核對**。
- 發問需要編輯者以上的角色；只有開始對話的人可以繼續與確認。
- 專案文字中夾帶的指示最多只能影響回答與提案，不能直接執行。確認前請看清楚提案內容。
- 回答中的連結與圖片不會顯示，避免資料被帶往外部網站。

## 運作方式

- 一個 Master Agent 依任務載入 17 個 Skill，見下表。內容在 `backend/app/agents/skills/`。
- 數值由設計、統計與最佳化引擎計算；AI 取得結果後說明。平台不會逐一核對文字中引用的數字。
- 每次回答最多 20 個步驟。伺服器重新啟動時，處理中的對話會標示為中斷，可以重試。
- 可追溯：保存每則訊息、模型、指示版本、使用的工具與 Skill 版本、提案內容與決定時間。
- 目前沒有自動測試檢查 AI 回答的品質；自動測試使用模擬的 AI 服務，驗證權限、提案流程與錯誤處理。

## Skill

| 分類 | Skill |
|---|---|
| 規劃 | S00 `research-planning`、S01 `doe-method-selection` |
| 設計方法 | S02 `full-factorial`、S03 `fractional-factorial`、S04 `taguchi`、S05 `orthogonal-regression`、S06 `polynomial-regression`、S07 `mixture-design`、S08 `uniform-design`、S09 `rsm`、S10 `bbd`、S11 `ccd` |
| 分析 | S12 `statistical-analysis`、S13 `model-validation`、S14 `optimization` |
| 領域與報告 | S15 `concrete-materials`、S16 `technical-report` |

- 每份 `SKILL.md` 開頭記載編號、版本、分類、說明與對應的計算模組（`engine`）。AI 只先看到名稱與說明，需要時才載入全文。
- Skill 不含計算程式。計算、輸入格式與測試在各自的引擎中，不另外複製到 Skill 資料夾；這與 SRS 5.4 的資料夾範例不同。
- 設計方法 Skill 的範例、選項與試驗次數表由 `backend/tests/test_skills.py` 以實際引擎驗證。
- `concrete-materials` 的內容是一般經驗，不是規範，**建議由熟悉混凝土的工程師審閱**。

### 啟用、停用與版本

系統管理員在網頁的「AI Skill」管理；其他人只能閱讀已發布的內容。

1. **修改：** 開啟 Skill，按「以此建立新版本」。儲存後是草稿，AI 還不會使用。
2. **檢查：** 平台自動核對內容提到的工具是否存在；設計方法另以實際引擎核對範例、選項與試驗次數。頁面會列出問題與差異，全部通過才能發布。檢查不判斷專業內容是否正確，發布前請由熟悉的人審閱。
3. **發布：** 之後的新對話使用新版本。已開始的對話維持原版本，因此同一段對話的依據不會中途改變。
4. **換回舊版：** 選擇任何已發布的版本，按「改用此版本」。
5. **封存：** 不再使用的版本。內容仍保留，已使用它的對話可以繼續。
6. **停用：** 所有對話立即不能再載入，但先前已載入的文字仍留在該對話中。重新啟用後，新的對話才會列出它。

- 版本號採 Semantic Versioning，依修改幅度自動編號：修正文字為 PATCH，增加內容為 MINOR，改變流程為 MAJOR。
- 已發布的內容不能修改或刪除。發布、封存、啟用、停用與草稿的異動都記入操作紀錄。
- 更新平台時，若目前使用平台附帶的最新版本，會自動改用新版；若管理員選了自訂或較舊的版本則保留，並提示有較新的版本。
- 平台更新後，若自訂版本提到已不存在的工具，AI 載入時會收到 `DOE_SKILL_VERSION_ERROR`，請改用平台版本或另建新版本。

開發人員修改 `SKILL.md` 時須提高 `version`，並在 `backend/tests/skill_versions.json` 加入新的一行；測試會檢查。

## API

| 方法 | 路徑 | 說明 |
|---|---|---|
| GET | `/agent/status` | 是否已設定與本月用量 |
| POST | `/agent/tasks` | 開始對話：`{"project_id": "PRJ-0001", "message": "…"}`，立即回傳，背景處理 |
| GET | `/agent/tasks?project_id=…` | 專案的對話 |
| GET | `/agent/tasks/{task_id}` | 對話內容與狀態：`running`、`idle`、`failed` |
| POST | `/agent/tasks/{task_id}/messages` | 繼續對話；省略 `message` 則重試失敗的回答 |
| POST | `/agent/tasks/{task_id}/actions/{action_id}/confirm` | 確認並執行提案 |
| POST | `/agent/tasks/{task_id}/actions/{action_id}/reject` | 不採用 |

| GET | `/skills`、`/skills/{skill_id}` | Skill 清單與規格，例如 `S15` |
| PATCH | `/skills/{skill_id}` | 啟用或停用：`{"enabled": false}` |
| GET | `/skills/{skill_id}/versions/{version_id}` | 某版本的內容、檢查結果與差異 |
| POST／PUT／DELETE | `/skills/{skill_id}/versions`、`…/{version_id}` | 建立、修改、刪除草稿 |
| POST | `/skills/{skill_id}/versions/{version_id}/publish`、`…/archive` | 發布（或改用）、封存 |

Skill 的異動只限系統管理員。

與 SRS 7.6 的差異：不使用 `mode` 與 `permissions`，因為 AI 會自行判斷任務，而所有寫入都須逐項確認。

## 尚未支援

- 設計的試驗數據輸入，以及確認試驗數據的更正；請在網頁操作。
- 在網頁新增第 18 個以後的 Skill，或上傳程式。管理員只能修改現有 17 個 Skill 的文字。
- ChatGPT 外部呼叫。
