"""GET /ask with the answer cache: what is played back, what is kept, what is not, and that a follow-up still understands a cached answer. The graph is replaced
by a script that puts events on the queue the way the real one does, so no model and no site is used."""
import asyncio
import json
import os
import tempfile
import unittest
from types import SimpleNamespace
from unittest import mock

from langchain_core.messages import AIMessage, HumanMessage

os.environ.setdefault("LANGFUSE_TRACING_ENABLED", "false")

from rag import answer_cache  # noqa: E402

QUESTION = "選課上限幾學分"


def good_script(text="答案：25 學分"):
    return [{"type": "meta", "live": True, "live_available": True, "snapshot_date": "2026-08-19"},
            {"type": "status", "text": "判斷問題類型：一般資訊"},
            {"type": "step", "kind": "row", "state": "live_same", "title": "教務處"},
            *[{"data": ch} for ch in text],
            {"type": "sources", "live": True, "groups": [{"items": [{"state": "live_same"}]}]}]


class FakeGraph:
    """Keeps a state per thread, like the checkpointer. `run` is what the next real run would leave behind."""

    def __init__(self):
        self.threads: dict[str, dict] = {}
        self.updates: list[tuple] = []

    async def aget_state(self, config):
        return SimpleNamespace(values=self.threads.get(config["configurable"]["thread_id"], {}))

    async def aupdate_state(self, config, values, as_node=None):
        self.updates.append((config["configurable"]["thread_id"], values, as_node))
        self.threads[config["configurable"]["thread_id"]] = dict(values)


class ServerCacheTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import server
        from fastapi.testclient import TestClient
        cls.server = server
        cls.client = TestClient(server.app)

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        env = {k: v for k, v in os.environ.items() if not k.startswith("ANSWER_CACHE")}
        env.update(ANSWER_CACHE_DIR=self._tmp.name, ANSWER_CACHE_SEMANTIC="off", ANSWER_CACHE_VARIANTS="1", ANSWER_CACHE_FIRST_SECONDS="0", ANSWER_CACHE_TOTAL_SECONDS="0")   # no waiting unless a test asks
        patch = mock.patch.dict(os.environ, env, clear=True)
        patch.start()
        self.addCleanup(patch.stop)
        self.graph = FakeGraph()
        self.runs = 0
        self.script = good_script()
        self.state = {"answer": "答案：25 學分", "query_type": "knowledge", "messages": [HumanMessage(content="頁面內容")]}
        self.raises = None

        async def fake_pump(question, subdomain_hint, session_id, config, queue, live=None):
            self.runs += 1
            for ev in self.script:
                await queue.put(ev)
            if self.raises:
                await queue.put(self.raises)
            self.graph.threads[config["configurable"]["thread_id"]] = dict(self.state, query=question)
            await queue.put(self.server._STREAM_DONE)

        for p in (mock.patch.object(self.server, "_graph", self.graph), mock.patch.object(self.server, "_pump", fake_pump),
                  mock.patch.object(self.server, "_cache_context", lambda: {"model": "m", "protocol": "ollama", "prompts": "p", "lang": False, "snapshot": "s"})):
            p.start()
            self.addCleanup(p.stop)

    def ask(self, question=QUESTION, **params):
        with self.client.stream("GET", "/ask", params={"question": question, "live": "on", **params}) as r:
            header = r.headers.get("x-answer-cache")
            events = [json.loads(line[6:]) for line in r.iter_lines() if line.startswith("data: ")]
        return header, events

    def test_the_first_time_is_answered_for_real_and_the_second_is_played_back_the_same(self):
        h1, first = self.ask()
        h2, second = self.ask()
        self.assertEqual((h1, h2), ("miss", "hit"))
        self.assertEqual(self.runs, 1)                                            # the graph ran only once
        self.assertEqual(answer_cache.merge_tokens(first), answer_cache.merge_tokens(second))
        self.assertEqual(second[-1], {"data": "SPECIAL_END_TOKEN"})
        self.assertEqual({e.get("type") for e in second} - {None}, {"meta", "status", "step", "sources"})   # the progress, sources and status come back too

    def test_a_played_back_answer_takes_about_as_long_as_the_settings_say(self):
        text = "答" * 700
        self.script, self.state["answer"] = good_script(text), text
        self.ask()
        slept: list[float] = []

        async def fake_sleep(seconds):
            slept.append(seconds)

        with mock.patch.dict(os.environ, {"ANSWER_CACHE_FIRST_SECONDS": "3", "ANSWER_CACHE_TOTAL_SECONDS": "10"}), \
                mock.patch.object(self.server.asyncio, "sleep", fake_sleep):
            header, events = self.ask()
        self.assertEqual(header, "hit")
        self.assertGreater(len(slept), 20)                                      # it waits between pieces, it does not arrive all at once
        self.assertTrue(9.0 <= sum(slept) <= 10.3, sum(slept))                  # and is done after about ten seconds
        self.assertEqual("".join(e["data"] for e in events if "data" in e and e["data"] != "SPECIAL_END_TOKEN"), text)

    def test_with_the_waiting_off_nothing_sleeps(self):
        self.ask()
        slept: list[float] = []

        async def fake_sleep(seconds):
            slept.append(seconds)

        with mock.patch.object(self.server.asyncio, "sleep", fake_sleep):
            self.ask()
        self.assertEqual(sum(slept), 0)

    # ---- similar questions: the model is asked, here replaced by a function that records what it was asked -------------------------------

    OTHER = "一學期最多可以修幾學分"

    def judge(self, reply="1", delay=0.0):
        """Patch the model call; returns the list of the calls it received."""
        calls = []

        def fake_chat(messages, max_tokens=None):
            calls.append(messages)
            if delay:
                import time as _t
                _t.sleep(delay)
            if isinstance(reply, Exception):
                raise reply
            return reply

        p = mock.patch("rag.llm_client.simple_chat", fake_chat)
        p.start()
        self.addCleanup(p.stop)
        return calls

    def similar_on(self, **extra):
        p = mock.patch.dict(os.environ, {"ANSWER_CACHE_SEMANTIC": "on", **extra})
        p.start()
        self.addCleanup(p.stop)

    def test_a_question_the_model_calls_the_same_is_answered_from_the_stored_one(self):
        self.similar_on()
        calls = self.judge("1")
        h1, first = self.ask()
        h2, second = self.ask(self.OTHER)
        self.assertEqual((h1, h2), ("miss", "similar"))
        self.assertEqual(self.runs, 1)                                             # the second was not answered for real
        self.assertEqual(answer_cache.merge_tokens(first), answer_cache.merge_tokens(second))
        self.assertEqual(len(calls), 1)
        text = calls[0][-1]["content"]
        self.assertIn(self.OTHER, text)                                            # the new question and the stored one were both shown to the model
        self.assertIn(QUESTION, text)

    def test_the_number_the_model_gives_picks_that_stored_question_out_of_several(self):
        self.similar_on()
        calls = self.judge("0")
        for question, text in ((QUESTION, "答案甲"), ("如何辦理休學", "答案乙")):          # the newer one is listed first
            self.script, self.state["answer"] = good_script(text), text
            self.ask(question)
        for reply, expected in (("1", "答案乙"), ("2", "答案甲")):
            self.judge(reply)
            header, events = self.ask("換個說法的新問題" + reply)
            self.assertEqual(header, "similar")
            self.assertEqual("".join(e["data"] for e in events if "data" in e and e["data"] != "SPECIAL_END_TOKEN"), expected)
        listing = self.judge("0")
        self.ask("又一個新問題")
        self.assertTrue(listing[0][-1]["content"].index("如何辦理休學") < listing[0][-1]["content"].index(QUESTION))
        del calls

    def test_when_the_model_says_none_the_question_is_answered_for_real_and_kept_for_later(self):
        self.similar_on()
        self.judge("0")
        self.assertEqual([self.ask()[0], self.ask(self.OTHER)[0]], ["miss", "miss"])
        self.assertEqual(self.runs, 2)
        self.assertEqual(answer_cache.stats()["with_text"], 2)                     # both are now candidates for a third wording

    def test_a_reply_that_is_not_one_clean_number_in_range_is_not_a_match(self):
        self.similar_on()
        self.ask()
        for reply in ("1 因為意思相同", "是第1個", "5", "-1", "", "一", "1,2"):
            with self.subTest(reply=reply):
                self.judge(reply)
                header, _ = self.ask(self.OTHER + "？" * 0 + f"（{reply}）")
                self.assertEqual(header, "miss")

    def test_a_model_that_fails_or_is_too_slow_never_hurts_the_question(self):
        self.similar_on(ANSWER_CACHE_SEMANTIC_TIMEOUT="0.05")
        self.ask()
        self.judge(RuntimeError("model down"))
        self.assertEqual(self.ask(self.OTHER)[0], "miss")
        self.judge("1", delay=0.6)
        header, events = self.ask(self.OTHER + "呢")
        self.assertEqual(header, "miss")                                            # too slow counts as not the same
        self.assertEqual(events[-1], {"data": "SPECIAL_END_TOKEN"})

    def test_with_nothing_stored_to_compare_with_the_model_is_not_called(self):
        self.similar_on()
        calls = self.judge("1")
        self.assertEqual(self.ask()[0], "miss")
        self.assertEqual(calls, [])

    def test_with_the_setting_off_nothing_is_compared_and_no_question_text_is_kept(self):
        calls = self.judge("1")                                                     # the default of this test class is off
        self.ask()
        self.assertEqual(self.ask(self.OTHER)[0], "miss")
        self.assertEqual(calls, [])
        self.assertEqual(answer_cache.stats()["with_text"], 0)

    def test_only_questions_of_the_same_kind_are_compared(self):
        self.similar_on()
        calls = self.judge("1")
        self.ask()                                                                   # live on
        self.assertEqual(self.ask(self.OTHER, live="off")[0], "miss")               # another live switch: another kind
        self.assertEqual(self.ask(self.OTHER + "？", subdomain="osa")[0], "miss")   # another site hint
        self.assertEqual(calls, [])

    WORDINGS = ["選課上限幾學分", "一學期最多可以修幾學分", "選課最多幾學分", "學期修課學分上限"]

    def test_differently_worded_asks_fill_one_set_and_the_next_one_is_played_back(self):
        self.similar_on(ANSWER_CACHE_VARIANTS="3")
        calls = self.judge("1")
        headers = [self.ask(w)[0] for w in self.WORDINGS[:3]]
        self.assertEqual(headers, ["miss", "miss", "miss"])                         # three real answers, the second and third added to the first's set
        self.assertEqual(self.runs, 3)
        self.assertEqual(len(calls), 2)                                             # the first had nothing to be compared with
        stats = answer_cache.stats()
        self.assertEqual((stats["questions"], stats["answers"], stats["with_text"]), (1, 3, 3))
        self.assertEqual(self.ask(self.WORDINGS[3])[0], "similar")                  # now the set is complete
        self.assertEqual(self.runs, 3)

    def test_the_same_wording_again_joins_its_own_set_without_asking_the_model(self):
        self.similar_on(ANSWER_CACHE_VARIANTS="3")
        calls = self.judge("1")
        self.assertEqual([self.ask()[0] for _ in range(3)], ["miss", "miss", "miss"])
        self.assertEqual(calls, [])
        self.assertEqual(self.ask()[0], "hit")

    def test_a_wording_that_already_has_answers_stays_in_its_own_set_even_if_another_set_exists(self):
        self.similar_on(ANSWER_CACHE_VARIANTS="3")
        self.judge("0")
        self.ask("如何辦理休學")                                                        # another set exists
        self.ask(self.WORDINGS[0])
        calls = self.judge("1")                                                       # a model that would now move this wording into the other set
        self.assertEqual(self.ask(self.WORDINGS[0])[0], "miss")
        self.assertEqual(calls, [])                                                    # but it is not asked: this wording has a set already
        stats = answer_cache.stats()
        self.assertEqual((stats["questions"], stats["answers"]), (2, 3))

    def test_a_wording_the_model_calls_different_starts_a_set_of_its_own(self):
        self.similar_on(ANSWER_CACHE_VARIANTS="3")
        self.judge("0")
        self.ask(self.WORDINGS[0])
        self.ask(self.WORDINGS[1])
        self.assertEqual(answer_cache.stats()["questions"], 2)

    def test_an_answer_added_to_another_set_still_belongs_to_its_own_wording_for_clearing(self):
        self.similar_on(ANSWER_CACHE_VARIANTS="3")
        self.judge("1")
        self.ask(self.WORDINGS[0])
        self.ask(self.WORDINGS[1])
        self.assertEqual(answer_cache.clear(self.WORDINGS[1]), 1)                   # clearing one wording removes the answer made for it, not the set
        self.assertEqual(answer_cache.stats()["answers"], 1)

    def test_nocache_never_asks_the_model(self):
        self.similar_on()
        calls = self.judge("1")
        self.ask()
        self.assertEqual(self.ask(self.OTHER, nocache="1")[0], "bypass")
        self.assertEqual(calls, [])

    def test_a_follow_up_after_a_similar_answer_knows_the_new_question(self):
        self.similar_on()
        self.judge("1")
        self.ask()
        self.ask(self.OTHER, session_id="s9")
        thread, values, as_node = self.graph.updates[-1]
        self.assertEqual(thread, "s9")
        self.assertEqual(values["query"], self.OTHER)
        self.assertEqual(as_node, "self_eval_node")
        self.assertEqual(self.ask("那暑修呢", session_id="s9")[0], "skip")

    def replayed(self, hit, elapsed, first="3", total="10"):
        """Play `hit` back as if the request had reached the server `elapsed` seconds ago. Returns (all the seconds slept, the seconds slept before the first
        character of the answer)."""
        import time as _time
        slept: list[float] = []
        first_char: list[float] = []

        async def fake_sleep(seconds):
            slept.append(seconds)

        async def run():
            async for chunk in self.server._replay(hit, _time.monotonic() - elapsed):
                ev = json.loads(chunk[6:])
                if "data" in ev and ev["data"] != "SPECIAL_END_TOKEN" and not first_char:
                    first_char.append(sum(slept))

        with mock.patch.dict(os.environ, {"ANSWER_CACHE_FIRST_SECONDS": first, "ANSWER_CACHE_TOTAL_SECONDS": total}), \
                mock.patch.object(self.server.asyncio, "sleep", fake_sleep):
            asyncio.run(run())
        return sum(slept), first_char[0]

    def stored_long_answer(self):
        text = "答" * 700                                                             # a short answer is not stretched, so a long one is used
        self.script, self.state["answer"] = good_script(text), text
        self.ask()
        return answer_cache.lookup(answer_cache.make_key(QUESTION, live=True, subdomain=None, context=self.server._cache_context())[0])

    def test_the_time_since_the_request_began_is_taken_off_the_playback(self):
        self.similar_on()
        hit = self.stored_long_answer()
        total, first = self.replayed(hit, 0.0)
        self.assertTrue(9.0 <= total <= 10.3, total)                                 # nothing passed yet: the whole set time
        self.assertTrue(2.5 <= first <= 3.05, first)
        total, first = self.replayed(hit, 1.5)
        self.assertTrue(7.9 <= total <= 8.8, total)                                  # a second and a half already waited: that much less to wait
        self.assertTrue(1.0 <= first <= 1.55, first)                                 # first character still by 3 s counted from the request
        total, first = self.replayed(hit, 4.0)
        self.assertTrue(5.5 <= total <= 6.3, total)                                  # ten seconds less the four already waited
        self.assertTrue(0.4 <= first <= 0.55, first)                                 # but never sooner than half a second after the playback begins
        total, first = self.replayed(hit, 50.0)
        self.assertLess(total, 1.5)                                                  # never negative, never stuck
        self.assertTrue(0.4 <= first <= 0.55, first)

    def test_with_the_waiting_set_to_zero_the_time_since_the_request_changes_nothing(self):
        self.similar_on()
        hit = self.stored_long_answer()
        self.assertEqual(self.replayed(hit, 5.0, first="0", total="0")[0], 0)

    def test_a_slow_start_of_the_request_is_taken_off_what_is_waited_during_the_playback(self):
        import time as _time
        self.stored_long_answer()

        async def quick_restore(session_id, question, answer):
            return None

        async def slow_restore(session_id, question, answer):
            _time.sleep(0.8)                                                        # the server is busy before the playback begins

        def waited(restore):
            slept: list[float] = []

            async def fake_sleep(seconds):
                slept.append(seconds)

            with mock.patch.dict(os.environ, {"ANSWER_CACHE_FIRST_SECONDS": "2", "ANSWER_CACHE_TOTAL_SECONDS": "5"}), \
                    mock.patch.object(self.server, "_restore_session", restore), mock.patch.object(self.server.asyncio, "sleep", fake_sleep):
                header, _ = self.ask(session_id="s1")
            self.assertEqual(header, "hit")
            return sum(slept)

        fast, slow = waited(quick_restore), waited(slow_restore)
        self.assertTrue(4.5 <= fast <= 5.3, fast)
        self.assertLess(fast - slow, 1.0)
        self.assertGreater(fast - slow, 0.5)                                         # the 0.8 s spent before the playback began is not waited again

    def test_the_log_lines_of_a_similar_question_name_no_question(self):
        import contextlib
        import io
        self.similar_on()
        self.judge("1")
        self.ask()
        buf = io.StringIO()
        with contextlib.redirect_stderr(buf):
            self.ask(self.OTHER)
        out = buf.getvalue()
        self.assertIn("[cache] judge", out)
        self.assertIn("[cache] similar", out)
        self.assertNotIn(self.OTHER, out)
        self.assertNotIn(QUESTION, out)

    def test_the_text_still_arrives_in_pieces(self):
        self.ask()
        _, second = self.ask()
        pieces = [e for e in second if "data" in e and e["data"] != "SPECIAL_END_TOKEN"]
        self.assertGreaterEqual(len(pieces), 1)
        self.assertEqual("".join(e["data"] for e in pieces), "答案：25 學分")

    def test_the_default_is_three_real_answers_before_the_fourth_comes_from_the_cache(self):
        with mock.patch.dict(os.environ, {"ANSWER_CACHE_VARIANTS": "3"}):
            headers = [self.ask()[0] for _ in range(5)]
        self.assertEqual(headers, ["miss", "miss", "miss", "hit", "hit"])
        self.assertEqual(self.runs, 3)

    def test_a_different_wording_or_live_switch_is_a_different_question(self):
        self.ask()
        self.assertEqual(self.ask("選課上限幾學分？")[0], "hit")
        self.assertEqual(self.ask("選課最多可以修幾學分")[0], "miss")
        self.assertEqual(self.ask(live="off")[0], "miss")

    def test_a_question_about_recent_news_is_never_kept(self):
        self.state["query_type"] = "recent"
        self.assertEqual([self.ask()[0], self.ask()[0]], ["miss", "miss"])
        self.assertEqual(self.runs, 2)

    def test_a_compound_question_that_holds_a_recent_list_is_never_kept(self):
        from rag.capabilities.recent.message import HEADER
        self.state["messages"] = [HumanMessage(content=HEADER + " 一則公告")]
        self.assertEqual([self.ask()[0], self.ask()[0]], ["miss", "miss"])

    def test_an_error_is_not_kept(self):
        self.script = good_script()
        self.raises = RuntimeError("boom")
        with self.assertLogs("rag.server", level="ERROR"):
            h, events = self.ask()
        self.assertTrue(any("error" in e for e in events))
        self.raises = None
        self.assertEqual(self.ask()[0], "miss")

    def test_an_empty_answer_is_not_kept(self):
        self.state["answer"] = ""
        self.ask()
        self.assertEqual(self.ask()[0], "miss")

    def test_an_answer_with_a_page_that_could_not_be_read_is_not_kept(self):
        self.script = good_script() + [{"type": "step", "kind": "row", "state": "snapshot_fallback"}]
        self.ask()
        self.script = good_script()
        self.assertEqual(self.ask()[0], "miss")                                  # nothing was stored by the poor run, so this one is real too

    def run_with_poor_row(self, state, allow):
        """One real run whose progress list holds a page of this state, then the same question again. Returns the second header and its events."""
        self.script = good_script() + [{"type": "step", "kind": "row", "state": state, "title": "事務組駐警班 人員頁"}]
        with mock.patch.dict(os.environ, {"ANSWER_CACHE_ALLOW_FALLBACK": "on"} if allow else {}):
            self.ask()
            return self.ask()

    def test_with_the_fallback_allowed_a_page_read_from_the_snapshot_is_kept_and_played_back_saying_so(self):
        header, events = self.run_with_poor_row("snapshot_fallback", allow=True)
        self.assertEqual(header, "hit")
        self.assertEqual(self.runs, 1)                                            # the second time came from the cache
        rows = [e for e in events if e.get("type") == "step" and e.get("kind") == "row"]
        self.assertIn("snapshot_fallback", [r.get("state") for r in rows])         # the played back progress list still says the page was read from the snapshot
        self.assertEqual(events[-1], {"data": "SPECIAL_END_TOKEN"})

    def test_without_the_setting_the_same_answer_is_not_kept(self):
        header, _ = self.run_with_poor_row("snapshot_fallback", allow=False)
        self.assertEqual(header, "miss")
        self.assertEqual(self.runs, 2)

    def test_with_the_fallback_allowed_a_page_that_could_not_be_read_at_all_is_still_not_kept(self):
        for state in ("failed", "live_incomplete"):
            with self.subTest(state=state):
                self.runs = 0
                answer_cache.clear()
                header, _ = self.run_with_poor_row(state, allow=True)
                self.assertEqual(header, "miss")
                self.assertEqual(self.runs, 2)

    def test_the_log_line_says_when_a_kept_answer_used_the_snapshot_and_never_names_the_question(self):
        import io
        import contextlib
        buf = io.StringIO()
        self.script = good_script() + [{"type": "step", "kind": "row", "state": "snapshot_fallback"}]
        with mock.patch.dict(os.environ, {"ANSWER_CACHE_ALLOW_FALLBACK": "on"}), contextlib.redirect_stderr(buf):
            self.ask()
        self.assertIn("[cache] store outcome=stored fallback=yes", buf.getvalue())
        self.assertNotIn(QUESTION, buf.getvalue())
        buf2 = io.StringIO()
        self.script = good_script()
        answer_cache.clear()
        with mock.patch.dict(os.environ, {"ANSWER_CACHE_ALLOW_FALLBACK": "on"}), contextlib.redirect_stderr(buf2):
            self.ask()
        self.assertIn("[cache] store outcome=stored", buf2.getvalue())
        self.assertNotIn("fallback=", buf2.getvalue())

    def test_a_follow_up_in_the_same_conversation_is_not_cached(self):
        self.assertEqual(self.ask(session_id="s1")[0], "miss")
        self.assertEqual(self.ask("那暑修呢", session_id="s1")[0], "skip")       # the thread already holds a turn
        self.assertEqual(self.ask("那暑修呢", session_id="s1")[0], "skip")

    def test_a_cached_answer_leaves_the_conversation_as_a_real_one_would_so_a_follow_up_understands(self):
        self.ask(session_id="a")                                                  # stored
        header, _ = self.ask(session_id="b")                                      # a new conversation gets it from the cache
        self.assertEqual(header, "hit")
        thread, values, as_node = self.graph.updates[-1]
        self.assertEqual((thread, as_node), ("b", "self_eval_node"))
        self.assertEqual(values["query"], QUESTION)
        self.assertEqual(values["answer"], "答案：25 學分")
        self.assertEqual([(type(m), m.content) for m in values["messages"]], [(HumanMessage, QUESTION), (AIMessage, "答案：25 學分")])
        self.assertEqual(self.ask("那暑修呢", session_id="b")[0], "skip")

    def test_a_question_without_a_conversation_touches_no_conversation(self):
        self.ask()
        self.ask()
        self.assertEqual(self.graph.updates, [])

    def test_nocache_answers_for_real_and_refreshes_what_is_kept(self):
        self.ask()
        self.script = good_script("新的答案")
        self.state["answer"] = "新的答案"
        header, events = self.ask(nocache="1")
        self.assertEqual(header, "bypass")
        self.assertEqual(self.runs, 2)
        header, again = self.ask()
        self.assertEqual(header, "hit")
        self.assertIn("新的答案", "".join(e["data"] for e in again if "data" in e))        # the refreshed one replaced the old

    def test_off_means_no_header_value_other_than_off_and_no_file(self):
        with mock.patch.dict(os.environ, {"ANSWER_CACHE": "off"}):
            self.assertEqual([self.ask()[0], self.ask()[0]], ["off", "off"])
        self.assertEqual(self.runs, 2)
        self.assertFalse(answer_cache.cache_path().exists())

    def test_a_cache_that_breaks_does_not_break_the_question(self):
        with mock.patch.dict(os.environ, {"ANSWER_CACHE_DIR": "/proc/definitely/not/writable"}):
            header, events = self.ask()
        self.assertIn(header, ("miss", "off"))
        self.assertIn({"data": "SPECIAL_END_TOKEN"}, events)
        self.assertIn("答", "".join(e.get("data", "") for e in events))

    def test_a_browser_that_leaves_before_the_end_stores_nothing(self):
        async def leave_early():
            plan = self.server._CachePlan("miss", *answer_cache.make_key(QUESTION, live=True, subdomain=None, context=self.server._cache_context()), store=True)
            gen = self.server._generate(QUESTION, None, None, True, cache=plan)
            async for chunk in gen:                                                # read until the answer text has begun, then walk away
                if '"data"' in chunk:
                    break
            await gen.aclose()
        asyncio.run(leave_early())
        self.assertEqual(self.ask()[0], "miss")

    def test_the_log_line_names_what_the_cache_did_and_never_the_question(self):
        import io
        import contextlib
        buf = io.StringIO()
        with contextlib.redirect_stderr(buf):
            self.ask()
            self.ask()
        out = buf.getvalue()
        self.assertIn("[cache] miss", out)
        self.assertIn("[cache] store outcome=stored", out)
        self.assertIn("[cache] hit played=1", out)
        self.assertNotIn(QUESTION, out)


