# NCCU 學務問答助手：Docker 日常操作

第一次部署與更新見 [docker.md](docker.md)。這裡放服務本身的細節、接前端、接進課程團隊的部署、安全，以及出問題時怎麼查。主機專屬的筆記（主機名稱、帳號、金鑰位置）寫在 `docs/docker-operations.local.md`，不進 git。

標「實測」的是在 WSL2（Docker 29.10.1、Compose v5.8.1）上做過的，標「未驗證」的沒有做過。

## 容器

compose 專案名是 `nccu-rag`，容器名是「專案名-服務-編號」，例如 `nccu-rag-assistant-1`。

| 容器 | 主機埠 | 說明 |
|---|---|---|
| `assistant` | 預設**沒有**；`DEV=1` 時 `127.0.0.1:8001` | 助手後端，uvicorn 單一程序。以 `APP_UID` 執行（非 root），內含 Chromium。掛載：索引（唯讀）、語料 `output/`（唯讀）、快取（可寫） |
| `indexer` | 無 | 一次性，建索引，profile `build-index`，由 `make index` 啟動 |
| `ollama` | 無 | compose 自帶的模型伺服器，profile `local-model`，模型放在 volume `ollama-models` |
| `ollama-pull` | 無 | 一次性，下載 `OLLAMA_MODEL` 後結束，profile `local-model` |

網路名稱固定是 `nccu-rag`，別的 compose 專案可以用 `external: true` 加入它。

**單一程序**：對話記憶放在這個程序的記憶體裡（`InMemorySaver`），開第二個 worker 就看不到彼此的對話，所以不要用多個 worker 或多個副本。重啟之後所有對話記憶都會消失。

## 常用指令

| 動作 | 指令 |
|---|---|
| 啟動（雲端模型） | `make up CLOUD=1` |
| 啟動並把埠開給這台主機（接前端或 `curl` 用） | `make up CLOUD=1 DEV=1` |
| 關閉 | `make down`，最保險是帶和啟動時相同的旗標，例如 `make down CLOUD=1 DEV=1` |
| 狀態 | `make ready`（容器健康狀態加上還缺什麼）、`docker compose ps` |
| 即時日誌 | `make logs`，Ctrl+C 離開 |
| 重建映像 | `make build` |
| 建索引 | `make index` |
| 助手有沒有上線（`DEV=1` 時） | `curl -s localhost:8001/config`、`curl -s localhost:8001/ready` |
| 進容器看一下 | `docker compose exec assistant sh` |
| 只檢查 compose 設定的語法 | `docker compose -f compose.yaml config -q` |

**不要**用不帶 `-q` 的 `docker compose config`：它會把 `.env` 的值展開印出來，包含金鑰。

沒有 `make` 時的對照：

| `make` | 對應的指令 |
|---|---|
| `make up CLOUD=1` | `mkdir -p data/index data/cache && docker compose -f compose.yaml -f compose.cloud.yaml up -d` |
| `make up LOCAL_MODEL=1` | `docker compose -f compose.yaml --profile local-model up -d` |
| `make index` | `docker compose -f compose.yaml --profile build-index run --rm indexer` |
| `make ready` | `docker compose -f compose.yaml ps assistant && docker compose -f compose.yaml exec assistant python -m rag.readiness` |

`/ready` 回 200 表示可以回答問題；回 503 只列出哪幾項檢查失敗（名稱），**不含主機位址、檔案路徑與補救指令**，因為這個端點可能被外面看到。路徑與補救指令看 `make ready` 的輸出，或容器日誌開頭的 `NOT READY:` 行。它只看本機的檔案（索引、語料），**不檢查模型連不連得上**，所以容器 healthy 不代表模型端點可用。`/health` 永遠回 200，只表示程序活著。

## 模型連線方式

助手只需要知道「去哪裡找 Ollama」，也就是 `OLLAMA_HOST` 與 `OLLAMA_MODEL`，換位址不用改程式。

| 用法 | 怎麼設 | 狀態 |
|---|---|---|
| Ollama 雲端 | `make up CLOUD=1` | 常用，可用 |
| 這台主機上已經在跑的 Ollama | 測試用，見下面「SSH 隧道與測試用的 hostnet」 | 可用 |
| compose 自帶的 Ollama | `make up LOCAL_MODEL=1` | 還沒試過（要下載約 20 GB 的模型） |
| 別台機器的 Ollama（SSH 隧道） | 見下 | 可用（用共用的 `gemma4:31b` 試過） |
| 課程團隊的 Ollama | `make up COURSE=1` | 還沒試過，見「接進課程團隊的部署」 |
| 雲端模型，並加入課程團隊的網路 | `make up CLOUD=1 JOIN=1` | 還沒試過，見「接進課程團隊的部署」 |
| 只有 `/v1` 的伺服器（llama.cpp、vLLM） | `LLM_PROTOCOL=openai` | 可用，見下面「只有 `/v1` 的伺服器」 |

只有 OpenAI 相容介面（`/v1`）的伺服器，例如 llama.cpp 的 `llama-server`，用 `LLM_PROTOCOL=openai`（見下面「只有 `/v1` 的伺服器」）。Ollama 本身兩種介面都有。

### 登入不等於用算力

| 層次 | 做了什麼 | 算力在哪裡 |
|---|---|---|
| 登入（`ssh 使用者@主機`） | 在那台主機開一個終端機，指令在那台執行 | 在那台，但只有你手動跑的指令才用得到 |
| 隧道（`ssh -L`） | 在這台開一個埠，連它就等於連到對方的服務。助手在這台跑，只是把「問模型」的請求送過去 | 模型在對方跑，助手在這台跑 |
| 把整個助手放到那台去跑 | 助手、索引、Chromium 都在那台 | 全在那台 |

要用別台機器的算力，那台上必須有 Ollama 在跑、模型已經載好、而且有一條路能到它。登入只是這條路的通行證。

### SSH 隧道與測試用的 hostnet

**在那台主機上先查**（全部唯讀，不呼叫模型）：

| 要看什麼 | 指令 |
|---|---|
| Ollama 聽哪個埠 | `ss -ltn \| grep -E ':114[0-9]{2}'` |
| 有哪些模型 | `OLLAMA_HOST=127.0.0.1:<埠> ollama list` |
| GPU 與誰在用 | `nvidia-smi`、`nvidia-smi --query-compute-apps=pid,process_name,used_memory --format=csv` |
| 那個行程怎麼啟動的 | `ps -o pid,user,etime,args -p <PID>` |
| 模型有沒有工具呼叫能力 | `OLLAMA_HOST=127.0.0.1:<埠> ollama show <模型標籤>`，看 `Capabilities` 有沒有 `tools` |
| 載入了哪些模型 | `curl -s localhost:<埠>/api/ps` |

`ollama` 指令預設連 11434。Ollama 不在預設埠時，一定要加 `OLLAMA_HOST=127.0.0.1:<埠>`，否則會看到空的或連不上。GPU 是共用的，已經被別人占滿時，不要去載大模型。

**在你這台開隧道**（另一個終端機視窗，保持開著，Ctrl+C 關閉）：

```bash
ssh -N -L 11436:localhost:<遠端埠> \
    -o ExitOnForwardFailure=yes -o ServerAliveInterval=30 -o ServerAliveCountMax=3 \
    <使用者>@<主機>
curl -s localhost:11436/api/version          # 通了會回遠端 Ollama 的版本
curl -s localhost:11436/api/tags             # 看到遠端的模型
```

