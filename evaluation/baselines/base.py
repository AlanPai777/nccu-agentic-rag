"""
evaluation/baselines/base.py

Base class of the comparison systems (plan 13.22) and the small pieces they share.

A baseline gets its material in its own way (`retrieve`), then the SAME synthesis step as the full system writes the answer: `synthesis_node`
(same prompt, same model, same 【資料狀態】 footer). `run()` returns a dict shaped like the final state of `agentic_rag.run()`
(`answer`, `messages`, `query_type`, `turn`, `self_eval_note`, `subdomain_hint`), so evaluation/run_system.py can store it and every later stage
(scoring, judging, the isolated trace) works unchanged.

Pages are written into ToolMessages with the header of rag/agentic/tools/page.py's get_page_tool ("get_page 取得 N 字，…" plus the ledger marker
line, then "全文：" and the text): rag/live/ledger.py only reads markers from ToolMessages that start that way.

Nothing here calls an LLM except through synthesis_node, and nothing reaches nccu.edu.tw unless the caller passes live=True.
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from langchain_core.messages import ToolMessage

from rag.agent_tools import get_page as _get_page_raw
from rag.agentic.nodes import synthesis as _synthesis
from rag.agentic.tools import search as _search_tool
from rag.live.clock import today_taipei
from rag.live.hook import apply_page


TOP_PAGES = 5               # pages a baseline shows or reads
SEARCH_TOP_K = 15           # rows asked from the index; a page can appear on more than one row, so ask for more than TOP_PAGES


def fts_path() -> Path:
    """The index search_texts uses (its path is relative to the repo root): the same page index for every system."""
    p = Path(_search_tool.FTS_DB)
    return p if p.is_absolute() else ROOT / p


def distinct_pages(hits: list[dict], n: int = TOP_PAGES) -> list[dict]:
    """The first n hits with different urls, in ranking order."""
    out, seen = [], set()
    for h in hits:
        if h["url"] in seen:
            continue
        seen.add(h["url"])
        out.append(h)
        if len(out) == n:
            break
    return out


def read_page(url: str, subdomain: str | None, live: bool | None) -> dict:
    """The page as the full system's get_page reads it: the snapshot from output/ (scoped to the hit's own subdomain), then the live check
    (`apply_page`). live=None leaves the snapshot untouched, False adds a "snapshot" marker, True checks the site. Returns {"error": ...} when
    the url is not in the corpus."""
    snapshot = _get_page_raw(url, subdomain=subdomain)
    return apply_page(url, snapshot, live)


def page_header(page: dict) -> str:
    """The first lines of get_page_tool's output: size, title, subdomain, and the ledger marker when there is one."""
    text = page.get("text", "")
    header = f"get_page 取得 {len(text)} 字，標題: {page.get('title', '')}，subdomain: {page.get('subdomain', '')}"
    if page.get("live_marker"):
        header += "\n" + page["live_marker"]
    return header


def page_message(page: dict, tool_name: str, call_id: str) -> ToolMessage:
    """A page as a ToolMessage. A page that could not be read gets the same failure line as get_page_tool."""
    if "error" in page:
        content = f"get_page 失敗: {page['error']}"
    else:
        content = f"{page_header(page)}\n\n全文：\n{page.get('text', '')}"
    return ToolMessage(content=content, name=tool_name, tool_call_id=call_id)


class Baseline:
    """Template: initial state -> retrieve (subclass) -> synthesis_node (shared)."""

    system_id = ""          # the value of the `system` field in prediction.json, and the name of the runs_<system> folder

    def retrieve(self, state: dict) -> dict:
        """Return {"messages": [...pages as ToolMessages...], "baseline": {...what was searched and read, for the trace}}."""
        raise NotImplementedError

    def initial_state(self, query: str, live: bool | None) -> dict:
        return {"query": query, "subdomain_hint": None, "query_type": None, "turn": 0, "rewritten": "", "stuck_turns": 0,
                "messages": [], "answer": None, "self_eval_note": None, "today": today_taipei(), "live": live}

    def synthesize(self, state: dict) -> dict:
        return _synthesis.synthesis_node(state)

    def run(self, query: str, live: bool | None = None) -> dict:
        state = self.initial_state(query, live)
        upd = dict(self.retrieve(state))
        state["messages"] = state["messages"] + upd.pop("messages", [])
        state.update(upd)
        out = dict(self.synthesize(state))
        state["messages"] = state["messages"] + out.pop("messages", [])
        state.update(out)
        return state
