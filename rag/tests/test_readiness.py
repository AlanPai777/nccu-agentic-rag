"""GET /health and GET /ready, on small indexes built for the test. Nothing here calls a model or a site."""
import json
import os
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from rag import index_tools as it
from rag import readiness
from rag.tests.test_index_tools import write_inputs


def names(rep, ok):
    return {c["name"] for c in rep["checks"] if c["ok"] is ok}


class ReadinessTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.output = self.tmp / "output"
        self.inputs = write_inputs(self.output)
        (self.output / "office_contacts_index.jsonl").write_text("{}\n", encoding="utf-8")

    def tearDown(self):
        self._tmp.cleanup()

    def index(self, **kw):
        return it.build_index(self.tmp / "idx.sqlite", self.inputs, log=lambda *_: None, **kw).target

    def report(self, db):
        return readiness.report(db, self.output)

    def test_a_whole_current_index_with_the_corpus_is_ready(self):
        rep = self.report(self.index())
        self.assertTrue(rep["ready"], rep)
        self.assertEqual(rep["warnings"], [])
        self.assertEqual(rep["info"]["index_records"], 3)
        self.assertEqual(rep["info"]["index_schema_version"], it.SCHEMA_VERSION)

    def test_an_index_without_a_version_is_ready_with_a_warning(self):
        db = self.index()
        conn = sqlite3.connect(db)
        conn.execute("PRAGMA user_version = 0")
        conn.execute("DROP TABLE build_info")
        conn.commit()
        conn.close()
        rep = self.report(db)
        self.assertTrue(rep["ready"], rep)
        self.assertEqual(len(rep["warnings"]), 1)

    def test_a_missing_index_is_not_ready_and_says_how_to_build_it(self):
        rep = self.report(self.tmp / "none.sqlite")
        self.assertFalse(rep["ready"])
        self.assertIn("index_file", names(rep, False))
        self.assertIn("build_index.py", next(c["fix"] for c in rep["checks"] if c["name"] == "index_file"))

    def test_a_sample_index_is_not_ready(self):
        rep = self.report(self.index(limit=1))
        self.assertFalse(rep["ready"])
        self.assertEqual(names(rep, False), {"index_not_sample"})

    def test_another_version_is_not_ready(self):
        db = self.index()
        conn = sqlite3.connect(db)
        conn.execute(f"PRAGMA user_version = {it.SCHEMA_VERSION + 1}")
        conn.commit()
        conn.close()
        self.assertEqual(names(self.report(db), False), {"index_version"})

    def test_a_file_that_is_not_a_database_is_not_ready(self):
        bad = self.tmp / "bad.sqlite"
        bad.write_text("not a database at all", encoding="utf-8")
        rep = self.report(bad)
        self.assertFalse(rep["ready"])
        self.assertTrue(names(rep, False) & {"index_open", "index_tables"})

    def test_an_empty_database_and_a_missing_table_are_not_ready(self):
        db = self.tmp / "empty.sqlite"
        sqlite3.connect(db).close()
        self.assertIn("index_tables", names(self.report(db), False))

    def test_a_missing_corpus_is_not_ready(self):
        rep = readiness.report(self.index(), self.tmp / "nowhere")
        self.assertEqual(names(rep, False), {"corpus_pages", "corpus_contacts"})

    def test_the_report_says_whether_a_key_is_set_and_nothing_more(self):
        with mock.patch.dict(os.environ, {"OLLAMA_API_KEY": "secret-key-123"}):
            self.assertEqual(self.report(self.index())["info"]["model_api_key"], "set")
        with mock.patch.dict(os.environ, {"OLLAMA_API_KEY": "", "OLLAMA_API_KEY_FILE": ""}):
            self.assertEqual(self.report(self.index_again())["info"]["model_api_key"], "not set")

    def index_again(self):
        return it.build_index(self.tmp / "idx2.sqlite", self.inputs, log=lambda *_: None).target

    def test_the_report_names_the_model_server_and_never_the_key(self):
        with mock.patch.dict(os.environ, {"OLLAMA_API_KEY": "secret-key-123", "OLLAMA_HOST": "http://ollama:11434", "OLLAMA_MODEL": "gemma4:31b"}):
            rep = self.report(self.index())
        self.assertEqual((rep["info"]["model_host"], rep["info"]["model"]), ("http://ollama:11434", "gemma4:31b"))
        self.assertNotIn("secret-key-123", json.dumps(rep))

    def test_checking_does_not_change_the_index(self):
        db = self.index()
        before = db.read_bytes()
        self.report(db)
        self.assertEqual(db.read_bytes(), before)


