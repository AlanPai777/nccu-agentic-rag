"""
evaluation/run_system.py

評測階段 1（plan/phase_k_evaluation_design.md 第 4 節）：用 gold 裡的題目跑一次
agentic_rag，把答案與「讀進 context 的頁面原文」存成 prediction.json。

不改系統：agentic_rag.run() 回傳的 final_state["messages"] 已含所有工具輸出與
resource_node / contact_node 注入的內容（CLI 的 _render_messages 跳過了 HumanMessage，
但 state 裡有），這裡只是把它們存下來。

預設 live=False（固定快照），不對 nccu.edu.tw 發任何請求；`--live on` 才查現場（先靜態，檢查不過才用
Chromium 渲染，`--browser off` 可關掉瀏覽器）。**--live on 會對 nccu.edu.tw 送請求，要使用者這一輪明說才能用。**
LIVE_BROWSER=off 在 import 時先設好（測試只 import 這個檔，不會啟動 Chromium）；只有 `--live on` 且瀏覽器沒關時，
main() 才拿掉它。LANGFUSE_TRACING_ENABLED=false 在 import 系統之前設好。

用法（在專案根目錄）：
  python evaluation/run_system.py evaluation/cashier_contact/gold.json
  python evaluation/run_system.py evaluation/cashier_contact/gold.json --label "修正前，試做"
  python evaluation/run_system.py evaluation/cashier_contact/gold.json --live on          # 查現場（會連 nccu.edu.tw）
  python evaluation/run_system.py evaluation/cashier_contact/gold.json --system bm25_only # 對照組 B1（agent_tools 是 B2）
輸出：
  <gold 所在資料夾>/runs/<run_id>/prediction.json                 （預設的系統 full，也就是現有的 agentic_rag）
  <gold 所在資料夾>/runs_<system>/<run_id>/prediction.json        （--system bm25_only 或 agent_tools，計畫 13.22 的對照組）
對照組的 live 快取放在自己的 run 資料夾裡（<run_id>/live_cache/，git 不收），不和別的 run 或正式系統共用。
run_id 是資料夾名，同時寫在 prediction.json 裡；時間、模型、版本、標籤也都在檔案裡，不放進路徑。
每次跑都是新資料夾，不覆蓋舊的；不要的 run 自己刪資料夾；用 evaluation/list_runs.py 看有哪幾次。
"""
import argparse
import datetime as dt
import json
import os
import re
import subprocess
import sys
from pathlib import Path

# 必須在 import agentic_rag 之前：Playwright 已安裝時，測試若走到 render 會啟動 Chromium
# 並請求真實網站（CLAUDE.md 的規定），Langfuse 沒開時 span 匯出會一直重試洗版。
os.environ["LIVE_BROWSER"] = "off"
os.environ.setdefault("LANGFUSE_TRACING_ENABLED", "false")

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from baselines import FULL, SYSTEMS, check_system, runs_name  # noqa: E402  (names only; no retrieval code is loaded)


def _shown(p) -> str:
    """給人看的路徑：在專案裡印相對路徑，在專案外（例如測試的暫存資料夾）印完整路徑。"""
    try:
        return str(Path(p).resolve().relative_to(ROOT))
    except ValueError:
        return str(p)

# synthesis_node 的提示詞要求每位承辦人後面加「——選擇原因：…」，那是系統自己寫的說明，不是使用者問的事實，
# 評分前剝掉（使用者決定，2026-11-11），剝掉的文字另存，需要時能回頭看。
_RATIONALE_RE = re.compile(r"[ \t]*[—–\-]{1,2}[ \t]*選擇原因[:：][^\n]*")
_SOURCE_LINE_RE = re.compile(r"\n[ \t>#*\-]*[【\[]?(?:引用來源|參考來源|資料來源|來源)[】\]]?\s*[:：]")


def split_answer(answer: str) -> tuple[str, dict]:
    """答案 → 正文（評分用）。剝掉 synthesis_node 附加的【資料狀態】段，
    答案最後的「來源：」行，以及每位承辦人後面的「——選擇原因：…」。回傳 (正文, 被剝掉的部分)。"""
    from rag.live.ledger import DISCLOSURE_HEADER

    stripped = {"disclosure": "", "sources": "", "rationale": []}
    body = answer or ""
    i = body.find(DISCLOSURE_HEADER)
    if i != -1:
        stripped["disclosure"] = body[i:].strip()
        body = body[:i]
    body = re.sub(r"\s*-{3,}\s*$", "", body.rstrip())

    # 最後一個「來源：」之後，如果只剩網址或條列，才剝掉（避免誤砍正文中的「來源」二字）
    matches = list(_SOURCE_LINE_RE.finditer("\n" + body))
    if matches:
        m = matches[-1]
        tail = ("\n" + body)[m.start():]
        rest = _SOURCE_LINE_RE.sub("", tail, count=1)
        if all(re.match(r"^\s*([-*>]\s*)?(<?https?://\S+>?|\[.*?\]\(https?://\S+\))?\s*$", ln) for ln in rest.splitlines()):
            stripped["sources"] = tail.strip()
            body = ("\n" + body)[: m.start()].lstrip("\n")
    stripped["rationale"] = [m.group().strip() for m in _RATIONALE_RE.finditer(body)]
    body = _RATIONALE_RE.sub("", body)
    return body.strip(), stripped


