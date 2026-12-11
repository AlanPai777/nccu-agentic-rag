# NCCU 學務問答助手：Docker 部署

這份文件說明怎麼用 Docker 把助手後端（`server.py`）跑起來，包含它需要的索引、語料與模型連線。**不包含**前端與選課助理的後端。

日常操作、接前端、接進課程團隊的部署與出問題時怎麼查，見 [docker-operations.md](docker-operations.md)。不用 Docker、直接用 Python 跑的做法見 [README.md](../README.md) 與 [setup.md](setup.md)。

標「實測」的步驟與數字，是在 WSL2（Docker 29.10.1、Compose v5.8.1、Python 3.14.4）上做過的。標「未驗證」的沒有做過，照著做之前先看一下限制。

## 需要什麼

- Linux 主機或 WSL2，Docker Engine 與 Compose v2（實測 Compose v5.8.1）。`make` 是選用的，每個 `make` 目標都能改成直接下 `docker compose`，見 [docker-operations.md](docker-operations.md) 的「常用指令」。
- git。
- 磁碟：

  | 項目 | 大小 | 說明 |
  |---|---|---|
  | 映像 | 約 2.2 GB | 第一次建置要下載約 560 MB：基礎映像約 50 MB、Python 套件約 113 MB、Chromium 的系統函式庫約 100 MB、Chromium 本體約 300 MB（實測，建置約 2 分鐘） |
  | 索引 | 約 3.5 GB | 全文搜尋索引。建置期間新舊並存，最高約 7 GB |
  | 語料 | 約 940 MB | git 追蹤的 `output/*/extracted_*.jsonl`，clone 下來就有。**不需要**那份 39 GB 的原始 HTML 與 PDF |

- 記憶體：容器本身沒有量過。開發機（15 GB）跑過全部流程。
- 一個模型端點，三選一：
  - **Ollama 雲端**：要一組金鑰。這是論文評測用的路徑，也是目前驗證最完整的。
  - **本機 Ollama**（compose 自帶）：第一次要下載模型，預設 `gemma4:31b` 約 20 GB，建議有 GPU。**未驗證**。
  - **別台機器上的 Ollama**：例如經 SSH 隧道。見 [docker-operations.md](docker-operations.md) 的「模型連線方式」。
- 網路：建置時要連 Docker Hub、PyPI、Debian 套件庫與 Playwright 的下載站。執行時只需要連模型端點；開「查現場」時還要連得到 `nccu.edu.tw`。

## 第一次部署

```bash
git clone <倉庫位址>
cd nccu-academic-rag
cp .env.example .env          # 用編輯器打開，照下一節填（雲端模型至少要填 OLLAMA_API_KEY）
make index                    # 建索引，約 20 分鐘，輸出 data/index/nccu-pages.fts5.sqlite
make up CLOUD=1               # 雲端模型。本機模型用 LOCAL_MODEL=1，見下
make ready                    # 預期看到 ready=True 與容器 healthy
```

| 步驟 | 做什麼 | 重跑時 |
|---|---|---|
| `make index` | 第一次會建置映像（約 2 分鐘），再用 `output/` 的語料建全文索引。先寫成 `.building` 暫存檔，完成並檢查筆數一致後才改名 | 目標檔已存在就**拒絕並結束**，不覆寫。要重建先把舊檔移走 |
| `make up CLOUD=1` | 建立 `data/index` 與 `data/cache`，啟動助手容器，**啟動後就返回**。健康檢查約 10 到 90 秒後轉為 healthy，用下一步確認 | 只重建有變的容器，已經在跑的不動 |
| `make ready` | 顯示容器健康狀態，再列出還缺什麼（索引、語料）。剛啟動時可能還是 `starting`，等一會再跑 | 唯讀，隨時可以跑 |

`CLOUD=1` 會用 `.env` 的 `OLLAMA_API_KEY`，Docker 以檔案的方式交給容器（容器的環境變數裡沒有金鑰）。沒有定義 `OLLAMA_API_KEY` 時 compose 會直接停下並說 `environment variable "OLLAMA_API_KEY" required by secret ... is not set`。

啟動之後，不經前端直接問一題：

```bash
make up CLOUD=1 DEV=1         # DEV=1 把埠開在 127.0.0.1:8001，只開給這台主機
curl -N "http://127.0.0.1:8001/ask?question=出納組電話幾號&live=off"
```