| 部分 | 意思 |
|---|---|
| `-N` | 不開 shell，只做轉發 |
| `-L 11436:localhost:<遠端埠>` | 本機埠:遠端看到的主機:遠端埠。`localhost` 是在**遠端**解讀的，也就是那台自己的 Ollama |
| `11436` | 你這台監聽的埠。**不要用 11434**，那通常是你自己的 Ollama |
| `ExitOnForwardFailure=yes` | 本機埠被占用時直接失敗，不要假裝成功 |
| `ServerAliveInterval=30`、`ServerAliveCountMax=3` | 每 30 秒送心跳，跑一題要好幾分鐘，才不會被中間設備切斷 |

隧道只綁 `127.0.0.1`（預設），**不要**改成 `0.0.0.0`，否則同網路的人可以透過你的隧道用那個模型。你的提問與送進模型的頁面文字會經 SSH 送到那台主機，要先確認那台可以接受。

**用 hostnet 測試**：容器在自己的網路裡，連不到這台主機的 `127.0.0.1`，所以測試時讓容器共用主機網路：

```bash
OLLAMA_HOST=http://127.0.0.1:11436 OLLAMA_MODEL=<模型標籤> LIVE_FETCH=off \
  docker compose -f compose.yaml -f compose.hostnet.yaml up -d
docker compose -f compose.yaml -f compose.hostnet.yaml down          # 測完關掉
```

`compose.hostnet.yaml` **只供測試**：容器沒有網路隔離，所以它讓伺服器只聽 `127.0.0.1`，否則會聽在這台主機的所有介面。不要拿它來部署。

要用哪個模型：必須有 `tools` 能力（工具呼叫），而且記憶體放得下下一節的上下文長度。

**建議的遠端限制**（參考課程團隊的 `llm-tunnel/README.md`）：遠端的 `~/.ssh/authorized_keys` 那一行寫 `from="<來源IP>",restrict,port-forwarding,permitopen="127.0.0.1:<埠>",command="/bin/false"`，限制來源、只允許轉發到 Ollama、不能執行指令。金鑰與 `known_hosts` 不進 git。取得主機金鑰時要比對指紋，不要直接信任 `ssh-keyscan` 的結果。

### 只有 `/v1` 的伺服器（OpenAI 相容介面）

llama.cpp 的 `llama-server`、vLLM、LM Studio 這類伺服器不說 Ollama 的協定，只說 OpenAI 的 `/v1/chat/completions`。在 `.env` 設：

```
LLM_PROTOCOL=openai
OPENAI_BASE_URL=http://127.0.0.1:18081/v1
OPENAI_MODEL=<伺服器上的模型名稱>
LLM_EXTRA='{"chat_template_kwargs": {"enable_thinking": false}}'
```

伺服器在別台機器、同一個網路連得到時，把位址換成那台的主機名稱與埠。例如用 llama.cpp 的 `llama-server`（啟動時加 `--jinja`，`--port 18080`）跑 `qwen3.8-flash-next`：

```
LLM_PROTOCOL=openai
OPENAI_BASE_URL=http://<llama-server 所在的主機>:18080/v1
OPENAI_MODEL=qwen3.8-flash-next
LLM_EXTRA='{"chat_template_kwargs": {"enable_thinking": false}}'
```

| 變數 | 說明 |
|---|---|
| `LLM_PROTOCOL` | `openai` 時，**程式裡每一次模型呼叫**（主迴圈、最終答案、近期迴圈，以及查詢重寫、路由、自評、辦公室與聯絡人解析）都送去這台伺服器，`OLLAMA_*` 不再使用。不設或留空就是 Ollama，行為和以前一樣。打錯字會拒絕啟動 |
| `OPENAI_BASE_URL`、`OPENAI_MODEL` | 沒有預設值，缺任何一個都拒絕啟動 |
| `LLM_EXTRA` | 每個請求多帶的欄位，JSON 物件。`.env` 裡要用**單引號**包住；不是合法的 JSON 物件就拒絕啟動。不要把金鑰放在這裡 |
| `OPENAI_API_KEY` | 選用，本機伺服器不看。沒設就送占位字串 `none`。不用 Docker 時也可用 `OPENAI_API_KEY_FILE=<檔案>` |

- **回答語言**：有些模型（例如 Qwen）會用簡體中文回答。最終答案的提示詞最後面會附一條規則：依原始問題的語言回答，中文（含簡體字提問）用繁體中文（臺灣用語），英文用英文。**只有 `LLM_PROTOCOL=openai` 預設開**，Ollama（gemma）預設關，提示詞和以前逐字相同。`ANSWER_LANGUAGE_RULE=on` 讓兩種協定都開，`off`（或任何其他值）讓兩種都關。這是一條提示詞規則，模型偶爾還是會漏出簡體字。只涵蓋最終答案，搜尋關鍵字與聯絡人姓名沒有處理。
- **拒絕啟動的樣子**：容器日誌開頭會有 `NOT READY: model_settings: ...` 與要改哪個變數；`make ready` 也看得到，`/ready` 對外只顯示 `model_settings` 失敗。
- **Docker 還不能用需要金鑰的伺服器**：compose 沒有把 `OPENAI_API_KEY` 交給容器（環境變數會被 `docker compose config` 與 `docker inspect` 顯示出來，要像 Ollama 那樣用 secret 檔案，尚未做）。本機的 `llama-server` 不需要金鑰，不受影響。
- **容器連得到那台伺服器才行**：`127.0.0.1` 在容器裡是容器自己。測試用 `compose.hostnet.yaml`（見上一節），正式環境要用容器網路裡看得到的位址。
- **伺服器要支援工具呼叫**：`llama-server` 要加 `--jinja`。上下文長度是伺服器啟動時決定的（`--ctx-size`），見下一節的說明。
- **已用 `llama-server`（模型 `qwen3.8-flash-next`）跑過**，vLLM 等其他伺服器沒試過。輸出上限用 `max_tokens`（直接呼叫）與 `max_completion_tokens`（LangChain 的 `ChatOpenAI`），`llama-server` 兩種都遵守。
- **改 `.env` 之後要重建容器才生效**：容器的環境變數是建立時定下來的，只改 `.env` 或只重開不重建，容器還是舊的設定。用 `make up`（與原本相同的旗標）重建，再用 `make ready` 確認。
- **主機名稱不能是空的**：用 shell 變數寫 `.env` 時，變數沒設會得到 `http://:18080/v1`，症狀是 `APIConnectionError`。寫完用 `grep -c -E '^OPENAI_BASE_URL=http://[^:/]+:[0-9]+/v1$' .env` 確認有一行符合。
- **主機連得到，不代表容器連得到**：容器有自己的網路。用一個只開 TCP 連線、不送請求的測試（旗標與 `make up` 相同）：`docker compose -f compose.yaml exec -T assistant python -c "import socket; socket.create_connection(('<主機>', 18080), 5); print('ok')"`。
- **這種伺服器通常沒有金鑰**：同一個網路裡連得到的人都能用，也會佔用它的 slot。用之前先問伺服器的管理者。連線沒有加密。
- **同時處理題數**：依伺服器的 slot 數設，例如 4 個 slot 設 3（`make limits MAX=3`，旗標與 `make up` 相同），留一個給別人。
- **切換與切回**：用這種伺服器時，`make up` 不帶 `CLOUD=1`（金鑰不必交給容器）。切回雲端：把上面四行在 `.env` 註解掉（`#` 開頭），再 `make up CLOUD=1`。**不先註解就切，四行還在，助手會繼續用這台伺服器。**
- **換模型後答案快取要重新暖機**：快取的鍵含模型與協定，換了之後舊答案不會被用到（沒有被刪，換回來時，沒過期的還能用）。

