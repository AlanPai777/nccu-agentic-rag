"""
Offline tests of the loop of a recent question: its tools, its model call, when it stops, how the graph and self_eval lead into it,
and that the general loop is left alone. Every model is replaced by a recorder or a script, the page reading is replaced by a
stand-in, and the list pages are the fake sites of test_node. Nothing is sent, no browser starts and no LLM is called.

Run from the repository root:  python -m unittest rag.capabilities.recent.tests.test_agent
"""

import unittest
from unittest import mock

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage

import agentic_rag
import server
from rag.agentic.nodes import compound, loop, self_eval
from rag.agentic.tools import TOOLS, page
from rag.capabilities.recent import agent
from rag.capabilities.recent.tests.test_node import Base
from rag.live import ledger

ITEM = "https://www.nccu.edu.tw/p/406-1000-1,r206.php?Lang=zh-tw"
BODY = "請洽出納組辦理，表單 QP-T01-03-02"


def call(url, n=0):
    return AIMessage(content="", tool_calls=[{"name": "get_page_tool", "args": {"url": url}, "id": f"c{n}"}])


def fake_reading(test):
    """get_page_tool's reading replaced: no corpus, no site. Returns the recorders of the office detection and the prefetch."""
    marker = ledger.make_marker(ITEM, ledger.LIVE_NEW, "2026-11-25T10:00", "2026-08-19")
    stand_ins = {
        "_get_page_raw": mock.Mock(return_value={"error": "not in the corpus"}),
        "apply_page": mock.Mock(return_value={"url": ITEM, "title": "T", "text": BODY, "live_marker": marker, "live_state": "live_new"}),
        "_detect_offices": mock.Mock(return_value=["出納組"]),
        "start_prefetch": mock.Mock(),
    }
    for name, stand_in in stand_ins.items():
        patcher = mock.patch.object(page, name, stand_in)
        patcher.start()
        test.addCleanup(patcher.stop)
    return stand_ins


class ToolTest(unittest.TestCase):
    def setUp(self):
        self.fakes = fake_reading(self)

    def test_the_loop_has_the_two_reading_tools_only(self):
        self.assertEqual([t.name for t in agent.TOOLS], ["get_page_tool", "extract_links_tool"])
        self.assertEqual(len(TOOLS), 5)

    def test_reading_a_page_looks_for_no_form_and_no_office(self):
        text = agent.recent_get_page_tool.invoke({"url": ITEM, "state": {"live": True}})
        self.assertTrue(text.startswith("get_page 取得"))
        self.assertIn(BODY, text)
        self.assertNotIn("[偵測到", text)
        self.fakes["_detect_offices"].assert_not_called()
        self.fakes["start_prefetch"].assert_not_called()
        self.assertEqual([s.url for s in ledger.parse_markers([ToolMessage(text, tool_call_id="1")])], [ITEM])

    def test_neither_tool_of_the_loop_looks_into_the_database(self):
        for tool in agent.TOOLS:
            tool.invoke({"url": ITEM, "state": {"live": True}})
        self.fakes["_get_page_raw"].assert_not_called()
        self.assertEqual(self.fakes["apply_page"].call_count, 2)
        for args in self.fakes["apply_page"].call_args_list:
            self.assertIn("error", args.args[1])

    def test_a_page_the_site_does_not_give_is_reported_as_unread(self):
        self.fakes["apply_page"].side_effect = lambda url, snapshot, live: snapshot      # what it returns when the fetch failed
        reading, links = (tool.invoke({"url": ITEM, "state": {"live": True}}) for tool in agent.TOOLS)
        self.assertTrue(reading.startswith("get_page 失敗: 只讀官網"))
        self.assertEqual(links, "extract_links 找到 0 個連結")
        self.assertEqual(ledger.parse_markers([ToolMessage(reading, tool_call_id="1")]), [])

    def test_the_general_tools_still_look_into_it(self):
        for tool in (page.get_page_tool, page.extract_links_tool):
            tool.invoke({"url": ITEM, "state": {"live": True, "subdomain_hint": "aca"}})
        self.assertEqual(self.fakes["_get_page_raw"].call_args_list, [mock.call(ITEM, subdomain="aca")] * 2)

    def test_the_general_tool_still_looks_for_them(self):
        text = page.get_page_tool.invoke({"url": ITEM, "state": {"live": True}})
        self.assertIn("[偵測到表單編號: QP-T01-03-02]", text)
        self.fakes["start_prefetch"].assert_called_once()
        self.fakes["apply_page"].return_value = {"url": ITEM, "title": "T", "text": "請洽出納組"}
        self.assertIn("[偵測到辦公室: 出納組]", page.get_page_tool.invoke({"url": ITEM, "state": {"live": True}}))


