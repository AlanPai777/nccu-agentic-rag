# Architecture

Current-state reference for the agentic RAG pipeline — what exists today
and how it fits together. For setup/running instructions see
[setup.md](setup.md); for the classic (embedding-based) system, see the
[README](../README.md)'s "How it works" section (the comparison table) and
[setup.md](setup.md#classic-rags-services-only-if-running-ragclassic_ragpy).

This is a distilled view of what the system does today. The working notes behind each design decision,
with the alternatives that were considered, are the author's own planning documents and are not part of this repository.

## Overview

`agentic_rag.py` (repo root) is the production entry point — a single
LLM tool-loop over the crawled NCCU academic-affairs corpus, replacing an
earlier multi-skill LangGraph pipeline (Phase E, deleted). Query
classification is a logging label, not a routing decision for most
queries. RESOURCE (form lookup) and CONTACT (office lookup) are early-exit
routes that loop back into the main tool loop afterward so the agent can
decide if more work is needed. RECENT (what is new) has a path and a loop of
its own, see "Recent announcements and events".

## Pipeline

```
Query
  │
  ▼
plan_node — rag/router.py's 2-layer classifier (keyword → LLM fallback).
             5-way split: compound / resource / contact / recent / knowledge.
             PROCEDURE is a label only (logging/self_eval) — it folds
             into "knowledge" here, not a separate graph route.
  │
  ├─(recent)───▶ recent_node ──▶ recent_agent_node ⇄ recent_tools ──▶ synthesis_node
  │                                                (its own loop, see below)
  │
  ├─(compound)──▶ multi_sub_query_node ──▶ synthesis_node
  │               (splits on 逗號/句號; each sub-query runs its own nested
  │                inner-loop, sequential v1 — not Send-parallel)
  │
  ├─(resource)────────────────┐
  ├─(contact)───────────────┐ │
  │                          │ │        ┌── ALSO reachable mid-loop, marker-
  │                          │ │        │   triggered from tool output:
  │                          ▼ ▼        │   [偵測到表單編號] / [偵測到辦公室]
  │                    resource_node ───┼──▶ contact_node
  │                          │          │        ▲
  │                          └──────────┴────────┘
  │                                     │
  │                    (both always funnel back into rewrite_node below —
  │                     even a pure RESOURCE/CONTACT query re-enters the
  │                     loop afterward so the agent can decide if more
  │                     work is needed, or finish)
  │                                     │
  └─(knowledge/procedure)───────────────┤
                                         ▼
                        ┌─────────────────────────────┐
                        │ rewrite_node (LLM)          │
                        │      ↓                       │
                        │ domain_router_node (turn 1) │
                        │      ↓                       │
                        │ agent_node (ChatOllama      │
                        │   .bind_tools(), 5 tools)   │
                        │      ↓                       │
                        │ tools (ToolNode: search_texts│
                        │  /grep_texts/get_page/       │
                        │  extract_links/get_form)     │
                        │      ↓                       │
                        │ loop back to rewrite_node,   │
                        │ OR marker exit up to         │
                        │ resource_node/contact_node   │
                        │ above                        │
                        └──────────────┬───────────────┘
                            agent decides "done"
                                       ▼
                               synthesis_node ◀──────────────╮
                                       │                       │
                               self_eval_node ──(retry, at    │
                                       │          most twice)──╯
                                      END
```

**Notable design choices:**
- **RESOURCE/CONTACT are first-class routes from `plan_node`, not just mid-loop side effects.** A query classified RESOURCE/CONTACT skips the initial tool-loop pass entirely and goes straight to `resource_node`/`contact_node` — the same two nodes also reachable mid-loop via deterministic marker detection on tool output, and chained (resource → contact) when a fetched form's own text mentions an office. All three entry paths funnel back into the loop afterward.
- **No hardcoded office/form lists.** Office detection (`_detect_offices()`) and form extraction work against whatever the retrieved content actually contains, not a fixed list tied to one procedure (e.g. leave-of-absence).
- **`self_eval_node` runs on every path**, including ones routed directly — a smooth routing path doesn't guarantee a correct answer. Two-stage: a free deterministic checklist gate first, LLM judgment only if that passes. One question gets at most three answers (`_MAX_ANSWERS`): after two rejections the third is used without being judged. A turn-count ceiling stays as a second guard. Pages that were tried and could not be read are listed to the judge separately, so an answer that says they were not read is not sent back for it.
- **No parametric fallback.** If retrieval genuinely finds nothing, the system says so — it does not answer from the LLM's own training knowledge. NCCU-specific institutional detail (which office handles what, current phone extensions, form IDs) is exactly the kind of long-tail fact no LLM's training data reliably has right.

## Recent announcements and events

A question that names both a time and something that gets announced (公告, 活動, 講座, 消息, 新聞, 更新) is classified `recent` by the
keyword layer. When the keywords do not settle it, the LLM layer can also choose `recent`. The code is in `rag/capabilities/recent/`.

```
live check on    plan_node ─▶ recent_node ─▶ recent_agent_node ⇄ recent_tools ─▶ synthesis_node ─▶ self_eval_node
live check off   plan_node ─▶ recent_node ─▶ synthesis_node ─▶ END   (not judged)
```

- **`recent_node`** reads the list pages and puts one message into the conversation. A question that names no unit reads the preset
  pages (campus announcements, academic affairs news, activity registration site). A question that names a registered unit reads that
  unit's page only, and naming an office reads the units registered under it. The units and the words that name them are in the
  registry, matched as text with no model call. It asks each host's `robots.txt` first (RFC 9309, only the `*` group, cached for a day). Successful
  reads are cached for 10 minutes. A browser is used when a page comes back empty, as a Cloudflare challenge or a 403, or yields no
  item. It waits at most 60 seconds, and a page that was not read is named in the message with the reason.
- **The message states the facts the program can work out**: the period the question means (今天, 昨天, 本週, a date, and so on), how
  far back each page reaches, whether a period holds nothing, which items are pinned or outside the period, and what must be told to
  the asker. A count is written only when a page covers the whole period.
- **Its loop is separate from the general one.** It has its own instructions and two tools, `get_page_tool` and `extract_links_tool`,
  which read the site only and never the database. There is no search, form lookup or office lookup. The model decides whether to open
  an item or look for older pages. The loop stops after 20 turns or on repeated calls.
- **Answering rules** are appended to the synthesis prompt only when such a message is present, so other questions keep their prompt.
- **The items are written as Markdown by the program** for the answer to copy: a heading per list with a link to the full list, then one
  line per item, date first and the title as the link.
- **Further questions** are made by program, one for each registered unit that was not read, for example 圖書館最近有什麼新公告, at
  most three (`SUGGESTIONS_SHOWN`) in registry order. Each is a whole question. The system does not carry anything over from the previous
  question. The command line shows them at the end of the answer, and the server sends them to the front end as a `suggestions` event.
- **`self_eval_node`** sends a rejected recent answer back to the recent loop. Without the live check the answer is not judged.
- **In a compound question** the recent part goes through the same loop. If the whole answer is rejected, the retry uses the general loop.

### Limitations

These come from the design or from a handful of single runs, not from a measured evaluation.

- Only the first page of each list is read at the start, so an older date may not be found. The next page of the campus announcements
  is a script button with no address on the page.
- Only registered units can be read. A follow-up typed by hand, such as 那昨天呢, is not understood as one.
- A question that says 新公告 without a word for a time is left to the LLM layer of the router.
- A question wrongly classified as recent has no search tool to fall back on.
- A publication date can be presented as if it were the day an event takes place. A rule now asks the model not to.
- A question about announcements may also list events.
- Pages the model opens are not checked against `robots.txt`. Only the list pages are.
- Rendering a list page in the browser has been tested with a stand-in only.

## Assistant API server

`server.py` (repo root) wraps the graph above in a FastAPI SSE service for
`CourseLangChain-frontend`'s "政大 AI 助手" page — the pipeline described so
far is otherwise unchanged, this is purely a serving layer. This
section is the distilled current-state summary.

- **Streaming**: `graph.astream(..., stream_mode=["updates","messages","custom"])` (`"custom"` carries the live-check progress events, see the next section).
  The `"messages"` stream is filtered to
  `isinstance(chunk, AIMessageChunk) and metadata["langgraph_node"]=="synthesis_node"`
  — both conditions matter. `langgraph_node` alone isn't enough because
  `stream_mode="messages"` surfaces *any* message added to `state["messages"]`
  by a node's return value, not just live token deltas; `synthesis_node`
  also appends its answer to `messages` (see below), so without the
  `isinstance` check the answer streamed twice — once as genuine deltas,
  once whole as that appended message.
- **Session memory**: `build_graph(checkpointer=InMemorySaver())` — `server.py`'s
  only caller that passes a real checkpointer (the CLI's `run()` doesn't).
  `session_id` maps directly to the LangGraph `thread_id`. In-memory only —
  no persistence across process restarts.
- **Cross-turn compaction**: `synthesis_node` appends its answer to
  `messages` as a plain `AIMessage` (not just `state["answer"]`, which no
  node reads and which every new turn resets to `None`) so the conclusion
  survives into the next turn. Before a new turn starts on an existing
  `thread_id`, `rag/agentic/compaction.py`'s `compact_previous_turn()`
  collapses the *entire* previous turn's `messages` (candidate lists,
  fetched pages, form/office text) down to just
  `[HumanMessage(prev_query), AIMessage(prev_answer)]` via LangGraph's
  `RemoveMessage` — otherwise `synthesis_node`'s un-scoped
  `_render_full_messages()` would leak a prior unrelated topic's fetched
  content into a new turn's synthesis prompt.
