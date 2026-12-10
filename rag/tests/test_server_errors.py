"""What the browser receives when answering fails: the front end's error branch still triggers, and nothing from the exception's text goes with it."""
import json
import os
import unittest


class ErrorEventTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("LANGFUSE_TRACING_ENABLED", "false")
        import server
        cls.server = server

    def event(self, exc):
        with self.assertLogs("rag.server", level="ERROR") as logs:
            ev = self.server._error_event(exc)
        return ev, logs

    def test_the_front_end_still_finds_an_error_and_a_message(self):
        ev, _ = self.event(RuntimeError("x"))
        self.assertTrue(ev["error"])
        self.assertIn("RuntimeError", ev["data"])

    def test_the_exception_text_is_not_sent_but_is_logged_with_its_traceback(self):
        secret = "cannot reach http://192.168.7.7:11434 at /srv/app/secret.py"
        try:
            raise ConnectionError(secret)
        except ConnectionError as e:
            ev, logs = self.event(e)
        sent = json.dumps(ev, ensure_ascii=False)
        for leaked in ("192.168.7.7", "/srv/app", "11434"):
            self.assertNotIn(leaked, sent)
        self.assertIn("ConnectionError", ev["error"])
        self.assertIn("192.168.7.7", "\n".join(logs.output))
        self.assertIsNotNone(logs.records[0].exc_info)


if __name__ == "__main__":
    unittest.main()
