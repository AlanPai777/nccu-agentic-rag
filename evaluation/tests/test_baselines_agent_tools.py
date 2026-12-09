"""
Offline checks for B2 (plan 13.22, step 3). No LLM (the agent's model call is a script, the synthesis call a recorder), no network, no real
index (KeywordStore is replaced). The tools run for real through LangGraph's ToolNode.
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

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage
from langgraph.errors import GraphRecursionError

from baselines import agent_tools, base
from rag.agentic.nodes import loop as loop_mod
from rag.agentic.nodes import synthesis as synthesis_mod
from rag.agentic.tools import page as page_tool
from rag.live import ledger

URL_A = "https://aca.nccu.edu.tw/a"
URL_F = "https://aca.nccu.edu.tw/with-form"
PAGES = {
    URL_A: {"url": URL_A, "title": "A 頁", "subdomain": "aca", "text": "甲頁的內容。"},
    URL_F: {"url": URL_F, "title": "表單頁", "subdomain": "aca", "text": "請填寫申請書 QP-T01-03-02 後送出。"},
}


def raw_page(url, subdomain=None):
    return dict(PAGES[url]) if url in PAGES else {"error": f"URL not found: {url}"}


class FakeStore:
    calls = []
    hits = []

    def __init__(self, db_path=None):
        FakeStore.calls.append({"db_path": str(db_path)})

    def search(self, query, top_k=20, subdomain=None):
        FakeStore.calls[-1].update({"query": query, "top_k": top_k, "subdomain": subdomain})
        return list(FakeStore.hits)


def call(name, **args):
    return {"name": name, "args": args, "id": f"c-{name}-{abs(hash(str(args))) % 10**6}", "type": "tool_call"}


class ScriptedAgent:
    """Stands in for the agent's model call: each reply is the next scripted AIMessage; the messages it was given are kept."""
    def __init__(self, replies):
        self.replies, self.seen = list(replies), []

    def __call__(self, messages):
        self.seen.append(list(messages))
        return self.replies.pop(0)


class Recorder:
    def __init__(self):
        self.prompts = []

    def __call__(self, prompt):
        self.prompts.append(prompt)
        return SimpleNamespace(content="答案。")


class PromptTest(unittest.TestCase):
    def test_it_is_the_full_systems_prompt_minus_the_automation_section_and_nothing_added(self):
        orig = loop_mod._AGENT_SYSTEM
        a, b = orig.index("**自動化機制說明"), orig.index("**範例1")
        self.assertEqual(agent_tools.AGENT_SYSTEM, orig[:a] + orig[b:])
        self.assertNotIn("自動化機制說明", agent_tools.AGENT_SYSTEM)
        self.assertNotIn("偵測到表單編號", agent_tools.AGENT_SYSTEM)
        self.assertNotIn("resource", agent_tools.AGENT_SYSTEM.lower())
        for kept in ("重要規則", "範例1", "範例2", "不可以直接用自己的知識回答", "你不負責撰寫最終答案"):
            self.assertIn(kept, agent_tools.AGENT_SYSTEM)

    def test_a_changed_full_system_prompt_is_noticed(self):
        orig = loop_mod._AGENT_SYSTEM
        with self.assertRaises(ValueError):
            agent_tools.derive_prompt(orig.replace("**自動化機制說明", "**機制說明"))        # heading gone
        with self.assertRaises(ValueError):
            agent_tools.derive_prompt(orig + "\n**範例1：again")                          # heading twice
        with self.assertRaises(ValueError):
            agent_tools.derive_prompt(orig.replace("**範例1", "**例子1"))                   # end marker gone


