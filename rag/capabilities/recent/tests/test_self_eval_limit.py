"""self_eval ends after the third answer, and is told which pages could not be read. No model is called."""
import unittest
from unittest import mock

from langchain_core.messages import AIMessage, ToolMessage

from rag.agentic.nodes import self_eval
from rag.agentic.tools import page
from rag.live import events

URL = "https://osa.nccu.edu.tw/tw/x"


def state(**more):
    call = AIMessage(content="", tool_calls=[{"name": "get_page_tool", "args": {"url": URL}, "id": "1"}])
    return {"query": "q", "query_type": "recent", "answer": "a", "messages": [call, ToolMessage("get_page 失敗: x", tool_call_id="1")], **more}


class LimitTest(unittest.TestCase):
    def judge(self, s):
        with mock.patch.object(self_eval, "stage1_checklist", return_value=[]), \
                mock.patch.object(self_eval, "simple_chat", return_value='{"verdict": "情況A", "reminder": "再查"}') as llm:
            return self_eval.self_eval_node(s), llm

    def test_two_answers_can_be_rejected_and_the_third_is_used_unjudged(self):
        s = state()
        for n in (1, 2):
            out, _ = self.judge(s)
            self.assertEqual((out["self_eval_note"], out["eval_rejects"]), ("再查", n))
            s["eval_rejects"] = out["eval_rejects"]
        out, llm = self.judge(s)
        self.assertEqual(out, {"self_eval_note": None})
        llm.assert_not_called()

    def test_a_page_that_failed_is_not_listed_as_read(self):
        _, llm = self.judge(state())
        prompt = llm.call_args.kwargs["messages"][0]["content"]
        self.assertIn("已讀過的頁面/表單URL：（尚無）", prompt)
        self.assertIn(f"沒有讀到任何內容：{URL}", prompt)

    def test_a_failed_read_ends_its_row(self):
        sent = []
        with mock.patch.object(events, "emit", sent.append), mock.patch.object(page, "apply_page", return_value={"error": "x"}), \
                mock.patch.object(page, "_snapshot", return_value={"error": "x"}):
            page.read_page(URL, {"live": True}, detect=False, database=False)
        rows = [(e["phase"], e["state"], e["label"]) for e in sent if e.get("kind") == "row"]
        self.assertEqual(rows, [("start", "pending", "讀取中…"), ("done", "failed", "讀取失敗")])
