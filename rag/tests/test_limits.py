"""rag/limits.py: where the four numbers come from (file, environment, default), how a file that changes or breaks is handled, and the queue that
lets a limited number of questions run and the rest wait in order."""
import asyncio
import contextlib
import io
import json
import os
import random
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from rag import limits

ENV_KEYS = ("MAX_RUNNING_QUESTIONS", "MAX_QUEUED_QUESTIONS", "QUEUE_WAIT_SECONDS", "QUESTION_TIMEOUT_SECONDS")


class LimitsTestCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.file = Path(self._tmp.name) / "limits.json"
        env = {k: v for k, v in os.environ.items() if k not in ENV_KEYS}
        for p in (mock.patch.dict(os.environ, env, clear=True), mock.patch.object(limits, "limits_path", lambda: self.file),
                  mock.patch.object(limits, "REFRESH_SECONDS", 0.0), mock.patch.object(limits, "POLL_SECONDS", 0.05)):
            p.start()
            self.addCleanup(p.stop)
        limits.reset()
        self.addCleanup(limits.reset)

    def write(self, data):
        self.file.write_text(data if isinstance(data, str) else json.dumps(data), encoding="utf-8")


class SettingsTest(LimitsTestCase):
    def test_everything_is_off_or_a_roomy_default_when_nothing_is_set(self):
        s = limits.current()
        self.assertEqual((s.max_running, s.max_queue, s.queue_wait, s.question_timeout), (0, 100, 300.0, 0.0))
        self.assertEqual(set(s.sources.values()), {"default"})

    def test_the_environment_is_used_when_there_is_no_file(self):
        with mock.patch.dict(os.environ, {"MAX_RUNNING_QUESTIONS": "50", "MAX_QUEUED_QUESTIONS": "7", "QUEUE_WAIT_SECONDS": "12.5", "QUESTION_TIMEOUT_SECONDS": "600"}):
            s = limits.current()
        self.assertEqual((s.max_running, s.max_queue, s.queue_wait, s.question_timeout), (50, 7, 12.5, 600.0))
        self.assertEqual(set(s.sources.values()), {"env"})

    def test_the_file_beats_the_environment_one_key_at_a_time(self):
        self.write({"max_running": 3})
        with mock.patch.dict(os.environ, {"MAX_RUNNING_QUESTIONS": "50", "QUESTION_TIMEOUT_SECONDS": "600"}):
            s = limits.current()
        self.assertEqual((s.max_running, s.question_timeout), (3, 600.0))
        self.assertEqual((s.sources["max_running"], s.sources["question_timeout_seconds"]), ("file", "env"))

    def test_zero_in_the_file_switches_a_limit_off_even_when_the_environment_sets_it(self):
        self.write({"max_running": 0, "question_timeout_seconds": 0})
        with mock.patch.dict(os.environ, {"MAX_RUNNING_QUESTIONS": "50", "QUESTION_TIMEOUT_SECONDS": "600"}):
            s = limits.current()
        self.assertEqual((s.max_running, s.question_timeout), (0, 0.0))

    def test_a_value_that_cannot_be_used_is_ignored_and_the_next_source_decides(self):
        bad = [True, False, "abc", "", None, -1, 2.5, [3], {"a": 1}, float("nan")]
        for value in bad:
            self.write({"max_running": value})
            with mock.patch.dict(os.environ, {"MAX_RUNNING_QUESTIONS": "9"}):
                self.assertEqual(limits.current().max_running, 9, repr(value))
        for value in ("abc", "-4", "2.5", "inf", "nan", "10s", " "):
            self.file.unlink(missing_ok=True)
            with mock.patch.dict(os.environ, {"MAX_RUNNING_QUESTIONS": value}):
                self.assertEqual(limits.current().max_running, 0, value)

    def test_the_wait_must_be_positive_and_the_queue_may_be_zero(self):
        self.write({"queue_wait_seconds": 0, "max_queue": 0})
        s = limits.current()
        self.assertEqual(s.queue_wait, 300.0)                                    # 0 seconds of waiting makes no sense: the default
        self.assertEqual(s.max_queue, 0)                                         # nobody waits

    def test_numbers_may_come_as_text(self):
        self.write({"max_running": "20", "queue_wait_seconds": " 45 "})
        s = limits.current()
        self.assertEqual((s.max_running, s.queue_wait), (20, 45.0))

    def test_a_changed_file_counts_from_the_next_look_and_a_removed_one_goes_back_to_the_environment(self):
        self.write({"max_running": 3})
        self.assertEqual(limits.current().max_running, 3)
        time.sleep(0.01)
        self.write({"max_running": 8})
        self.assertEqual(limits.current().max_running, 8)
        self.file.unlink()
        with mock.patch.dict(os.environ, {"MAX_RUNNING_QUESTIONS": "5"}):
            self.assertEqual(limits.current().max_running, 5)

    def test_a_file_is_looked_at_again_no_more_often_than_the_refresh_time(self):
        self.write({"max_running": 3})
        with mock.patch.object(limits, "REFRESH_SECONDS", 3600.0):
            limits.reset()
            self.assertEqual(limits.current().max_running, 3)
            time.sleep(0.01)
            self.write({"max_running": 8})
            self.assertEqual(limits.current().max_running, 3)                      # not looked at yet
        self.assertEqual(limits.current().max_running, 8)

    def test_a_broken_file_keeps_the_last_good_values_and_says_so_once(self):
        self.write({"max_running": 4})
        self.assertEqual(limits.current().max_running, 4)
        time.sleep(0.01)
        buf = io.StringIO()
        with contextlib.redirect_stderr(buf):
            self.write("{ this is not json")
            for _ in range(3):
                self.assertEqual(limits.current().max_running, 4)
        self.assertEqual(buf.getvalue().count("[limit] file unreadable"), 1)
        time.sleep(0.01)
        self.write({"max_running": 6})                                           # fixed: used again at once
        self.assertEqual(limits.current().max_running, 6)

    def test_a_file_that_is_not_an_object_is_treated_like_a_broken_one(self):
        self.write({"max_running": 4})
        limits.current()
        time.sleep(0.01)
        with contextlib.redirect_stderr(io.StringIO()):
            self.write([1, 2, 3])
            self.assertEqual(limits.current().max_running, 4)

    def test_the_log_line_for_a_broken_file_does_not_hold_what_was_in_it(self):
        buf = io.StringIO()
        with contextlib.redirect_stderr(buf):
            self.write("{ secret-looking-text")
            limits.current()
        self.assertNotIn("secret-looking-text", buf.getvalue())

    def test_the_question_time_limit_still_reads_the_old_variable(self):
        for value, expected in ((None, 0.0), ("", 0.0), ("0", 0.0), ("-5", 0.0), ("abc", 0.0), ("600", 600.0), (" 0.3 ", 0.3)):
            env = {} if value is None else {"QUESTION_TIMEOUT_SECONDS": value}
            with mock.patch.dict(os.environ, env):
                self.assertEqual(limits.question_timeout(), expected, value)