### Ollama 的上下文長度

Ollama 預設的視窗很小（多數機器上是 4096），超過就**悄悄截掉提示的開頭，而且不報錯**。助手不知道自己該做什麼，就一直重複同一個搜尋，直到跑很久或撞上限。

單次呼叫能有多大：助手每一輪都把整份歷史送給模型（讀過的頁面全文都在裡面，沒有截短，輪數也沒有上限），所以單次輸入隨讀的頁面數累積變大。**一次呼叫的輸入加輸出可以到將近 2 萬 token**（複合題或多輪對話會更多）。

所以 compose 自帶的 Ollama 預設 `OLLAMA_CONTEXT_LENGTH=32768`。這**不是**最大值：暫存（KV cache）隨長度線性增加，8B 模型在 32768 約 4 GB（依架構估算，沒有實測），131072 約 16 GB。記憶體不夠時在 `.env` 降到 `16384`。課程團隊自己用 16384。

| 你用的是 | 怎麼設 |
|---|---|
| compose 自帶的 Ollama | `.env` 的 `OLLAMA_CONTEXT_LENGTH` |
| 你自己的 Ollama | 啟動時 `OLLAMA_CONTEXT_LENGTH=32768 ollama serve` |
| 沒辦法改伺服器的啟動方式 | 做一個變體模型：`printf 'FROM <模型>\nPARAMETER num_ctx 32768\n' > Modelfile`，`ollama create <模型>-32k -f Modelfile`（不下載，只多一份設定），`OLLAMA_MODEL` 改用新名稱。`ollama show <新名稱>` 看得到 `num_ctx`，不需要呼叫模型 |
| Ollama 雲端 | 不用設。模型的最大視窗是 262144，實際用多少由雲端決定。我們一直正常 |
| llama.cpp（`llama-server`） | 啟動時就固定：`--ctx-size` 是**總量**，由 `--parallel` 個 slot 平分（我們用過的那台：131072 除以 4，每個 slot 32768，用 `GET /props` 可以查）。客戶端不用也不能設。見「只有 `/v1` 的伺服器」 |

**共用的 `gemma4:31b`（課程團隊的 Ollama）目前載入的視窗是 16384**（`GET /api/ps` 的 `context_length`，從隧道那端查到）。這是視窗，輸入加輸出合計，不是只限輸入。困難題一次呼叫的輸入加輸出可以到將近 2 萬 token，16384 就不夠，超過時 Ollama 不會報錯，是悄悄截掉開頭。要調大視窗請找伺服器的管理者決定：視窗和目前載入的不同時，Ollama 會把 31B 重新載入，**會中斷正在用它的所有人**。我們這邊不送 `num_ctx`，視窗完全由伺服器設定。

想知道自己實際用了多少，開 `LLM_LOG=info`，見「日誌」。

## 答案快取

同一個問題再問一次，不用再花一兩分鐘，約一秒就回，demo 時很方便。**預設開**。

| 項目 | 說明 |
|---|---|
| 怎麼運作 | 第一次真的去跑，把整串事件（進度列、來源、答案）記下來；之後原樣重播。一題最多存 **3 份**：前 3 次都是真實系統，**第 4 次起輪流**回這 3 份，所以不會每次都一模一樣 |
| 什麼算同一題 | 整理後的問題文字（空白、全形半形、大小寫、結尾問號不影響）加上「查現場」開關、模型、提示詞等。**說法不同時**，由模型再判斷一次（見下一列）；「休學」和「復學」只差一個字，答案完全不同，所以判斷很嚴格 |
| 相似的問題 | **預設開**。找不到一模一樣的問題時，會請模型把新問題和已存的問題（模型、提示詞、「查現場」開關與網站範圍都相同的那些，最近的 25 題）比一次：只有**問的是完全同一件事、只是說法不同**才算（例：「選課上限幾學分」和「一學期最多可以修幾學分」）；事項、單位、身分、數字不同、拿不準、模型太慢（預設 6 秒）、出錯或回的不是一個數字，一律當作不同題，照常去跑。已存的那題如果還不到 3 份，新說法照常去跑，答案**加進那一題的份數裡**（所以用 3 種不同說法各問一次，也能湊滿 3 份）；3 份存滿之後，再問那題或它的換句話說才命中。命中時標頭是 `similar`，花掉的判斷時間會從重播的時間扣掉，整體仍約 10 秒。沒有可比的題就不呼叫模型。想不比對：`.env` 寫 `ANSWER_CACHE_SEMANTIC=off`。判斷用的是和主程式同一個模型與設定（雲端、本機、OpenAI 相容服務都一樣）；走 OpenAI 相容服務時，請照「接其他主機上的模型」那一節保留 `LLM_EXTRA`（關閉思考），否則模型可能還沒輸出數字就被截斷，結果是永遠判成不同題（不會答錯，只是沒有相似題命中）。判斷只在雲端實測過 |
| 存多久 | 每份各自從產生起算 **1 天**，之後問再多次也不會延長。快取從第 3 份存好時開始回答，到**最早那一份**過期為止（也就是第一次問之後 1 天）；之後該題只剩 2 份，會再跑一次真的補滿 |
| 不快取 | 一個對話的第二題起、**最近公告與活動**（本來就快）、出錯、答案是空的、有頁面讀不到的（見下一列：現場讀不到、改用資料庫快照的，可以選擇保留） |
| 讀不到、改用快照的答案 | 預設**不快取**：網路一時不順，不該把那個樣子存一整天。但**每次都讀不到的頁面**（例如某個 PDF、某個人員頁）會讓那一題永遠暖不起來。`.env` 設 `ANSWER_CACHE_ALLOW_FALLBACK=on`（只有 `on` 有效）就會把「現場讀失敗、改用資料庫快照」的答案也存起來。重播時進度列與來源**照樣標著「使用資料庫」**，不會假裝成已查官網。**完全讀不到、什麼都沒有的頁面（`failed`）仍然不存**。日誌會多一個 `fallback=yes`：`[cache] store outcome=stored fallback=yes`。這個設定不在快取的鍵裡，改了不會讓已經暖好的答案失效；改完要 `make up` 重建容器才會生效 |
| 重播的節奏 | 第一個字 3 秒內、整體約 10 秒（見下面「怎麼看有沒有命中」），不會像預先寫好的一下子全出來 |
| 官網查證時間 | 重播時是**當時**的時間（「12/10 15:12」這種格式帶日期），不會改成現在 |
| 模型連不上時 | 精確命中照常重播（不需要模型）。相似題判斷失敗只是當作沒命中；真的去跑時主模型也連不上，就顯示錯誤，**不會用快取裡最接近的答案頂替**（沒有確認是同一題，等於用可能錯的答案當確定的答案）。demo 前用同一個說法把題目各問 3 次，現場模型出問題時仍能答 |
| 看有沒有用到 | 瀏覽器開發者工具 Network 頁，`/ask` 的回應標頭 `X-Answer-Cache`：`hit`（重播）、`similar`（說法不同但被判斷為同一題）、`miss`、`bypass`、`skip`、`off`；日誌每題一行 `[cache] ...`（沒有提問內容） |
| 看每一題存了幾份 | `make cache-stats`：總數，加上**每個問題一行**（幾份、是否已滿，沒滿會寫還差幾份、被回放幾次、最新一份多久前），不含問題內容。`make cache-list`：同樣，另外顯示每題的前 40 個字（使用者問了什麼，要看才顯示）。暖機時用它確認每題都滿 3 份 |
| 清掉 | `make cache-clear`（全部）、`make cache-clear Q="選課上限幾學分"`（一題）；**伺服器不用重啟**。單次略過並更新：`/ask?...&nocache=1` |
| 關掉 | `.env` 寫 `ANSWER_CACHE=off`。**開發抓取或搜尋的程式時請關掉**，否則會看到舊答案（比對依據看不到這些程式的改動；也可以把 `ANSWER_CACHE_VERSION` 改個數字讓舊答案全部作廢） |
| 隱私 | 檔案 `answers.sqlite` 放在 `data/cache/`，存答案與**問題原文**（比對相似的問題要用）。問題原文只在這個檔案裡，不進日誌、不送到別處，只在比對時交給你設定的模型。`ANSWER_CACHE_SEMANTIC=off` 時只存問題的雜湊，不存原文（但答案本身與進度列仍會透露問了什麼）。**不想留紀錄的部署請設 `ANSWER_CACHE=off`** |