`live=off` 是不連學校網站。看到一串以 `data:` 開頭的事件，最後是 `SPECIAL_END_TOKEN`，就是走完了。實測：約 10 秒，答案與來源正確。

不加 `DEV=1` 時，**容器沒有對主機開任何埠**，只加入名為 `nccu-rag` 的網路，供同一台機器上別的容器連（`http://assistant:8001`）。為什麼這樣設計見 [docker-operations.md](docker-operations.md) 的「安全檢查」。

### 用本機 Ollama（未驗證）

```bash
make up LOCAL_MODEL=1         # 同時啟動 ollama 與 ollama-pull
docker compose logs -f ollama-pull     # 第一次會下載 OLLAMA_MODEL，預設 gemma4:31b 約 20 GB
```

`ollama-pull` 下載完就結束，`assistant` 不需要等它。模型還沒下載完時問問題會失敗。有 NVIDIA 顯卡時再加 `GPU=1`（要先裝 NVIDIA Container Toolkit，**未驗證**，這台機器沒有顯卡）。

這個路徑的**上下文長度**很重要：Ollama 預設的視窗很小，會**悄悄截掉提示的開頭**，助手就會一直重複同一個搜尋。所以 compose 幫自帶的 Ollama 設了 `OLLAMA_CONTEXT_LENGTH`，預設 32768，原因與調整方式見下一節與 [docker-operations.md](docker-operations.md) 的「出問題時」。

## 資料與索引

| 資料 | 在哪裡 | 說明 |
|---|---|---|
| 語料 | `output/<子網域>/extracted_texts.jsonl`、`extracted_supplementary.jsonl`、`output/office_contacts_index.jsonl` | 都在 git 裡，唯讀掛載進容器，不進映像。212 個檔案、約 940 MB |
| 索引 | `data/index/nccu-pages.fts5.sqlite` 與 `.manifest.json` | 不進 git。`make index` 建置。內容與先前手動建的那份索引（`rag/fts_proto3.db`）完全相同（實測：筆數 203,924，每個網址的文字雜湊、每個子網域的筆數、10 句固定查詢都一致） |
| 現場查證快取 | `data/cache/live.sqlite` | 不進 git，助手執行時寫入 |
| 答案快取 | `data/cache/answers.sqlite` | 不進 git，助手執行時寫入。存已完成的答案與問題原文，每份 1 天。`make cache-clear` 清空，`ANSWER_CACHE=off` 關閉，見 [docker-operations.md](docker-operations.md)「答案快取」 |
| 日誌 | `data/logs/` | 你自己放的，不進 git |

索引旁的 `.manifest.json` 記錄輸入檔的雜湊、筆數、建置時間、jieba 版本與詞典雜湊。要比較兩份索引：

```bash
python scripts/compare_index.py <舊索引> <新索引>      # 結束碼 0 且最後一行是「RESULT: identical」才算相同
```

語料更新（重新爬取、重新抽取文字）之後要重建索引。`make index` 不會覆寫，所以先把舊索引改名，建完比較，確認後再換。

## 不同機器的設定

`.env` 是唯一要改的檔案。改完重啟容器才生效（`make down` 再 `make up`）。**容器讀不到 `.env` 本身**，`compose.yaml` 把需要的變數逐項列給容器，所以新增變數時 compose 也要列出來。

### 選模型端點

| 你要 | 指令 | 模型端點 |
|---|---|---|
| Ollama 雲端 | `make up CLOUD=1` | `https://ollama.com`，模型 `gemma4:31b-cloud`，金鑰來自 `.env` 的 `OLLAMA_API_KEY` |
| 本機 Ollama | `make up LOCAL_MODEL=1` | compose 自帶的 `ollama`，模型 `gemma4:31b` |
| 課程團隊的 Ollama | `make up COURSE=1` | 加入他們的網路，用 `http://nccu-llm.internal:11435`。**未驗證**，見 [docker-operations.md](docker-operations.md) |
| 別台機器的 Ollama | 在 `.env` 設 `OLLAMA_HOST` 與 `OLLAMA_MODEL` | 見「模型連線方式」 |

`CLOUD=1` 與 `COURSE=1` 不能同時用，同時用會被 `make` 擋下並說明。

### `.env` 的變數