class CommandTest(unittest.TestCase):
    """python -m rag.readiness, which docker/entrypoint.sh runs at the start."""

    def run_main(self, rep):
        import io
        from contextlib import redirect_stderr
        buf = io.StringIO()
        with mock.patch.object(readiness, "report", return_value=rep), redirect_stderr(buf):
            return readiness.main(), buf.getvalue()

    def test_exit_code_0_and_a_ready_line_when_ready(self):
        code, out = self.run_main({"ready": True, "checks": [], "warnings": [], "info": {"index_path": "/x"}})
        self.assertEqual(code, 0)
        self.assertIn("ready", out)

    def test_exit_code_1_and_the_fix_when_not_ready(self):
        rep = {"ready": False, "checks": [{"name": "index_file", "ok": False, "detail": "missing", "fix": "build it"}], "warnings": [], "info": {}}
        code, out = self.run_main(rep)
        self.assertEqual(code, 1)
        self.assertIn("build it", out)


class ModelSettingsTest(unittest.TestCase):
    """The report names the model server of the protocol in force, and a setting that cannot be used is a failed check, not a traceback."""
    setUp, tearDown, index, report = ReadinessTest.setUp, ReadinessTest.tearDown, ReadinessTest.index, ReadinessTest.report
    OPENAI = {"LLM_PROTOCOL": "openai", "OPENAI_BASE_URL": "http://127.0.0.1:18081/v1", "OPENAI_MODEL": "qwen-x"}

    def test_the_default_reports_the_ollama_server_and_its_protocol(self):
        with mock.patch.dict(os.environ, {}, clear=True):
            info = self.report(self.index())["info"]
        self.assertEqual((info["llm_protocol"], info["model_endpoint"], info["model"]), ("ollama", "hosted", "gemma4:31b-cloud"))

    def test_openai_reports_that_server_and_never_the_key(self):
        db = self.index()
        with mock.patch.dict(os.environ, {**self.OPENAI, "OPENAI_API_KEY": "k-made-up-5"}, clear=True):
            rep = self.report(db)
        self.assertTrue(rep["ready"], rep)
        i = rep["info"]
        self.assertEqual((i["llm_protocol"], i["model_host"], i["model"], i["model_endpoint"], i["model_api_key"]),
                         ("openai", "http://127.0.0.1:18081/v1", "qwen-x", "custom", "set"))
        self.assertNotIn("k-made-up-5", json.dumps(rep))
        with mock.patch.dict(os.environ, self.OPENAI, clear=True):
            self.assertEqual(self.report(db)["info"]["model_api_key"], "not set")

    def test_an_unusable_setting_is_a_failed_check_that_leaks_nothing(self):
        db = self.index()
        for env in ({"LLM_PROTOCOL": "openia"}, {"LLM_PROTOCOL": "openai"}, {**self.OPENAI, "LLM_EXTRA": "{secret-text"}):
            with self.subTest(env=env), mock.patch.dict(os.environ, env, clear=True):
                rep = self.report(db)
            self.assertFalse(rep["ready"])
            self.assertIn("model_settings", names(rep, False))
            self.assertNotIn("secret-text", json.dumps(rep))

    def test_the_public_view_names_the_protocol_but_not_the_server(self):
        db = self.index()
        with mock.patch.dict(os.environ, self.OPENAI, clear=True):
            view = readiness.public_view(self.report(db))
        self.assertEqual(view["info"]["llm_protocol"], "openai")
        self.assertNotIn("127.0.0.1", json.dumps(view))
        self.assertNotIn("18081", json.dumps(view))


class EndpointTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("LANGFUSE_TRACING_ENABLED", "false")
        import server
        from fastapi.testclient import TestClient
        cls.server, cls.client = server, TestClient(server.app)

    def test_health_answers_without_looking_at_anything(self):
        with mock.patch.object(self.server.readiness, "report", side_effect=AssertionError("must not be called")):
            r = self.client.get("/health")
        self.assertEqual((r.status_code, r.json()), (200, {"status": "ok"}))

    def test_ready_is_200_when_ready_and_503_with_the_failures_when_not(self):
        good = {"ready": True, "checks": [], "warnings": [], "info": {}}
        bad = {"ready": False, "checks": [{"name": "index_file", "ok": False, "detail": "x", "fix": "build"}], "warnings": [], "info": {}}
        with mock.patch.object(self.server.readiness, "report", return_value=good):
            self.assertEqual(self.client.get("/ready").status_code, 200)
        with mock.patch.object(self.server.readiness, "report", return_value=bad):
            r = self.client.get("/ready")
        self.assertEqual(r.status_code, 503)
        # Deliberate change (chore/public-endpoints): the HTTP answer names the failed check but carries no fix text or detail (they hold paths)
        self.assertEqual(r.json()["checks"], [{"name": "index_file", "ok": False}])

    def test_ready_passes_whether_live_is_available(self):
        with mock.patch.object(self.server.readiness, "report", return_value={"ready": True}) as m:
            self.client.get("/ready")
        self.assertIn("live_available", m.call_args.kwargs["extra_info"])


if __name__ == "__main__":
    unittest.main()