**設定一覽**（都寫在 `.env`，改完 `make down`、`make up`；預設值都不必改）：

| 設定 | 預設 | 意思 |
|---|---|---|
| `ANSWER_CACHE` | 開 | `off` 全關 |
| `ANSWER_CACHE_TTL` | 86400 | 每份答案存幾秒 |
| `ANSWER_CACHE_VARIANTS` | 3 | 一題存幾份、輪流回；設 1 就是每題一份 |
| `ANSWER_CACHE_SEMANTIC` | 開 | `off` 不比對相似問題，也不存問題原文 |
| `ANSWER_CACHE_SEMANTIC_TIMEOUT` | 6 | 比對相似問題最多等幾秒，超過當作不同題 |
| `ANSWER_CACHE_FIRST_SECONDS` / `ANSWER_CACHE_TOTAL_SECONDS` | 3 / 10 | 重播時第一個字幾秒內出現、整體約幾秒；0 就一次出完 |
| `ANSWER_CACHE_VERSION` | （空） | 改個數字，舊答案全部作廢 |

**什麼會讓暖機的答案全部失效**：比對依據是一組條件算出來的鑰匙，其中任何一項變了，舊答案就「找不到」，要重新暖機（故意的：免得把舊提示詞、舊模型、舊資料產生的答案當成新答案）：

| 變了就整組失效 | 例子 |
|---|---|
| 任何一個提示詞（**所有提示詞合算成一個值**，差一個字、一個空白就不同，連沒用到那個提示詞的題目也失效） | 改 `rag/agentic/nodes/synthesis.py` 的 `_SYNTHESIS_PROMPT`，或路由、聯絡人、最近公告、自評等其他提示詞 |
| 模型或協定 | `.env` 的 `OLLAMA_MODEL`、`LLM_PROTOCOL` |
| 語言規則開關 | `ANSWER_LANGUAGE_RULE` |
| 快照日期 | 重新爬取後 `rag/live/config.py` 的 `SNAPSHOT_ASOF` 更新 |
| 手動作廢 | `ANSWER_CACHE_VERSION` 改個數字 |

失效是「找不到」，**不是被清掉**：舊答案還在檔案裡、仍算進 `make cache-stats` 的總數，直到 1 天過期，所以改完請順手 `make cache-clear` 再重新暖機（每題同一說法 3 次、新對話、「查現場」開著）。

反過來，改**搜尋或抓取的程式**不會改變鑰匙，舊答案會繼續被回放，要自己 `make cache-clear` 或改 `ANSWER_CACHE_VERSION`。只改顯示、文件、測試、重播節奏、前端或 gateway 不影響暖機。**demo 前不要更新**；非更新不可時，先看這次提交有沒有動到上面那些東西：`git diff --name-only <現在>..origin/main | grep -E '^rag/(agentic/(nodes|logic)/|router\.py|skills/|capabilities/recent/(agent|message)|live/config\.py)'`（有列出檔案不一定動到提示詞，沒列出一定沒動到那些檔案；模型與開關看 `.env`）。

**怎麼看有沒有命中**：

1. 瀏覽器按 F12，開 **Network（網路）** 分頁，**再**問問題。
2. 點名字像 `ask?question=…` 的那個請求，在 **Headers → Response Headers** 找 `x-answer-cache`：`hit` 是用到快取，`miss` 是這次真的去跑。
3. 或看日誌（`make logs`），每題一行：`[cache] miss`、`[cache] store outcome=stored`、`[cache] hit played=1 age_min=37`、`[cache] judge candidates=5 choice=2 seconds=0.6`（比對相似的問題）、`[cache] similar played=1 age_min=37`（沒有提問內容）。
4. 命中的答案不是一下子全出來：**第一個字約 3 秒出現，整體約 10 秒完成**（預設值，短答案較快），進度列也會在前幾秒內依序出現，看起來像一次很快的真實回答。這兩個時間是從請求到達伺服器起算：查快取、比對相似問題、伺服器忙碌而等待的時間都會先扣掉，所以很多人同時用時也大約是設定的時間（第一個字最快也在重播開始後 0.5 秒，讓進度列看得到）。時間可以用 `ANSWER_CACHE_FIRST_SECONDS` 與 `ANSWER_CACHE_TOTAL_SECONDS` 調整，設 0 就一次出完。

測試時要用**新的對話**；同一個問題要問 **4 次**才會看到 `hit`（前 3 次是真的，各存成一份，第 4 次起輪流回這 3 份）。

demo 前一天或當天早上，把要 demo 的題目各問 3 次（要在 24 小時內），之後都是快取。設定見 `.env.example` 的「Answer cache」。

### 快速暖機（demo 前）

目的：把要展示的題目各存 3 份，demo 時都是重播（第一個字約 2 秒、整題約 6 秒，不呼叫雲端、不排隊）。答案只留 1 天，所以在 demo 當天早上（或前一晚）做。27 題約 15 到 20 分鐘，約 980 次模型呼叫，開著「查現場」時也會對學校網站發請求。

在**主機上**做，直接打 gateway 的 `127.0.0.1:18090`，**不經公開代理**，所以不受「公開網址的請求上限」影響：

