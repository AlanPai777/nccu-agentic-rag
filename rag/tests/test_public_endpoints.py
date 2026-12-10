"""What leaves the machine over HTTP: the `/config` contract the front end relies on, and a `/ready` that names no host, path or key."""

import json
import os
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("LANGFUSE_TRACING_ENABLED", "false")

from rag import readiness  # noqa: E402


def front_end_accepts(status: int, content_type: str, body) -> bool:
    """CourseLangChain-frontend's availabilityFromProbe, as Python: 2xx, JSON, a plain object, `live_available` a boolean."""
    return 200 <= status < 300 and "application/json" in content_type and isinstance(body, dict) and isinstance(body.get("live_available"), bool)


class ConfigContractTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import server
        from fastapi.testclient import TestClient
        cls.client = TestClient(server.app)

    def get(self, live_fetch):
        env = {k: v for k, v in os.environ.items() if k != "LIVE_FETCH"}
        if live_fetch is not None:
            env["LIVE_FETCH"] = live_fetch
        with mock.patch.dict(os.environ, env, clear=True):
            return self.client.get("/config")

    def test_contract_for_each_setting_of_live_fetch(self):
        for setting, expected in ((None, True), ("on", True), ("off", False)):
            with self.subTest(LIVE_FETCH=setting):
                r = self.get(setting)
                body = r.json()
                self.assertTrue(front_end_accepts(r.status_code, r.headers["content-type"], body))
                self.assertIs(body["live_available"], expected)
                self.assertIsInstance(body["snapshot_date"], str)

    def test_the_rule_itself_rejects_a_string_boolean(self):
        self.assertFalse(front_end_accepts(200, "application/json", {"live_available": "true"}))
        self.assertFalse(front_end_accepts(200, "text/html", {"live_available": True}))
        self.assertFalse(front_end_accepts(200, "application/json", [True]))
        self.assertFalse(front_end_accepts(404, "application/json", {"live_available": True}))


class PublicViewTest(unittest.TestCase):
    REPORT = {
        "ready": False,
        "checks": [{"name": "index_file", "ok": True, "detail": "/secret/dir/index.sqlite"},
                   {"name": "corpus_pages", "ok": False, "detail": "no files under /secret/out", "fix": "run /secret/script.py"}],
        "warnings": ["legacy index"],
        "info": {"index_path": "/secret/dir/index.sqlite", "index_records": 5, "index_schema_version": 1, "model_host": "http://nccu-llm.internal:11435",
                 "model_endpoint": "custom", "model": "m", "model_api_key": "set", "live_available": True, "index_built_at": "x"},
    }

    def test_nothing_sensitive_survives(self):
        text = json.dumps(readiness.public_view(self.REPORT))
        for needle in ("/secret", "nccu-llm", "internal", "model_api_key", "fix", "detail", "index_path", "model_host"):
            self.assertNotIn(needle, text)

    def test_allowed_fields_are_kept(self):
        v = readiness.public_view(self.REPORT)
        self.assertIs(v["ready"], False)
        self.assertEqual(v["checks"], [{"name": "index_file", "ok": True}, {"name": "corpus_pages", "ok": False}])
        self.assertEqual(v["warnings"], ["legacy index"])
        self.assertEqual(v["info"], {"index_records": 5, "index_schema_version": 1, "model": "m", "model_endpoint": "custom", "live_available": True})

    def test_endpoint_kind(self):
        self.assertEqual(readiness.endpoint_kind("https://ollama.com"), "hosted")
        self.assertEqual(readiness.endpoint_kind("https://ollama.com/"), "hosted")
        self.assertEqual(readiness.endpoint_kind("http://nccu-llm.internal:11435"), "custom")
        self.assertEqual(readiness.endpoint_kind("http://localhost:11434"), "custom")

    def test_the_full_report_still_has_the_host_and_paths(self):
        rep = readiness.report(db=Path("/nope/x.sqlite"), output_dir=Path("/nope/out"))
        self.assertIn("model_host", rep["info"])
        self.assertIn("index_path", rep["info"])
        self.assertIn("fix", rep["checks"][0])


class ReadyEndpointTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import server
        from fastapi.testclient import TestClient
        cls.server, cls.client = server, TestClient(server.app)

    def make_index(self, d: Path) -> Path:
        db = d / "secretdir-index.sqlite"
        conn = sqlite3.connect(db)
        conn.execute("CREATE TABLE chunks_meta (id INTEGER)")
        conn.execute("INSERT INTO chunks_meta VALUES (1)")
        conn.execute("CREATE VIRTUAL TABLE chunks_fts USING fts5(t)")
        conn.commit()
        conn.close()
        return db

    def test_ready_names_no_host_path_or_key(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            out = d / "corpus"
            (out / "aca").mkdir(parents=True)
            (out / "aca" / "extracted_texts.jsonl").write_text("{}\n")
            (out / "office_contacts_index.jsonl").write_text("{}\n")
            db = self.make_index(d)
            env = {"NCCU_FTS_DB": str(db), "OLLAMA_HOST": "http://nccu-llm.internal:11435", "OLLAMA_API_KEY": "dummy-key-123"}
            with mock.patch.dict(os.environ, env), mock.patch.object(readiness, "OUTPUT_DIR", out):
                r = self.client.get("/ready")
            self.assertEqual(r.status_code, 200)
            for needle in ("nccu-llm", "secretdir", tmp, "dummy-key-123", "model_api_key", "index_path", "detail", "fix"):
                self.assertNotIn(needle, r.text)
            self.assertEqual(r.json()["info"]["model_endpoint"], "custom")

    def test_not_ready_lists_check_names_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            env = {"NCCU_FTS_DB": str(Path(tmp) / "missing.sqlite")}
            with mock.patch.dict(os.environ, env):
                r = self.client.get("/ready")
            self.assertEqual(r.status_code, 503)
            self.assertNotIn(tmp, r.text)
            self.assertNotIn("fix", r.text)
            self.assertIn({"name": "index_file", "ok": False}, r.json()["checks"])


if __name__ == "__main__":
    unittest.main()