def _text(content) -> str:
    if isinstance(content, str):
        return content
    return json.dumps(content, ensure_ascii=False)


def serialize_context(messages) -> tuple[list[dict], list[dict]]:
    """messages → (context, tool_calls)。context 只收 ToolMessage 與 HumanMessage
    （工具輸出與 resource/contact 節點注入的內容）；AIMessage 的 tool_calls 另存成 trace。"""
    context, calls = [], []
    for i, m in enumerate(messages):
        kind = type(m).__name__
        if kind == "AIMessage":
            for c in getattr(m, "tool_calls", None) or []:
                calls.append({"message_index": i, "name": c.get("name"), "args": c.get("args")})
        elif kind in ("ToolMessage", "HumanMessage"):
            context.append({
                "message_index": i,
                "role": kind,
                "tool": getattr(m, "name", None),
                "text": _text(m.content),
            })
    return context, calls


_MARKER_RE = re.compile(r"\[live:src ([^\]]*?) url=([^\]]+)\]")   # same shape as rag/live/ledger.py
_KV_RE = re.compile(r"(\w+)=(\S*)")
_EXT_IN_LIST_RE = re.compile(r"分機\s*(\d{4,5})")
_INDEX_PATH = ROOT / "output" / "office_contacts_index.jsonl"


def _index_by_url() -> dict[str, dict]:
    by_url: dict[str, dict] = {}
    if _INDEX_PATH.exists():
        for line in _INDEX_PATH.open(encoding="utf-8"):
            rec = json.loads(line)
            if rec.get("url"):
                by_url.setdefault(rec["url"], rec)
    return by_url


def enrich_contact_context(context: list[dict]) -> tuple[list[dict], dict]:
    """聯絡人題的 context。contact_node 注入的是「整理過的清單」（LLM 實際看到的內容），不是頁面原文，
    所以 gold 的原文依據無法對它逐字比對。清單末尾的 ledger 標記（kind=contact）記錄了名單讀自哪些頁面
    （D24 修正後這個網址才可信），這裡用網址從 office_contacts_index.jsonl 查出頁面原文，另存成
    role=ContactPage 的 context 項目；清單本身標成 contact_list 保留（用來判斷「解析後保留了嗎」）。

    一致性檢查：清單列出的每個分機，都應出現在它所讀頁面的原文裡。不一致代表紀錄的網址不可信，
    或解析憑空產生了分機，評測結果要小心。"""
    index = _index_by_url()
    out, pages_added, checks = [], {}, {"contact_pages": [], "contact_consistency": []}
    context = [c for c in context if c.get("kind") != "contact_page"]     # 可重複執行：先拿掉上一次加的頁面
    for item in context:
        item = dict(item)
        text = item["text"]
        markers = [(dict(_KV_RE.findall(kv)), url) for kv, url in _MARKER_RE.findall(text)]
        contact_markers = [(kv, url) for kv, url in markers if kv.get("kind") == "contact"]
        if item["role"] != "HumanMessage" or "【各辦公室聯絡資訊】" not in text:
            out.append(item)
            continue
        item["kind"] = "contact_list"
        out.append(item)
        listed = set(_EXT_IN_LIST_RE.findall(text.split("[live:src")[0]))
        page_texts = []
        for kv, url in contact_markers:
            if url.startswith("fixed://"):
                checks["contact_pages"].append({"url": url, "source": "fixed_data", "found_in_index": False})
                continue
            rec = index.get(url)
            checks["contact_pages"].append({"url": url, "source": "index_snapshot", "found_in_index": bool(rec)})
            if not rec:
                continue
            page_texts.append(rec.get("text", ""))
            if url not in pages_added:
                pages_added[url] = True
                out.append({
                    "message_index": item["message_index"],
                    "role": "ContactPage",
                    "tool": "contact_node(page)",
                    "kind": "contact_page",
                    "source_url": url,
                    "snapshot_at": (rec.get("fetched_at") or "")[:10],
                    "text": rec.get("text", ""),
                })
        joined = re.sub(r"\s+", "", "".join(page_texts))
        missing = sorted(e for e in listed if e not in joined)
        # 清單裡的辦公室總機（來自 OFFICE_SOURCES 的舊頁面）不一定在人員頁裡，單獨列出、不算不一致
        checks["contact_consistency"].append({
            "listed_extensions": sorted(listed),
            "not_in_cited_pages": missing,
            "ok": (not missing) if page_texts else None,
        })
    return out, checks


