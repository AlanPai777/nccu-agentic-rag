"""The settings that differ between machines: their defaults are the values used before, and a variable replaces them. Nothing here reads a model or a site."""
import os
import unittest
from pathlib import Path
from unittest import mock

from rag import settings


class IndexPathTest(unittest.TestCase):
    def test_without_a_variable_it_is_the_index_the_program_always_used(self):
        with mock.patch.dict(os.environ, {"NCCU_FTS_DB": ""}):
            self.assertEqual(settings.fts_db_path(), settings.ROOT / "rag" / "fts_proto3.db")

    def test_the_default_does_not_depend_on_the_directory_the_program_starts_in(self):
        self.assertTrue(settings.fts_db_path().is_absolute())

    def test_a_variable_replaces_it_and_a_relative_path_starts_at_the_repository_root(self):
        with mock.patch.dict(os.environ, {"NCCU_FTS_DB": "data/index/pages.sqlite"}):
            self.assertEqual(settings.fts_db_path(), settings.ROOT / "data" / "index" / "pages.sqlite")
        with mock.patch.dict(os.environ, {"NCCU_FTS_DB": "/srv/index/pages.sqlite"}):
            self.assertEqual(settings.fts_db_path(), Path("/srv/index/pages.sqlite"))

    def test_the_search_tool_and_the_domain_router_read_the_same_index(self):
        from rag import domain_router
        from rag.agentic.tools import search
        self.assertEqual(Path(search.FTS_DB), domain_router._FTS_DB_PATH)


class OllamaTest(unittest.TestCase):
    def test_the_defaults_are_the_hosted_service_and_its_model_name(self):
        with mock.patch.dict(os.environ, {}, clear=True):
            got = settings.ollama_settings()
        self.assertEqual((got.host, got.model, got.api_key), ("https://ollama.com", "gemma4:31b-cloud", ""))

    def test_a_local_server_needs_its_own_host_and_model_name(self):
        env = {"OLLAMA_HOST": "http://ollama:11434", "OLLAMA_MODEL": "gemma4:31b"}
        with mock.patch.dict(os.environ, env, clear=True):
            got = settings.ollama_settings()
        self.assertEqual((got.host, got.model, got.api_key), ("http://ollama:11434", "gemma4:31b", ""))

    def test_both_clients_read_them_from_here(self):
        from rag import llm_client
        from rag.agentic.nodes import loop
        self.assertEqual((loop.OLLAMA_HOST, loop.OLLAMA_MODEL, loop.OLLAMA_API_KEY), (llm_client.OLLAMA_HOST, llm_client.OLLAMA_MODEL, llm_client.OLLAMA_API_KEY))



class KeyFileTest(unittest.TestCase):
    """The key can come from a file, which is how Docker passes it. The key in these tests is made up."""
    KEY = "made-up-key-0123456789"

    def setUp(self):
        import tempfile
        self._tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def key_file(self, text, name="key"):
        p = self.dir / name
        p.write_text(text, encoding="utf-8")
        return p

    def got(self, **env):
        with mock.patch.dict(os.environ, env, clear=True):
            return settings.ollama_settings()

    def test_the_file_is_read_and_its_line_end_is_dropped(self):
        self.assertEqual(self.got(OLLAMA_API_KEY_FILE=str(self.key_file(self.KEY + "\n"))).api_key, self.KEY)

    def test_the_file_wins_over_the_variable(self):
        self.assertEqual(self.got(OLLAMA_API_KEY="from-variable", OLLAMA_API_KEY_FILE=str(self.key_file(self.KEY))).api_key, self.KEY)

    def test_an_empty_file_leaves_the_variable_in_force_and_no_file_means_no_key(self):
        empty = str(self.key_file(""))
        self.assertEqual(self.got(OLLAMA_API_KEY="from-variable", OLLAMA_API_KEY_FILE=empty).api_key, "from-variable")
        self.assertEqual(self.got(OLLAMA_API_KEY_FILE=empty).api_key, "")
        self.assertEqual(self.got().api_key, "")

    def test_a_file_that_cannot_be_read_falls_back_and_the_log_names_the_path_not_a_key(self):
        missing = str(self.dir / "nope")
        with self.assertLogs("rag.settings", level="WARNING") as logs:
            got = self.got(OLLAMA_API_KEY="from-variable", OLLAMA_API_KEY_FILE=missing)
        self.assertEqual(got.api_key, "from-variable")
        self.assertIn(missing, "\n".join(logs.output))
        self.assertNotIn("from-variable", "\n".join(logs.output))

    def test_a_relative_path_starts_at_the_repository_root(self):
        rel = "rag/tests/_key_file_for_test.txt"
        path = settings.ROOT / rel
        path.write_text(self.KEY, encoding="utf-8")
        try:
            self.assertEqual(self.got(OLLAMA_API_KEY_FILE=rel).api_key, self.KEY)
        finally:
            path.unlink()

    def test_the_key_is_not_in_the_text_of_the_settings_object(self):
        got = self.got(OLLAMA_API_KEY=self.KEY)
        self.assertEqual(got.api_key, self.KEY)
        self.assertNotIn(self.KEY, repr(got))
        self.assertNotIn(self.KEY, str(got))