| 變數 | 預設 | 效果 |
|---|---|---|
| `OLLAMA_API_KEY` | 無 | 只有 `CLOUD=1` 才讀。**不會**以環境變數放進容器 |
| `OLLAMA_HOST` | 依上表（本機是 `http://ollama:11434`） | 模型伺服器位址。設了會蓋過 `CLOUD=1`、`COURSE=1` 的預設，要成對改 `OLLAMA_MODEL` |
| `OLLAMA_MODEL` | 依上表 | 模型標籤，要和那台伺服器 `ollama list` 的標籤完全一致。雲端的標籤多一個 `-cloud` |
| `OLLAMA_CONTEXT_LENGTH` | `32768` | 只對 compose 自帶的 `ollama` 有效。單次呼叫的輸入可以到 15,000 token 以上（代理把讀過的每個頁面都留在歷史裡），視窗不夠就被悄悄截斷。32768 的暫存對 8B 模型約 4 GB，記憶體不夠時降到 `16384` |
| `LIVE_FETCH` | 空 | 「查現場」的總開關。空白：由每個請求決定（前端的開關預設是開的，`curl` 沒帶參數就視為關）。`on`：同上，但沒帶參數時預設開。`off`：**永遠不連學校網站** |
| `LIVE_BROWSER` | 空 | `off`：永不啟動 Chromium，需要渲染的頁面退回資料庫的內容 |
| `LIVE_LOG` | 空 | `info`：印出現場查證抓的每個頁面與耗時 |
| `LLM_LOG` | 空 | `info`：印出每次模型呼叫的輸入與輸出 token 數、耗時與節點，**只有數字，不含提問與答案** |
| `LANGFUSE_TRACING_ENABLED` | `false` | 沒有 Langfuse 時保持 `false`，否則匯出失敗的重試會洗版 |
| `ASSISTANT_FRONTEND_ORIGIN` | `http://localhost:3001` | 只有瀏覽器直接連到助手（不經同源的 `/assistant-api`）時才需要 |
| `DATA_DIR` | `./data` | 放索引與快取的資料夾 |
| `OUTPUT_DIR` | `./output` | 語料的位置 |
| `INDEX_FILE` | `nccu-pages.fts5.sqlite` | `DATA_DIR/index/` 底下的索引檔名 |
| `APP_UID`、`APP_GID` | `1000` | 容器以這個使用者執行，快取資料夾要寫得進去。用 `id -u`、`id -g` 查你自己的 |
| `ASSISTANT_PORT` | `8001` | `DEV=1` 時開在 `127.0.0.1` 的埠 |
| `NCCU_NETWORK` | `nccu_default` | `COURSE=1` 要加入的網路 |
| `OLLAMA_IMAGE` | `ollama/ollama:latest` | 自帶的 Ollama 映像。標籤沒有驗證過 |

Python 直接執行時還有 `NCCU_FTS_DB`（索引路徑），compose 已經幫容器設好，不需要自己設。

**金鑰只放 `.env`**，不要寫進任何會進 git 的檔案、文件、issue 或日誌。用編輯器打開 `.env`，不要用 `echo ... >> .env`，那會留在 shell history。

## 更新

```bash
git pull
make build                    # 只有程式或套件清單有變才會重建，沒變的層用快取（實測：改程式重建約 15 秒）
make up CLOUD=1               # 只重建有變的容器
make ready
```

**沒有自動回滾**。更新出問題時，`git checkout` 回上一個提交，再 `make build` 與 `make up`。映像只有一個標籤 `nccu-rag-assistant:local`，新的會蓋過舊的。

## 開發這個 repo

```bash
scripts/run_tests.sh fast                    # rag/tests、recent、基準系統，約 1.5 分鐘
scripts/run_tests.sh all                     # 再加評測的 live cache 與 systems，約 5 分鐘
scripts/run_tests.sh rag.tests.test_settings # 只跑指定的模組，數秒
```

這支腳本固定用一個假的 `OLLAMA_API_KEY`（`load_dotenv` 不會蓋掉已經設好的變數，所以 `.env` 裡的真金鑰不會進到測試的程序）、`LIVE_BROWSER=off`、一個指向關閉埠的代理，所以測試不會連任何網站，也不會呼叫模型。

改了 compose 或 Dockerfile 之後，`rag/tests/test_docker_files.py` 會檢查：預設不開埠、金鑰不在環境變數裡、`CLOUD=1` 與 `COURSE=1` 不能混用、存取紀錄關閉等。

接下來：[docker-operations.md](docker-operations.md)。
