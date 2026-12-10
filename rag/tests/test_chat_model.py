"""The graph's chat model for the two protocols. Nothing here calls a model: a ChatOpenAI is only built, and its request is only assembled."""
import os
import subprocess
import sys
import unittest
from types import SimpleNamespace
from unittest import mock

os.environ.setdefault("LANGFUSE_TRACING_ENABLED", "false")

from langchain_core.messages import HumanMessage  # noqa: E402

from rag import chat_model  # noqa: E402
from rag.llm_usage import UsageCallback  # noqa: E402
from rag.settings import ROOT, OpenAISettings  # noqa: E402

S = OpenAISettings("http://127.0.0.1:1/v1", "qwen-x", "none", {"chat_template_kwargs": {"enable_thinking": False}})


class BuildTest(unittest.TestCase):
    def test_the_model_url_key_and_extra_fields_come_from_the_settings(self):
        llm = chat_model.build_openai_llm(OpenAISettings("http://127.0.0.1:1/v1", "qwen-x", "k-made-up-1", {"a": 1}))
        self.assertEqual(llm.model_name, "qwen-x")
        self.assertEqual(llm.openai_api_base, "http://127.0.0.1:1/v1")
        self.assertEqual(llm.openai_api_key.get_secret_value(), "k-made-up-1")
        self.assertEqual(llm.extra_body, {"a": 1})
        self.assertNotIn("k-made-up-1", repr(llm))

    def test_no_extra_fields_means_none(self):
        self.assertIsNone(chat_model.build_openai_llm(OpenAISettings("http://x/v1", "m", "none")).extra_body)

    def test_token_counts_are_requested_in_the_stream_and_recorded(self):
        llm = chat_model.build_openai_llm(S)
        self.assertTrue(llm.stream_usage)
        self.assertTrue(any(isinstance(c, UsageCallback) for c in llm.callbacks))

    def test_the_request_carries_the_extra_fields(self):
        payload = chat_model.build_openai_llm(S)._get_request_payload([HumanMessage(content="hi")])
        self.assertEqual(payload["extra_body"], {"chat_template_kwargs": {"enable_thinking": False}})


class AnswerLimitTest(unittest.TestCase):
    def test_ollama_keeps_num_predict_8192(self):
        llm = mock.MagicMock()
        chat_model.with_answer_limit(llm, "ollama")
        llm.bind.assert_called_once_with(options={"num_predict": 8192})

    def test_openai_sets_an_output_limit_in_the_request(self):
        llm = chat_model.build_openai_llm(S)
        bound = chat_model.with_answer_limit(llm, "openai")
        payload = llm._get_request_payload([HumanMessage(content="hi")], **bound.kwargs)
        self.assertEqual(payload.get("max_completion_tokens", payload.get("max_tokens")), 8192)
        self.assertNotIn("options", payload)

    def test_synthesis_uses_the_limit_of_the_protocol_in_force(self):
        from rag.agentic.nodes import synthesis
        resp = SimpleNamespace(usage_metadata={}, response_metadata={}, content="x")
        for protocol, expected in (("ollama", {"options": {"num_predict": 8192}}), ("openai", {"max_tokens": 8192})):
            with self.subTest(protocol=protocol):
                llm = mock.MagicMock()
                llm.bind.return_value.invoke.return_value = resp
                with mock.patch.object(synthesis, "_llm", llm), mock.patch.object(synthesis, "PROTOCOL", protocol):
                    synthesis._invoke_synthesis_llm("prompt")
                llm.bind.assert_called_once_with(**expected)


class GraphChoiceTest(unittest.TestCase):
    """The choice is made when the module is imported, so each case is a fresh interpreter."""

    def run_py(self, code: str, **env):
        base = {k: v for k, v in os.environ.items() if k not in ("LLM_PROTOCOL", "OPENAI_BASE_URL", "OPENAI_MODEL", "OPENAI_API_KEY", "LLM_EXTRA")}
        base.update({"OLLAMA_API_KEY": "dummy-key", "LANGFUSE_TRACING_ENABLED": "false", "LIVE_BROWSER": "off", **env})
        return subprocess.run([sys.executable, "-c", code], cwd=ROOT, env=base, capture_output=True, text=True, timeout=120)

    CODE = ("import sys; from rag.agentic.nodes import loop; "
            "print(type(loop._llm).__name__, loop.PROTOCOL, loop.ACTIVE_MODEL, 'langchain_openai' in sys.modules)")

    def test_without_a_setting_it_is_the_ollama_model_and_langchain_openai_is_not_even_loaded(self):
        r = self.run_py(self.CODE)
        self.assertEqual(r.stdout.split(), ["ChatOllama", "ollama", "gemma4:31b-cloud", "False"], r.stderr[-400:])

    def test_openai_gives_a_chat_openai_with_the_given_model(self):
        r = self.run_py(self.CODE, LLM_PROTOCOL="openai", OPENAI_BASE_URL="http://127.0.0.1:1/v1", OPENAI_MODEL="qwen-x")
        self.assertEqual(r.stdout.split(), ["ChatOpenAI", "openai", "qwen-x", "True"], r.stderr[-400:])

    def test_a_bad_setting_refuses_to_start(self):
        for env in ({"LLM_PROTOCOL": "openia"}, {"LLM_PROTOCOL": "openai"},
                    {"LLM_PROTOCOL": "openai", "OPENAI_BASE_URL": "http://x/v1", "OPENAI_MODEL": "m", "LLM_EXTRA": "{bad"}):
            with self.subTest(env=env):
                r = self.run_py(self.CODE, **env)
                self.assertNotEqual(r.returncode, 0)
                self.assertIn("SettingsError", r.stderr)


if __name__ == "__main__":
    unittest.main()
