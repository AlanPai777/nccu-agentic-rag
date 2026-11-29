"""
Offline tests of recent_node and of the graph around it. The sites are the fake ones of test_collect, the cache is a temporary file,
and in the graph tests every node that calls an LLM is replaced by a stand-in. The question is classified by the real router,
which settles these questions with its keyword layer. Nothing is sent, no browser starts and no LLM is called.

Run from the repository root:  python -m unittest rag.capabilities.recent.tests.test_node
"""

import tempfile
import unittest
from pathlib import Path
from unittest import mock

from langchain_core.messages import AIMessage, HumanMessage

import agentic_rag
from rag.agentic.nodes import compound
from rag.capabilities.recent import agent, message, node
from rag.capabilities.recent.tests.test_collect import FakeSites
from rag.live import ledger
from rag.live.cache import LiveCache
from rag.live.fetcher import Fetcher
from rag.live.ratelimit import RateLimiter

import httpx


class Base(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        ticks = [0.0]
        limiter = RateLimiter(clock=lambda: ticks[0], sleep=lambda s: ticks.__setitem__(0, ticks[0] + s))
        cache = LiveCache(Path(folder.name) / "live.sqlite")
        self.addCleanup(cache._db.close)
        self.sites = FakeSites()
        fetcher = Fetcher(limiter=limiter, cache=cache, transport=httpx.MockTransport(self.sites), sleep=lambda s: None)
        self.addCleanup(fetcher.close)
        patcher = mock.patch.object(node, "get_fetcher", return_value=fetcher)
        patcher.start()
        self.addCleanup(patcher.stop)
        environment = mock.patch.dict("os.environ", {"LIVE_FETCH": ""})
        environment.start()
        self.addCleanup(environment.stop)

    def state(self, query="今天有什麼公告", **kw):
        return {"query": query, "today": "2026-11-25", "live": True, "messages": [], **kw}

    def content(self, update):
        self.assertEqual(len(update["messages"]), 1)
        return update["messages"][0].content


class NodeTest(Base):
    def test_it_reads_the_preset_pages_and_adds_one_message(self):
        text = self.content(node.recent_node(self.state()))
        self.assertTrue(text.startswith("[近期項目] 查詢日 2026-11-25"))
        self.assertEqual(len(ledger.parse_markers([HumanMessage(content=text)])), 3)
        self.assertEqual(len(self.sites.pages_asked()), 3)

    def test_the_period_comes_from_the_question_and_the_day_from_the_state(self):
        text = self.content(node.recent_node(self.state("本週有什麼公告", today="2026-11-25")))
        self.assertIn("問的期間：2026-11-23 到 2026-11-25", text)
        text = self.content(node.recent_node(self.state("最近有什麼公告")))
        self.assertIn("沒有指定期間", text)

    def test_without_the_live_check_nothing_is_requested_and_the_reason_is_given(self):
        for live in (False, None):
            text = self.content(node.recent_node(self.state(live=live)))
            self.assertIn("沒有開啟查現場", text, live)
        self.assertEqual(self.sites.asked, [])

    def test_it_does_not_read_twice_for_one_question(self):
        first = node.recent_node(self.state())["messages"]
        self.assertEqual(node.recent_node(self.state(messages=first)), {})
        self.assertEqual(node.recent_node(self.state(live=False, messages=first)), {})
        self.assertEqual(len(self.sites.pages_asked()), 3)

    def test_the_list_of_an_earlier_turn_does_not_count(self):
        earlier = [HumanMessage(content=f"{message.HEADER} 舊的"), AIMessage(content="答案")]
        update = node.recent_node(self.state(messages=earlier, compacted_boundary=2))
        self.assertIn("2026-11-25", self.content(update))

    def test_words_of_the_asker_that_quote_the_opening_words_later_in_a_message_do_not_count(self):
        quoted = [HumanMessage(content="前文 [近期項目] 引用")]
        self.assertIn("messages", node.recent_node(self.state(messages=quoted)))

    def test_one_progress_row_for_each_page_read(self):
        self.sites.pages["aca.nccu.edu.tw"] = (500, b"x")
        sent = []
        with mock.patch("rag.live.events.emit", side_effect=sent.append):
            node.recent_node(self.state())
        rows = [e for e in sent if e.get("kind") == "row"]
        self.assertEqual([r["title"] for r in rows], ["校首頁", "活動網"])
        self.assertEqual([e["phase"] for e in sent if e.get("kind") == "group"], ["start", "done"])


class GraphTest(Base):
    """The graph with a stand-in for every node that calls an LLM. The stand-in for the agent says it is done at once."""

    def stand_ins(self, module):
        self.seen_by_synthesis = []

        def rewrite(state):
            return {"turn": state.get("turn", 0) + 1, "rewritten": state["query"]}

        def synthesis(state):
            self.seen_by_synthesis = list(state["messages"])
            return {"answer": "答", "messages": [AIMessage(content="答")]}

        patches = {"rewrite_node": rewrite, "domain_router_node": lambda s: {}, "agent_node": lambda s: {"messages": [AIMessage(content="夠了")]}}
        if module is agentic_rag:
            patches.update(synthesis_node=synthesis, self_eval_node=lambda s: {"self_eval_note": None})
        for name, stand_in in patches.items():
            patcher = mock.patch.object(module, name, stand_in)
            patcher.start()
            self.addCleanup(patcher.stop)

    def run_graph(self, question, live=True):
        compound._loop_graph_cache = None
        self.addCleanup(setattr, compound, "_loop_graph_cache", None)
        self.stand_ins(agentic_rag)
        self.stand_ins_inner()
        start = agentic_rag.initial_state(question, None, live)
        start["today"] = "2026-11-25"
        visited, state = [], None
        for mode, chunk in agentic_rag.build_graph().stream(start, stream_mode=["updates", "values"]):
            if mode == "updates":
                visited += list(chunk)
            else:
                state = chunk
        return visited, state

    def stand_ins_inner(self):
        keep = self.seen_by_synthesis
        self.stand_ins(compound)
        self.seen_by_synthesis = keep
        patcher = mock.patch.object(agent, "recent_agent_node", lambda s: {"turn": 1, "messages": [AIMessage(content="夠了")]})
        patcher.start()
        self.addCleanup(patcher.stop)

    def recent_messages(self):
        return [m for m in self.seen_by_synthesis if str(m.content).startswith(message.HEADER)]

    def test_a_recent_question_goes_through_the_node_and_then_its_own_loop(self):
        visited, state = self.run_graph("今天有什麼公告")
        self.assertEqual(visited, ["plan_node", "recent_node", "recent_agent_node", "synthesis_node", "self_eval_node"])
        self.assertEqual(state["query_type"], "recent")
        self.assertEqual(len(self.recent_messages()), 1)
        self.assertIn("【資料狀態】", ledger.status_section(ledger.parse_markers(self.seen_by_synthesis)))

    def test_a_compound_question_reaches_the_node_with_the_live_choice(self):
        visited, state = self.run_graph("如何辦理休學，今天有什麼公告")
        self.assertEqual(visited[:2], ["plan_node", "multi_sub_query_node"])
        self.assertEqual(state["query_type"], "compound")
        self.assertEqual(len(self.recent_messages()), 1)
        self.assertEqual(len(ledger.parse_markers(self.seen_by_synthesis)), 3)

    def test_a_compound_question_without_the_live_check_requests_nothing(self):
        self.run_graph("如何辦理休學，今天有什麼公告", live=False)
        self.assertIn("沒有開啟查現場", self.recent_messages()[0].content)
        self.assertEqual(self.sites.asked, [])

    def test_other_questions_do_not_reach_the_node(self):
        visited, _ = self.run_graph("如何辦理休學")
        self.assertNotIn("recent_node", visited)
        self.assertEqual(self.sites.asked, [])


class ServerLabelTest(unittest.TestCase):
    def test_the_front_end_has_a_name_for_the_type(self):
        import server
        self.assertIn("近期公告與活動", server._status_text("plan_node", {"query_type": "recent"}))


if __name__ == "__main__":
    unittest.main()