_RUN_ID_RE = re.compile(r"^run(\d+)$")


def new_run_id(runs_dir: Path) -> str:
    """下一個 run 的 id。目前是流水號（現有最大編號加 1，不是資料夾數量加 1，刪掉中間的不會亂）；
    之後要改成隨機碼只改這個函式：其他程式（verify_run、list_runs）都不依賴 id 的格式。
    注意：刪掉最後一個之後，下一個 run 會重用那個編號，所以不要在文件裡永久引用某個編號。"""
    nums = [int(m.group(1)) for p in runs_dir.glob("run*") if p.is_dir() and (m := _RUN_ID_RE.match(p.name))]
    return f"run{max(nums, default=0) + 1:02d}"


def runs_dir(question_dir: Path, system: str = FULL) -> Path:
    """題目資料夾裡放這個系統的 run 的地方：full 是 runs/，其他是 runs_<system>/。"""
    return Path(question_dir) / runs_name(system)


def system_paths(system: str = FULL) -> list[str]:
    """判斷「系統有沒有未提交的修改」要看的路徑。對照組的程式在 evaluation/baselines，不在 rag/，所以要另外加；
    full 維持原樣，免得它的版本字串因為對照組還沒提交而變。"""
    paths = ["rag", "agentic_rag.py", "server.py"]
    if check_system(system) != FULL:
        paths.append("evaluation/baselines")
    return paths


def git_rev(system: str = FULL) -> str:
    try:
        out = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=ROOT, capture_output=True, text=True, timeout=10)
        dirty = subprocess.run(["git", "status", "--porcelain", "--", *system_paths(system)],
                               cwd=ROOT, capture_output=True, text=True, timeout=10).stdout.strip()
        return out.stdout.strip() + ("+uncommitted" if dirty else "")
    except Exception:
        return "unknown"


