"""Token usage recording. It must be off by default, write only numbers, never break a model call, and leave the model objects as they were."""
import logging
import os
import unittest
import uuid
from types import SimpleNamespace
from unittest import mock

from langchain_core.messages import AIMessage
from langchain_core.outputs import ChatGeneration, LLMResult

from rag import llm_usage


def result(content="THE QUESTION AND THE ANSWER", usage=None, meta=None):
    msg = AIMessage(content=content, usage_metadata=usage, response_metadata=meta or {})
    return LLMResult(generations=[[ChatGeneration(message=msg)]])


class ConfigureTest(unittest.TestCase):
    def setUp(self):
        self._handler, self._level = llm_usage._handler, llm_usage.log.level
        llm_usage._handler = None
        for h in list(llm_usage.log.handlers):
            llm_usage.log.removeHandler(h)

    def tearDown(self):
        for h in list(llm_usage.log.handlers):
            llm_usage.log.removeHandler(h)
        llm_usage._handler = self._handler
        if self._handler is not None:
            llm_usage.log.addHandler(self._handler)
        llm_usage.log.setLevel(self._level)

    def test_it_is_off_unless_asked_for(self):
        for value in ("", "off", "bogus", "   "):
            self.assertIsNone(llm_usage.configure(value))
        self.assertEqual(llm_usage.log.handlers, [])

    def test_info_attaches_one_handler_even_when_called_twice(self):
        first = llm_usage.configure("info")
        self.assertIsNotNone(first)
        self.assertIs(llm_usage.configure("INFO"), first)
        self.assertEqual(len(llm_usage.log.handlers), 1)
        self.assertEqual(llm_usage.log.level, logging.INFO)

    def test_the_variable_is_read_when_no_value_is_given(self):
        with mock.patch.dict(os.environ, {"LLM_LOG": "info"}):
            self.assertIsNotNone(llm_usage.configure())


class RecordTest(unittest.TestCase):
    def setUp(self):
        llm_usage.reset()

    def test_one_line_with_the_numbers_the_model_and_the_caller(self):
        with self.assertLogs("rag.llm", level="INFO") as logs:
            llm_usage.record("m1", 3120, 212, seconds=4.84, source="agent_node")
        self.assertEqual(logs.output[0].split(":", 2)[2], "m1 prompt_tokens=3120 completion_tokens=212 seconds=4.8 source=agent_node")

    def test_unknown_numbers_are_left_out_and_a_call_with_no_numbers_is_not_recorded(self):
        with self.assertLogs("rag.llm", level="INFO") as logs:
            llm_usage.record("m1", 100, None)
        self.assertNotIn("completion_tokens", logs.output[0])
        with self.assertNoLogs("rag.llm", level="INFO"):
            llm_usage.record("m1", None, None)
            llm_usage.record("m1", mock.MagicMock(), "x")           # what a test double or a broken reply would give
            llm_usage.record("m1", True, False)                      # a bool is not a count
        self.assertEqual(llm_usage.stats()["m1"]["calls"], 1)

    def test_the_largest_prompt_is_kept_per_model(self):
        for p in (500, 3100, 900):
            llm_usage.record("a", p, 10)
        llm_usage.record("b", 42, 1)
        s = llm_usage.stats()
        self.assertEqual((s["a"]["calls"], s["a"]["max_prompt"], s["a"]["total_prompt"]), (3, 3100, 4500))
        self.assertEqual(s["b"]["max_prompt"], 42)


