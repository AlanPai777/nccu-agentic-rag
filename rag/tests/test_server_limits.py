"""The longest a question may take (QUESTION_TIMEOUT_SECONDS, rag/limits.py): off unless set, counted from the start of the request, never held against an
answer that finished in time, nothing stored for a question that was stopped."""
import asyncio
import io
import json
import os
import contextlib
import tempfile
import time
import unittest
from unittest import mock

from langchain_core.messages import HumanMessage

from rag import answer_cache, limits
from rag.tests.test_server_cache import FakeGraph, good_script

QUESTION = "選課上限幾學分？"


class QuestionTimeoutSettingTest(unittest.TestCase):
    def read(self, value):
        with mock.patch.dict(os.environ, {limits.QUESTION_TIMEOUT_ENV: value} if value is not None else {}, clear=False):
            if value is None:
                os.environ.pop(limits.QUESTION_TIMEOUT_ENV, None)
            return limits.question_timeout()

    def test_it_is_off_unless_a_positive_number_is_set(self):
        for value in (None, "", "  ", "0", "-5", "abc", "nan", "inf", "10s"):
            self.assertEqual(self.read(value), 0.0, value)

    def test_a_number_of_seconds_is_read_as_it_is(self):
        self.assertEqual(self.read("600"), 600.0)
        self.assertEqual(self.read(" 0.3 "), 0.3)


class QuestionTimeoutTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import server
        from fastapi.testclient import TestClient
        cls.server = server
        cls.client = TestClient(server.app)

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        env = {k: v for k, v in os.environ.items() if not k.startswith(("ANSWER_CACHE", "QUESTION_TIMEOUT"))}
        env.update(ANSWER_CACHE_DIR=self._tmp.name, ANSWER_CACHE_SEMANTIC="off", ANSWER_CACHE_VARIANTS="1", ANSWER_CACHE_FIRST_SECONDS="0", ANSWER_CACHE_TOTAL_SECONDS="0")
        patch = mock.patch.dict(os.environ, env, clear=True)
        patch.start()
        self.addCleanup(patch.stop)
        self.graph = FakeGraph()
        self.runs = 0
        self.cancelled = 0
        self.hang = False                        # True: the run does not end for 4 s, the way a stuck question would
        self.delay = 0.0                         # seconds a run takes before it ends on its own
        self.script = good_script()
        self.state = {"answer": "答案：25 學分", "query_type": "knowledge", "messages": [HumanMessage(content="頁面內容")]}

        async def fake_pump(question, subdomain_hint, session_id, config, queue, live=None):
            self.runs += 1
            try:
                for ev in self.script:
                    await queue.put(ev)
                # The answer is already in the state, the way it is when a question is stuck after writing one (the judge loops, a page never loads):
                # without the limit's own guard, this is what would be stored.
                self.graph.threads[config["configurable"]["thread_id"]] = dict(self.state, query=question)
                if self.hang or self.delay:      # a stuck question ends by itself after 4 s so that a broken limit fails a test instead of hanging it
                    await asyncio.sleep(4 if self.hang else self.delay)
                await queue.put(self.server._STREAM_DONE)
            except asyncio.CancelledError:
                self.cancelled += 1
                raise

        for p in (mock.patch.object(self.server, "_graph", self.graph), mock.patch.object(self.server, "_pump", fake_pump),
                  mock.patch.object(self.server, "_cache_context", lambda: {"model": "m", "protocol": "ollama", "prompts": "p", "lang": False, "snapshot": "s"})):
            p.start()
            self.addCleanup(p.stop)

    def ask(self, question=QUESTION):
        buf = io.StringIO()
        started = time.monotonic()
        with contextlib.redirect_stderr(buf):
            with self.client.stream("GET", "/ask", params={"question": question, "live": "on"}) as r:
                header = r.headers.get("x-answer-cache")
                events = [json.loads(line[6:]) for line in r.iter_lines() if line.startswith("data: ")]
        return header, events, time.monotonic() - started, buf.getvalue()

    def test_without_the_setting_a_question_that_finishes_is_answered_and_stored_as_before(self):
        header, events, _, log = self.ask()
        self.assertEqual(header, "miss")
        self.assertEqual(self.runs, 1)
        self.assertEqual(events[-1], {"data": "SPECIAL_END_TOKEN"})
        self.assertFalse([e for e in events if e.get("error")])
        self.assertNotIn("[limit]", log)
        self.assertEqual(self.ask()[0], "hit")                                       # stored: the second time is played back

    def test_without_the_setting_a_slow_question_is_left_alone(self):
        self.delay = 1.3
        header, events, seconds, log = self.ask()
        self.assertGreater(seconds, 1.2)
        self.assertFalse([e for e in events if e.get("error")])
        self.assertNotIn("[limit]", log)

    def test_a_question_that_takes_a_while_but_ends_in_time_is_not_touched_by_the_limit(self):
        os.environ["QUESTION_TIMEOUT_SECONDS"] = "3"
        self.delay = 0.8
        header, events, seconds, log = self.ask()
        self.assertGreater(seconds, 0.7)
        self.assertFalse([e for e in events if e.get("error")])
        self.assertNotIn("[limit]", log)

    def test_a_question_that_finishes_in_time_is_not_touched_by_the_limit(self):
        os.environ["QUESTION_TIMEOUT_SECONDS"] = "30"
        header, events, _, log = self.ask()
        self.assertFalse([e for e in events if e.get("error")])
        self.assertEqual(events[-1], {"data": "SPECIAL_END_TOKEN"})
        self.assertNotIn("[limit]", log)
        self.assertEqual(self.ask()[0], "hit")

    def test_a_question_that_does_not_end_is_stopped_when_the_time_is_up_not_a_heartbeat_later(self):
        os.environ["QUESTION_TIMEOUT_SECONDS"] = "0.4"
        self.hang = True
        header, events, seconds, log = self.ask()
        self.assertLess(seconds, 3)                                                  # a heartbeat is 15 s: waiting for it would take that long
        last = [e for e in events if e.get("error")]
        self.assertEqual(len(last), 1)
        self.assertIn("QuestionTimeout", last[0]["error"])
        self.assertIn("太久", last[0]["data"])
        self.assertEqual(events[-1], {"data": "SPECIAL_END_TOKEN"})                  # the front end still gets its end of stream
        self.assertIn("答", "".join(e.get("data", "") for e in events))              # what was already sent stays
        self.assertIn("[limit] timeout seconds=0", log)

    def test_the_run_behind_a_stopped_question_is_cancelled(self):
        os.environ["QUESTION_TIMEOUT_SECONDS"] = "0.3"
        self.hang = True
        self.ask()
        time.sleep(0.2)
        self.assertEqual(self.cancelled, 1)

    def test_a_stopped_question_stores_nothing_and_the_next_try_runs_for_real(self):
        os.environ["QUESTION_TIMEOUT_SECONDS"] = "0.3"
        self.hang = True
        self.ask()
        self.assertFalse(answer_cache.cache_path().exists() and answer_cache.stats(path=answer_cache.cache_path())["answers"])
        self.hang = False
        header, events, _, _ = self.ask()
        self.assertEqual(header, "miss")                                             # nothing was stored, so it is answered for real
        self.assertFalse([e for e in events if e.get("error")])
        self.assertEqual(self.runs, 2)

    def test_a_question_that_keeps_sending_events_is_held_to_the_limit_too(self):
        os.environ["QUESTION_TIMEOUT_SECONDS"] = "0.4"

        async def chatty(question, subdomain_hint, session_id, config, queue, live=None):
            for _ in range(60):                  # sends something every 0.05 s; ends by itself after 3 s so that a broken limit fails the test instead of hanging it
                await queue.put({"type": "status", "text": "還在找"})
                await asyncio.sleep(0.05)
            await queue.put(self.server._STREAM_DONE)

        with mock.patch.object(self.server, "_pump", chatty):
            _, events, seconds, _ = self.ask()
        self.assertLess(seconds, 2)
        self.assertTrue([e for e in events if e.get("error")])

    def test_the_limit_counts_from_the_start_of_the_request_not_from_the_first_event(self):
        os.environ["QUESTION_TIMEOUT_SECONDS"] = "5"
        self.hang = True

        async def run():
            plan = self.server._CachePlan("miss", *answer_cache.make_key(QUESTION, live=True, subdomain=None, context=self.server._cache_context()), store=True)
            gen = self.server._generate(QUESTION, None, None, True, cache=plan, request_started=time.monotonic() - 4.8)    # 4.8 s were spent before the generator started
            started = time.monotonic()
            chunks = [c async for c in gen]
            return time.monotonic() - started, chunks

        seconds, chunks = asyncio.run(run())
        self.assertLess(seconds, 2)                                                  # 0.2 s were left, not 5
        self.assertTrue(any("QuestionTimeout" in c for c in chunks))

    def test_an_answer_played_back_from_the_cache_is_not_held_to_the_limit(self):
        self.ask()                                                                   # stored with no limit set
        os.environ["QUESTION_TIMEOUT_SECONDS"] = "0.001"
        header, events, _, log = self.ask()
        self.assertEqual(header, "hit")
        self.assertFalse([e for e in events if e.get("error")])
        self.assertNotIn("[limit]", log)

    def test_the_log_line_never_holds_the_question(self):
        os.environ["QUESTION_TIMEOUT_SECONDS"] = "0.3"
        self.hang = True
        _, _, _, log = self.ask("我的學號 412345678 要退選嗎？")
        self.assertIn("[limit] timeout", log)
        self.assertNotIn("412345678", log)


if __name__ == "__main__":
    unittest.main()
