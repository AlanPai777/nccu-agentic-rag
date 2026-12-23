# An Agentic Question-Answering System for Cross-Office Administrative Procedure Integration

*NCCU Academic Affairs RAG Assistant*

A bilingual (Chinese/English) Q&A system for **National Chengchi University (NCCU)** academic affairs. Students and staff ask natural-language questions about course registration, graduation requirements, leave-of-absence procedures, tuition, dormitories, and more — the system returns grounded answers with cited sources, pulled from 150+ crawled NCCU subdomains.

<!--
DEMO VIDEO (to be added by the author, last step). Do not put a made-up link here.
  1. On github.com, open README.md and click the pencil (Edit).
  2. Drag the mp4 file into the editor and wait until GitHub inserts its own URL
     (it looks like https://github.com/user-attachments/assets/...).
  3. Keep that URL on a line of its own, with an empty line before and after it, right here.
  4. Click Preview and check that a player appears, then commit.
  5. Delete this comment.
Notes: GitHub limits the upload size (about 10 MB on a free account, not verified; follow the message GitHub shows).
If the file is too large, shrink it to 720p and 30-60 seconds. Push local changes first, then edit on github.com,
otherwise the next local push is rejected and needs a git pull. Make sure the recording shows no host names,
IP addresses, keys or .env contents.
-->

## Try it

- **[Live demo](https://docs.nccu-helper.duckdns.org/)** — ask a question about NCCU academic affairs; answers come with their sources.
- **[Project page](https://alanpai777.github.io/projects/agentic-rag/)** — the project write-up, including the report.
<!-- Slides: add a bullet here with the link to the online slides when it is ready, e.g. "- **[Slides](URL)** — the presentation (shared, editable online)." -->

## About this project

This repository is part of the **大地遊戲 - 整合處室系統** project of the [NCCU-AI-SYSTEM](https://github.com/NCCU-AI-SYSTEM) organization. I was responsible for the Agentic RAG component and built an Agentic-RAG-specific UI on top of the team's shared frontend.

### Related repositories

- [CourseLangChain-all](https://github.com/NCCU-AI-SYSTEM/CourseLangChain-all) — the team project: the deployment that brings the assistants and the shared frontend together.
- [CourseLangChain-frontend](https://github.com/NCCU-AI-SYSTEM/CourseLangChain-frontend) — the shared frontend, with the page for this assistant ("政大 AI 助手").
- [NCCU-Crawler](https://github.com/AlanPai777/NCCU-Crawler) — the crawler that produced the corpus this assistant searches.

## How it works

**Topics covered**: course registration (credit limits, add/drop deadlines, cross-school enrollment) · academic records & graduation requirements · leave of absence, reinstatement, and withdrawal procedures · tuition & fee refund policies · student affairs (scholarships, dormitories, clubs, counseling) · library services · international/exchange student services · general affairs & campus regulations.

Two implementations live in this repo. The Agentic RAG is the one in use; the Classic RAG is kept for reference.

| | Agentic RAG | Classic RAG |
|---|---|---|
| Entry point | `agentic_rag.py` | `rag/classic_rag.py` |
| Status | **Production, active development** | Stable, not actively developed |
| Retrieval | LLM-driven tool loop (search/grep/fetch pages, no chunking) | Qdrant dense + FTS5 keyword → RRF fusion |
| Setup | A model endpoint + a 20 min index build (see **Setup** below) | 3 local services + a 40–60 min index build |
| Data needed | Included in this repo (the search index is built from it) | Included, plus a built Qdrant/FTS5 index |

## Setup 安裝與啟動

（這一節用繁體中文寫，其餘段落是英文。English runbook for the Python path: [docs/setup.md](docs/setup.md).）

助手要能回答問題，需要三樣東西：**程式與語料**（clone 就有，語料是 git 追蹤的 `output/*/extracted_*.jsonl`，約 940 MB）、**搜尋索引**（不在 git 裡，要自己建，約 20 分鐘、3.5 GB）、**一個模型端點**（Ollama 雲端要一組金鑰，或本機、別台機器上的 Ollama）。**不需要**重新爬取學校網站。

標「實測」的是在 WSL2（Docker 29.10.1、Python 3.14.4）上做過的。

### 先選一條路

| | 路徑一：Docker | 路徑二：直接用 Python |
|---|---|---|
| 適合 | 在別人的機器上跑、部署、不想自己裝 Python 與瀏覽器 | 開發、改程式、除錯 |
| 需要 | Docker Engine 與 Compose v2、`make`（選用）、約 6 GB 磁碟 | Python 3.14（實測，別的版本未驗證）、約 4 GB 磁碟 |
| 啟動 | `make up CLOUD=1` | `python server.py` 或 `python agentic_rag.py "問題"` |
| 詳細說明 | [docs/docker.md](docs/docker.md)、[docs/docker-operations.md](docs/docker-operations.md) | [docs/setup.md](docs/setup.md) |

兩條路用同一份程式與同一份索引，**埠 8001 同一時間只能有一個在用**。

### 路徑一：Docker

```bash
git clone <倉庫位址>
cd nccu-academic-rag
cp .env.example .env          # 用編輯器打開，填 OLLAMA_API_KEY（Ollama 雲端的金鑰：https://ollama.com/settings/keys）
make index                    # 建索引，約 20 分鐘；第一次也會建映像（約 2 分鐘，下載約 560 MB）
make up CLOUD=1 DEV=1         # 啟動；DEV=1 把埠開在 127.0.0.1:8001，只開給這台主機
make ready                    # 等約一分鐘，預期容器 healthy、ready=True
```

問一題（`live=off` 不連學校網站）：

```bash
curl -N "http://127.0.0.1:8001/ask?question=出納組電話幾號&live=off"
```

看到一串 `data:` 開頭的事件，最後是 `SPECIAL_END_TOKEN`，就成功了（實測約 10 秒）。結束時 `make down CLOUD=1 DEV=1`。

| 你要 | 改成 |
|---|---|
| 不用雲端、用本機 Ollama | `make up LOCAL_MODEL=1`（第一次會下載約 20 GB 的模型，未驗證）。**先確認 `.env` 裡 `OLLAMA_HOST`、`OLLAMA_MODEL` 這兩行是註解掉的**（`.env.example` 本來就是），否則助手仍然會連雲端，下載的目標也會變成 `.env` 裡寫的模型 |
| 用課程團隊的 Ollama | `make up COURSE=1`（未驗證） |
| 用雲端模型，並加入課程團隊的網路 | `make up CLOUD=1 JOIN=1`（未驗證） |
| 用別台機器的 Ollama | 在 `.env` 設 `OLLAMA_HOST` 與 `OLLAMA_MODEL`，見 [docs/docker-operations.md](docs/docker-operations.md) |
| 用只有 `/v1` 的伺服器（llama.cpp、vLLM） | 在 `.env` 設 `LLM_PROTOCOL=openai`、`OPENAI_BASE_URL`、`OPENAI_MODEL`，見 [docs/docker-operations.md](docs/docker-operations.md)「只有 `/v1` 的伺服器」。這條路徑預設會在最終答案提示詞附上「用繁體中文回答」的規則，`ANSWER_LANGUAGE_RULE=off` 可關閉 |
| 完全不要碰學校網站 | 在指令前加 `LIVE_FETCH=off`，例如 `LIVE_FETCH=off make up CLOUD=1 DEV=1` |
| 同一題再問，很快就出來 | 這是**答案快取**（預設開）：只在 Docker 的 `server.py`，同一題問滿 3 次後，之後的回答從快取重播，每份存 1 天。檔案是 `data/cache/answers.sqlite`，**存答案與問題原文**。不想留紀錄：`.env` 寫 `ANSWER_CACHE=off`；只關相似問題的比對：`ANSWER_CACHE_SEMANTIC=off`；清掉：`make cache-clear`。開發搜尋或抓取的程式時請關掉，否則會看到舊答案。細節見 [docs/docker-operations.md](docs/docker-operations.md)「答案快取」 |

### 路徑二：直接用 Python

```bash
git clone <倉庫位址>
cd nccu-academic-rag
python3 -m venv venv && source venv/bin/activate
pip install -r requirements-assistant.txt     # 不是 requirements.txt，見下方說明
playwright install chromium                   # 只有「查現場」要渲染頁面時才用。Linux 上加 --with-deps。不裝的話在 .env 設 LIVE_BROWSER=off

cp .env.example .env                          # 用編輯器打開，填 OLLAMA_API_KEY
python scripts/build_index.py                 # 建索引，約 20 分鐘，寫到 rag/fts_proto3.db（已存在就拒絕，不覆寫）
python -m rag.readiness                       # 預期最後一行 ready: index ...

python agentic_rag.py "如何辦理休學"           # 命令列問一題
LANGFUSE_TRACING_ENABLED=false python server.py   # 或啟動 API 伺服器（埠 8001），給前端用
```

`requirements.txt` 是整個倉庫（含 Classic RAG 與評測）的舊清單，**缺 `langchain-ollama`**，只裝它會在匯入時失敗。助手請用 `requirements-assistant.txt`（16 個套件，固定版本）。這份清單在 Docker 映像裡用 Python 3.14 裝過，`pip check` 無衝突；在全新的 venv 裡從頭跑完上面的步驟，**沒有完整做過**。

`LLM_PROVIDER=openrouter` 還需要另外安裝 `llama-index`（`openai` 與 `langchain-openai` 已經在 `requirements-assistant.txt` 裡，給 `LLM_PROTOCOL=openai` 用），這份 README 不涵蓋。

### 確認有沒有成功

| 檢查 | 預期 |
|---|---|
| `make ready`（Docker）或 `python -m rag.readiness`（Python） | `ready`，沒有 `NOT READY` |
| `curl -s localhost:8001/config`（`python server.py` 或 `DEV=1`） | `{"live_available":...,"snapshot_date":"2026-08-19"}` |
| 問一題 | 有答案與來源，沒有錯誤事件 |

### 常見問題

| 現象 | 原因與做法 |
|---|---|
| `NOT READY: index_file` | 索引還沒建。`make index` 或 `python scripts/build_index.py` |
| 回 401 | 金鑰不對，或 `.env` 還留著範例的 `your_ollama_api_key_here` |
| `make up CLOUD=1` 說 `OLLAMA_API_KEY ... is not set` | `.env` 沒有 `OLLAMA_API_KEY` 這一行 |
| 助手一直重複同一個搜尋，很久沒有答案 | 本機 Ollama 的上下文太小被截斷，見 [docs/docker-operations.md](docs/docker-operations.md) 的「Ollama 的上下文長度」 |
| 埠 8001 被占用 | 容器與 `python server.py` 不能同時開 |
| 容器裡第一次查學校網站（快取是空的）要等一兩分鐘或出現 `ConnectTimeout`，但直接 `python server.py` 同樣的問題很快 | 網路路徑上有 VPN、PPPoE 或隧道，容器的網路 MTU 比路徑能通過的大（預設已是 1400；仍然太大就在 `.env` 寫 `NETWORK_MTU=1300`，再 `make down`、`make up`）。直接在 WSL 跑的程式用的是 WSL 自己的網卡，要另外 `sudo ip link set dev eth0 mtu 1400`。見 [docs/docker-operations.md](docs/docker-operations.md) 的「出問題時」 |

其他現象見 [docs/docker-operations.md](docs/docker-operations.md) 的「出問題時」。

### 下一步

| 我要 | 看 |
|---|---|
| 接前端（政大 AI 助手頁） | [docs/docker-operations.md](docs/docker-operations.md) 的「接前端」 |
| 接進課程團隊的部署 | [docs/docker-operations.md](docs/docker-operations.md) 的「接進課程團隊的部署」 |
| 打開「查現場」 | [docs/setup.md](docs/setup.md)（Path 1c）與下面的 Live check 一節 |
| 跑測試 | `scripts/run_tests.sh fast`（約 1.5 分鐘，不連網、不呼叫模型） |

## Live check against nccu.edu.tw (Phase J)

The corpus is a snapshot (pages as of 2026-08-19; the office contact directory as of 2026-08-25). With **live mode** on, the pages an answer is actually based on are re-fetched from `nccu.edu.tw`, compared with the snapshot, and each source is shown with the time it was checked and what was found: *unchanged*, *updated*, *taken from the site*, or *site unreachable, database used*. It is a demonstration that the system can look things up right now, not a claim of better answers.

- It is **off unless asked for**: with `LIVE_FETCH` unset the CLI and `curl` never contact the university's servers. The frontend's "查現場" switch (default on) asks for it per question.
- Searching (`search_texts`, `grep_texts`) always reads the database; only reading a page, a form, or an office's staff page checks the site.
- How to run it and what the settings mean: [docs/setup.md](docs/setup.md#path-1c--live-mode-checking-pages-against-nccuedutw). How it works: [docs/architecture.md](docs/architecture.md#live-check-against-nccuedutw-phase-j).

## Recent announcements and events

Questions such as 今天有什麼公告 or 昨天有什麼活動 are answered from list pages read at that moment: the campus announcements of the university home page, the news of the Office of Academic Affairs, and the activity registration site. A question that names a registered unit, such as 圖書館最近有什麼公告, reads that unit's news instead (general affairs, two student affairs units, the library, the computer centre, academic affairs).

- It **needs live mode**. Without it the answer only asks you to turn the check on, because the database snapshot cannot say what is new.
- Only the first page of each list is read at the start, and units that are not registered are not read. An answer says when a period is not covered.
- How it works: [docs/architecture.md](docs/architecture.md#recent-announcements-and-events). Adding a list page: [rag/capabilities/recent/README.md](rag/capabilities/recent/README.md).

## Documentation

| I want to... | See |
|---|---|
| Get it running (full setup, Docker or Python) | [Setup](#setup-安裝與啟動) above, [docs/docker.md](docs/docker.md), [docs/setup.md](docs/setup.md) |
| Run, operate and debug the Docker setup | [docs/docker-operations.md](docs/docker-operations.md) |
| Understand how the pipeline works | [docs/architecture.md](docs/architecture.md) |
| Run the SSE API server (connect a frontend) | [docs/setup.md](docs/setup.md#path-1b--run-the-assistant-api-server-for-a-frontend-integration) |
| Turn live checking on, or look at the live UI without any network | [docs/setup.md](docs/setup.md#path-1c--live-mode-checking-pages-against-nccuedutw) |
| Update or expand the crawled corpus | [docs/setup.md](docs/setup.md#path-2--refresh-or-expand-the-corpus) |
| See what is not done yet and the known limitations | [docs/architecture.md](docs/architecture.md#future-work) |
| Run the classic (embedding-based) system | [docs/setup.md](docs/setup.md#classic-rags-services-only-if-running-ragclassic_ragpy), README table in "How it works" |

## License

MIT