```bash
cd ~/workspace/nccu/nccu-agentic-rag     # 你的部署目錄
# 0. 題目：一行一題，原字原句（要和 demo 時問的一樣）；最近公告那類不快取，不要放
#    例：cat > questions.txt <<'EOF' ... EOF
# 1. 暖機專用的限制：排隊約 10 到 15 分鐘，所以等待與單題時間要放寬
make limits CLOUD=1 JOIN=1 MAX=5 QUEUE=100 WAIT=3600 TIMEOUT=3600
# 2. （可省略）清掉舊的，從乾淨的開始
make cache-clear CLOUD=1 JOIN=1
# 3. 每題送 3 次（同時 40 個，助手自己只讓 5 個真跑，其餘排隊）；全部完成才會回到提示字元，建議在 tmux 或 nohup 裡跑
awk '{for(i=0;i<3;i++) print}' questions.txt | xargs -d '\n' -P 40 -I{} curl -s -G "http://127.0.0.1:18090/assistant-api/ask" --data-urlencode "question={}" --data-urlencode "live=on" -o /dev/null
# 4. 驗證：每題再問 1 次（重播，不呼叫雲端），都要是 hit 或 similar（換個說法的題可能併進另一題，所以不要只數 complete 的組數）
awk 1 questions.txt | xargs -d '\n' -P 30 -I{} sh -c 'printf "%s  %s\n" "$(curl -s -D - -o /dev/null -G "$0" --data-urlencode "question=$1" --data-urlencode live=on | tr -d "\r" | grep -i "^x-answer-cache" | tr -d " ")" "$1"' "http://127.0.0.1:18090/assistant-api/ask" {}
make cache-list CLOUD=1 JOIN=1 | grep 'needs'                    # 還缺的組；沒有輸出就好了（只有 miss 的題才需要補）
# 5. 還原（一定要做）：`make limits` 不能有 WARNING
make limits CLOUD=1 JOIN=1 MAX=5 QUEUE=100 WAIT=300 TIMEOUT=1200
```

- 缺的題，把它們放進一個新的檔案再送一次（步驟 3）。**某些題一直暖不起來**，多半是它要讀的某個頁面現場讀不到，答案帶著 `snapshot_fallback`（使用資料庫快照）；在 `.env` 設 `ANSWER_CACHE_ALLOW_FALLBACK=on` 並 `make up` 才會存。
- 不要把同一批的 `WAIT`／`TIMEOUT` 留在 3600：使用者不會等那麼久。
- 要從別的電腦經公開網址暖機，同一個 IP 任何一分鐘內不要超過約 60 個請求（見「公開網址的請求上限」）。

## 限制單題的時間與同時處理的題數

助手預設**什麼都不限制**：一題可以跑多久、同時有幾題在跑都沒有上限。一題卡住（網頁一直讀不到、自評一直重寫）會一直佔著連線，直到使用者關掉分頁。要限制，有四個數字：

| 數字 | 檔案裡的名稱 | 環境變數（`.env`） | 預設 | 意思 |
|---|---|---|---|---|
| 同時處理的題數 | `max_running` | `MAX_RUNNING_QUESTIONS` | 0（不限） | 同一時間**真的在跑**的題數，其餘的排隊，依到達順序輪流 |
| 排隊的人數 | `max_queue` | `MAX_QUEUED_QUESTIONS` | 100 | 最多幾題可以排隊，再來的立刻被告知「目前使用的人較多」；0 表示不排隊 |
| 排隊最久等多久 | `queue_wait_seconds` | `QUEUE_WAIT_SECONDS` | 300 | 超過就被告知「目前使用的人較多」 |
| 單題最久多久 | `question_timeout_seconds` | `QUESTION_TIMEOUT_SECONDS` | 0（不限） | 從**請求到達**起算，**包含排隊的時間** |

只有真的在跑的題受限制。**從快取重播的答案不排隊、也不算名額**（它們十秒內就結束），所以很多人同時問「已經暖好的題」不會被擋。

### 不重啟就能改：`make limits`

數字放在檔案 `data/cache/limits.json`（和答案快取同一個資料夾），伺服器每隔幾秒（最多 2 秒）重讀一次，所以**改了立刻生效，不用重啟**。重啟會切斷正在寫的答案、清掉所有對話記憶（對話在記憶體裡），demo 當天不該為了改數字做這件事。

```bash
make limits                          # 看現在生效的數字，以及每個數字來自檔案、環境變數還是預設
make limits MAX=5                    # 同時最多 5 題在跑
make limits MAX=50 QUEUE=100 WAIT=300 TIMEOUT=600
make limits MAX=0                    # 不限同時題數（0 就是關掉）
make limits CLEAR=1                  # 刪掉檔案，回到環境變數與預設
```

改了就一直留著（檔案在掛載的資料夾裡，容器重啟也不會變回去），所以**測試時改的小數字要記得改回來**：單題時間小於 60 秒時，`make limits` 會多印一行 `WARNING`，提醒你這可能是測試留下的值（新題通常要 10 秒以上，會全部被切掉，暖機也一題都存不進去）。

每個數字的來源順序是：**檔案 ＞ 環境變數 ＞ 預設**。檔案裡寫 `0` 會把「同時題數」或「單題時間」關掉，即使環境變數有設。

- 調高同時題數：排隊中的題**立刻**一起進去。
- 調低同時題數：正在跑的題**一題都不會被中斷**，新的題排隊，直到正在跑的題數降到新上限以下。
- 檔案裡某個數字不能用（不是數字、負數、小數放在要整數的地方、布林值）：只忽略那一個，由環境變數或預設決定。
- 檔案不是合法的 JSON（例如編輯到一半）：整個忽略，**沿用上一次好的數字**，日誌有一行 `[limit] file unreadable`。
- 也可以直接用編輯器改 `data/cache/limits.json`，例如：`{"max_running": 5, "max_queue": 100, "queue_wait_seconds": 300, "question_timeout_seconds": 1200}`。

### 被擋下或逾時時使用者看到什麼

| 情況 | 瀏覽器收到 | 日誌（不含提問） |
|---|---|---|
| 排隊的人滿了，或排隊等太久 | 「目前使用的人較多，請稍後再試。」（失敗的樣子，前端不用改）加結束標記 | `[limit] busy reason=queue_full running=… queued=…` 或 `reason=wait` |
| 單題超過時間（包含還在排隊的時候） | 「這一題花的時間太久，已停止。請換個說法，或稍後再試。」加結束標記 | `[limit] timeout seconds=600`（排隊時逾時多一個 `while_waiting=yes`） |
| 排過隊才開始 | 一般的答案 | `[limit] queued waited=12.3` |

以上都**不會存進答案快取**，下次同樣的問題會重新跑。排隊的時候連線保持開著，和平常一樣每 15 秒送一次 keepalive，前端與反向代理不會斷線；前端目前不會顯示「排隊中」，只是等。瀏覽器中途離開，排隊的題就放棄輪次、把名額讓給下一個。

### 兩個要知道的限制

- **模型呼叫與抓網頁是在執行緒裡跑的同步程式，無法強制中斷。**單題時間到了，使用者那邊立刻結束，但正在進行的那一次呼叫會自己跑完，之後不再進下一輪。所以這個設定釋放的是連線與名額，不是立刻釋放模型的那一次呼叫。
- 同一個對話的那一輪停在半途，和使用者中途關掉分頁相同；同一個 `session_id` 的下一題照常可以問。

### 建議的數字

**同時題數不要設得比雲端模型能同時處理的數字高太多。** 這是實測出來的：雲端的 Ollama 同時只服務約 3 個請求（官方定價頁寫 Pay as you go 與 Pro 為 3、Max 與 Team 為 10，以你的帳號為準），超過的請求它會先排隊，**排隊也滿了就回 `too many concurrent requests (status code: 429)`**。75 個題同時送出時大多數失敗。把同時題數設在雲端能服務的數字附近，助手自己排隊，使用者就不會看到這個錯誤。

