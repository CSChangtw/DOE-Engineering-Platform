# DOE Engineering Platform

工程材料實驗設計與統計分析平台（SRS V1.2）— 第一階段專案骨架。

說明網站：<https://cschangtw.github.io/DOE-Engineering-Platform/>

封面為 `index.html`，下載專案後也可以用瀏覽器開啟，可由此進入首頁 `home.html` 與各份文件。部署與操作步驟（附圖）見 `documentation/deployment-manual.html`，下載後用瀏覽器開啟。各設計方法的理論、參數與選用準則見 `documentation/doe-method-guide.html`。

## 技術架構
- Frontend: React + TypeScript + Vite（PWA-ready）
- Backend: Python + FastAPI
- Data: SQLAlchemy + SQLite（可切換 PostgreSQL）
- Testing: pytest
- Deployment: Docker Compose
- AI: DOE Master Agent + SKILL.md / Python 混合式 Skills

## 本階段範圍
1. 建立前後端專案結構。
2. 提供 FastAPI health endpoint。
3. 建立專案資料模型與資料庫初始化。
4. 建立 DOE 設計引擎共用介面與十種方法的待實作模組。
5. 建立 Agent / Skill 契約。
6. 建立基本測試與 Docker 部署骨架。

> 十種設計方法全部可用（D01 全因子、D02 部分因子、D03 田口直交表、D04 迴歸正交、D05 多項式迴歸、D06 配方設計、D07 均勻設計、D08 反應曲面法、D09 Box-Behnken、D10 中央合成），用法見 `documentation/DESIGN_ENGINES.md`。試驗數據、ANOVA 與二次迴歸見 `documentation/ANALYSIS.md`。操作介面見 `documentation/USER-MANUAL.md`。多目標最佳化見 `documentation/OPTIMIZATION.md`，實際配比與確認試驗見 `documentation/CONFIRMATION.md`，試驗報告見 `documentation/REPORTS.md`，HTTPS 部署、備份與還原見 `documentation/DEPLOYMENT.md`。方法推薦見 `documentation/RECOMMENDATION.md`。分析結果解讀見 `documentation/INTERPRETATION.md`。AI 助理見 `documentation/AGENT.md`。各方法須依方法規格逐一實作、驗證及建立測試案例後才能標示為可用。

## 本機啟動（Backend）
```bash
cd backend
python -m venv .venv
# Windows: .venv\Scripts\activate
# macOS/Linux: source .venv/bin/activate
pip install -e ".[dev]"
uvicorn app.main:app --reload
```
API 文件： http://127.0.0.1:8000/docs （用法見 `documentation/API.md` 與 `documentation/ANALYSIS.md`）

第一次使用請建立管理員：`python -m app.cli create-admin`。角色與安全注意事項見 `documentation/ACCESS.md`。

> 預設以 HTTP 執行，只適合信任的內部網路；給其他人使用請依 `documentation/DEPLOYMENT.md` 啟用 HTTPS。

使用 PostgreSQL：`pip install -e ".[postgres]"`，並設定 `DATABASE_URL=postgresql+psycopg://使用者:密碼@主機/資料庫`。

## 本機啟動（Frontend）
```bash
cd frontend
npm ci
npm run dev
```
開啟 http://localhost:5173 。`/api` 會轉送到後端，預設 `http://127.0.0.1:8000`，可用環境變數 `API_TARGET` 變更。

## 執行測試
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

## Docker
```bash
docker compose up --build
# 第一次使用，另開一個終端機建立管理員：
docker compose exec backend python -m app.cli create-admin
```

## 建議 GitHub 分支策略
- `main`: 穩定版本
- `develop`: 整合開發
- `feature/*`: 個別功能
- `release/*`: 候選版本

## 工程資料治理原則
- 原始試驗資料不可由 AI 或模型預測值覆寫。
- 同一拌次多個試體須保留批次關聯，不可自動視為獨立拌次重複。
- 每次設計與分析須記錄方法版本、參數、亂數種子及軟體版本。
- 模型結果須附診斷資訊及適用範圍，不得只輸出最佳化答案。