class NodeTest(unittest.TestCase):
    def test_the_model_is_given_its_own_instructions_and_the_question(self):
        seen = []
        history = [HumanMessage("[近期項目] 清單")]
        with mock.patch.object(agent, "_invoke_llm", side_effect=lambda m: seen.append(m) or AIMessage(content="夠了")):
            update = agent.recent_agent_node({"query": "今天有什麼公告", "messages": history, "turn": 3})
        self.assertEqual([type(m) for m in seen[0]], [SystemMessage, HumanMessage, HumanMessage])
        self.assertEqual(seen[0][0].content, agent.SYSTEM)
        self.assertIn("今天有什麼公告", seen[0][1].content)
        self.assertEqual((update["turn"], [m.content for m in update["messages"]]), (4, ["夠了"]))

    def test_it_stops_when_the_model_asks_for_nothing(self):
        self.assertEqual(agent._after_recent_agent({"messages": [AIMessage(content="夠了")]}), "end")
        self.assertEqual(agent._after_recent_agent({"messages": [call(ITEM)]}), "tools")

    def test_it_stops_at_the_guard_and_on_repeated_calls(self):
        different = [call(f"{ITEM}{i}", i) for i in range(3)]
        self.assertEqual(agent._after_recent_tools({"turn": agent.MAX_TURN - 1, "messages": different}), "agent")
        self.assertEqual(agent._after_recent_tools({"turn": agent.MAX_TURN, "messages": different}), "end")
        self.assertEqual(agent._after_recent_tools({"turn": 2, "messages": [call(ITEM, i) for i in range(3)]}), "end")

    def test_the_guard_is_the_number_self_eval_stops_at(self):
        self.assertEqual(agent.MAX_TURN, self_eval._SELF_EVAL_MAX_TURN)

    def test_without_the_live_check_the_loop_is_skipped(self):
        with mock.patch.dict("os.environ", {"LIVE_FETCH": ""}):
            self.assertEqual(agent._after_recent_node({"live": True}), "agent")
            self.assertEqual(agent._after_recent_node({"live": False}), "end")
            self.assertEqual(agent._after_recent_node({"live": None}), "end")


class SelfEvalTest(unittest.TestCase):
    def run_eval(self, query_type):
        prompts = []

        def model(messages, max_tokens=None):
            prompts.append(messages[0]["content"])
            return '{"verdict": "情況A", "reminder": "再看一次"}'

        state = {"query": "今天有什麼公告", "query_type": query_type, "live": True, "messages": [], "answer": "答", "turn": 1}
        with mock.patch.object(self_eval, "simple_chat", side_effect=model):
            update = self_eval.self_eval_node(state)
        return prompts, update, self_eval._after_self_eval({**state, **update})

    def test_a_rejected_recent_answer_goes_back_to_its_own_loop(self):
        prompts, _, route = self.run_eval("recent")
        self.assertEqual(route, "recent")
        self.assertTrue(prompts[0].endswith(agent.SELF_EVAL_NOTE))

    def test_other_questions_are_judged_and_routed_as_before(self):
        prompts, _, route = self.run_eval("knowledge")
        self.assertEqual(route, "rewrite")
        self.assertNotIn("近期公告或活動", prompts[0])

    def test_only_a_recent_answer_without_the_live_check_goes_unjudged(self):
        with mock.patch.dict("os.environ", {"LIVE_FETCH": ""}):
            for query_type, live, expected in (("recent", False, "end"), ("recent", None, "end"), ("recent", True, "judge"),
                                               ("knowledge", False, "judge"), ("compound", False, "judge")):
                self.assertEqual(agent.after_synthesis({"query_type": query_type, "live": live}), expected, (query_type, live))