| 數字 | 建議 | 原因 |
|---|---|---|
| 同時題數 `MAX` | **5**（約 3 個在跑加約 2 個排在雲端那邊） | 再高就會看到 429 |
| 排隊人數 `QUEUE` | 100 | 暖機一次送 75 題也放得下 |
| 排隊最久等多久 `WAIT` | 300（預設） | `WAIT` 是**時間**，不是名次：從開始排隊起算，**滿 5 分鐘還沒輪到**才請使用者稍後再試（不是一排進去就被擋）。每分鐘約完成 5 到 6 題，所以一次湧入很多沒暖過的新題時，排得比較後面的人（大約第 25 到 30 個之後，隨題目難易而變）會等滿 5 分鐘後才被告知忙碌。立刻被告知忙碌的只有一種：同時排隊的已經有 `QUEUE`（100）個。暖好的題不排隊，不受影響 |
| 單題最久 `TIMEOUT` | 1200（**含排隊的時間**） | 一題正常要 20 到 110 秒，排隊時可以多幾分鐘 |

- 一題正常要 20 到 110 秒（單獨跑），查現場遇到慢的網站會到幾分鐘；「查現場太慢」的提醒在 120 與 300 秒出現，只提醒、不中斷。
- 暖機時 75 題會排隊約 10 到 15 分鐘（每分鐘約完成 5 到 6 題），所以 `WAIT` 與 `TIMEOUT` 要比平常大（例如各 3600），暖完再改回上面的值。`make limits` 看到 `WARNING` 就是單題時間設得太小（小於 60 秒）。
- 這些數字只影響**真的在跑**的題。從快取重播的答案不排隊，100 個人同時問暖好的題都沒問題。
- 沒有暖過的新題在負載下要等好幾分鐘，所以 demo 前要把會問的題目都暖好。

設定見 `.env.example` 的「Limits」。

## 接前端

**開發時**，前端用 Vite 在這台主機上跑，把 `/assistant-api` 代理到 `localhost:8001`：

```bash
make up CLOUD=1 DEV=1                  # 後端，把埠開在 127.0.0.1:8001
cd <前端資料夾> && pnpm dev                       # 前端，埠 3000，瀏覽器開 http://localhost:3000
```

實測：瀏覽器、Vite 代理、容器內的助手、雲端模型走通，一題約 8 秒。前端的 `vite.config.ts` 不用改。

**前端靠 `GET /assistant-api/config` 判斷助手有沒有上線**：回 2xx、JSON、而且 `live_available` 是布林值才算上線，否則入口標「即將推出」、助手頁顯示「服務尚未上線」。**不要改 `/config` 的回應格式**，改了入口會悄悄變成「即將推出」。後端沒開、或請求落到前端的 `index.html`（回 200 的 HTML），都會被判成未上線，這是前端刻意的設計。

**部署時**走同源：前端與助手放在同一個網址底下，由 nginx 轉給助手並去掉前綴，不需要 CORS。**只轉發前端用到的兩個端點**：`/config` 與 `/ask`，而且只收 GET。不要寫成整個 `/assistant-api/` 前綴都轉發，那樣 `/health`、`/ready`、FastAPI 的 `/docs` 與 `/openapi.json` 也會一起公開到外面。轉發的設定草稿（**未實測**，要等有 nginx 與我們的容器同時在跑才能驗證）：

```nginx
location = /assistant-api/config {
    limit_except GET { deny all; }
    set $assistant http://nccu-assistant:8001;       # 在課程團隊的網路裡的別名（`COURSE=1` 或 `JOIN=1`）；自己的 nginx 與助手在 nccu-rag 網路時用服務名稱 http://assistant:8001。容器重建 IP 會變，所以要每次解析（需要 resolver 127.0.0.11）
    rewrite ^ /config break;                         # 用變數寫 proxy_pass 時 nginx 不會自動改路徑，所以明寫
    proxy_pass $assistant;
    proxy_http_version 1.1;
    proxy_set_header Connection "";
}

location = /assistant-api/ask {
    limit_except GET { deny all; }
    set $assistant http://nccu-assistant:8001;
    rewrite ^ /ask break;
    proxy_pass $assistant;
    proxy_http_version 1.1;
    proxy_set_header Connection "";
    proxy_buffering off;                             # SSE 要逐段送出，不能被緩衝
    proxy_cache off;
    proxy_read_timeout 900s;                         # 一題可能跑好幾分鐘
    proxy_send_timeout 900s;
}

location /assistant-api/ { return 404; }             # 其餘一律不轉發（/health、/ready、/docs、/openapi.json）
```

`rewrite ^ /ask break;` 不會丟掉查詢字串（`?question=...`），nginx 會把原本的參數接在改寫後的路徑後面。`/health` 與 `/ready` 給容器自己的檢查與 `make ready` 用，不需要經過 gateway。

兩個 compose 專案要接在同一個網路上：我們的網路固定叫 `nccu-rag`。對方的 compose 在最上層宣告 `networks: { nccu-rag: { external: true } }`，並讓 nginx 所在的那個服務也加入這個網路（`networks: [default, nccu-rag]`），就能用服務名稱 `assistant:8001` 連。`location` 裡不要再寫 `add_header`，否則 server 層的標頭（例如 CSP）不會繼承。

## 接進課程團隊的部署

**未驗證**。這台機器連不到他們的網路與主機，`compose.course.yaml` 只檢查過語法與合併後的設定。這一節交給他們測。

他們的部署（`CourseLangChain-all`，compose 專案名 `nccu`）已經有一個 `nccu-llm-tunnel`，用 `ssh -L` 把遠端主機上 Ollama 的 `127.0.0.1:11436` 轉成容器網路裡的 `nccu-llm.internal:11435`，他們的 gateway 也有一個 `/assistant-api/` 的占位，目前固定回 503。

**埠號的對應**：`11436` 是隧道的**遠端那一端**（真正的 Ollama），`11435` 是隧道容器對外的埠（在跑隧道的主機上是 `127.0.0.1:11435`，在容器網路裡是 `nccu-llm.internal:11435`）。`compose.course.yaml` 的預設指向後者，**不用改**。從隧道那端用 `/api/ps` 與 `/api/show` 只讀查過：`gemma4:31b`（30.7B、Q4_K_M）已載入、視窗 16384、能力有 `tools`、`thinking`、`vision`。

**模型的兩種選擇**：`COURSE=1` 加入他們的網路**並且**用他們共用的 Ollama（隧道）；`COURSE=1` 與 `CLOUD=1` 都在決定模型伺服器，不能同時用。只想加入他們的網路、模型用雲端時，用 **`make up CLOUD=1 JOIN=1`**：`JOIN=1` 只加入網路、別名 `nccu-assistant`，不碰任何模型設定（`compose.join.yaml`）。下面的步驟兩種都適用，差別只在步驟 3 的指令與要不要金鑰（`CLOUD=1` 要在 `.env` 設 `OLLAMA_API_KEY`，建議為這個部署另建一把專用金鑰，作廢時不影響別處）。

**先決條件**