class AdmissionTest(LimitsTestCase):
    def run_async(self, coro):
        async def capped():                                  # a broken queue fails the test after 15 s instead of hanging it
            return await asyncio.wait_for(coro, timeout=15)
        return asyncio.run(capped())

    def test_with_no_limit_everyone_goes_straight_in_and_is_counted(self):
        async def go():
            waits = [await limits.admission.acquire() for _ in range(300)]
            return waits, limits.admission.running
        waits, running = self.run_async(go())
        self.assertEqual(set(waits), {0.0})
        self.assertEqual(running, 300)

    def test_the_questions_over_the_limit_wait_and_go_in_the_order_they_came(self):
        self.write({"max_running": 2})
        order = []

        async def one(name, hold):
            await limits.admission.acquire()
            order.append(("in", name))
            await asyncio.sleep(hold)
            limits.admission.release()
            order.append(("out", name))

        async def go():
            tasks = []
            for name in "abcde":
                tasks.append(asyncio.ensure_future(one(name, 0.15)))
                await asyncio.sleep(0.01)
            await asyncio.gather(*tasks)
        self.run_async(go())
        ins = [n for kind, n in order if kind == "in"]
        self.assertEqual(ins, list("abcde"))
        self.assertEqual(limits.admission.running, 0)
        # never more than two inside at once
        inside = peak = 0
        for kind, _ in order:
            inside += 1 if kind == "in" else -1
            peak = max(peak, inside)
        self.assertEqual(peak, 2)

    def test_a_finished_question_lets_the_next_one_in_at_once_not_at_the_next_look(self):
        self.write({"max_running": 1})

        async def go():
            await limits.admission.acquire()
            waiter = asyncio.ensure_future(limits.admission.acquire())
            await asyncio.sleep(0.05)
            started = time.monotonic()
            limits.admission.release()
            await asyncio.wait_for(waiter, timeout=5)
            return time.monotonic() - started
        with mock.patch.object(limits, "POLL_SECONDS", 30.0):                        # nothing but the release can wake it in time
            self.assertLess(self.run_async(go()), 1.0)

    def test_a_question_that_waited_is_told_how_long(self):
        self.write({"max_running": 1})

        async def go():
            await limits.admission.acquire()
            task = asyncio.ensure_future(limits.admission.acquire())
            await asyncio.sleep(0.2)
            limits.admission.release()
            return await task
        self.assertGreaterEqual(self.run_async(go()), 0.15)

    def test_a_full_queue_says_busy_at_once(self):
        self.write({"max_running": 1, "max_queue": 1})

        async def go():
            await limits.admission.acquire()
            waiting = asyncio.ensure_future(limits.admission.acquire())
            await asyncio.sleep(0.05)
            started = time.monotonic()
            with self.assertRaises(limits.Busy) as ctx:
                await limits.admission.acquire()
            took = time.monotonic() - started
            waiting.cancel()
            await asyncio.gather(waiting, return_exceptions=True)
            return ctx.exception.reason, took, limits.admission.running, len(limits.admission.waiters)
        reason, took, running, waiters = self.run_async(go())
        self.assertEqual(reason, "queue_full")
        self.assertLess(took, 0.2)
        self.assertEqual((running, waiters), (1, 0))

    def test_with_a_queue_of_zero_nobody_waits(self):
        self.write({"max_running": 1, "max_queue": 0})

        async def go():
            await limits.admission.acquire()
            with self.assertRaises(limits.Busy):
                await limits.admission.acquire()
        self.run_async(go())

    def test_a_question_that_waits_too_long_gets_busy_and_leaves_no_trace(self):
        self.write({"max_running": 1, "queue_wait_seconds": 0.3})

        async def go():
            await limits.admission.acquire()
            started = time.monotonic()
            with self.assertRaises(limits.Busy) as ctx:
                await limits.admission.acquire()
            return ctx.exception.reason, time.monotonic() - started, len(limits.admission.waiters), limits.admission.running
        reason, took, waiters, running = self.run_async(go())
        self.assertEqual(reason, "wait")
        self.assertTrue(0.25 < took < 1.0, took)
        self.assertEqual((waiters, running), (0, 1))

    def test_when_the_whole_question_time_is_shorter_than_the_wait_it_is_a_timeout_not_busy(self):
        self.write({"max_running": 1, "queue_wait_seconds": 30})

        async def go():
            await limits.admission.acquire()
            with self.assertRaises(limits.QuestionTimedOut):
                await limits.admission.acquire(deadline=time.monotonic() + 0.2)
        self.run_async(go())

    def test_raising_the_limit_lets_the_waiting_in_without_anyone_finishing(self):
        self.write({"max_running": 1})

        async def go():
            await limits.admission.acquire()
            tasks = [asyncio.ensure_future(limits.admission.acquire()) for _ in range(3)]
            await asyncio.sleep(0.15)
            still_waiting = sum(1 for t in tasks if not t.done())
            time.sleep(0.01)
            self.write({"max_running": 10})
            waits = await asyncio.wait_for(asyncio.gather(*tasks), timeout=2)
            return still_waiting, waits, limits.admission.running
        still_waiting, waits, running = self.run_async(go())
        self.assertEqual(still_waiting, 3)
        self.assertEqual(running, 4)

    def test_lowering_the_limit_stops_nobody_who_runs_and_new_ones_wait_until_the_number_is_under_it(self):
        self.write({"max_running": 5})

        async def go():
            for _ in range(4):
                await limits.admission.acquire()
            time.sleep(0.01)
            self.write({"max_running": 2})
            newcomer = asyncio.ensure_future(limits.admission.acquire())
            await asyncio.sleep(0.15)
            states = [newcomer.done()]
            limits.admission.release()                       # 3 running: still over the new limit
            await asyncio.sleep(0.15)
            states.append(newcomer.done())
            limits.admission.release()                       # 2 running: not under it yet
            await asyncio.sleep(0.15)
            states.append(newcomer.done())
            limits.admission.release()                       # 1 running: room
            await asyncio.wait_for(newcomer, timeout=2)
            return states, limits.admission.running
        states, running = self.run_async(go())
        self.assertEqual(states, [False, False, False])
        self.assertEqual(running, 2)

    def test_a_browser_that_leaves_while_waiting_gives_up_its_turn_without_costing_a_place(self):
        self.write({"max_running": 1})

        async def go():
            await limits.admission.acquire()
            leaver = asyncio.ensure_future(limits.admission.acquire())
            stayer = asyncio.ensure_future(limits.admission.acquire())
            await asyncio.sleep(0.05)
            leaver.cancel()
            await asyncio.gather(leaver, return_exceptions=True)
            limits.admission.release()
            await asyncio.wait_for(stayer, timeout=2)
            return limits.admission.running, len(limits.admission.waiters)
        self.assertEqual(self.run_async(go()), (1, 0))

    def test_a_place_granted_at_the_moment_the_browser_leaves_is_given_back(self):
        self.write({"max_running": 1})

        async def go():
            await limits.admission.acquire()
            task = asyncio.ensure_future(limits.admission.acquire())
            await asyncio.sleep(0.05)
            limits.admission.release()                       # grants the place to `task` ...
            task.cancel()                                    # ... and the browser leaves before `task` ran again
            await asyncio.gather(task, return_exceptions=True)
            return limits.admission.running
        self.assertEqual(self.run_async(go()), 0)

    def test_a_crowd_never_runs_more_than_the_limit_and_the_count_ends_at_zero(self):
        self.write({"max_running": 4, "max_queue": 1000, "queue_wait_seconds": 60})
        rnd = random.Random(7)
        state = {"inside": 0, "peak": 0, "done": 0}

        async def one(i):
            await asyncio.sleep(rnd.random() * 0.1)
            try:
                await limits.admission.acquire()
            except limits.Busy:
                return
            state["inside"] += 1
            state["peak"] = max(state["peak"], state["inside"])
            await asyncio.sleep(rnd.random() * 0.03)
            state["inside"] -= 1
            state["done"] += 1
            limits.admission.release()

        async def go():
            await asyncio.gather(*(one(i) for i in range(200)))
        self.run_async(go())
        self.assertLessEqual(state["peak"], 4)
        self.assertEqual(state["done"], 200)
        self.assertEqual((limits.admission.running, len(limits.admission.waiters)), (0, 0))