class HeadersTest(unittest.TestCase):
    """No key, no Authorization header: "Bearer " with nothing after it is refused by httpx before the request leaves (LocalProtocolError), which made
    every model call fail with a local Ollama. The keys here are made up. The ollama package adds a header itself from the OLLAMA_API_KEY variable when
    none is given, so these tests run without that variable."""

    def test_a_key_gives_the_header_and_no_key_or_only_spaces_gives_none(self):
        self.assertEqual(settings.OllamaSettings("h", "m", "k-123").headers, {"Authorization": "Bearer k-123"})
        self.assertEqual(settings.OllamaSettings("h", "m", "").headers, {})
        self.assertEqual(settings.OllamaSettings("h", "m", "   ").headers, {})

    def test_the_header_is_not_in_the_text_of_the_settings_object(self):
        s = settings.OllamaSettings("h", "m", "k-123")
        self.assertNotIn("k-123", repr(s))

    def test_the_chat_model_of_the_graph_sends_no_header_without_a_key(self):
        from rag.agentic.nodes import loop
        with mock.patch.dict(os.environ, {}, clear=True):
            without = loop._build_llm(settings.OllamaSettings("http://127.0.0.1:11434", "m", ""))
            with_key = loop._build_llm(settings.OllamaSettings("http://127.0.0.1:11434", "m", "k-123"))
        self.assertNotIn("authorization", without._client._client.headers)
        self.assertEqual(with_key._client._client.headers["authorization"], "Bearer k-123")

    def test_the_plain_client_passes_the_same_headers(self):
        from rag import llm_client
        for key, expected in (("", {}), ("k-123", {"Authorization": "Bearer k-123"})):
            with mock.patch.object(llm_client, "_ollama", settings.OllamaSettings("http://127.0.0.1:11434", "m", key)), \
                 mock.patch("ollama.Client", side_effect=RuntimeError("stop here")) as client:
                with self.assertRaises(RuntimeError):
                    llm_client._ollama_chat([], [], 10)
            self.assertEqual(client.call_args.kwargs["headers"], expected)


if __name__ == "__main__":
    unittest.main()