- 他們的那組在跑，而且 `.env` 的 `LLM_TUNNEL_TARGET` 有填、`nccu-llm-tunnel` 是 healthy（`docker ps`）。
- 他們網路的名稱。預設是 `nccu_default`，查法：`docker network ls | grep nccu`。名稱不同時在我們的 `.env` 設 `NCCU_NETWORK`。
- 那台遠端 Ollama 的模型名稱與是否有 `tools` 能力，以及伺服器的上下文長度有沒有設（見上一節）。

**步驟**

| # | 動作 | 說明 |
|---|---|---|
| 1 | `make index`，或把已經建好的索引放到 `data/index/` | 索引不進映像，要先有 |
| 2 | `.env` 需要時設 `OLLAMA_MODEL`、`NCCU_NETWORK` | 預設 `gemma4:31b`（他們 `.env.example` 的範例）與 `nccu_default` |
| 3 | `make up COURSE=1`（或雲端模型用 `make up CLOUD=1 JOIN=1`） | 加入他們的網路，用 `http://nccu-llm.internal:11435`（`JOIN=1` 時模型由 `CLOUD=1` 決定）。**不要用容器名稱** `nccu-llm-tunnel`：Ollama 只聽 loopback 時，只放行 `localhost`、IP 與 `.internal`、`.local` 結尾的名稱，其他名稱回 403 |
| 4 | `make ready`，再從他們的 gateway 容器連一次：`docker exec <專案>-web wget -qO- http://nccu-assistant:8001/config` | 預期回 `{"live_available":...,"snapshot_date":...}`。我們的服務在他們網路裡的別名是 `nccu-assistant` |
| 5 | 把 gateway 的 `/assistant-api/` 占位換成上一節的三個 `location`（兩個精確比對加一個 404），`set $assistant` 的位址用 `http://nccu-assistant:8001` | **他們的 CD 在 PR 合併後就會部署**，先確認步驟 4 通了再合併 |
| 6 | 開網站的 `/assistant`，問「出納組電話幾號」 | 入口應該自動從「即將推出」變成可用，前端不用改 |

沒有金鑰：隧道接的是本機的 Ollama，不需要。助手在沒有金鑰時不送 `Authorization` 標頭。

**出問題時**

| 現象 | 先看 |
|---|---|
| 回 403 | 用了容器名稱。改成 `nccu-llm.internal` |
| 連不到模型 | `docker logs <專案>-llm-tunnel`：認證失敗、主機金鑰不符都在這裡 |
| `network nccu_default declared as external, but could not be found` | 他們的那組沒起，或網路名稱不同（`NCCU_NETWORK`） |
| 找不到模型 | `OLLAMA_MODEL` 和那台 `ollama list` 的標籤不一致 |
| 一直重複呼叫工具、不收斂 | 他們那台 Ollama 的上下文太小，伺服器要 `OLLAMA_CONTEXT_LENGTH=32768`（或至少 16384）。這個設定在他們的伺服器上，不在我們的程式裡 |
| 入口還是「即將推出」 | gateway 還沒換掉 503 占位，或步驟 4 不通 |

**請回報給我們**：他們的 Ollama 主機是哪一台、模型名稱、上下文長度怎麼設、步驟 4 與 6 的結果。

### 公開網址的請求上限

經公開網址進來的 `/assistant-api/` 請求（`/config` 與 `/ask`），要先通過公開的 HTTPS 代理（Caddy，在另一台機器，由課程團隊管理）。實測：**同一個來源 IP 在約一分鐘內只能有約 60 個這類請求**，第 61 個起回 `HTTP 429`，約一分鐘後恢復。這個 429 不是助手也不是 gateway 回的（在主機內部同時 100 個都能正常回答）。兩個不同的來源 IP 各自有約 60 個。

- 算的是**請求次數**，不是同時連線數：每 0.4 秒送一個、任何時刻只開著約 20 個，第 61 個一樣被擋。
- 首頁與靜態檔（HTML、JS、CSS）不受影響。`/assistant-api/config`（每個人開一次頁面約 1 次）與 `/assistant-api/ask`（每問一題 1 次）共用同一個額度。
- **同一個 WiFi 或同一間教室的人通常共用同一個公網 IP**，合起來一分鐘只有約 60 次：例如 30 個人各開一次頁面、各問一題就用完了。demo 的場地網路要先確認，或請代理的管理者調高上限、對校內網段放寬。
- 100 個人來自不同的公網 IP（例如各用手機網路）則各自只有自己的額度，不會碰到。
- 暖機或壓力測試從單一電腦送，**任何一分鐘內的請求都不要超過約 60 個**（`crowd.py warm --waves 2`；`storm`、`ramp_public.py` 之間隔一分鐘以上）。

## 安全檢查

| 項目 | 現況 | 要注意 |
|---|---|---|
| 認證 | **沒有**。誰連得到，誰就能呼叫 `/ask` | 不要放到外網。預設不對主機開埠；`DEV=1` 才開，而且只綁 `127.0.0.1`。Docker 的埠對應會繞過 `ufw` 這類主機防火牆，所以預設不開比綁 `127.0.0.1` 更安全。綁 `127.0.0.1` 擋不住同一台機器上的其他使用者 |
| 提問去哪裡 | 送到模型端點 | 用 Ollama 雲端時，每個問題與送進模型的頁面文字都會到雲端。用本機模型就不會 |
| 提問會不會被記下來 | 容器日誌**不記**：存取紀錄是關的（`--no-access-log`，否則 `/ask?question=...` 會整行寫進 `docker logs`）。`LLM_LOG` 只印數字，`LIVE_LOG` 只印學校頁面的網址與耗時。錯誤事件只送例外類別名稱，詳細內容在容器日誌 | 不經 Docker 直接跑 `python server.py` 時，終端機仍會印出含提問的存取紀錄 |
| 金鑰 | 只放 `.env`。雲端模式由 compose 以檔案交給容器（`/run/secrets/ollama_api_key`），容器的環境變數裡沒有金鑰 | `docker compose config` 與 `docker inspect` 會把環境變數展開，所以只用 `config -q`，不要把未過濾的輸出貼出去。曾經發生過一次 |
| 查現場 | 請求從這台主機的 IP 發出。User-Agent 自稱 `NCCU-Edu-Crawler/1.0`，是沿用爬蟲專案的寫法，不是這個系統自己的身分。只連學校網域的白名單，不跟隨導向到白名單之外 | `LIVE_FETCH=off` 是總開關，設了就永遠不連學校網站 |
| 公開的端點 | gateway 只轉發 `/config` 與 `/ask`；`/ready` 的回應不含模型主機、路徑、檢查細節與金鑰旗標（只有 `model_endpoint`：`hosted` 或 `custom`） | 前綴整段轉發會公開 `/health`、`/ready`、`/docs`、`/openapi.json`。兩者都靠測試釘住（`test_public_endpoints.py`），gateway 片段未實測 |
| 映像 | 非 root。不含 `.env`、`output/`、`data/`、`secrets`、`.git`（`.dockerignore`） | |
| 資料夾權限 | `data/cache` 要寫得進去 | 容器以 `APP_UID` 執行。資料夾由 Docker 自己建立時會是 root，所以先用 `make init` 建。放在 Windows 磁碟（NTFS）上時 `chmod` 沒有效果 |
| `compose.hostnet.yaml` | 只供測試 | 容器沒有網路隔離，見「SSH 隧道與測試用的 hostnet」 |