class ToolsTest(unittest.TestCase):
    def setUp(self):
        FakeStore.calls, FakeStore.hits = [], []
        for p in (mock.patch.object(agent_tools, "KeywordStore", FakeStore), mock.patch.object(base, "_get_page_raw", raw_page)):
            p.start()
            self.addCleanup(p.stop)

    def test_the_five_tools_and_which_ones_are_the_full_systems_own(self):
        from rag.agentic.tools import form, grep
        self.assertEqual([t.name for t in agent_tools.TOOLS],
                         ["search_texts", "grep_texts_tool", "get_page_tool", "extract_links_tool", "get_form_tool"])
        self.assertIs(agent_tools.TOOLS[1], grep.grep_texts_tool)
        self.assertIs(agent_tools.TOOLS[3], page_tool.extract_links_tool)
        self.assertIs(agent_tools.TOOLS[4], form.get_form_tool)
        self.assertIsNot(agent_tools.TOOLS[2], page_tool.get_page_tool)      # the wrapper, without the office detection

    def test_search_texts_lists_the_top_five_pages_with_what_the_judge_would_have_seen_and_asks_for_no_subdomain(self):
        FakeStore.hits = [{"url": f"https://x/{i}", "title": f"T{i}", "subdomain": "aca", "bm25_score": -1.5, "text_clean": f"[連結](http://l) 內文{i}"}
                          for i in range(7)]
        out = agent_tools.search_texts.invoke({"query": "休學 表單"})
        self.assertEqual((FakeStore.calls[0]["query"], FakeStore.calls[0]["subdomain"]), ("休學 表單", None))
        self.assertTrue(FakeStore.calls[0]["db_path"].endswith("rag/fts_proto3.db"))
        self.assertIn("找到5筆候選", out)
        from rag.agentic.logic.rewrite import _strip_md_links
        self.assertIn("1. [aca] T0 (score=-1.5)\n   URL: https://x/0\n   " + _strip_md_links("[連結](http://l) 內文0"), out)   # as the judge saw it
        self.assertNotIn("https://x/5", out)

    def test_search_texts_with_no_hits(self):
        self.assertEqual(agent_tools.search_texts.invoke({"query": "沒有"}), "search_texts('沒有') 無候選結果")

    def _b3(self, url, state, offices):
        with mock.patch.object(page_tool, "_get_page_raw", raw_page), mock.patch.object(page_tool, "_detect_offices", lambda text: offices), \
                mock.patch.object(page_tool, "start_prefetch", lambda *a, **k: None):
            return page_tool.get_page_tool.func(url, state)

    def test_get_page_wrapper_equals_the_full_systems_output_when_no_office_is_found(self):
        state = {"live": False, "subdomain_hint": None}
        for url in (URL_A, URL_F):                                                     # without and with a form id on the page
            self.assertEqual(agent_tools.get_page_tool.func(url, state), self._b3(url, state, offices=[]))
        self.assertIn("[偵測到表單編號: QP-T01-03-02]", agent_tools.get_page_tool.func(URL_F, state))

    def test_get_page_wrapper_never_detects_offices(self):
        state = {"live": False, "subdomain_hint": None}
        theirs = self._b3(URL_A, state, offices=["註冊組"])
        self.assertIn("[偵測到辦公室: 註冊組]", theirs)                                  # the full system adds the line (its routing marker)
        mine = agent_tools.get_page_tool.func(URL_A, state)
        self.assertNotIn("偵測到辦公室", mine)
        self.assertFalse(hasattr(agent_tools, "_detect_offices"))                      # and the module cannot call it at all

    def test_get_page_wrapper_failure_line(self):
        self.assertEqual(agent_tools.get_page_tool.func("https://nowhere/x", {"live": False}), "get_page 失敗: URL not found: https://nowhere/x")