class ProtocolTest(unittest.TestCase):
    def test_the_default_is_ollama_so_nothing_changes_until_it_is_set(self):
        with mock.patch.dict(os.environ, {}, clear=True):
            self.assertEqual(settings.llm_protocol(), "ollama")
        with mock.patch.dict(os.environ, {"LLM_PROTOCOL": "  "}, clear=True):
            self.assertEqual(settings.llm_protocol(), "ollama")

    def test_openai_is_accepted_in_any_case_and_anything_else_refuses(self):
        with mock.patch.dict(os.environ, {"LLM_PROTOCOL": "OpenAI"}, clear=True):
            self.assertEqual(settings.llm_protocol(), "openai")
        with mock.patch.dict(os.environ, {"LLM_PROTOCOL": "openia"}, clear=True):
            with self.assertRaises(settings.SettingsError):
                settings.llm_protocol()

    def test_the_ollama_settings_are_not_touched_by_the_new_variables(self):
        env = {"LLM_PROTOCOL": "openai", "OPENAI_BASE_URL": "http://x/v1", "OPENAI_MODEL": "m", "LLM_EXTRA": "{}"}
        with mock.patch.dict(os.environ, env, clear=True):
            got = settings.ollama_settings()
        self.assertEqual((got.host, got.model, got.api_key), ("https://ollama.com", "gemma4:31b-cloud", ""))


class OpenAISettingsTest(unittest.TestCase):
    BASE = {"OPENAI_BASE_URL": "http://127.0.0.1:18081/v1", "OPENAI_MODEL": "qwen3.8-flash-next"}

    def get(self, **more):
        with mock.patch.dict(os.environ, {**self.BASE, **more}, clear=True):
            return settings.openai_settings()

    def test_url_and_model_are_read_and_a_missing_key_becomes_the_placeholder(self):
        got = self.get()
        self.assertEqual((got.base_url, got.model, got.api_key, got.extra), ("http://127.0.0.1:18081/v1", "qwen3.8-flash-next", "none", {}))

    def test_a_key_is_used_and_is_not_in_the_text_of_the_object(self):
        got = self.get(OPENAI_API_KEY="sk-made-up-123")
        self.assertEqual(got.api_key, "sk-made-up-123")
        self.assertNotIn("sk-made-up-123", repr(got))

    def test_without_url_or_model_it_refuses(self):
        for env in ({}, {"OPENAI_BASE_URL": "http://x/v1"}, {"OPENAI_MODEL": "m"}):
            with self.subTest(env=env), mock.patch.dict(os.environ, env, clear=True):
                with self.assertRaises(settings.SettingsError):
                    settings.openai_settings()

    def test_extra_is_a_json_object(self):
        got = self.get(LLM_EXTRA='{"chat_template_kwargs": {"enable_thinking": false}}')
        self.assertEqual(got.extra, {"chat_template_kwargs": {"enable_thinking": False}})

    def test_bad_extra_refuses_and_the_message_does_not_repeat_the_text(self):
        for bad in ("{not json", "[1, 2]", '"text"'):
            with self.subTest(bad=bad):
                with self.assertRaises(settings.SettingsError) as cm:
                    self.get(LLM_EXTRA=bad)
                self.assertNotIn("not json", str(cm.exception))


class OpenAIKeyFileTest(unittest.TestCase):
    BASE = {"OPENAI_BASE_URL": "http://x/v1", "OPENAI_MODEL": "m"}

    def got(self, **env):
        with mock.patch.dict(os.environ, {**self.BASE, **env}, clear=True):
            return settings.openai_settings()

    def test_the_file_is_read_and_wins_over_the_variable(self):
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "k"
            f.write_text("from-file-1\n", encoding="utf-8")
            self.assertEqual(self.got(OPENAI_API_KEY="from-variable", OPENAI_API_KEY_FILE=str(f)).api_key, "from-file-1")
            f.write_text("", encoding="utf-8")
            self.assertEqual(self.got(OPENAI_API_KEY="from-variable", OPENAI_API_KEY_FILE=str(f)).api_key, "from-variable")
            self.assertEqual(self.got(OPENAI_API_KEY_FILE=str(f)).api_key, "none")

    def test_a_missing_file_falls_back_and_the_log_names_the_path_only(self):
        with self.assertLogs("rag.settings", level="WARNING") as logs:
            got = self.got(OPENAI_API_KEY="from-variable", OPENAI_API_KEY_FILE="/nope/k")
        self.assertEqual(got.api_key, "from-variable")
        self.assertIn("/nope/k", "\n".join(logs.output))
        self.assertNotIn("from-variable", "\n".join(logs.output))
