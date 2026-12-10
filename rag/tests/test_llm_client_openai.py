"""rag/llm_client.py with LLM_PROTOCOL=openai: the plain calls (rewrite, router, self-eval, contacts...) go to the same server as the graph.
The OpenAI client is replaced by a fake, so nothing here reaches a server."""
import os
import unittest
from types import SimpleNamespace as NS
from unittest import mock

os.environ.setdefault("LANGFUSE_TRACING_ENABLED", "false")

from rag import llm_client  # noqa: E402

ENV = {"LLM_PROTOCOL": "openai", "OPENAI_BASE_URL": "http://127.0.0.1:1/v1", "OPENAI_MODEL": "qwen-x", "OPENAI_API_KEY": "k-made-up-9",
       "LLM_EXTRA": '{"chat_template_kwargs": {"enable_thinking": false}}'}


def reply(content="hello", tool_calls=None, usage=NS(prompt_tokens=11, completion_tokens=5, total_tokens=16)):
    return NS(choices=[NS(message=NS(content=content, tool_calls=tool_calls))], usage=usage)


def fake_openai(response):
    client = mock.MagicMock()
    client.chat.completions.create.return_value = response
    return mock.patch("openai.OpenAI", return_value=client), client


class OpenAIPathTest(unittest.TestCase):
    def call(self, response, env=None, **kw):
        patcher, client = fake_openai(response)
        with mock.patch.dict(os.environ, env or ENV, clear=True), patcher as cls:
            out = llm_client.chat_with_tools([{"role": "user", "content": "q"}], **kw)
        return out, client, cls

    def test_the_request_goes_to_the_configured_server_with_its_model_and_extra_fields(self):
        (content, calls), client, cls = self.call(reply(), tools=[])
        self.assertEqual((content, calls), ("hello", None))
        self.assertEqual(cls.call_args.kwargs, {"base_url": "http://127.0.0.1:1/v1", "api_key": "k-made-up-9"})
        kw = client.chat.completions.create.call_args.kwargs
        self.assertEqual(kw["model"], "qwen-x")
        self.assertEqual(kw["extra_body"], {"chat_template_kwargs": {"enable_thinking": False}})
        self.assertEqual(kw["max_tokens"], 8192)
        self.assertNotIn("tools", kw)

    def test_a_given_limit_is_kept_and_tools_are_passed(self):
        tools = [{"type": "function", "function": {"name": "t"}}]
        _, client, _ = self.call(reply(), tools=tools, max_tokens=100)
        kw = client.chat.completions.create.call_args.kwargs
        self.assertEqual((kw["max_tokens"], kw["tools"], kw["tool_choice"]), (100, tools, "auto"))

    def test_tool_calls_come_back_in_the_unified_format(self):
        tc = NS(id="c1", function=NS(name="search", arguments='{"q": 1}'))
        (content, calls), _, _ = self.call(reply(content=None, tool_calls=[tc]), tools=[{"x": 1}])
        self.assertIsNone(content)
        self.assertEqual(calls, [{"id": "c1", "type": "function", "function": {"name": "search", "arguments": '{"q": 1}'}}])

    def test_token_counts_are_recorded_and_a_reply_without_usage_is_fine(self):
        with mock.patch.object(llm_client.llm_usage, "record") as rec:
            self.call(reply(), tools=[])
        rec.assert_called_once_with("qwen-x", 11, 5, source="llm_client")
        with mock.patch.object(llm_client.llm_usage, "record") as rec:
            (content, _), _, _ = self.call(reply(usage=None), tools=[])
        self.assertEqual(content, "hello")
        rec.assert_not_called()

    def test_without_extra_fields_none_are_sent(self):
        env = {k: v for k, v in ENV.items() if k != "LLM_EXTRA"}
        _, client, _ = self.call(reply(), env=env, tools=[])
        self.assertNotIn("extra_body", client.chat.completions.create.call_args.kwargs)

    def test_the_protocol_wins_over_the_old_provider_switch(self):
        with mock.patch.object(llm_client, "PROVIDER", "openrouter"):
            _, client, cls = self.call(reply(), tools=[])
        # the OpenRouter path would also call a fake client, so check where the request was aimed
        self.assertEqual(cls.call_args.kwargs["base_url"], "http://127.0.0.1:1/v1")
        self.assertEqual(client.chat.completions.create.call_args.kwargs["model"], "qwen-x")

    def test_the_active_model_is_the_openai_one(self):
        with mock.patch.dict(os.environ, ENV, clear=True):
            self.assertEqual(llm_client.get_active_model(), "qwen-x")


class DefaultPathTest(unittest.TestCase):
    def test_without_the_setting_the_ollama_path_is_used_as_before(self):
        with mock.patch.dict(os.environ, {}, clear=True), \
             mock.patch.object(llm_client, "_ollama_chat", return_value=("a", None)) as o, \
             mock.patch.object(llm_client, "_openai_chat", side_effect=AssertionError("must not be called")):
            self.assertEqual(llm_client.simple_chat([{"role": "user", "content": "q"}]), "a")
        o.assert_called_once()

    def test_openrouter_still_works_when_the_protocol_is_not_set(self):
        with mock.patch.dict(os.environ, {}, clear=True), mock.patch.object(llm_client, "PROVIDER", "openrouter"), \
             mock.patch.object(llm_client, "_openrouter_chat", return_value=("b", None)) as r, \
             mock.patch.object(llm_client, "_ollama_chat", side_effect=AssertionError("must not be called")):
            self.assertEqual(llm_client.simple_chat([{"role": "user", "content": "q"}]), "b")
        r.assert_called_once()
        with mock.patch.dict(os.environ, {}, clear=True), mock.patch.object(llm_client, "PROVIDER", "ollama"):
            self.assertEqual(llm_client.get_active_model(), llm_client.OLLAMA_MODEL)


if __name__ == "__main__":
    unittest.main()