class CallbackTest(unittest.TestCase):
    def setUp(self):
        llm_usage.reset()

    def run_one(self, res, node="agent_node"):
        cb, rid = llm_usage.UsageCallback("fallback-model"), uuid.uuid4()
        cb.on_chat_model_start({}, [[]], run_id=rid, metadata={"langgraph_node": node})
        cb.on_llm_end(res, run_id=rid)
        return cb

    def test_numbers_model_seconds_and_node_come_out_and_the_text_does_not(self):
        res = result(usage={"input_tokens": 1234, "output_tokens": 56, "total_tokens": 1290},
                     meta={"model": "gemma4:31b-cloud", "total_duration": 2_500_000_000})
        with self.assertLogs("rag.llm", level="INFO") as logs:
            self.run_one(res)
        line = logs.output[0]
        self.assertIn("gemma4:31b-cloud prompt_tokens=1234 completion_tokens=56 seconds=2.5 source=agent_node", line)
        self.assertNotIn("THE QUESTION AND THE ANSWER", line)

    def test_the_model_name_falls_back_to_the_one_given(self):
        with self.assertLogs("rag.llm", level="INFO") as logs:
            self.run_one(result(usage={"input_tokens": 5, "output_tokens": 1, "total_tokens": 6}))
        self.assertIn("fallback-model", logs.output[0])

    def test_a_reply_without_usage_is_ignored_without_an_error(self):
        with self.assertNoLogs("rag.llm", level="INFO"):
            self.run_one(result(usage=None))
            llm_usage.UsageCallback().on_llm_end(object())          # not even a result object
            llm_usage.UsageCallback().on_llm_end(None)

    def test_a_reply_that_makes_the_reader_fail_is_swallowed(self):
        """usage_metadata that is not a mapping: reading it raises inside the callback, and the model call must not notice."""
        bad = SimpleNamespace(generations=[[SimpleNamespace(message=SimpleNamespace(usage_metadata="not a dict", response_metadata=None))]])
        llm_usage.UsageCallback().on_llm_end(bad)
        broken = SimpleNamespace(generations=[[SimpleNamespace(message=mock.MagicMock(usage_metadata=mock.MagicMock(get=mock.MagicMock(side_effect=RuntimeError))))]])
        llm_usage.UsageCallback().on_llm_end(broken)

    def test_the_node_of_one_call_does_not_leak_into_the_next(self):
        cb = self.run_one(result(usage={"input_tokens": 1, "output_tokens": 1, "total_tokens": 2}))
        self.assertEqual(cb._nodes, {})


class WiringTest(unittest.TestCase):
    """The old behaviour stays and the recorder is attached."""

    def test_the_agent_chat_model_is_still_the_same_ollama_model_and_carries_the_recorder(self):
        from rag.agentic.nodes import loop
        from rag.settings import OllamaSettings
        with mock.patch.dict(os.environ, {}, clear=True):
            llm = loop._build_llm(OllamaSettings("http://127.0.0.1:11434", "m-test", ""))
        self.assertEqual((type(llm).__name__, llm.model, llm.base_url), ("ChatOllama", "m-test", "http://127.0.0.1:11434"))
        self.assertNotIn("authorization", llm._client._client.headers)
        self.assertTrue(any(isinstance(c, llm_usage.UsageCallback) for c in llm.callbacks))

    def test_the_raw_ollama_client_still_returns_what_it_returned_and_records_the_call(self):
        from rag import llm_client
        llm_usage.reset()
        reply = SimpleNamespace(message=SimpleNamespace(content="hello", tool_calls=None), prompt_eval_count=321, eval_count=45,
                                total_duration=1_000_000_000)
        client = mock.MagicMock()
        client.chat.return_value = reply
        with mock.patch("ollama.Client", return_value=client), \
             mock.patch.object(llm_client, "get_client", return_value=mock.MagicMock()), \
             self.assertLogs("rag.llm", level="INFO") as logs:
            out = llm_client._ollama_chat([{"role": "user", "content": "the question"}], [], None)
        self.assertEqual(out, ("hello", None))
        self.assertIn("prompt_tokens=321 completion_tokens=45 seconds=1.0 source=llm_client", logs.output[0])
        self.assertNotIn("the question", logs.output[0])
        self.assertEqual(client.chat.call_args.kwargs["options"], {"num_predict": 8192})

    def test_a_reply_with_no_counts_does_not_break_the_raw_client(self):
        from rag import llm_client
        reply = SimpleNamespace(message=SimpleNamespace(content="hi", tool_calls=None), prompt_eval_count=None, eval_count=None, total_duration=None)
        client = mock.MagicMock()
        client.chat.return_value = reply
        with mock.patch("ollama.Client", return_value=client), mock.patch.object(llm_client, "get_client", return_value=mock.MagicMock()):
            self.assertEqual(llm_client._ollama_chat([], [], 10), ("hi", None))


if __name__ == "__main__":
    unittest.main()
