"""
Offline checks for the base class and B1 (plan 13.22, step 2). No LLM (the synthesis call is replaced by a recorder), no network (live=False and
live=True both go through stubs), no real index (KeywordStore is replaced).
"""
import os
import sys
import unittest
from types import SimpleNamespace
from unittest import mock

os.environ["LIVE_BROWSER"] = "off"
os.environ.setdefault("LANGFUSE_TRACING_ENABLED", "false")
import helpers

ROOT = helpers.ROOT
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from baselines import base, bm25_only
from rag.agentic.nodes import synthesis as synthesis_mod
from rag.agentic.tools import page as page_tool
from rag.live import ledger

PAGES = {
    "https://aca.nccu.edu.tw/a": {"url": "https://aca.nccu.edu.tw/a", "title": "A 頁", "subdomain": "aca", "text": "甲頁的內容。"},
    "https://aca.nccu.edu.tw/b": {"url": "https://aca.nccu.edu.tw/b", "title": "B 頁", "subdomain": "aca", "text": "乙頁的內容。"},
    "https://osa.nccu.edu.tw/c": {"url": "https://osa.nccu.edu.tw/c", "title": "C 頁", "subdomain": "osa", "text": "丙頁的內容。"},
}


def hit(url, score=1.0):
    return {"url": url, "title": PAGES.get(url, {}).get("title", ""), "subdomain": PAGES.get(url, {}).get("subdomain", ""), "bm25_score": score}


class FakeStore:
    calls = []
    hits = []

    def __init__(self, db_path=None):
        FakeStore.calls.append({"db_path": str(db_path)})

    def search(self, query, top_k=20, subdomain=None):
        FakeStore.calls[-1].update({"query": query, "top_k": top_k, "subdomain": subdomain})
        return list(FakeStore.hits)


class Recorder:
    """Stands in for the synthesis LLM call: remembers the prompt, returns a fixed answer."""
    def __init__(self):
        self.prompts = []

    def __call__(self, prompt):
        self.prompts.append(prompt)
        return SimpleNamespace(content="答案。")


def raw_page(url, subdomain=None):
    return dict(PAGES[url]) if url in PAGES else {"error": f"URL not found: {url}"}