- **Status side channel**: `{"type":"status",...}` events reuse text nodes
  already generate for their own purposes (`rewrite_node`'s `rewritten`,
  `domain_router_node`/`self_eval_node`'s injected messages) rather than a
  dedicated summarizer call. `self_eval_node`'s retry signal
  (`{"type":"reset"}`, telling the frontend to file a rejected draft into
  its thinking-log instead of concatenating it with the replacement answer)
  keys off `self_eval_note` being set — one of self_eval's three failure
  branches (情況B) never populates `messages`, so that field is the signal
  common to all three — **and** (2026-09-03 fix) `server.py`'s own tracked
  `state["turn"]` still being below `self_eval_node`'s `_SELF_EVAL_MAX_TURN`
  ceiling. That second condition matters: on the ceiling turn,
  `self_eval_node` can still reject (`self_eval_note` truthy), but
  `_after_self_eval` routes to `"end"` instead of back for another
  synthesis pass, so no replacement answer is ever coming. Without this
  guard, that terminal rejection fired `reset` anyway, wiping the
  already-streamed (often correct) final answer and leaving the frontend
  blank with "已停止生成" even though the backend had produced a good
  answer — full investigation trail in `debug.md` (repo root, untracked).
  Since the cap of three answers, the unjudged third answer leaves `self_eval_note` empty, so no `reset` follows it.

## Live check against nccu.edu.tw (Phase J)

The corpus is a snapshot. With live mode on, the pages an answer is based on are re-fetched
from `nccu.edu.tw`, compared with the snapshot, and every source is reported with a check time
and a status. This section is the distilled current state. The graph above is unchanged: live checking is a
layer under the tools and the two routed nodes, so the agent still just calls `get_page`.

```
get_page_tool ─────────┐
extract_links_tool ────┼─▶ hook.apply_page ──┐
get_form_tool ─────────┤                      │          allowlist (*.nccu.edu.tw, redirects too)
resource_node ─────────┴─▶ hook.apply_form ──┤          per-host rate limit, retry, circuit breaker
contact_node ──▶ contacts.fetch_contact_pages ┤          side cache rag/live/_cache (TTL by kind, keyed by url + kind; staff pages are written, never read)
                                              ▼
                              Fetcher (httpx) ── static result not enough (see "Rendering in a browser") ──▶ Chromium
                                              │                       (one browser-owner thread, same extractor)
                                              ▼
                          compare.normalize/compare  (counters and volatile lines removed)
                          resolve: same → snapshot text · changed → live text · failed → snapshot + disclosure
                                              │
                         ledger marker  [live:src status=… checked=… snap=… url=…]  in the tool output header
                                              │
                       ┌──────────────────────┴───────────────────────┐
         synthesis_node appends 【資料狀態】 footer          server.py: build_sources() → `sources` event
         (state["answer"] keeps it; not streamed)            (grouped by site, only pages the model really read)
```

- **The side cache is keyed by url and kind.** The same moltke form url is stored as a `page` row (plain text, by `get_page`) and as a `form` row (packed JSON, by `fetch_form`); a read only uses a row whose kind matches, and an unparsable form row is a miss (F35; before, reading the page first made `fetch_form` crash). In live mode `get_form`'s text carries the official download link as its own line after the marker line (F36).
- **Searching never touches the site.** `search_texts` and `grep_texts` read the database and only find candidates; reading a page (`get_page`), a form, or an office's staff page is what checks the site. A search row labelled "使用資料庫" is therefore correct. A question the agent answers from search snippets alone, without reading a page, has no checked content.
- **Per-question choice.** `AgentState.live` (`True` / `False` / `None`) is set from `/ask?live=on|off` or the CLI's `--live`, and the tools read it with `InjectedState`. `rag/live/config.py::live_enabled` combines it with `LIVE_FETCH` (see [setup.md](setup.md#path-1c--live-mode-checking-pages-against-nccuedutw)). `None` leaves every output byte-identical to the pre-live system; an explicit `False` makes the tools write a `snapshot` marker so the sources list still shows the database pages that were read.
- **Ledger.** The marker lines are the single source of truth: the footer and the `sources` event are both built from them with `ledger.parse_markers`, which only trusts the headers of tool messages (page text is sanitized, so a page cannot forge a marker). User-facing wording lives in `ledger.py` (`_LABEL`, `_SHORT_LABEL`): 已與官網核對，內容無變動 · 已與官網核對，內容已更新 · 從官網取得 · 未能連上官網，使用資料庫（8/19） · 此頁需瀏覽器顯示，未能核對，使用資料庫（8/19） · 官網顯示此表單已停用 · 使用內建的固定聯絡資料（非官網頁面） · 使用資料庫（8/19）. The "此頁需瀏覽器顯示" label is still defined for the front end, but nothing produces that state any more (see "Rendering in a browser").
- **Rendering in a browser.** Whether a static (httpx) result is enough is decided in `rag/live/escalate.py::fetch_with_escalation`, which both `get_page` (`hook.apply_page`, so `extract_links` too) and the staff pages (`contacts.process_page`) use. It fetches statically, runs the checks the caller passes in, and renders the page once in Chromium only if a check asks for it. Condition A looks at the fetch alone and applies to every page: an empty result, a Cloudflare challenge or a 403 is rendered, while a timeout, 429, 5xx, 404, a redirect off the allowlist and a certificate failure are not, because a heavier visit to a host that is struggling only makes it worse. Condition B compares with the snapshot, and what it compares depends on how that snapshot was made. A staff snapshot was rendered in a browser, so a static page whose similarity falls below `LIVE_STATIC_SIMILARITY_MIN` is missing what the browser showed. Any other snapshot was fetched statically, so it cannot contain what only a browser shows, and only a drop in length (static text under `LIVE_ESCALATE_BELOW_RATIO` of the snapshot's) reveals a page that has since turned into one needing JavaScript. Condition C, no contact could be parsed, belongs to staff pages. The result then goes to `resolve`, which has no length guard: a short result after a render may be a page that really became short. Forms are not rendered. `LIVE_BROWSER=off` keeps the browser from starting, and a page that would have been rendered falls back to the snapshot.
- **One extractor.** Live HTML goes through the same `rag/preprocess.py::extract_html_bytes` as the corpus, so differences between live and snapshot are meant to be real changes. Known exceptions are recorded in the plan (a contact-index snapshot whose page structure differed from today's; staff emails that a site writes with JavaScript are decoded by `_decode_script_emails_in_soup`).
- **Progress events** (`"custom"` stream, `rag/live/events.py`): `{"type":"step","kind":"group",…}` opens one block per tool action (`search`, `grep`, `page`, `links`, `form`, `contacts`), `{"type":"step","kind":"row",…}` adds or updates a page row inside it (pending → done, with state, label, check time, cached age). Worker threads must be started with `events.submit_with_context` (a copy of the node's context), otherwise the stream writer fails while streaming and succeeds silently under `invoke`.
- **Server additions** (`server.py`): `GET /config` (`live_available`, `snapshot_date`), `/ask?live=on|off`, a `meta` event at the start, `slow` notices (120 s / 300 s, once each, only before answer text appears), and a `sources` event sent after the graph ends, so a `self_eval` retry cannot leave a stale list. After `sources`, a question about recent news also gets a `suggestions` event. A page row that ends with nothing to read has the state `failed` (讀取失敗). The sources list groups by site, and the activity registration pages on `moltke` form a group of their own (活動網), apart from the school forms on the same host. The status side channel now says only what the action blocks cannot (question type, narrowed site, what a page mentioned).
- **Frontend** (`CourseLangChain-frontend`, `useChat.ts`, `ProgressList.vue`, `SourcesModal.vue`, `LiveSwitch.vue`): a collapsible timeline of notes and action blocks, a sources pill and modal grouped by site, the "查現場" switch, the waiting notice.
- **Parent units** (`rag/agentic/logic/parent_offices.py`): a unit whose index page is a site's home page (教務處, 學生事務處) has no staff there, so `contact_node` reads its sibling staff pages instead, in `docs/contact.csv` order, three at a time (`PARENT_BATCH_SIZE`, the user's choice), stopping at the first batch with parsed contacts; the parent's own page and then `KNOWN_CONTACTS` come last. This happens only when the parent is named in the user's question: on the direct CONTACT route the question is scanned on every turn, and a parent that appears only in page text is skipped. Stray spaces inside a unit name are removed (between Chinese characters only) before the detector's substring checks. Checked against the real site for 教務處 and 學生事務處 (single sample); multi-turn, compound questions and other hosts are not verified.
- **Not done**: a "waiting" row state for pages queued behind the same host's rate limit (they show "讀取中…"), a marker for `extract_links` (it goes through `apply_page` but writes no ledger line), model-written narration of the steps (the lines are assembled by code).

### Politeness toward the university servers

- **Where requests may go.** Only `nccu.edu.tw` and its subdomains. Anything else is refused before a request is made.
- **Identity.** The httpx requests send the same User-Agent string as the earlier crawler that built the corpus, an "academic research bot". The URL inside it points at the university home page, so the string does not say how to reach this project. Playwright keeps Chromium's own default user agent. A page that answers 403 is read again with Chromium, so a block aimed at the crawler's user agent is not respected there. Staff pages have always behaved this way and other pages now do too.
- **Pace.** Each host allows one new request per second and two in flight, and the whole process allows four in flight. `osa.nccu.edu.tw` is limited to one request every 10 seconds, one at a time, because its robots.txt asks for `Crawl-delay: 10`. `moltke` and `cpbae` have their own settings. All of it is in `rag/live/config.py` and can be changed with environment variables.
- **Failures.** A request that times out, or a host that fails several times in a row, only affects its own pages. Those pages fall back to the snapshot and are marked as a fallback in the answer.
- **Certificates.** Verification is turned off for one host only, `cashier.nccu.edu.tw`, and every such page is flagged so the answer can say it.

### Known limitations

- `aff.nccu.edu.tw` and `mend.nccu.edu.tw` do not send an intermediate certificate, like `cashier`, but they are not on the exception list. Their pages show as unreachable.
- robots.txt is read while running only for the list pages of recent announcements. Other page reads do not check it. The 10-second pace for `osa` is written into the settings by hand.
- A page that is fetched but yields no people is not reported as such to the user.
- The failure message "未能連上官網" is shown for every failed fetch, including a 404 or an empty page.
- Contact lists are limited to a few people per office in the final answer, even when the page lists many more.
- A page that was already a JavaScript shell when the corpus was crawled (found in `x`, `cpbae` and `gcit`, and probably most of what `oic` lists) has an empty snapshot and an empty static fetch, so nothing triggers a render. The plan records why no reliable signal was found.
- Forms are not rendered, and since `resolve` lost its length guard a form that comes back as a fragment replaces the snapshot.
- A page read in the browser is cached as the rendered text, so reading it again inside the cache lifetime does not render again. A staff page is not cached that way, because staff pages are never read from the cache, and one question has no limit on how many pages it may render.

## Deployment (Docker)

`compose.yaml` runs the assistant server (`server.py`, one uvicorn process, Chromium inside) as a non-root user. What is **not** in the image is mounted:
the corpus `output/` (read-only), the search index (read-only, built by `scripts/build_index.py` through `make index`) and the live cache (writable).
Everything is written up in [docker.md](docker.md) (install) and [docker-operations.md](docker-operations.md) (operate, connect, debug), in Traditional Chinese.

| Part | What it does |
|---|---|
| Services | `assistant`; `indexer` (one shot, profile `build-index`); `ollama` and `ollama-pull` (profile `local-model`) |
| Overrides | `compose.cloud.yaml` (hosted Ollama, the key from `.env` reaches the container as a secret file, never as an environment variable), `compose.course.yaml` (join the course team's network and use their Ollama, not tested), `compose.dev.yaml` (publish `127.0.0.1:8001`), `compose.gpu.yaml` (not tested), `compose.hostnet.yaml` (**tests only**, shares the host network) |
| Ports | None published by default. The service joins the network `nccu-rag`; `DEV=1` publishes `127.0.0.1:8001`. There is no authentication |
| Settings | `rag/settings.py` reads the index path (`NCCU_FTS_DB`) and the model server (`OLLAMA_HOST`, `OLLAMA_MODEL`, `OLLAMA_API_KEY` or `OLLAMA_API_KEY_FILE`) in one place. No key means no `Authorization` header |
| Readiness | `GET /health` (process is up) and `GET /ready` (index and corpus are there; 503 with the names of the failed checks). `/ready` looks at local files only and does not test the model server. Its HTTP answer is `readiness.public_view`: no model host, path, check detail, fix text or key flag (the full report stays in `make ready` and the container log) |
| Index | `rag/index_tools.py`: built through `KeywordStore.build_index` into a temporary file and renamed, never overwrites, writes a manifest; `scripts/compare_index.py` compares two indexes |
| Logging | The access log is off (`--no-access-log`), because `/ask?question=...` would write every question into `docker logs`. `LLM_LOG=info` prints the token counts of every model call (numbers only, `rag/llm_usage.py`), `LIVE_LOG=info` the pages the live check fetched. An error event sends only the exception's class name |
| Context window | An Ollama with a small window cuts the start of the prompt silently and the agent repeats one search. The agent sends its whole history on every turn, so a single call can carry 15,000 tokens or more. The Ollama that compose starts uses `OLLAMA_CONTEXT_LENGTH=32768`. A llama-server fixes its window when it starts (`--ctx-size`, shared by its `--parallel` slots), the client cannot set it |
| Model protocol | `LLM_PROTOCOL` (default `ollama`) picks the protocol of every model call. With `openai` (`OPENAI_BASE_URL`, `OPENAI_MODEL`, optional `LLM_EXTRA` request fields), the graph uses `ChatOpenAI` (`rag/chat_model.py`) and the plain calls in `rag/llm_client.py` go to the same server, for example llama.cpp's llama-server. An unusable setting stops the start and shows in `/ready` as the failed check `model_settings`. `/ready` also reports `llm_protocol`. The Ollama path is unchanged and does not load `langchain_openai` |
| Answer language | `ANSWER_LANGUAGE_RULE` (`rag/agentic/logic/answer_language.py`): a rule at the end of the final answer's prompt (a Chinese question, Simplified characters too, is answered in Traditional Chinese, an English one in English). On by default only with `LLM_PROTOCOL=openai`; the Ollama prompt stays as it was. Only the final answer is covered |
| Not supported | A key for an OpenAI compatible server cannot be handed to the container yet (compose has no secret file for it); a server that needs one is not usable from Docker |

## Key modules

| Module | Role |
|---|---|
| `agentic_rag.py` | Graph assembly + CLI (`build_graph(checkpointer=None)`/`initial_state()`/`--subdomain`/`--stream`/`--no-eval`) |
| `server.py` | FastAPI SSE server for `CourseLangChain-frontend` — see "Assistant API server" above |
| `rag/agentic/compaction.py` | `compact_previous_turn()` — cross-turn `messages` compaction via `RemoveMessage`, called by `server.py` |
| `rag/agentic/nodes/` | Graph-node wrappers: `plan.py`, `loop.py` (rewrite/domain_router/agent), `resource.py`, `contact.py`, `synthesis.py`, `compound.py`, `self_eval.py` |
| `rag/agentic/logic/` | Pure functions behind the nodes — office/form detection, rewrite, self-eval checks — testable without any graph state |
| `rag/agentic/tools/` | The 5 tools the agent can call: `search_texts` (FTS5 on the rewritten query and on the question as asked, merged, then an LLM judge; F37), `grep_texts`, `get_page`, `extract_links`, `get_form` |
| `rag/router.py` | 2-layer query classifier (keyword → LLM fallback), reused by `plan_node` |
| `rag/capabilities/recent/` | Recent announcements and events: time window, list parsers, registry, reading, message, graph node and its loop |
| `rag/agent_tools.py` | Retrieval primitives reading from `output/<subdomain>/extracted_*.jsonl` |
| `rag/llm_client.py` | Ollama cloud / OpenRouter client |
| `rag/eval.py` | 13-criteria / 26-point scoring used in regression testing |
| `rag/skills/office_lookup_skill.py` | Office-contact lookup against `output/office_contacts_index.jsonl`; regex-parses labeled/tabular page layouts first, falls back to an LLM extraction pass (`_llm_extract_contacts()`) over the whole page when the regex layer can't find an explicit name label (2026-09-03 fix — see `debug.md`) |
| `rag/live/` | Live check against nccu.edu.tw: `hook.py` (`apply_page`/`apply_form`), `fetcher.py`, `browser.py` (Chromium owner thread), `escalate.py` (when a static result is not enough, and the shared static-then-browser sequence), `contacts.py`, `forms.py`, `compare.py`, `resolve.py`, `robots.py`, `ledger.py` (markers, footer), `sources.py`, `events.py`, `site_names.py`, `config.py` |
| `rag/classic_rag.py` | Separate, stable classic (embedding-based) RAG system — not part of this pipeline, see README |

## Project structure

```
agentic_rag.py               # production entry point (repo root)
server.py                    # FastAPI SSE server for CourseLangChain-frontend (Phase I)

rag/
├── classic_rag.py            # Classic RAG CLI entry point (stable, separate system)
├── router.py                 # 2-layer query classifier, shared by plan_node
├── domain_router.py          # Layer 1/2/3 subdomain routing (keyword table / FTS5 count / global fallback)
├── agent_tools.py            # Retrieval primitives: grep_texts, get_page, extract_links, get_form
├── llm_client.py             # Ollama cloud + OpenRouter client
├── eval.py                   # 13-criteria / 26-point regression scoring
├── preprocess.py             # HTML/PDF -> extracted_texts.jsonl (single record)
├── preprocess_all.py         # Batch extraction driver (all/one subdomain)
├── keyword_store.py          # SQLite-FTS5 + jieba BM25 (shared by search_texts and Classic RAG)
├── proto1_direct.py          # Older baseline agent loop (Mode 1/2/3), reference only
│
├── analyze_links.py          # One-off: discover supplementary link sources in a crawled subdomain
├── fetch_moltke_forms.py     # One-off: download form PDFs from moltke.nccu.edu.tw
├── fetch_supplementary.py    # One-off: download direct-URL supplementary files
├── fetch_office_contacts.py  # One-off: Playwright re-crawl of docs/FindURLs/contact.csv -> office_contacts_index.jsonl
├── supplementary_map.py      # Shared helper: read/write output/<subdomain>/supplementary_map.json
├── export_for_llm.py         # One-off: merge extracted_texts.jsonl files for manual web-LLM testing
│
├── agentic/                  # Agentic RAG's package (imported by ../agentic_rag.py)
│   ├── state.py                  # AgentState TypedDict
│   ├── compaction.py             # compact_previous_turn() -- server.py's cross-turn RemoveMessage compaction
│   ├── nodes/                    # Graph-node wrappers
│   │   ├── plan.py                   plan_node, _after_plan
│   │   ├── loop.py                   rewrite_node, domain_router_node, agent_node, tool routing
│   │   ├── resource.py               resource_node
│   │   ├── contact.py                contact_node
│   │   ├── synthesis.py              synthesis_node
│   │   ├── compound.py               multi_sub_query_node
│   │   └── self_eval.py              self_eval_node
│   ├── logic/                    # Pure functions behind the nodes (no graph state)
│   │   ├── office_detection.py
│   │   ├── form_extraction.py
│   │   ├── rewrite.py
│   │   └── self_eval_checks.py
│   └── tools/                    # The 5 @tool functions exposed to the agent
│       ├── search.py                 search_texts
│       ├── grep.py                   grep_texts_tool
│       ├── page.py                   get_page_tool, extract_links_tool
│       └── form.py                   get_form_tool
│
├── live/                     # Phase J: live check against nccu.edu.tw (see the section above)
│
├── capabilities/
│   └── recent/                   # Recent announcements and events (see the section above)
│
├── skills/
│   ├── office_lookup_skill.py    # Dynamic office-contact lookup (output/office_contacts_index.jsonl)
│   └── procedure_skill.py        # Retained, no remaining callers post-migration
│
└── (classic RAG only, dormant) retriever.py / generator.py / pipeline.py / cache.py /
    embedder.py / indexer.py / build_chunks.py / chunker.py / app.py

output/
└── <subdomain>/
    ├── extracted_texts.jsonl          # tracked in git -- what agentic_rag.py actually reads
    ├── extracted_supplementary.jsonl  # tracked in git, where present -- moltke/newdoc form content
    └── supplementary_map.json         # tracked in git -- form ID -> URL/metadata index
output/office_contacts_index.jsonl     # tracked in git -- Playwright-extracted office directory
```

## Dataset coverage

Verified 2026-09-02 via `git ls-files output/` and a line count of each `extracted_texts.jsonl` (one line = one page/record). Numbers here will drift as the corpus grows — re-run those commands rather than trusting this table indefinitely.

- **154 subdomains** tracked in git, **203,510 records** total.
- The corpus is much broader than the handful of central administrative offices this project's eval suite and prompt engineering actually target — it also includes dozens of individual college/department subdomains (their own announcements, course listings, etc.), several of which are larger by page count than any central office.

**Largest subdomains by record count** (subdomain codes are NCCU's own; most of the ones below are individual colleges/departments — office-name translations are only given for the ones independently documented elsewhere in this project, to avoid guessing at unfamiliar unit names):

| Subdomain | Records | |
|---|---|---|
| `commerce` | 26,289 | |
| `ba` | 12,996 | |
| `osa` | 10,417 | ← core office (Student Affairs / 學務處) |
| `ord` | 9,451 | |
| `aca` | 6,590 | ← core office (Academic Affairs / 教務處) |
| `learning` | 5,335 | ← core office (Teaching & Learning Center) |
| `rmi` | 4,935 | |
| `outgoing-iep` | 4,913 | |
| `stat` | 4,817 | |
| `mis2` | 4,772 | |
| `law` | 4,662 | |
| `finance` | 4,497 | |
| `mba` | 4,296 | |
| `tiipm` | 4,270 | |
| `ib` | 3,844 | |
| `flc` | 2,944 | |
| `mepa` | 2,743 | |
| `history` | 2,589 | |
| `labor` | 2,532 | |
| `banking` | 2,382 | |

**Other core offices** — smaller by volume, but central to the leave-of-absence and related administrative procedures this system was originally built and evaluated around:

| Subdomain | Office | Records |
|---|---|---|
| `www.lib` | Library / 圖書館 (main site; 25+ library sub-subdomains also crawled, e.g. `archive.lib`, `nccur.lib`) | 460 |
| `oic` | International Cooperation / 國合處 | 360 |
| `cashier` | Cashier / 出納組 | 99 |

The 23 subdomains named above (20 by volume + these 3 core offices) are the ones this project's own documentation and eval suite reference by name. The remaining **131 subdomains** (154 total − 23 named) are smaller, long-tail college/department/unit sites not individually described anywhere in this project's docs — run `git ls-files output/*/extracted_texts.jsonl` for the full list.

Supplementary PDFs (official forms from moltke.nccu.edu.tw and newdoc.nccu.edu.tw) are indexed separately per subdomain in `supplementary_map.json` — `get_form()` reads these, not `extracted_texts.jsonl`.

> Some subdomains under `nccuga` and similar administrative groups render content via JavaScript and were largely unextractable via static crawling; this was investigated and found to affect only a small number of true positives (`x`/`cpbae`/`gcit`), not the broader `nccuga` group as originally suspected.

## Evaluation comparison systems (`evaluation/baselines/`)

To show what the design of the full system (`agentic_rag.py`, "B3") contributes, the evaluation compares it with two reduced systems built on the same model, the same `synthesis_node`, the same live layer and the same page index (`rag/fts_proto3.db`, one row per page):

- **B1 `bm25_only`**: one BM25 search with the question as asked, the first five distinct pages read whole, one synthesis. No rewrite, subdomain hint, judge, tools, contact or form nodes, or self-evaluation.
- **B2 `agent_tools`**: an agent with the five tools and no judge. Its system prompt is the full system's `_AGENT_SYSTEM` with the "automation" section cut out and nothing added (derived in code, so a change to the full system's prompt is noticed); `get_page_tool` is the full system's output without the office detection. No plan, rewrite, domain-router, resource/contact nodes or self-evaluation, and no turn cap of its own.

The code lives in `evaluation/baselines/` and only imports from `rag/`; nothing in `rag/` imports it. Their runs go to `evaluation/<question>/runs_<system>/`, each with its own live cache (`LIVE_CACHE_DIR`). How to run them: `evaluation/README.md` ("對照實驗"). Current results (three systems, three rounds, 2026-11-29 to 30, system code before the answer cap): `evaluation/README.md` (top) and `evaluation/reports/three_rounds/report.md`; the first comparison (`batch07`) is historical. Scores of every system use the same denominator (all keypoints of a question, metric version `2026-11-29.all-keypoints`). Design record: `plan/phase_k_evaluation_design.md` 13.22.

## Current status

**Evaluation**: the current measurement is the keypoint evaluation above (11 questions, three systems, three rounds; see `evaluation/README.md`). The older checklist score (`rag/eval.py`, last run 2026-09-02) was 26/26 on the flagship "如何辦理休學" (leave-of-absence procedure) query, stable across the current regression suite (compound queries, contact lookups, form-download queries, and previously-unstable factual queries all pass).

**Known limitations**:
- **KNOWLEDGE-path stability isn't proven, only mitigated.** Occasionally the model doesn't call the tools a factual query needs. There's no silent-wrong-answer fallback for this anymore — a failure now surfaces as an honest "not found" — but the underlying non-determinism (LLM sampling variance, not a code bug) hasn't been eliminated, just reduced through tool-scoping, de-duplication, and few-shot examples.
- **`$\rightarrow$` sometimes appears instead of `→`** in generated answers (LaTeX-style arrow from the model). Cosmetic, both forms are accounted for in scoring.
- **Cross-page data inconsistencies exist in the underlying corpus** — e.g. the same office's phone extension differs between two crawled pages. The system reports what each source actually says rather than picking one arbitrarily, which is correct behavior, but surfaces the corpus's own inconsistency to the user.

## Future work

Items with a clear direction but not yet started.

- **Split `rag/agentic/` out of the `rag/` package.** Right now `agentic_rag.py` sits at repo root but still imports from `rag.agentic.*`, and `rag/` also holds shared utilities (`agent_tools.py`, `router.py`, `llm_client.py`, `eval.py`, etc.) that both the agentic and classic systems depend on. A cleaner split — agentic-specific code fully out of `rag/`, shared utilities in their own package — is deferred until there's enough shared-code growth to justify the ~15-file import rewrite.
- **Parallelize compound-query handling.** `multi_sub_query_node` currently processes sub-queries sequentially (v1); a `Send`-based parallel version is a known, scoped upgrade, not yet done.
- **Human-in-the-loop steering.** Letting a user redirect the agent mid-query (e.g. "no, I meant the other office") via LangGraph's `interrupt()` + a checkpointer is an open research thread, not yet prototyped.
- **Broader office-detection coverage.** Office detection currently works against whatever's in retrieved content, but hasn't been stress-tested against the full 150+ subdomain office catalog beyond the cases already in the regression suite.
- **Answer-type-aware search judging.** The search tool's relevance judge currently checks topic match, not whether a candidate page's content actually contains the type of answer being asked for (a number, a name, a date). This is a known gap behind some of the harder factual-query failures.