def _print_checks(context: list[dict], checks: dict) -> None:
    pages = [c for c in context if c.get("kind") == "contact_page"]
    for p in pages:
        print(f"[contact 頁面] {p['source_url']}（快照 {p['snapshot_at']}，{len(p['text'])} 字）")
    for p in checks["contact_pages"]:
        if p["source"] == "fixed_data":
            print(f"[contact 內建固定資料] {p['url']}（不是頁面）")
        elif not p["found_in_index"]:
            # 紀錄的網址不在聯絡人索引裡 = 它不是名單讀自的人員頁（D24 修正前的紀錄就是這樣），查不到原文
            print(f"[警告] contact 紀錄的網址不在 office_contacts_index.jsonl：{p['url']}（查不到頁面原文，context 缺名單來源）",
                  file=sys.stderr)
    for c in checks["contact_consistency"]:
        if c["ok"] is False:
            print(f"[警告] 清單的分機不在所引頁面裡：{c['not_in_cited_pages']}（紀錄的網址可能不可信）", file=sys.stderr)
        elif c["ok"] is True:
            print(f"[一致性檢查] 清單 {len(c['listed_extensions'])} 個分機都在所引頁面裡")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("gold", help="gold.json 路徑（題目取自其中的 query）")
    ap.add_argument("--query", default=None, help="改用這個問法（預設用 gold 的 query）")
    ap.add_argument("--label", default="", help="這次 run 的人看得懂的名字（例如「修正前，試做」）；選填，寫進 prediction.json")
    ap.add_argument("--live", choices=["on", "off"], default="off",
                    help="on = 查現場（會對 nccu.edu.tw 送請求，要使用者批准）；預設 off = 固定快照")
    ap.add_argument("--browser", choices=["on", "off"], default=None,
                    help="現場讀取時要不要允許 Chromium 渲染；預設：live on 時開、live off 時關")
    ap.add_argument("--run-id", default=None, help="指定 run 資料夾名（批次腳本先取號用）；預設自動取下一個流水號")
    ap.add_argument("--system", choices=SYSTEMS, default=FULL,
                    help="跑哪個系統：full = 現有的 agentic_rag（預設）；bm25_only = B1；agent_tools = B2。結果放 runs/ 或 runs_<system>/")
    ap.add_argument("--reprocess", default=None, metavar="PREDICTION_JSON",
                    help="不重跑系統：把既有的 prediction.json 的 context 重新整理（不呼叫 LLM、不上網），結果另存 prediction.reprocessed.json")
    args = ap.parse_args()

    if args.reprocess:
        src = Path(args.reprocess).resolve()
        pred = json.loads(src.read_text(encoding="utf-8"))
        pred["context"], pred["checks"] = enrich_contact_context(pred["context"])
        out = src.with_name("prediction.reprocessed.json")
        out.write_text(json.dumps(pred, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        _print_checks(pred["context"], pred["checks"])
        print(f"已寫入 {_shown(out)}")
        return

    gold_path = Path(args.gold).resolve()
    gold = json.loads(gold_path.read_text(encoding="utf-8"))
    query = args.query or gold["query"]
    system = args.system

    # 對照組：run 資料夾先建好，live 快取放在裡面。LIVE_CACHE_DIR 在 import rag.live.config 時只讀一次，所以要在任何 import 之前設。
    # full 不動（維持原本共用的 rag/live/_cache，結果與之前的 run 可比）。
    runs_root = runs_dir(gold_path.parent, system)
    run_id = args.run_id or new_run_id(runs_root)
    out_dir = runs_root / run_id
    if system != FULL:
        out_dir.mkdir(parents=True, exist_ok=False)          # 已存在就報錯，不覆蓋舊 run
        os.environ["LIVE_CACHE_DIR"] = str(out_dir / "live_cache")

    live_on = args.live == "on"
    browser_on = (args.browser == "on") if args.browser else live_on
    live_env = os.environ.get("LIVE_FETCH")
    if live_on:
        # LIVE_FETCH=off（或無法辨識）是總開關：請求再怎麼要求也不查現場。靜默退回快照會讓這次 run 名不符實，所以直接停。
        from rag.live.config import live_enabled
        if not live_enabled(True):
            sys.exit(f"[run_system] 要求 --live on，但 LIVE_FETCH={live_env!r} 是總開關（off 或無法辨識），系統不會查現場。"
                     "請把 LIVE_FETCH 清空或設成 on 再跑。")
        if browser_on:
            os.environ.pop("LIVE_BROWSER", None)       # 拿掉 import 時設的 off，讓 Chromium 能在需要時啟動
        print(f"[run_system] live=True（會對 nccu.edu.tw 送請求），瀏覽器渲染 {'開' if browser_on else '關'}，"
              f"LIVE_FETCH={live_env!r}", file=sys.stderr)
    else:
        print(f"[run_system] LIVE_FETCH={live_env!r}, 這題用 live=False（不查現場）", file=sys.stderr)

    from rag.llm_client import get_active_model
    if system == FULL:
        import agentic_rag  # noqa: E402  (env 必須先設好)
        run_one = agentic_rag.run
    else:
        import importlib
        run_one = importlib.import_module(f"baselines.{system}").run

    started = dt.datetime.now().astimezone()
    final_state = run_one(query, live=live_on)
    finished = dt.datetime.now().astimezone()

    answer_raw = final_state.get("answer") or ""
    body, stripped = split_answer(answer_raw)
    context, tool_calls = serialize_context(final_state.get("messages", []))
    context, checks = enrich_contact_context(context)

    prediction = {
        "status": "ok",
        "elapsed_seconds": round((finished - started).total_seconds(), 1),
        "query_id": gold["query_id"],
        "query": query,
        "run_id": run_id,
        "label": args.label,
        "started_at": started.isoformat(timespec="seconds"),
        "finished_at": finished.isoformat(timespec="seconds"),
        "system": system,
        "system_version": git_rev(system),
        "model": get_active_model(),
        "live": live_on,
        "browser": browser_on,
        "live_fetch_env": live_env,
        "answer_raw": answer_raw,
        "answer_body": body,
        "stripped": stripped,
        "context": context,
        "checks": checks,
        "trace": {
            "query_type": final_state.get("query_type"),
            "turn": final_state.get("turn"),
            "self_eval_note": final_state.get("self_eval_note"),
            "subdomain_hint": final_state.get("subdomain_hint"),
            "tool_calls": tool_calls,
        },
    }
    if system != FULL:
        prediction["trace"]["baseline"] = final_state.get("baseline")       # 對照組自己的紀錄：搜了什麼、讀了哪幾頁／跑了幾輪、為什麼停
    out_dir.mkdir(parents=True, exist_ok=(system != FULL))          # full：已存在就報錯，不覆蓋舊 run（對照組上面已經建過了）
    if (out_dir / "prediction.json").exists():
        raise FileExistsError(f"{out_dir / 'prediction.json'} 已存在，不覆蓋")
    out = out_dir / "prediction.json"
    out.write_text(json.dumps(prediction, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    print(f"已寫入 {_shown(out)}")
    print(f"答案 {len(answer_raw)} 字（正文 {len(body)} 字）；context {len(context)} 筆、"
          f"{sum(len(c['text']) for c in context)} 字；工具呼叫 {len(tool_calls)} 次")
    _print_checks(context, checks)
    print("\n--- 答案正文 ---")
    print(body)


if __name__ == "__main__":
    main()