class Bm25OnlyTest(unittest.TestCase):
    def setUp(self):
        FakeStore.calls, FakeStore.hits = [], []
        self.llm = Recorder()
        patches = [mock.patch.object(bm25_only, "KeywordStore", FakeStore),
                   mock.patch.object(base, "_get_page_raw", raw_page),
                   mock.patch.object(synthesis_mod, "_invoke_synthesis_llm", self.llm)]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)

    def test_the_question_as_asked_is_searched_once_with_no_subdomain(self):
        FakeStore.hits = [hit("https://aca.nccu.edu.tw/a")]
        bm25_only.run("休學申請表在哪裡下載", live=False)
        self.assertEqual(len(FakeStore.calls), 1)
        c = FakeStore.calls[0]
        self.assertEqual((c["query"], c["subdomain"], c["top_k"]), ("休學申請表在哪裡下載", None, bm25_only.SEARCH_TOP_K))
        self.assertTrue(c["db_path"].endswith("rag/fts_proto3.db"))

    def test_distinct_pages_keeps_ranking_order_and_stops_at_five(self):
        urls = [f"https://x/{i}" for i in range(8)]
        hits = [hit(urls[0]), hit(urls[0]), hit(urls[1]), hit(urls[2]), hit(urls[1]), hit(urls[3]), hit(urls[4]), hit(urls[5])]
        got = [h["url"] for h in bm25_only.distinct_pages(hits)]
        self.assertEqual(got, urls[:5])

    def test_every_page_is_read_whole_and_reaches_the_prompt(self):
        FakeStore.hits = [hit(u) for u in PAGES]
        state = bm25_only.run("問題", live=False)
        self.assertEqual(len(self.llm.prompts), 1)                       # one synthesis call, nothing else
        for p in PAGES.values():
            self.assertIn(p["text"], self.llm.prompts[0])
        self.assertIn("問題", self.llm.prompts[0])
        self.assertEqual(state["answer"].split("\n")[0], "答案。")

    def test_live_off_writes_a_snapshot_marker_per_page_and_the_footer_lists_them(self):
        FakeStore.hits = [hit(u) for u in PAGES]
        state = bm25_only.run("問題", live=False)
        sources = ledger.parse_markers(state["messages"])
        self.assertEqual(sorted(s.url for s in sources), sorted(PAGES))
        self.assertTrue(all(s.status == ledger.SNAPSHOT for s in sources))
        self.assertIn(ledger.DISCLOSURE_HEADER, state["answer"])

    def test_live_none_keeps_pages_untouched_and_adds_no_footer(self):
        FakeStore.hits = [hit("https://aca.nccu.edu.tw/a")]
        state = bm25_only.run("問題", live=None)
        self.assertNotIn(ledger.DISCLOSURE_HEADER, state["answer"])
        self.assertNotIn("[live:src", str(state["messages"][0].content))

    def test_live_true_goes_through_apply_page_with_live_true(self):
        FakeStore.hits = [hit("https://aca.nccu.edu.tw/a")]
        seen = []

        def fake_apply(url, snapshot, live=None, render=None):
            seen.append((url, live))
            out = dict(snapshot)
            out["text"] = "官網上的新內容。"
            return out
        with mock.patch.object(base, "apply_page", fake_apply):
            state = bm25_only.run("問題", live=True)
        self.assertEqual(seen, [("https://aca.nccu.edu.tw/a", True)])
        self.assertIn("官網上的新內容。", self.llm.prompts[0])
        self.assertEqual(state["baseline"]["pages"][0]["chars"], len("官網上的新內容。"))

    def test_page_header_matches_get_page_tool(self):
        """ledger.parse_markers only reads ToolMessages that start like get_page_tool's output, so the header must be the same."""
        url = "https://aca.nccu.edu.tw/a"
        state_for_tool = {"live": False, "subdomain_hint": None}
        with mock.patch.object(page_tool, "_get_page_raw", raw_page), \
                mock.patch.object(page_tool, "_detect_offices", lambda text: []), \
                mock.patch.object(page_tool, "start_prefetch", lambda *a, **k: None):
            theirs = page_tool.get_page_tool.func(url, state_for_tool)
        mine = base.page_message(self._read(url), "get_page_tool", "t").content
        self.assertEqual(mine, theirs)                    # header, marker line and body, character for character

    def _read(self, url):
        with mock.patch.object(base, "_get_page_raw", raw_page):
            return base.read_page(url, None, False)

    def test_a_page_missing_from_the_corpus_gets_the_same_failure_line_as_get_page(self):
        FakeStore.hits = [hit("https://nowhere/x")]
        state = bm25_only.run("問題", live=False)
        self.assertEqual(state["messages"][0].content, "get_page 失敗: URL not found: https://nowhere/x")
        self.assertEqual(state["baseline"]["pages"][0]["chars"], 0)

    def test_no_hits_still_produces_an_answer_from_an_empty_context(self):
        FakeStore.hits = []
        state = bm25_only.run("問題", live=False)
        self.assertIn("（尚無內容）", self.llm.prompts[0])
        self.assertTrue(state["answer"])
        self.assertEqual(state["baseline"]["pages"], [])

    def test_the_result_has_the_shape_run_system_reads(self):
        FakeStore.hits = [hit("https://aca.nccu.edu.tw/a")]
        state = bm25_only.run("問題", live=False)
        for k in ("answer", "messages", "query_type", "turn", "self_eval_note", "subdomain_hint"):
            self.assertIn(k, state)
        self.assertEqual((state["query_type"], state["turn"], state["self_eval_note"], state["subdomain_hint"]), (None, 0, None, None))
        names = [type(m).__name__ for m in state["messages"]]
        self.assertEqual(names, ["ToolMessage", "AIMessage"])           # the page, then the answer; no tool calls were made
        self.assertEqual(state["baseline"]["system"], "bm25_only")

    def test_pages_carry_the_same_tool_name_as_the_full_systems_pages_and_no_tool_was_called(self):
        FakeStore.hits = [hit(u) for u in PAGES]
        state = bm25_only.run("問題", live=False)
        pages = [m for m in state["messages"] if type(m).__name__ == "ToolMessage"]
        self.assertEqual({m.name for m in pages}, {"get_page_tool"})
        self.assertFalse(any(getattr(m, "tool_calls", None) for m in state["messages"]))

    def test_the_index_is_the_one_search_texts_uses(self):
        from rag.agentic.tools import search
        self.assertTrue(str(bm25_only.fts_path()).endswith(str(search.FTS_DB)))


if __name__ == "__main__":
    unittest.main()
