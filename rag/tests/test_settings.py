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


if __name__ == "__main__":
    unittest.main()
