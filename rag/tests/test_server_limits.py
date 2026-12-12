"""The limits of rag/limits.py inside server.py's /ask: the longest a question may take (off unless set, counted from the start of the request, never held
against an answer that finished in time, nothing stored for a question that was stopped) and how many questions are answered for real at once (the rest
wait in order, a browser that leaves gives its turn back, a played back answer never waits)."""
import asyncio
import io
import json
import os
import contextlib
import tempfile
import time
import unittest
from pathlib import Path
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


class ServerLimitsBase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import server
        from fastapi.testclient import TestClient
        cls.server = server
        cls.client = TestClient(server.app)

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        env = {k: v for k, v in os.environ.items() if not k.startswith(("ANSWER_CACHE", "QUESTION_TIMEOUT", "MAX_RUNNING", "MAX_QUEUED", "QUEUE_WAIT"))}
        env.update(ANSWER_CACHE_DIR=self._tmp.name, ANSWER_CACHE_SEMANTIC="off", ANSWER_CACHE_VARIANTS="1", ANSWER_CACHE_FIRST_SECONDS="0", ANSWER_CACHE_TOTAL_SECONDS="0")
        patch = mock.patch.dict(os.environ, env, clear=True)
        patch.start()
        self.addCleanup(patch.stop)
        for p in (mock.patch.object(limits, "REFRESH_SECONDS", 0.0), mock.patch.object(limits, "POLL_SECONDS", 0.05)):
            p.start()
            self.addCleanup(p.stop)
        limits.reset()
        self.graph = FakeGraph()
        self.runs = 0
        self.inside = self.peak = 0              # how many runs are going at this moment, and the most there ever were
        self.cancelled = 0
        self.hang = False                        # True: the run does not end for 4 s, the way a stuck question would
        self.delay = 0.0                         # seconds a run takes before it ends on its own
        self.script = good_script()
        self.state = {"answer": "答案：25 學分", "query_type": "knowledge", "messages": [HumanMessage(content="頁面內容")]}

        async def fake_pump(question, subdomain_hint, session_id, config, queue, live=None):
            self.runs += 1
            self.inside += 1
            self.peak = max(self.peak, self.inside)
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
            finally:
                self.inside -= 1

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

    def run_capped(self, coro):
        async def capped():                      # a broken limit fails the test after 10 s instead of hanging it
            return await asyncio.wait_for(coro, timeout=10)
        return asyncio.run(capped())

    def tearDown(self):
        time.sleep(0.05)                         # a cancelled run finishes its clean up after the request returned
        self.assertEqual(limits.admission.running, 0, "a place was never given back")
        self.assertEqual(len(limits.admission.waiters), 0)

    def plan(self, store=True):
        return self.server._CachePlan("miss", *answer_cache.make_key(QUESTION, live=True, subdomain=None, context=self.server._cache_context()), store=store)

    def gen(self, question=QUESTION, store=False):
        return self.server._generate(question, None, None, True, cache=self.plan() if store else None)


class QuestionTimeoutTest(ServerLimitsBase):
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


def collect(agen):
    async def run():
        return [c async for c in agen]
    return run()


def events_of(chunks):
    return [json.loads(c[6:]) for c in chunks if c.startswith("data: ")]


