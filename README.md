# DOE 實驗設計分析系統

[![自動檢查](https://github.com/CSChangtw/DOE-Engineering-Platform/actions/workflows/tests.yml/badge.svg?branch=main)](https://github.com/CSChangtw/DOE-Engineering-Platform/actions/workflows/tests.yml)

規劃混凝土與工程材料試驗，分析因子影響，找出符合強度、成本等要求的配比，並用確認試驗驗證。系統安裝在自己的電腦或伺服器，用瀏覽器操作。

**說明網站：<https://cschangtw.github.io/DOE-Engineering-Platform/>**

- [部署操作手冊](https://cschangtw.github.io/DOE-Engineering-Platform/documentation/deployment-manual.html)：安裝、帳號、操作步驟、備份與問題排除，附圖
- [模式選用指南](https://cschangtw.github.io/DOE-Engineering-Platform/documentation/doe-method-guide.html)：十種設計方法的理論、試驗參數、分析方法與選用準則

說明網站只提供文件，不能直接操作系統。

## 功能

| 步驟 | 內容 |
|---|---|
| 規劃 | 設定因子、可行範圍與因子之間的限制，依研究目的推薦設計方法 |
| 產生設計 | 十種設計方法，保存前可預覽試驗次數與配比；也可登錄已做過或文獻中的試驗配比 |
| 輸入數據 | 網頁填寫或上傳 Excel，區分拌次與試體，更正時保留原值 |
| 統計分析 | ANOVA、一次與二次迴歸、S/N 比、模型診斷、反應曲面與文字解讀 |
| 最佳化 | 同時考慮強度、成本、碳排等多個目標，附預測區間 |
| 確認試驗 | 登錄實際配比與實測值，自動判定是否通過 |
| 報告 | 產生內容相同的 Word、PDF 與 HTML |
| AI 助理（選用） | 以文字討論規劃與結果；新增或執行都要由使用者確認 |

另有帳號與專案權限、操作紀錄、HTTPS 部署和每日自動備份。

### 設計方法

| 編號 | 方法 | 適合的情況 |
|---|---|---|
| D01 | 全因子 | 因子少，要看完整組合 |
| D02 | 部分因子 | 因子多，先找出重要的 |
| D03 | 田口法 | 用較少試驗比較多個水準 |
| D04 | 迴歸正交 | 希望各係數的估計互不影響 |
| D05 | 多項式迴歸 | 試驗次數受限、有組合限制或含類別因子 |
| D06 | 配方設計 | 各成分合計固定，可合併水膠比等製程因子 |
| D07 | 均勻設計 | 水準多，想初步探索 |
| D08 | 反應曲面法 | 還不知道最佳範圍在哪裡 |
| D09 | Box-Behnken | 找曲線關係，且不做全部因子都在極端的組合 |
| D10 | 中央合成 | 找最佳值與曲線關係 |

## 安裝

需要 Git 與 Docker Compose 2.24 以上。

```bash
git clone https://github.com/CSChangtw/DOE-Engineering-Platform.git
cd DOE-Engineering-Platform
docker compose up -d --build
docker compose exec backend python -m app.cli create-admin
```

最後一行會建立第一位管理員。完成後開啟 <http://localhost:5173> 登入。

> 預設以 HTTP 執行，只適合自己的電腦。給其他人使用前，請依[部署說明](documentation/DEPLOYMENT.md)啟用 HTTPS。

更新前先備份：

```bash
docker compose exec backup python -m app.backup create
git pull
docker compose up -d --build
```

## 說明文件

| 主題 | 文件 |
|---|---|
| 操作說明 | [USER-MANUAL.md](documentation/USER-MANUAL.md) |
| 設計方法的選項與限制 | [DESIGN_ENGINES.md](documentation/DESIGN_ENGINES.md) |
| 方法推薦 | [RECOMMENDATION.md](documentation/RECOMMENDATION.md) |
| 試驗數據與統計分析 | [ANALYSIS.md](documentation/ANALYSIS.md) |
| 分析結果解讀 | [INTERPRETATION.md](documentation/INTERPRETATION.md) |
| 多目標最佳化 | [OPTIMIZATION.md](documentation/OPTIMIZATION.md) |
| 實際配比與確認試驗 | [CONFIRMATION.md](documentation/CONFIRMATION.md) |
| 試驗報告 | [REPORTS.md](documentation/REPORTS.md) |
| 帳號與權限 | [ACCESS.md](documentation/ACCESS.md) |
| HTTPS、備份與還原 | [DEPLOYMENT.md](documentation/DEPLOYMENT.md) |
| AI 助理 | [AGENT.md](documentation/AGENT.md) |
| API | [API.md](documentation/API.md) |

## 目前限制

- 分析與最佳化以模擬數據和教科書案例驗證，尚未用真實試驗專案驗證。
- AI 助理的流程以模擬服務測試，尚未驗證真實回答的品質。使用時，提問與專案資料會傳到 Anthropic，費用由金鑰的帳號負擔。
- 不支援裂區設計，以及兩個因子相乘等非線性限制。
- 沒有雙重驗證。對網際網路開放時，請另加防火牆或 VPN。
- 模型預測值不是實測值，採用建議配比前請做確認試驗。

## 開發

| 部分 | 技術 |
|---|---|
| 前端 | React、TypeScript、Vite |
| 後端 | Python 3.12 以上、FastAPI、SQLAlchemy |
| 統計 | NumPy、SciPy、statsmodels |
| 資料庫 | SQLite，可改用 PostgreSQL |
| 部署 | Docker Compose、Caddy |

### 後端
```bash
cd backend
python -m venv .venv
# Windows: .venv\Scripts\activate
# macOS/Linux: source .venv/bin/activate
pip install -e ".[dev]"
uvicorn app.main:app --reload
```
API 文件：<http://127.0.0.1:8000/docs>，用法見 [API.md](documentation/API.md)。

第一次使用請建立管理員：`python -m app.cli create-admin`。角色與安全注意事項見 [ACCESS.md](documentation/ACCESS.md)。

使用 PostgreSQL：`pip install -e ".[postgres]"`，並設定 `DATABASE_URL=postgresql+psycopg://使用者:密碼@主機/資料庫`。

### 前端
```bash
cd frontend
npm ci
npm run dev
```
開啟 http://localhost:5173 。`/api` 會轉送到後端，預設 `http://127.0.0.1:8000`，可用環境變數 `API_TARGET` 變更。

### 執行測試
```bash
cd backend
pip install -e ".[dev]"
pytest                             # 後端

cd ../frontend
npm ci
npm test                           # 網頁的計算與格式
npx playwright install chromium    # 只需執行一次
npm run e2e                        # 用瀏覽器實際操作網頁
```
`npm run e2e` 會自行啟動後端，使用暫時的空白資料庫，不會動到既有資料；後端套件若裝在虛擬環境，請先啟用，或用環境變數 `PYTHON` 指定。

每次推送到 GitHub 都會自動執行以上全部測試，另外包含 PostgreSQL 與 Docker 啟動檢查，結果在 repo 的 Actions 頁面。瀏覽器測試失敗時，可在該次執行的頁面下載 `browser-test-report`，內有截圖與操作過程。

## 工程資料治理原則
- 原始試驗資料不可由 AI 或模型預測值覆寫。
- 同一拌次多個試體須保留批次關聯，不可自動視為獨立拌次重複。
- 每次設計與分析須記錄方法版本、參數、亂數種子及軟體版本。
- 模型結果須附診斷資訊及適用範圍，不得只輸出最佳化答案。

## 回報問題

請在 [Issues](https://github.com/CSChangtw/DOE-Engineering-Platform/issues) 說明操作步驟與錯誤訊息。這個專案是公開的，請先移除真實試驗數據、客戶資料與金鑰。

## 授權

本專案採用 [MIT 授權條款](LICENSE)，著作權人為 CSChangtw。使用、修改或散布時，請保留著作權與授權聲明。安裝時下載的第三方套件，依各自的授權條款。