class ScriptTest(LimitsTestCase):
    """scripts/limits.py, the command behind `make limits`."""

    def setUp(self):
        super().setUp()
        import importlib.util
        spec = importlib.util.spec_from_file_location("limits_script", Path(__file__).resolve().parent.parent.parent / "scripts" / "limits.py")
        self.script = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.script)

    def run_script(self, *argv):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = self.script.main(list(argv))
        return code, out.getvalue(), err.getvalue()

    def test_show_names_each_number_and_where_it_comes_from(self):
        with mock.patch.dict(os.environ, {"QUEUE_WAIT_SECONDS": "45"}):
            self.write({"max_running": 50})
            code, out, _ = self.run_script("show")
        self.assertEqual(code, 0)
        self.assertRegex(out, r"max_running\s+50\s+from file")
        self.assertRegex(out, r"queue_wait_seconds\s+45\s+from env")
        self.assertRegex(out, r"max_queue\s+100\s+from default")
        self.assertIn("exists", out)

    def test_set_writes_the_numbers_given_keeps_the_others_and_shows_the_result(self):
        self.write({"max_queue": 7, "question_timeout_seconds": 600})
        code, out, _ = self.run_script("set", "--max-running", "50", "--queue-wait", "120")
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(self.file.read_text(encoding="utf-8")), {"max_queue": 7, "question_timeout_seconds": 600, "max_running": 50, "queue_wait_seconds": 120.0})
        self.assertRegex(out, r"max_running\s+50\s+from file")

    def test_a_number_set_counts_for_the_server_at_once(self):
        self.run_script("set", "--max-running", "3")
        self.assertEqual(limits.current().max_running, 3)

    def test_zero_is_a_value_for_a_limit_that_can_be_switched_off(self):
        code, _, _ = self.run_script("set", "--max-running", "0", "--timeout", "0")
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(self.file.read_text(encoding="utf-8")), {"max_running": 0, "question_timeout_seconds": 0.0})

    def test_a_value_that_cannot_be_used_changes_nothing(self):
        self.write({"max_running": 4})
        before = self.file.read_text(encoding="utf-8")
        for bad in (("--max-running", "abc"), ("--max-running", "2.5"), ("--max-running", "-1"), ("--queue-wait", "0"), ("--timeout", "-3"), ("--max-queue", "x")):
            code, _, err = self.run_script("set", "--max-running", "9", *bad)
            self.assertEqual(code, 2, bad)
            self.assertIn("nothing was changed", err)
            self.assertEqual(self.file.read_text(encoding="utf-8"), before, bad)

    def test_a_time_limit_under_a_minute_is_warned_about_where_the_numbers_are_shown(self):
        for seconds in ("5", "30", "59.9"):
            self.write({"question_timeout_seconds": float(seconds)})
            code, out, _ = self.run_script("show")
            self.assertEqual(code, 0)
            self.assertIn("WARNING: question_timeout_seconds", out, seconds)
            self.assertIn("make limits TIMEOUT=600", out)

    def test_setting_a_short_time_limit_shows_the_warning_straight_away(self):
        _, out, _ = self.run_script("set", "--timeout", "5")
        self.assertIn("WARNING: question_timeout_seconds is 5", out)

    def test_no_warning_for_a_usual_time_or_for_no_limit_at_all(self):
        for value in (60, 600, 0):
            self.write({"question_timeout_seconds": value})
            _, out, _ = self.run_script("show")
            self.assertNotIn("WARNING", out, value)
        self.file.unlink()
        self.assertNotIn("WARNING", self.run_script("show")[1])

    def test_the_warning_also_covers_a_short_time_that_comes_from_the_environment(self):
        with mock.patch.dict(os.environ, {"QUESTION_TIMEOUT_SECONDS": "10"}):
            _, out, _ = self.run_script("show")
        self.assertIn("WARNING", out)

    def test_set_without_a_number_says_so(self):
        code, _, err = self.run_script("set")
        self.assertEqual(code, 2)
        self.assertIn("nothing to set", err)
        self.assertFalse(self.file.exists())

    def test_clear_deletes_the_file_and_the_environment_decides_again(self):
        self.write({"max_running": 4})
        code, out, _ = self.run_script("clear")
        self.assertEqual(code, 0)
        self.assertFalse(self.file.exists())
        self.assertEqual(self.run_script("clear")[1], "there was no file\n")
        self.assertEqual(limits.current().max_running, 0)

    def test_a_broken_file_is_replaced_by_what_is_set_and_it_says_so(self):
        self.write("{ not json")
        code, _, err = self.run_script("set", "--max-running", "5")
        self.assertEqual(code, 0)
        self.assertIn("could not be read", err)
        self.assertEqual(json.loads(self.file.read_text(encoding="utf-8")), {"max_running": 5})

    def test_no_half_written_file_or_leftover_is_left_in_the_folder(self):
        self.run_script("set", "--max-running", "5")
        self.run_script("set", "--timeout", "600")
        self.assertEqual(sorted(p.name for p in self.file.parent.iterdir()), ["limits.json"])


if __name__ == "__main__":
    unittest.main()