class AdmissionInServerTest(ServerLimitsBase):
    def setLimits(self, **values):
        (Path(self._tmp.name) / "limits.json").write_text(json.dumps(values), encoding="utf-8")

    def test_with_no_limit_set_a_crowd_runs_at_once_as_before(self):
        self.delay = 0.3

        async def go():
            return await asyncio.gather(*(collect(self.gen()) for _ in range(12)))
        results = self.run_capped(go())
        self.assertEqual(self.peak, 12)
        for chunks in results:
            self.assertFalse([e for e in events_of(chunks) if e.get("error")])

    def test_only_the_limited_number_run_at_once_and_the_others_get_their_answer_in_turn(self):
        self.setLimits(max_running=2)
        self.delay = 0.3
        started = time.monotonic()

        async def go():
            return await asyncio.gather(*(collect(self.gen()) for _ in range(6)))
        results = self.run_capped(go())
        took = time.monotonic() - started
        self.assertEqual(self.peak, 2)
        self.assertEqual(self.runs, 6)
        self.assertGreater(took, 0.85)                                               # three rounds of 0.3 s
        for chunks in results:
            ev = events_of(chunks)
            self.assertFalse([e for e in ev if e.get("error")])
            self.assertEqual(ev[-1], {"data": "SPECIAL_END_TOKEN"})
            self.assertIn("答", "".join(e.get("data", "") for e in ev))

    def test_the_connection_gets_a_keepalive_while_a_question_waits_for_its_turn(self):
        self.setLimits(max_running=1)
        self.delay = 0.6

        async def go():
            with mock.patch.object(self.server, "_HEARTBEAT_SEC", 0.1):
                return await asyncio.gather(collect(self.gen()), collect(self.gen()))
        first, second = self.run_capped(go())
        self.assertIn(": keepalive\n\n", second[:4])                                    # it waited and the connection said so
        self.assertEqual(events_of(second)[-1], {"data": "SPECIAL_END_TOKEN"})

    def test_a_question_that_finds_the_queue_full_is_told_so_at_once_and_stores_nothing(self):
        self.setLimits(max_running=1, max_queue=0)
        self.delay = 0.5
        buf = io.StringIO()

        async def go():
            holder = asyncio.ensure_future(collect(self.gen()))
            await asyncio.sleep(0.1)
            started = time.monotonic()
            refused = await collect(self.gen("我的學號 412345678 要退選嗎？", store=True))
            took = time.monotonic() - started
            return refused, took, await holder
        with contextlib.redirect_stderr(buf):
            refused, took, held = self.run_capped(go())
        ev = events_of(refused)
        self.assertLess(took, 0.3)
        self.assertEqual(ev[0]["error"], "QuestionBusy")
        self.assertIn("人較多", ev[0]["data"])
        self.assertEqual(ev[-1], {"data": "SPECIAL_END_TOKEN"})
        self.assertEqual(self.runs, 1)                                                # the refused question never ran
        self.assertIn("[limit] busy reason=queue_full", buf.getvalue())
        self.assertNotIn("412345678", buf.getvalue())
        self.assertFalse([e for e in events_of(held) if e.get("error")])              # the one that was running is not disturbed
        self.assertEqual(answer_cache.stats(path=answer_cache.cache_path())["answers"], 0)   # nothing was stored for the refused question

    def test_a_question_that_waits_longer_than_the_wait_is_told_the_assistant_is_busy(self):
        self.setLimits(max_running=1, queue_wait_seconds=0.3)
        self.hang = True

        async def go():
            holder = asyncio.ensure_future(collect(self.gen()))
            await asyncio.sleep(0.1)
            refused = await collect(self.gen())
            holder.cancel()
            await asyncio.gather(holder, return_exceptions=True)
            return refused
        refused = self.run_capped(go())
        self.assertEqual(events_of(refused)[0]["error"], "QuestionBusy")

    def test_the_time_of_the_whole_question_includes_the_wait_for_a_turn(self):
        self.setLimits(max_running=1, queue_wait_seconds=30, question_timeout_seconds=0.4)
        self.hang = True
        buf = io.StringIO()

        async def go():
            await limits.admission.acquire()                                          # a place held by someone who has no time limit of their own
            started = time.monotonic()
            try:
                late = await collect(self.gen())
            finally:
                limits.admission.release()
            return late, time.monotonic() - started
        with contextlib.redirect_stderr(buf):
            late, took = self.run_capped(go())
        self.assertLess(took, 1.5)
        self.assertGreater(took, 0.3)
        self.assertIn("QuestionTimeout", events_of(late)[0]["error"])
        self.assertIn("while_waiting=yes", buf.getvalue())

    def test_a_played_back_answer_never_waits_and_takes_no_place(self):
        self.ask()                                                                    # stored: the next ask is played back
        self.setLimits(max_running=1, max_queue=0)
        self.hang = True

        async def go():
            holder = asyncio.ensure_future(collect(self.gen("一個沒存過的新問題")))
            await asyncio.sleep(0.1)
            started = time.monotonic()
            response = await self.server.ask(QUESTION, None, None, "on", None)
            chunks = [c async for c in response.body_iterator]
            took = time.monotonic() - started
            holder.cancel()
            await asyncio.gather(holder, return_exceptions=True)
            return response.headers["X-Answer-Cache"], chunks, took
        header, chunks, took = self.run_capped(go())
        self.assertEqual(header, "hit")
        self.assertLess(took, 1.0)
        self.assertFalse([e for e in events_of(chunks) if e.get("error")])

    def test_a_browser_that_leaves_while_waiting_gives_up_its_turn_and_the_next_one_gets_it(self):
        self.setLimits(max_running=1)
        self.delay = 0.4

        async def go():
            holder = asyncio.ensure_future(collect(self.gen()))
            await asyncio.sleep(0.05)
            leaver = self.gen()
            first = asyncio.ensure_future(leaver.__anext__())                         # it asks, and waits for its turn
            await asyncio.sleep(0.1)
            first.cancel()
            await asyncio.gather(first, return_exceptions=True)
            await leaver.aclose()
            third = await collect(self.gen())
            await holder
            return third
        third = self.run_capped(go())
        self.assertFalse([e for e in events_of(third) if e.get("error")])
        self.assertEqual(self.runs, 2)                                                # the one that left never ran

    def test_a_place_granted_while_the_browser_is_busy_leaving_is_given_back(self):
        self.setLimits(max_running=1)
        self.delay = 0.3

        async def go():
            await limits.admission.acquire()                                          # someone else holds the only place
            with mock.patch.object(self.server, "_HEARTBEAT_SEC", 0.05):
                leaver = self.gen()
                first = await leaver.__anext__()                                      # it waits, and the connection says so
                self.assertEqual(first, ": keepalive\n\n")
                limits.admission.release()                                            # the place is given to it ...
                await asyncio.sleep(0.1)                                              # ... and it is ready before the browser has read the keepalive
                await leaver.aclose()                                                 # the browser leaves now
            return limits.admission.running
        self.assertEqual(self.run_capped(go()), 0)
        self.assertEqual(self.runs, 0)                                                # it never started

    def test_a_place_is_given_back_when_the_question_fails_is_stopped_or_ends(self):
        self.setLimits(max_running=1)
        self.script = good_script()

        async def go():
            await collect(self.gen())                                                 # ends normally
            self.state = {}                                                           # nothing to store: still ends
            await collect(self.gen(store=True))
            return limits.admission.running
        self.assertEqual(self.run_capped(go()), 0)

    def test_a_failed_run_gives_the_place_back(self):
        self.setLimits(max_running=1)

        async def boom(question, subdomain_hint, session_id, config, queue, live=None):
            await queue.put(RuntimeError("model unreachable"))
            await queue.put(self.server._STREAM_DONE)

        async def go():
            with mock.patch.object(self.server, "_pump", boom), self.assertLogs("rag.server", level="ERROR"):
                chunks = await collect(self.gen())
            return chunks, limits.admission.running
        chunks, running = self.run_capped(go())
        self.assertTrue([e for e in events_of(chunks) if e.get("error")])
        self.assertEqual(running, 0)

    def test_raising_the_limit_while_questions_wait_lets_them_in_without_a_restart(self):
        self.setLimits(max_running=1)
        self.hang = True

        async def go():
            tasks = [asyncio.ensure_future(collect(self.gen())) for _ in range(4)]
            await asyncio.sleep(0.2)
            before = self.inside
            time.sleep(0.01)
            self.setLimits(max_running=4)
            await asyncio.sleep(0.4)
            after = self.inside
            for t in tasks:
                t.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
            return before, after
        before, after = self.run_capped(go())
        self.assertEqual((before, after), (1, 4))


if __name__ == "__main__":
    unittest.main()
