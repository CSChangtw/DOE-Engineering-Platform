# HTTPS 部署、備份與還原

以下指令都在專案資料夾執行，需要 Docker Compose 2.24 以上。

## 啟用 HTTPS

1. 把 `.env.example` 複製為 `.env`，取消註解並修改兩行：

   ```
   COMPOSE_FILE=docker-compose.https.yml
   SITE_ADDRESS=doe.example.com
   ```

2. 啟動：

   ```bash
   docker compose up -d --build
   ```

3. 第一次使用時建立管理員：`docker compose exec backend python -m app.cli create-admin`

4. 開啟 `https://` 加上 `SITE_ADDRESS`。

資料與原本的 `docker-compose.yml` 共用同一個資料卷，既有專案會保留（資料夾名稱不要改變，Docker 以它辨識資料）。設定後，5173 與 8000 埠不再開放，API 的位址改為 `https://網址/api/v1`，`/docs` 頁面不對外提供。

### SITE_ADDRESS 要填什麼

| 情況 | 填寫 | 憑證 |
|---|---|---|
| 有網域，且可從網際網路連線 | `doe.example.com` | 自動向 Let's Encrypt 申請並更新。網域須指向此伺服器，並開放 80 與 443 埠 |
| 公司內部網路 | 伺服器的固定 IP（如 `192.168.1.10`），或 `doe.internal` 這類內部名稱 | 系統自行簽發，每台電腦須先信任根憑證 |
| 已有公司發的憑證 | 憑證上的名稱 | 見下方 |

**信任根憑證（內部網路）：** 匯出後安裝到每台使用者電腦的「受信任的根憑證授權單位」。沒有安裝時，瀏覽器會顯示不安全警告；不要讓使用者習慣略過警告，否則無法分辨真正的攻擊。

```bash
docker compose cp frontend:/data/caddy/pki/authorities/local/root.crt doe-root.crt
```

根憑證的私密金鑰存在 `caddy_data` 資料卷，取得它的人可以對信任此憑證的電腦冒充任何網站，請保護伺服器與該資料卷。

**使用公司憑證：** 把檔案放在 `certs` 資料夾，並在 `.env` 加上：

```
SITE_TLS=tls /certs/site.crt /certs/site.key
```

憑證更換後執行 `docker compose restart frontend`。

## 自動備份

啟動後立即備份一次，之後每天 02:30（台灣時間）備份，兩種 Compose 設定都有。使用中也能備份，不需要停機。每份備份都會重新解壓並檢查資料庫，通過才算成功。

- 位置：專案資料夾的 `backups`，檔名是備份的 UTC 時間。
- 保留：最近 30 天的全部備份，加上更早每個月的最後一份，共保留 12 個月。
- 狀態：管理員可在「操作紀錄」頁查看；備份異常時，管理員的專案列表會出現警告。失敗後每 10 分鐘重試。
- 內容：全部專案、數據、報告、帳號與操作紀錄。不包含 `.env` 與憑證。

設定值見 `.env.example`。備份時間用 `BACKUP_TIME` 調整，時區用 `REPORT_TIMEZONE`（報告也使用同一個時區）；修改後執行 `docker compose up -d`。

**請把備份放到另一台設備。** 預設位置與資料庫在同一顆硬碟，硬碟故障或勒索軟體會同時毀掉兩者。可以把 `BACKUP_PATH` 設為網路磁碟或外接硬碟，或定期複製 `backups` 資料夾。備份檔沒有加密，請保存在受控管的位置。

```bash
docker compose exec backup python -m app.backup create   # 立即備份，更新系統前建議執行
docker compose exec backup python -m app.backup list     # 列出備份
```

## 還原

```bash
docker compose stop frontend backend backup
docker compose run --rm --no-deps backup python -m app.backup restore 備份檔名
docker compose up -d
```

- 還原前會先檢查備份檔，損壞的檔案不會取代資料庫。
- 目前的資料庫會先另存為 `-before-restore` 備份，還原錯了可以再還原回來。
- 還原後所有人都要重新登入，密碼與帳號狀態回到備份當時。

**搬到新伺服器：** 在新伺服器取得相同或較新版本的程式與 `.env`，把備份檔放進 `backups`，先執行 `docker compose create`，再依上面的步驟還原。

建議每季在另一台電腦上試著還原一次，確認備份真的可用。

## 更新系統

```bash
docker compose exec backup python -m app.backup create
git pull
docker compose up -d --build
```

## 使用 PostgreSQL

內建備份只支援 SQLite。使用 PostgreSQL 時請移除 `backup` 服務，改用 `pg_dump`，或資料庫服務提供的備份。