class RestoreIntoTheRealGraphTest(unittest.TestCase):
    """The fake graph above cannot say whether LangGraph accepts the update, so this uses the real graph (no model is called: nothing is run)."""

    def test_a_restored_turn_leaves_nothing_to_run_and_the_next_turn_can_compact_it(self):
        from langgraph.checkpoint.memory import InMemorySaver
        import server
        from agentic_rag import build_graph
        from rag.agentic.compaction import compact_previous_turn
        graph = build_graph(checkpointer=InMemorySaver())
        config = {"configurable": {"thread_id": "real"}}
        with mock.patch.object(server, "_graph", graph):
            asyncio.run(server._restore_session("real", QUESTION, "答案：25 學分"))
        state = graph.get_state(config)
        self.assertEqual(state.next, ())                                           # no step is waiting to run
        self.assertEqual([(type(m), m.content) for m in state.values["messages"]], [(HumanMessage, QUESTION), (AIMessage, "答案：25 學分")])
        compact_previous_turn(graph, config)                                       # what server.py does before the next question of this conversation
        state = graph.get_state(config)
        self.assertEqual([(type(m), m.content) for m in state.values["messages"]], [(HumanMessage, QUESTION), (AIMessage, "答案：25 學分")])
        self.assertEqual(state.values["compacted_boundary"], 2)


if __name__ == "__main__":
    unittest.main()
