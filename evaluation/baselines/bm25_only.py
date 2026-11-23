"""
evaluation/baselines/bm25_only.py

B1 of plan 13.22: BM25 only. The question as asked goes to the same full-text index the full system searches (rag/fts_proto3.db, one row per
page), the first 5 distinct pages are read whole (snapshot, then the live check when live is on), and ONE synthesis call writes the answer.

What it deliberately does not have: no query rewrite, no domain router and no subdomain hint, no judge, no tool loop, no links, forms or
contact lookup, no self check. No cap on page length (get_page does not cut pages either); a page set too long for the model fails the run,
and that is reported as a failure, not repaired here.
"""
from __future__ import annotations

from pathlib import Path

from .base import ROOT, Baseline, page_message, read_page
from rag.agentic.tools import search as _search_tool
from rag.keyword_store import KeywordStore

TOP_PAGES = 5               # pages given to the model
SEARCH_TOP_K = 15           # rows asked from the index; a page can appear on more than one row, so ask for more than TOP_PAGES


def fts_path() -> Path:
    """The index search_texts uses (its path is relative to the repo root)."""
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


class Bm25Only(Baseline):
    system_id = "bm25_only"

    def retrieve(self, state: dict) -> dict:
        query = state["query"]
        hits = KeywordStore(db_path=fts_path()).search(query, top_k=SEARCH_TOP_K, subdomain=None)
        pages = distinct_pages(hits)
        messages, read = [], []
        for i, h in enumerate(pages, start=1):
            page = read_page(h["url"], h.get("subdomain"), state.get("live"))
            # The name is only a label, the same as the full system gives a page it read, so every system's context looks alike; no tool was
            # called here (there is no AIMessage with tool_calls), and the synthesis step reads only the content of these messages.
            messages.append(page_message(page, "get_page_tool", f"bm25-{i}"))
            read.append({"rank": i, "url": h["url"], "title": h.get("title", ""), "subdomain": h.get("subdomain", ""),
                         "bm25_score": h.get("bm25_score"), "chars": len(page.get("text", "")) if "error" not in page else 0,
                         "error": page.get("error")})
        return {"messages": messages,
                "baseline": {"system": self.system_id, "search_query": query, "rows_asked": SEARCH_TOP_K, "rows_returned": len(hits), "pages": read}}


def run(query: str, live: bool | None = None) -> dict:
    return Bm25Only().run(query, live=live)