class RunTest(unittest.TestCase):
    def setUp(self):
        FakeStore.calls, FakeStore.hits = [], []
        FakeStore.hits = [{"url": URL_A, "title": "A 頁", "subdomain": "aca", "bm25_score": -1.0, "text_clean": "甲頁"}]
        self.llm = Recorder()
        for p in (mock.patch.object(agent_tools, "KeywordStore", FakeStore), mock.patch.object(base, "_get_page_raw", raw_page),
                  mock.patch.object(synthesis_mod, "_invoke_synthesis_llm", self.llm)):
            p.start()
            self.addCleanup(p.stop)

    def _run(self, replies, live=False):
        agent = ScriptedAgent(replies)
        with mock.patch.object(agent_tools, "_invoke_agent", agent):
            return agent_tools.run("休學怎麼辦", live=live), agent

    def test_search_then_read_then_stop(self):
        state, agent = self._run([AIMessage(content="", tool_calls=[call("search_texts", query="休學")]),
                                  AIMessage(content="", tool_calls=[call("get_page_tool", url=URL_A)]),
                                  AIMessage(content="夠了")])
        first = agent.seen[0]
        self.assertIsInstance(first[0], SystemMessage)
        self.assertEqual(first[0].content, agent_tools.AGENT_SYSTEM)
        self.assertIn("休學怎麼辦", first[1].content)
        self.assertEqual(len(agent.seen), 3)
        self.assertEqual(len(self.llm.prompts), 1)                                     # one synthesis call
        self.assertIn("甲頁的內容。", self.llm.prompts[0])
        b = state["baseline"]
        self.assertEqual((b["system"], b["tool_rounds"], b["stopped_by"], [c["name"] for c in b["tool_calls"]]),
                         ("agent_tools", 2, "agent", ["search_texts", "get_page_tool"]))
        self.assertEqual((state["turn"], state["query_type"], state["subdomain_hint"], state["self_eval_note"]), (2, None, None, None))
        self.assertIn(ledger.DISCLOSURE_HEADER, state["answer"])                       # live=False: the page read carries a snapshot marker
        self.assertEqual([s.url for s in ledger.parse_markers(state["messages"])], [URL_A])

    def test_the_agent_may_answer_without_any_tool(self):
        state, _ = self._run([AIMessage(content="我直接說")])
        self.assertEqual(state["baseline"]["tool_rounds"], 0)
        self.assertEqual(state["baseline"]["stopped_by"], "agent")

    def test_three_identical_rounds_in_a_row_stop_the_loop_like_the_full_system(self):
        same = lambda: AIMessage(content="", tool_calls=[call("search_texts", query="一樣")])
        state, agent = self._run([same(), same(), same(), same()])
        self.assertEqual(len(agent.seen), 3)                                           # the fourth reply is never asked for
        self.assertEqual((state["baseline"]["tool_rounds"], state["baseline"]["stopped_by"]), (3, "repeated_calls"))
        self.assertEqual(len(self.llm.prompts), 1)                                     # and the answer is still written

    def test_ten_different_rounds_are_fine_there_is_no_cap_of_its_own(self):
        replies = [AIMessage(content="", tool_calls=[call("search_texts", query=f"詞{i}")]) for i in range(10)] + [AIMessage(content="夠了")]
        state, _ = self._run(replies)
        self.assertEqual((state["baseline"]["tool_rounds"], state["baseline"]["stopped_by"]), (10, "agent"))

    def test_an_error_from_the_graph_is_not_caught_and_no_answer_is_made_up(self):
        class Boom:
            def invoke(self, state):
                raise GraphRecursionError("limit")
        with mock.patch.object(agent_tools, "build_graph", lambda: Boom()):
            with self.assertRaises(GraphRecursionError):
                agent_tools.run("永遠不停", live=False)
        self.assertEqual(self.llm.prompts, [])                                          # a failed run gets no synthesis call

    def test_the_agent_node_does_not_store_the_system_prompt_in_the_state(self):
        state, _ = self._run([AIMessage(content="夠了")])
        self.assertFalse(any(isinstance(m, SystemMessage) for m in state["messages"]))
        self.assertTrue(any(isinstance(m, HumanMessage) for m in state["messages"]))


if __name__ == "__main__":
    unittest.main()