## 日誌

| 日誌 | 怎麼開 | 內容 |
|---|---|---|
| 容器日誌 | `make logs` | 啟動時一行 `ready: index <路徑>`（或列出缺什麼）、uvicorn 啟動訊息、錯誤與堆疊。**沒有存取紀錄** |
| `LIVE_LOG=info` | `.env` | `[live] live contact page <網址> -> live_same via httpx (0.2s, 1 requests)`：抓了哪一頁、結果（`live_same`＝和快照相同）、耗時 |
| `LLM_LOG=info` | `.env` | `[llm] <模型> prompt_tokens=7269 completion_tokens=8 seconds=0.3 source=llm_client`：每次模型呼叫的輸入與輸出 token、耗時、節點（`agent_node`、`synthesis_node`、`llm_client`） |

怎麼用 `LLM_LOG`：視窗限制的是**單次呼叫**的輸入（再加輸出），不是一題的總和，所以看 `prompt_tokens` 的**最大值**，和 `OLLAMA_CONTEXT_LENGTH` 比。一題的總和只影響費用。代理每一輪都比上一輪長，合成通常是最大的一次。

## 出問題時

| 現象 | 先看 |
|---|---|
| `make up CLOUD=1` 說 `environment variable "OLLAMA_API_KEY" required by secret ... is not set` | `.env` 沒有 `OLLAMA_API_KEY` 這一行。不用雲端就不要加 `CLOUD=1` |
| `make up` 說 `CLOUD=1 and COURSE=1 both choose the model server` | 兩個只能選一個 |
| 在容器裡第一次查學校網站（快取是空的）很久都沒有結果、或日誌出現 `ConnectTimeout`，**但直接在主機上跑 `python server.py` 同樣的問題很快** | 容器的網路 MTU（最大封包）比路徑能通過的大，常見於 VPN、PPPoE 或隧道：大封包被丟掉，連線要等一兩分鐘才通或失敗。**預設已經是 1400**（Docker 自己的預設是 1500）；仍然卡就在 `.env` 寫 `NETWORK_MTU=1300`（越小越保險，只是稍慢），想回到 Docker 的預設寫 `NETWORK_MTU=1500`，然後 `make down` 再 `make up`（網路要重建才會套用）。`docker network inspect nccu-rag --format '{{index .Options "com.docker.network.driver.mtu"}}'` 看目前值。`compose.course.yaml` 加入的是課程團隊的網路，它的 MTU 要在他們那邊設。**直接在 WSL 跑**（`python server.py`）的程式用的是 WSL 自己的網卡，不受這個設定影響，要另外 `sudo ip link set dev eth0 mtu 1400`（暫時的，WSL 重啟就恢復） |
| `/ready` 回 503，`index_file` 失敗 | 索引不存在：`make index`，或確認 `INDEX_FILE` 與 `DATA_DIR` |
| `/ready` 回 503，`corpus_pages` 或 `corpus_contacts` 失敗 | 語料沒掛進去：`OUTPUT_DIR` 指向的資料夾要有 `<子網域>/extracted_texts.jsonl` 與 `office_contacts_index.jsonl` |
| `/ready` 回 503，`index_not_sample` 失敗 | 這個索引是小樣本（用 `--limit` 或 `--subdomain` 建的）。重建完整的 |
| `/ready` 回 503，`index_version` 失敗 | 索引的版本號和程式不同，重建 |
| 容器一直 `unhealthy` | `make logs` 看開頭的 `NOT READY:` 行與 `fix:` 補救指令。容器不會因此停掉，`/health` 仍回 200 |
| `make index` 說目標已經存在 | 設計如此，不覆寫。把舊檔移走，或用 `--output` 指向別的檔案 |
| 助手一直重複同一個搜尋，很久沒有答案 | 本機或自帶 Ollama 的**上下文太小**，被悄悄截斷。見「Ollama 的上下文長度」，並用 `LLM_LOG=info` 看 `prompt_tokens` |
| 問題送出後很快就回錯誤 | `make logs`。前端與 `/ask` 的錯誤事件只有例外類別名稱（例如 `ConnectError`），完整內容在容器日誌 |
| 回 401 | 金鑰不對。`.env` 還留著範例的占位字串 `your_ollama_api_key_here` 也會這樣（Docker 的 `CLOUD=1` 與直接跑 Python 都一樣） |
| 連不到模型（`ConnectError`、connection refused） | `OLLAMA_HOST` 對不對、那個埠有沒有東西。`LOCAL_MODEL=1` 時 `docker compose ps` 看 `ollama` 有沒有起來、`docker compose logs ollama-pull` 看模型下載完沒有 |
| 回 403（經隧道） | 用了容器名稱。見「接進課程團隊的部署」 |
| 快取寫不進去（`Permission denied` 在 `/data/cache`） | 資料夾由 Docker 以 root 建立。`sudo chown -R "$(id -u):$(id -g)" data/cache`，或設對 `APP_UID`、`APP_GID`，以後先 `make init` |
| `bind: address already in use`（8001） | 同一時間只能有一個：容器的 `DEV=1` 與直接跑的 `python server.py` 不能同時開 |
| 前端入口顯示「即將推出」 | 前端判定助手沒上線。先 `curl -s localhost:8001/config` 要回 JSON，再 `curl -s localhost:3000/assistant-api/config`（經 Vite）要回同樣的 JSON |
| 前端顯示「連線中斷」 | 後端中途重啟、或中間的代理切斷了串流（`proxy_read_timeout`） |
| 映像建置失敗 | 看 `docker build --progress=plain` 的輸出。要下載的來源有四個（見 [docker.md](docker.md) 的「需要什麼」），其中任何一個連不上都會失敗 |
| 想確認有沒有連學校網站 | `LIVE_FETCH=off` 時絕對不會。`LIVE_LOG=info` 會列出每一個抓的頁面 |

## 驗證狀態

**已經實際跑過**：建索引、建映像、`/health` 與 `/ready`、雲端 Ollama 加前端、經 SSH 隧道連別台機器的 Ollama、連 OpenAI 相容的 `llama-server`、查學校網站（live）。

**還沒試過**：compose 自帶的 `ollama` 與模型下載、`compose.gpu.yaml`、`compose.course.yaml` 加入課程團隊的網路與 gateway、容器裡用 Chromium 渲染頁面、需要金鑰的 OpenAI 相容服務、多使用者與同時多個請求。

測試的細節與數字不放在這份文件裡。

## 已知限制

- 沒有認證，不要放到外網。
- 對話記憶在單一程序的記憶體裡，重啟就掉，不能開多個副本。
- 沒有自動回滾，也沒有自動更新。
- 一題要跑多久、同時能處理幾題，預設都**沒有上限**，要限制見「限制單題的時間與同時處理的題數」。
- 一題裡每一次模型呼叫的輸入**沒有上限**（代理保留讀過的所有頁面全文、迴圈沒有輪數上限）。視窗小的模型會被截斷。
- 只有 `/v1` 的伺服器要設 `LLM_PROTOCOL=openai`（見「模型連線方式」），可以使用，回答的好壞由使用者依自己的需求判斷；需要金鑰的 OpenAI 相容服務在 Docker 裡還不能用。
- 聯絡人的答案可能每次列出不同的人：頁面上有幾位，模型挑其中幾位，每次不一定一樣。