class GraphTest(Base):
    """The real recent loop in the real graphs, with a script in place of the model."""

    def setUp(self):
        super().setUp()
        fake_reading(self)
        compound._loop_graph_cache = None
        self.addCleanup(setattr, compound, "_loop_graph_cache", None)
        self.final = []

        def rewrite(state):
            return {"turn": state.get("turn", 0) + 1, "rewritten": state["query"]}

        def synthesis(state):
            self.final = list(state["messages"])
            return {"answer": "答"}

        general = {"rewrite_node": rewrite, "domain_router_node": lambda s: {}, "agent_node": lambda s: {"messages": [AIMessage(content="夠了")]}}
        for module, extra in ((agentic_rag, {"synthesis_node": synthesis}), (compound, {})):
            for name, stand_in in {**general, **extra}.items():
                patcher = mock.patch.object(module, name, stand_in)
                patcher.start()
                self.addCleanup(patcher.stop)

    def run_graph(self, question, replies, verdicts=('{"verdict": "通過"}',), live=True):
        replies, verdicts = iter(replies), iter(verdicts)
        with mock.patch.object(agent, "_invoke_llm", side_effect=lambda m: next(replies)), \
             mock.patch.object(self_eval, "simple_chat", side_effect=lambda **kw: next(verdicts)):
            start = agentic_rag.initial_state(question, None, live)
            start["today"] = "2026-11-25"
            visited, state = [], None
            for mode, chunk in agentic_rag.build_graph().stream(start, {"recursion_limit": 100}, stream_mode=["updates", "values"]):
                if mode == "updates":
                    visited += list(chunk)
                else:
                    state = chunk
        return visited, state

    def test_reading_a_page_comes_back_to_the_recent_agent_only(self):
        visited, state = self.run_graph("今天有什麼公告", [call(ITEM), AIMessage(content="夠了")])
        self.assertEqual(visited, ["plan_node", "recent_node", "recent_agent_node", "recent_tools", "recent_agent_node",
                                   "synthesis_node", "self_eval_node"])
        self.assertEqual(state["turn"], 2)
        self.assertEqual(len([m for m in self.final if isinstance(m, ToolMessage)]), 1)

    def test_an_endless_reader_is_stopped_at_the_guard(self):
        visited, state = self.run_graph("今天有什麼公告", (call(f"{ITEM}{i}", i) for i in range(100)))
        self.assertEqual(visited.count("recent_agent_node"), agent.MAX_TURN)
        self.assertEqual(visited[-3:], ["recent_tools", "synthesis_node", "self_eval_node"])

    def test_a_rejection_sends_it_round_the_recent_loop_again(self):
        visited, _ = self.run_graph("今天有什麼公告", [AIMessage(content="夠了")] * 2,
                                    ['{"verdict": "情況A", "reminder": "再看"}', '{"verdict": "通過"}'])
        self.assertEqual(visited.count("recent_agent_node"), 2)
        self.assertNotIn("rewrite_node", visited)

    def test_a_new_classification_does_not_read_the_lists_again(self):
        visited, _ = self.run_graph("今天有什麼公告", [AIMessage(content="夠了")] * 2,
                                    ['{"verdict": "情況B"}', '{"verdict": "通過"}'])
        self.assertEqual((visited.count("recent_node"), visited.count("recent_agent_node")), (2, 2))
        self.assertEqual(len(self.sites.pages_asked()), 3)

    def test_without_the_live_check_the_answer_is_the_last_step(self):
        with mock.patch.dict("os.environ", {"LIVE_FETCH": ""}):
            visited, state = self.run_graph("今天有什麼公告", [], [], live=False)       # an empty script: any model call fails the test
        self.assertEqual(visited, ["plan_node", "recent_node", "synthesis_node"])
        self.assertEqual((state["answer"], self.sites.asked), ("答", []))

    def test_the_recent_part_of_a_compound_question_takes_the_recent_loop(self):
        visited, _ = self.run_graph("如何辦理休學，今天有什麼公告", [call(ITEM), AIMessage(content="夠了")])
        self.assertEqual(visited, ["plan_node", "multi_sub_query_node", "synthesis_node", "self_eval_node"])
        reads = [m for m in self.final if isinstance(m, ToolMessage)]
        self.assertEqual(len(reads), 1)
        self.assertNotIn("[偵測到", reads[0].content)


class ServerTest(unittest.TestCase):
    def test_the_progress_line_of_the_recent_agent(self):
        update = {"messages": [AIMessage(content="夠了")]}
        self.assertEqual(server._status_text("recent_agent_node", update), "資料已足夠，整理答案")


if __name__ == "__main__":
    unittest.main()
