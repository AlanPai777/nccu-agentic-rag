"""rag/answer_cache.py: what counts as the same question, what is stored, how many answers are kept and played back in turn, when they expire, how they are
cleared. A temporary folder is used for the file. Nothing here calls a model or a site."""
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from rag import answer_cache as ac

CTX = {"model": "m1", "protocol": "ollama", "prompts": "p1", "lang": False, "snapshot": "2026-08-19"}
STREAM = [{"type": "meta", "live": True}, {"type": "step", "kind": "row", "state": "live_same"}, {"data": "你"}, {"data": "好"},
          {"type": "sources", "groups": [{"items": [{"state": "live_same"}]}]}]


def key(question="選課上限幾學分", live=True, subdomain=None, **ctx):
    return ac.make_key(question, live=live, subdomain=subdomain, context={**CTX, **ctx})[0]


class NormalizeTest(unittest.TestCase):
    def test_spacing_width_case_and_closing_punctuation_do_not_matter(self):
        same = ["選課上限幾學分", "選課上限幾學分？", "選課上限幾學分?", "  選課上限幾學分  ", "選課上限幾學分！！", "選課上限幾學分。"]
        self.assertEqual({ac.normalize_question(q) for q in same}, {"選課上限幾學分"})
        self.assertEqual(ac.normalize_question("How  MANY credits?"), ac.normalize_question("how many credits"))
        self.assertEqual(ac.normalize_question("ＡＢＣ　１２３"), "abc 123")

    def test_a_different_wording_is_a_different_question(self):
        self.assertNotEqual(key("選課上限幾學分"), key("選課最多可以修幾學分"))
        self.assertNotEqual(key("如何辦理休學"), key("如何辦理復學"))               # one character apart, different answers

    def test_a_question_that_is_nothing_but_punctuation_has_no_key(self):
        self.assertEqual(ac.make_key("？？ ", live=True, subdomain=None, context=CTX), (None, None))
        self.assertEqual(ac.make_key(None, live=True, subdomain=None, context=CTX), (None, None))


class KeyTest(unittest.TestCase):
    def test_everything_that_shapes_an_answer_is_part_of_the_key(self):
        base = key()
        for name, other in {
            "live": key(live=False), "subdomain": key(subdomain="aca"), "model": key(model="m2"), "protocol": key(protocol="openai"),
            "prompts": key(prompts="p2"), "language rule": key(lang=True), "snapshot": key(snapshot="2026-09-01"),
        }.items():
            with self.subTest(changed=name):
                self.assertNotEqual(other, base)

    def test_the_same_question_has_the_same_key_and_the_version_setting_changes_it(self):
        self.assertEqual(key(), key("選課上限幾學分？"))
        base = key()
        with mock.patch.dict(os.environ, {"ANSWER_CACHE_VERSION": "2"}):
            self.assertNotEqual(key(), base)

    def test_the_site_hint_is_not_case_sensitive(self):
        self.assertEqual(key(subdomain="ACA"), key(subdomain="aca"))


class SettingsTest(unittest.TestCase):
    def env(self, **kw):
        base = {k: v for k, v in os.environ.items() if not k.startswith("ANSWER_CACHE")}
        base.update(kw)
        return mock.patch.dict(os.environ, base, clear=True)

    def test_on_by_default_and_only_on_or_nothing_means_on(self):
        for value, expected in (("", True), ("on", True), ("ON", True), (" on ", True), ("off", False), ("0", False), ("false", False), ("no", False)):
            with self.subTest(value=value), self.env(ANSWER_CACHE=value):
                self.assertIs(ac.enabled(), expected)
        with self.env():
            self.assertTrue(ac.enabled())

    def test_defaults_are_one_day_and_three_answers_and_bad_values_fall_back(self):
        with self.env():
            self.assertEqual((ac.ttl_seconds(), ac.variants()), (86400.0, 3))
        with self.env(ANSWER_CACHE_TTL="3600", ANSWER_CACHE_VARIANTS="1"):
            self.assertEqual((ac.ttl_seconds(), ac.variants()), (3600.0, 1))
        for bad in ("abc", "0", "-5"):
            with self.subTest(ttl=bad), self.env(ANSWER_CACHE_TTL=bad):
                self.assertEqual(ac.ttl_seconds(), 86400.0)
        with self.env(ANSWER_CACHE_VARIANTS="abc"):
            self.assertEqual(ac.variants(), 3)
        with self.env(ANSWER_CACHE_VARIANTS="0"):
            self.assertEqual(ac.variants(), 1)

    def test_the_file_is_in_the_given_folder_or_the_live_cache_folder(self):
        with self.env(ANSWER_CACHE_DIR="/some/where"):
            self.assertEqual(ac.cache_path(), Path("/some/where/answers.sqlite"))
        with self.env(LIVE_CACHE_DIR=""):
            from rag.live import config as live_config
            self.assertEqual(ac.cache_path(), live_config.CACHE_DIR / "answers.sqlite")


class StorableTest(unittest.TestCase):
    def test_a_complete_answer_is_kept(self):
        self.assertEqual(ac.storable(STREAM, "答案", recent=False), (True, "ok"))

    def test_these_are_never_kept(self):
        cases = {
            "recent": (STREAM, "答案", True),
            "error": (STREAM + [{"data": "抱歉", "error": "ReadTimeout"}], "答案", False),
            "empty_answer": (STREAM, "  ", False),
            "no_text": ([{"type": "meta"}], "答案", False),
        }
        for reason, (events, answer, recent) in cases.items():
            with self.subTest(reason=reason):
                self.assertEqual(ac.storable(events, answer, recent), (False, reason))

    def test_an_answer_with_a_page_that_could_not_be_read_is_not_kept_wherever_the_state_shows(self):
        for state in ("snapshot_fallback", "live_incomplete", "failed"):
            row = [{"type": "step", "kind": "row", "state": state}, {"data": "x"}]
            src = [{"data": "x"}, {"type": "sources", "groups": [{"items": [{"state": state}]}]}]
            for events in (row, src):
                with self.subTest(state=state, where=events[0].get("type") or "sources"):
                    self.assertEqual(ac.storable(events, "答案", False), (False, "degraded"))

    def poor_events(self, *states):
        rows = [{"type": "step", "kind": "row", "state": s} for s in states]
        src = {"type": "sources", "groups": [{"items": [{"state": s} for s in states]}]}
        return [{"data": "x"}] + rows + [src]

    def test_by_default_the_snapshot_fallback_is_still_not_kept(self):
        self.assertEqual(ac.storable(self.poor_events("live_same", "snapshot_fallback"), "答案", False), (False, "degraded"))
        self.assertEqual(ac.storable(self.poor_events("snapshot_fallback"), "答案", False, allow_fallback=False), (False, "degraded"))

    def test_with_the_fallback_allowed_a_page_read_from_the_snapshot_is_kept_wherever_the_state_shows(self):
        for events in ([{"data": "x"}, {"type": "step", "kind": "row", "state": "snapshot_fallback"}],
                       [{"data": "x"}, {"type": "sources", "groups": [{"items": [{"state": "snapshot_fallback"}]}]}],
                       self.poor_events("live_same", "live_changed", "snapshot_fallback")):
            self.assertEqual(ac.storable(events, "答案", False, allow_fallback=True), (True, "ok"))

    def test_with_the_fallback_allowed_a_page_that_could_not_be_read_at_all_is_still_not_kept(self):
        for bad in ("failed", "live_incomplete"):
            for events in (self.poor_events(bad), self.poor_events("snapshot_fallback", bad), self.poor_events(bad, "snapshot_fallback")):
                with self.subTest(state=bad):
                    self.assertEqual(ac.storable(events, "答案", False, allow_fallback=True), (False, "degraded"))

    def test_with_the_fallback_allowed_a_page_that_could_not_be_read_is_still_caught_when_only_the_sources_show_it(self):
        for bad in ("failed", "live_incomplete"):
            only_sources = [{"data": "x"}, {"type": "sources", "groups": [{"items": [{"state": "live_same"}, {"state": bad}]}]}]
            only_row = [{"data": "x"}, {"type": "step", "kind": "row", "state": bad}]
            for events in (only_sources, only_row):
                with self.subTest(state=bad, where=events[1].get("type")):
                    self.assertEqual(ac.storable(events, "答案", False, allow_fallback=True), (False, "degraded"))

    def test_allowing_the_fallback_changes_nothing_else_that_is_never_kept(self):
        self.assertEqual(ac.storable(STREAM, "答案", True, allow_fallback=True), (False, "recent"))
        self.assertEqual(ac.storable(STREAM + [{"data": "抱", "error": "X"}], "答案", False, allow_fallback=True), (False, "error"))
        self.assertEqual(ac.storable(STREAM, " ", False, allow_fallback=True), (False, "empty_answer"))

    def test_the_fallback_is_allowed_only_when_the_setting_is_exactly_on(self):
        for value, expected in (("", False), ("off", False), ("1", False), ("true", False), ("yes", False), ("on ", True), ("ON", True), ("on", True)):
            with mock.patch.dict(os.environ, {"ANSWER_CACHE_ALLOW_FALLBACK": value}):
                self.assertEqual(ac.allow_fallback(), expected, value)
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("ANSWER_CACHE_ALLOW_FALLBACK", None)
            self.assertFalse(ac.allow_fallback())

    def test_the_events_can_tell_whether_a_page_was_read_from_the_snapshot(self):
        self.assertTrue(ac.uses_fallback(self.poor_events("live_same", "snapshot_fallback")))
        self.assertTrue(ac.uses_fallback([{"type": "step", "kind": "row", "state": "snapshot_fallback"}]))
        self.assertTrue(ac.uses_fallback([{"data": "x"}, {"type": "sources", "groups": [{"items": [{"state": "live_same"}, {"state": "snapshot_fallback"}]}]}]))
        self.assertTrue(ac.uses_fallback([{"data": "x"}, {"type": "step", "kind": "row", "state": "snapshot_fallback"}]))
        self.assertFalse(ac.uses_fallback(self.poor_events("live_same", "snapshot", "failed")))
        self.assertFalse(ac.uses_fallback(STREAM))

    def test_a_snapshot_chosen_by_the_live_switch_and_the_fixed_contacts_are_normal(self):
        events = [{"data": "x"}, {"type": "step", "kind": "row", "state": "snapshot"}, {"type": "step", "kind": "row", "state": "fixed_data"}]
        self.assertEqual(ac.storable(events, "答案", False), (True, "ok"))


class StreamTest(unittest.TestCase):
    def test_neighbouring_text_is_joined_and_other_events_stay_where_they_were(self):
        merged = ac.merge_tokens([{"type": "a"}, {"data": "你"}, {"data": "好"}, {"type": "reset"}, {"data": "再"}, {"data": "見"}])
        self.assertEqual(merged, [{"type": "a"}, {"data": "你好"}, {"type": "reset"}, {"data": "再見"}])

    def test_playback_cuts_the_text_into_pieces_and_keeps_the_order(self):
        out = list(ac.replay_events([{"type": "meta"}, {"data": "x" * 50}, {"type": "sources"}], chunk=24))
        self.assertEqual([e.get("type") for e in out], ["meta", None, None, None, "sources"])
        self.assertEqual("".join(e["data"] for e in out if "data" in e), "x" * 50)
        self.assertEqual([len(e["data"]) for e in out if "data" in e], [24, 24, 2])


def process(n):
    return [{"type": "meta"}] + [{"type": "step", "kind": "row", "state": "live_same", "id": f"r{i}"} for i in range(n)] + [{"type": "status", "text": "查詢"}]


def timeline(schedule):
    """(time it appears, event) from the waits."""
    now, out = 0.0, []
    for wait, ev in schedule:
        now += wait
        out.append((now, ev))
    return out


class ScheduleTest(unittest.TestCase):
    def sched(self, text_len, first=3.0, total=10.0, events=None, seed=1):
        import random
        events = (events if events is not None else process(4)) + [{"data": "字" * text_len}, {"type": "sources", "groups": []}]
        return timeline(ac.replay_schedule(events, first, total, random.Random(seed)))

    def test_the_first_character_comes_within_three_seconds_and_all_is_done_after_about_ten(self):
        for n in (600, 2500, 4500):
            with self.subTest(chars=n):
                tl = self.sched(n)
                first_text = next(t for t, ev in tl if "data" in ev)
                self.assertTrue(2.5 <= first_text <= 3.0, first_text)           # not later than three seconds, and not at once
                self.assertTrue(9.3 <= tl[-1][0] <= 10.7, tl[-1][0])           # done after about ten

    def test_the_process_comes_first_inside_the_thinking_time_then_the_text_then_the_sources(self):
        tl = self.sched(1000)
        kinds = ["data" if "data" in ev else ev["type"] for _, ev in tl]
        first_text = kinds.index("data")
        self.assertEqual(kinds[:first_text], ["meta", "step", "step", "step", "step", "status"])
        self.assertEqual(kinds[-1], "sources")
        self.assertTrue(all(k == "data" for k in kinds[first_text:-1]))
        times = [t for t, _ in tl[:first_text]]
        self.assertLessEqual(max(times), 2.6)                                   # the rows come inside the thinking time, not after it
        self.assertGreater(max(times), 1.8)                                     # and are spread over it, not all at once at the start
        self.assertEqual(times, sorted(times))
        self.assertGreater(len(set(times)), 3)

    def test_the_text_is_unchanged_and_arrives_a_few_characters_at_a_time(self):
        tl = self.sched(2500)
        pieces = [ev["data"] for _, ev in tl if "data" in ev]
        self.assertEqual("".join(pieces), "字" * 2500)
        self.assertTrue(all(1 <= len(p) <= 7 for p in pieces))
        self.assertGreater(len(set(round(b[0] - a[0], 3) for a, b in zip(tl, tl[1:]) if "data" in a[1] and "data" in b[1])), 10)   # not evenly spaced

    def test_a_short_answer_is_not_stretched_and_a_very_long_one_is_not_squeezed(self):
        self.assertLess(self.sched(100)[-1][0], 6.0)
        self.assertGreater(self.sched(20000)[-1][0], 20.0)

    def test_a_rejected_draft_is_followed_by_a_pause_that_counts_towards_the_total(self):
        import random
        events = process(2) + [{"data": "草" * 500}, {"type": "reset"}, {"data": "字" * 800}, {"type": "sources", "groups": []}]
        tl = timeline(ac.replay_schedule(events, 3.0, 10.0, random.Random(2)))
        reset_at = next(i for i, (_, ev) in enumerate(tl) if ev.get("type") == "reset")
        self.assertAlmostEqual(tl[reset_at][0] - tl[reset_at - 1][0], 0.5, places=3)
        self.assertTrue(9.3 <= tl[-1][0] <= 10.7, tl[-1][0])

    def test_without_any_process_rows_the_first_character_still_comes_by_the_time(self):
        tl = self.sched(1000, events=[])
        self.assertTrue(2.8 <= tl[0][0] <= 3.0, tl[0][0])

    def test_zero_means_everything_at_once(self):
        import random
        events = process(3) + [{"data": "字" * 100}]
        for first, total in ((0, 10), (3, 0), (0, 0)):
            with self.subTest(first=first, total=total):
                out = ac.replay_schedule(events, first, total, random.Random(1))
                self.assertTrue(all(w == 0 for w, _ in out))
                self.assertEqual("".join(ev["data"] for _, ev in out if "data" in ev), "字" * 100)

    def test_the_same_seed_gives_the_same_pace(self):
        self.assertEqual(self.sched(800, seed=5), self.sched(800, seed=5))
        self.assertNotEqual(self.sched(800, seed=5), self.sched(800, seed=6))


class PaceSettingsTest(unittest.TestCase):
    def env(self, **kw):
        base = {k: v for k, v in os.environ.items() if not k.startswith("ANSWER_CACHE")}
        base.update(kw)
        return mock.patch.dict(os.environ, base, clear=True)

    def test_the_defaults_are_three_seconds_and_ten(self):
        with self.env():
            self.assertEqual((ac.first_seconds(), ac.total_seconds()), (3.0, 10.0))

    def test_zero_is_allowed_and_a_bad_value_falls_back_to_the_default(self):
        with self.env(ANSWER_CACHE_FIRST_SECONDS="0", ANSWER_CACHE_TOTAL_SECONDS="0"):
            self.assertEqual((ac.first_seconds(), ac.total_seconds()), (0.0, 0.0))
        for bad in ("abc", "-1"):
            with self.subTest(value=bad), self.env(ANSWER_CACHE_FIRST_SECONDS=bad, ANSWER_CACHE_TOTAL_SECONDS=bad):
                self.assertEqual((ac.first_seconds(), ac.total_seconds()), (3.0, 10.0))

    def test_the_whole_is_never_sooner_than_the_first_character(self):
        with self.env(ANSWER_CACHE_FIRST_SECONDS="8", ANSWER_CACHE_TOTAL_SECONDS="5"):
            self.assertEqual((ac.first_seconds(), ac.total_seconds()), (8.0, 8.0))


class SimilarTest(unittest.TestCase):
    """The pure parts of comparing a new question with stored ones: the prompt, the strict reading of the reply, which stored questions are offered."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.path = Path(self._tmp.name) / "answers.sqlite"
        patch = mock.patch.dict(os.environ, {k: v for k, v in os.environ.items() if not k.startswith("ANSWER_CACHE")}, clear=True)
        patch.start()
        self.addCleanup(patch.stop)
        self.addCleanup(self._tmp.cleanup)
        self.ctx = ac.context_hash(live=True, subdomain=None, context=CTX)

    def put(self, question, times=3, ctx=None, qtext=True, now=None, **kw):
        k, qh = ac.make_key(question, live=True, subdomain=None, context=CTX)
        for _ in range(times):
            ac.store(k, qh, STREAM, "答案", qtext=question if qtext else None, ctx=ctx or self.ctx, now=now, path=self.path, **kw)
        return k

    def cands(self, **kw):
        return ac.candidates(self.ctx, path=self.path, **kw)

    def test_only_one_clean_whole_number_in_range_counts(self):
        self.assertEqual([ac.parse_choice(r, 3) for r in ("1", " 2 ", "3", "２", "3。", "2.")], [1, 2, 3, 2, 3, 2])
        for bad in ("0", "4", "-1", "", None, "一", "1 2", "1,2", "第1題", "1 因為", "1.5", "答案是 1", "9999", "0001"[:0] + "x"):
            with self.subTest(reply=bad):
                self.assertEqual(ac.parse_choice(bad, 3), 0)

    def test_the_prompt_shows_the_question_and_numbers_every_stored_one(self):
        msgs = ac.judge_messages("休學怎麼辦", ["如何辦理休學", "選課上限"])
        self.assertEqual([m["role"] for m in msgs], ["system", "user"])
        self.assertIn("休學怎麼辦", msgs[1]["content"])
        self.assertIn("1. 如何辦理休學", msgs[1]["content"])
        self.assertIn("2. 選課上限", msgs[1]["content"])

    def test_the_prompt_is_strict_and_names_the_pairs_that_must_not_be_mixed_up(self):
        s = ac.JUDGE_SYSTEM
        for must in ("休學", "復學", "出納組", "註冊組", "大學部", "碩士班", "上限", "下限", "不確定", "回 0", "只回一個"):
            self.assertIn(must, s)

    def test_the_context_hash_changes_with_everything_but_the_question(self):
        base = ac.context_hash(live=True, subdomain=None, context=CTX)
        self.assertEqual(base, ac.context_hash(live=True, subdomain="", context=CTX))
        for other in (ac.context_hash(live=False, subdomain=None, context=CTX), ac.context_hash(live=True, subdomain="osa", context=CTX),
                      ac.context_hash(live=True, subdomain=None, context={**CTX, "model": "m2"}),
                      ac.context_hash(live=True, subdomain=None, context={**CTX, "prompts": "p2"})):
            self.assertNotEqual(base, other)
        with mock.patch.dict(os.environ, {"ANSWER_CACHE_VERSION": "2"}):
            self.assertNotEqual(base, ac.context_hash(live=True, subdomain=None, context=CTX))

    def test_stored_questions_of_the_same_kind_with_all_their_answers_are_offered_newest_first(self):
        a = self.put("如何辦理休學", now=1000.0)
        b = self.put("選課上限幾學分", now=2000.0)
        self.assertEqual(self.cands(now=2100.0), [(b, "選課上限幾學分"), (a, "如何辦理休學")])

    def test_what_must_not_be_offered_is_not(self):
        self.put("滿的", now=1000.0)
        self.put("別種", ctx="other", now=1002.0)                                # another kind
        self.put("沒有問題文字", qtext=False, now=1003.0)                         # kept before similar questions, or with the setting off
        gone = self.put("過期", now=1004.0)
        mine = self.put("自己", now=1005.0)
        out = dict(self.cands(exclude_key=mine, now=1000.0 + 86400 * 0.5))
        self.assertEqual(set(out.values()), {"滿的", "過期"})
        self.assertNotIn(mine, out)
        self.assertEqual(self.cands(now=1000.0 + 86400 * 2), [])                # all expired
        del gone

    def test_a_question_with_fewer_answers_than_a_hit_needs_is_offered_too(self):
        part = self.put("只有兩份", times=2, now=1000.0)
        self.assertEqual(self.cands(now=1001.0), [(part, "只有兩份")])
        self.assertEqual(ac.count(part, now=1001.0, path=self.path), 2)
        self.assertEqual(ac.count(part, now=1000.0 + 86400 * 2, path=self.path), 0)          # an expired answer is not counted
        self.assertEqual(ac.count("nothing", path=self.path), 0)
        self.assertIsNone(ac.lookup(part, now=1001.0, path=self.path))                      # and two are still not enough to play back

    def test_at_most_the_newest_few_are_offered(self):
        for i in range(ac.MAX_CANDIDATES + 7):
            self.put(f"問題{i}", times=3, now=1000.0 + i)
        out = self.cands(now=2000.0)
        self.assertEqual(len(out), ac.MAX_CANDIDATES)
        self.assertEqual(out[0][1], f"問題{ac.MAX_CANDIDATES + 6}")

    def test_a_file_made_before_this_gets_the_new_columns_and_its_old_answers_are_not_offered(self):
        import sqlite3
        conn = sqlite3.connect(self.path)
        conn.execute("CREATE TABLE answers (id INTEGER PRIMARY KEY AUTOINCREMENT, key TEXT NOT NULL, qhash TEXT NOT NULL, created_at REAL NOT NULL, "
                     "expires_at REAL NOT NULL, served INTEGER NOT NULL DEFAULT 0, events TEXT NOT NULL, answer TEXT NOT NULL)")
        conn.execute("INSERT INTO answers (key, qhash, created_at, expires_at, events, answer) VALUES ('k', 'h', 1, 9e12, '[]', 'old')")
        conn.commit()
        conn.close()
        self.assertEqual(self.cands(), [])
        self.assertEqual(ac.stats(path=self.path)["answers"], 1)                 # still there, still counted
        self.put("新的")
        self.assertEqual([q for _, q in self.cands()], ["新的"])

    def test_stats_count_the_answers_that_carry_the_question_text(self):
        self.put("有", times=2)
        self.put("無", times=1, qtext=False)
        self.assertEqual(ac.stats(path=self.path)["with_text"], 2)

    def test_the_settings(self):
        with mock.patch.dict(os.environ, {}, clear=True):
            self.assertTrue(ac.semantic_enabled())
            self.assertEqual(ac.semantic_timeout(), 6.0)
        for value, expected in (("on", True), ("", True), ("off", False), ("no", False), ("0", False)):
            with self.subTest(value=value), mock.patch.dict(os.environ, {"ANSWER_CACHE_SEMANTIC": value}):
                self.assertEqual(ac.semantic_enabled(), expected)
        with mock.patch.dict(os.environ, {"ANSWER_CACHE": "off"}):
            self.assertFalse(ac.semantic_enabled())                                 # the cache itself off means nothing is compared either
        for value, expected in (("2.5", 2.5), ("abc", 6.0), ("0", 6.0), ("-3", 6.0)):
            with self.subTest(timeout=value), mock.patch.dict(os.environ, {"ANSWER_CACHE_SEMANTIC_TIMEOUT": value}):
                self.assertEqual(ac.semantic_timeout(), expected)


class SetsTest(unittest.TestCase):
    """ac.sets(): one line of numbers for each question, and the question text only when asked for."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.path = Path(self._tmp.name) / "answers.sqlite"
        patch = mock.patch.dict(os.environ, {k: v for k, v in os.environ.items() if not k.startswith("ANSWER_CACHE")}, clear=True)
        patch.start()
        self.addCleanup(patch.stop)
        self.addCleanup(self._tmp.cleanup)

    def put(self, question, times, now, qtext="same", text_of=None):
        """`times` answers for `question`; the text kept is the question itself unless `qtext` says otherwise (None keeps no text)."""
        k, qh = ac.make_key(question, live=True, subdomain=None, context=CTX)
        for _ in range(times):
            ac.store(k, qh, STREAM, "答案", qtext=question if qtext == "same" else qtext, now=now, path=self.path)
        return k

    def test_one_entry_per_question_newest_first_with_the_numbers_a_warm_up_needs(self):
        a = self.put("如何辦理休學", 3, now=1000.0)
        self.put("選課上限幾學分", 1, now=1500.0)
        self.put("出納組電話幾號", 2, now=1200.0)
        ac.lookup(a, now=1300.0, path=self.path)
        ac.lookup(a, now=1300.0, path=self.path)
        out = ac.sets(now=2000.0, path=self.path)
        self.assertEqual([(e["answers"], e["served"], e["complete"], e["needs"]) for e in out], [(1, 0, False, 2), (2, 0, False, 1), (3, 2, True, 0)])
        self.assertEqual([(e["newest_min"], e["oldest_min"]) for e in out], [(8, 8), (13, 13), (16, 16)])        # newest answered first

    def test_numbers_only_unless_the_text_is_asked_for(self):
        self.put("如何辦理休學", 3, now=1000.0)
        (entry,) = ac.sets(now=1100.0, path=self.path)
        self.assertNotIn("text", entry)
        self.assertNotIn("wordings", entry)
        self.assertTrue(all(isinstance(v, (int, bool)) for v in entry.values()))             # nothing that could hold what a user asked

    def test_the_text_is_the_first_wording_cut_to_forty_characters_and_counts_the_other_wordings(self):
        k = self.put("如何辦理休學", 2, now=1000.0)
        ac.store(k, ac.question_hash("我想辦理休學，我要如何辦理?"), STREAM, "答案", qtext="我想辦理休學，我要如何辦理?", now=1100.0, path=self.path)
        self.put("長" * 100, 1, now=1200.0)
        out = ac.sets(include_text=True, now=2000.0, path=self.path)
        by_len = {e["answers"]: e for e in out}
        self.assertEqual((by_len[3]["text"], by_len[3]["wordings"]), ("如何辦理休學", 2))              # the set that another wording joined
        self.assertEqual((by_len[1]["text"], by_len[1]["wordings"]), ("長" * 40, 1))

    def test_a_set_that_keeps_no_text_shows_none(self):
        self.put("如何辦理休學", 1, now=1000.0, qtext=None)
        (entry,) = ac.sets(include_text=True, now=1100.0, path=self.path)
        self.assertEqual((entry["text"], entry["wordings"]), (None, 0))

    def test_expired_answers_are_not_counted_and_no_file_gives_nothing(self):
        self.put("如何辦理休學", 3, now=1000.0)
        self.assertEqual(ac.sets(now=1000.0 + 86400 + 1, path=self.path), [])
        self.assertEqual(ac.sets(path=Path(self._tmp.name) / "nothing.sqlite"), [])
        self.assertFalse((Path(self._tmp.name) / "nothing.sqlite").exists())                  # looking creates no file

    def test_how_many_more_are_needed_follows_the_setting(self):
        self.put("如何辦理休學", 2, now=1000.0)
        with mock.patch.dict(os.environ, {"ANSWER_CACHE_VARIANTS": "2"}):
            (entry,) = ac.sets(now=1100.0, path=self.path)
        self.assertEqual((entry["complete"], entry["needs"]), (True, 0))
        (entry,) = ac.sets(now=1100.0, path=self.path)
        self.assertEqual((entry["complete"], entry["needs"]), (False, 1))


class ConcurrencyTest(unittest.TestCase):
    """Many people asking the same question at the same moment (threads released together by a barrier, so the overlap is real and not luck)."""
    PEOPLE = 30

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.path = Path(self._tmp.name) / "answers.sqlite"
        patch = mock.patch.dict(os.environ, {k: v for k, v in os.environ.items() if not k.startswith("ANSWER_CACHE")}, clear=True)
        patch.start()
        self.addCleanup(patch.stop)
        self.addCleanup(self._tmp.cleanup)
        self.k, self.qh = ac.make_key("選課上限幾學分", live=True, subdomain=None, context=CTX)

    def run_all(self, work):
        """Run `work(i)` in PEOPLE threads at once; the results in order. An exception in a thread fails the test."""
        import threading
        start, results, errors = threading.Barrier(self.PEOPLE), [None] * self.PEOPLE, []

        def one(i):
            try:
                start.wait()
                results[i] = work(i)
            except Exception as e:  # noqa: BLE001
                errors.append(e)

        threads = [threading.Thread(target=one, args=(i,)) for i in range(self.PEOPLE)]
        for th in threads:
            th.start()
        for th in threads:
            th.join()
        self.assertEqual(errors, [])
        return results

    def test_many_new_questions_at_once_never_keep_more_than_the_allowed_number(self):
        import threading
        asked = threading.Barrier(self.PEOPLE)

        def work(i):
            miss = ac.lookup(self.k, path=self.path) is None        # nobody has stored anything yet: every one of them answers for real
            asked.wait()                                             # ...and they all finish at the same moment
            return miss, ac.store(self.k, self.qh, STREAM, f"答案{i}", path=self.path)

        results = self.run_all(work)
        self.assertTrue(all(miss for miss, _ in results))
        outcomes = [outcome for _, outcome in results]
        self.assertEqual((outcomes.count("stored"), outcomes.count("full")), (3, self.PEOPLE - 3))
        self.assertEqual(ac.stats(path=self.path)["answers"], 3)

    def test_many_askers_of_a_complete_set_all_get_an_answer_and_share_it_evenly(self):
        for n in range(3):
            ac.store(self.k, self.qh, STREAM, f"答案{n}", path=self.path)
        hits = self.run_all(lambda i: ac.lookup(self.k, path=self.path))
        self.assertTrue(all(h is not None for h in hits))
        counts = sorted(sum(1 for h in hits if h.answer == f"答案{n}") for n in range(3))
        self.assertEqual(counts, [10, 10, 10])
        self.assertEqual(ac.stats(path=self.path)["served"], self.PEOPLE)


class FileTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.path = Path(self._tmp.name) / "answers.sqlite"
        patch = mock.patch.dict(os.environ, {k: v for k, v in os.environ.items() if not k.startswith("ANSWER_CACHE")}, clear=True)
        patch.start()
        self.addCleanup(patch.stop)
        self.addCleanup(self._tmp.cleanup)
        self.k, self.qh = ac.make_key("選課上限幾學分", live=True, subdomain=None, context=CTX)

    def put(self, text="答案", **kw):
        return ac.store(self.k, self.qh, STREAM, text, path=self.path, **kw)

    def get(self, **kw):
        return ac.lookup(self.k, path=self.path, **kw)

    def test_the_first_three_are_answered_for_real_and_the_fourth_is_played_back(self):
        for n in range(3):
            self.assertIsNone(self.get(), f"before answer {n + 1} is stored")
            self.assertEqual(self.put(f"答案{n + 1}"), "stored")
        self.assertIsNotNone(self.get())

    def test_the_stored_answers_are_played_back_in_turn_and_come_back_as_stored(self):
        for n in range(3):
            self.put(f"答案{n + 1}")
        seen = [self.get().answer for _ in range(6)]
        self.assertEqual(sorted(seen[:3]), ["答案1", "答案2", "答案3"])          # all three before any is repeated
        self.assertEqual(seen[:3], seen[3:])                                     # then the same order again
        hit = self.get()
        self.assertEqual(hit.events, ac.merge_tokens(STREAM))

    def test_more_than_the_allowed_number_are_not_kept(self):
        for _ in range(3):
            self.put()
        self.assertEqual(self.put(), "full")
        self.assertEqual(ac.stats(path=self.path)["answers"], 3)

    def test_one_answer_is_enough_when_the_setting_says_so(self):
        with mock.patch.dict(os.environ, {"ANSWER_CACHE_VARIANTS": "1"}):
            self.assertIsNone(self.get())
            self.put("only")
            self.assertEqual(self.get().answer, "only")
            self.assertEqual(self.put(), "full")

    def test_nocache_refreshes_by_dropping_the_oldest(self):
        for n in range(3):
            self.put(f"答案{n + 1}", now=1000 + n)
        self.assertEqual(self.put("新", replace_oldest=True, now=2000), "stored")
        answers = sorted(self.get(now=2001).answer for _ in range(3))
        self.assertEqual(answers, ["新", "答案2", "答案3"])

    def test_an_answer_is_kept_for_the_time_from_when_it_was_made_and_playing_it_back_does_not_extend_it(self):
        with mock.patch.dict(os.environ, {"ANSWER_CACHE_TTL": "100", "ANSWER_CACHE_VARIANTS": "1"}):
            self.put(now=1000)
            self.assertIsNotNone(self.get(now=1050))
            self.assertIsNotNone(self.get(now=1099))
            self.assertIsNone(self.get(now=1100))                              # 100 s after it was made, however often it was asked in between

    def test_an_expired_answer_leaves_room_for_a_new_one(self):
        with mock.patch.dict(os.environ, {"ANSWER_CACHE_TTL": "100", "ANSWER_CACHE_VARIANTS": "1"}):
            self.put("old", now=1000)
            self.assertEqual(self.put("new", now=1200), "stored")
            self.assertEqual(self.get(now=1201).answer, "new")

    def test_age_in_minutes_is_reported(self):
        for _ in range(3):
            self.put(now=1000)
        self.assertEqual(self.get(now=1000 + 37 * 60).age_min, 37)

    def test_other_questions_and_other_settings_do_not_see_it(self):
        for _ in range(3):
            self.put()
        other = ac.make_key("選課上限幾學分", live=False, subdomain=None, context=CTX)[0]
        self.assertIsNone(ac.lookup(other, path=self.path))

    def test_clear_one_question_or_everything(self):
        k2, qh2 = ac.make_key("如何辦理休學", live=True, subdomain=None, context=CTX)
        for _ in range(3):
            self.put()
            ac.store(k2, qh2, STREAM, "別題", path=self.path)
        self.assertEqual(ac.clear("選課上限幾學分？", path=self.path), 3)         # the same question however it was written
        self.assertIsNone(self.get())
        self.assertEqual(ac.stats(path=self.path)["answers"], 3)
        self.assertEqual(ac.clear(path=self.path), 3)
        self.assertEqual(ac.stats(path=self.path)["answers"], 0)

    def test_clearing_a_question_clears_it_for_every_live_switch_and_model(self):
        for live in (True, False):
            kk, qq = ac.make_key("選課上限幾學分", live=live, subdomain=None, context=CTX)
            ac.store(kk, qq, STREAM, "x", path=self.path)
        self.assertEqual(ac.clear("選課上限幾學分", path=self.path), 2)

    def test_clear_and_stats_on_a_folder_with_no_file_do_nothing_and_create_nothing(self):
        gone = Path(self._tmp.name) / "none" / "answers.sqlite"
        self.assertEqual(ac.clear(path=gone), 0)
        self.assertFalse(ac.stats(path=gone)["exists"])
        self.assertFalse(gone.parent.exists())

    def test_stats_are_numbers_only(self):
        for _ in range(3):
            self.put(now=1000)
        self.get(now=1060)
        s = ac.stats(path=self.path, now=1000 + 10 * 60)
        self.assertEqual((s["answers"], s["valid"], s["questions"], s["served"], s["oldest_min"], s["newest_min"]), (3, 3, 1, 1, 10, 10))
        self.assertTrue(all(isinstance(v, (int, str, bool, type(None))) for v in s.values()))

    def test_the_file_holds_no_question_text(self):
        for _ in range(3):
            self.put()
        raw = self.path.read_bytes()
        self.assertNotIn("選課上限幾學分".encode("utf-8"), raw)

    def test_a_broken_file_means_no_cache_not_an_error(self):
        self.path.write_bytes(b"this is not a sqlite file at all" * 200)
        self.assertIsNone(self.get())
        self.assertEqual(self.put(), "error")


class ScriptTest(unittest.TestCase):
    """scripts/answer_cache.py, the command behind `make cache-clear` and `make cache-stats`."""

    def setUp(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location("answer_cache_script", Path(__file__).resolve().parent.parent.parent / "scripts" / "answer_cache.py")
        self.script = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.script)
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        patch = mock.patch.dict(os.environ, {"ANSWER_CACHE_DIR": self._tmp.name, "ANSWER_CACHE": "on"})
        patch.start()
        self.addCleanup(patch.stop)
        self.k, self.qh = ac.make_key("選課上限幾學分", live=True, subdomain=None, context=CTX)
        for _ in range(3):
            ac.store(self.k, self.qh, STREAM, "答案")

    def run_script(self, *argv):
        import contextlib
        import io
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = self.script.main(list(argv))
        return code, out.getvalue()

    def test_stats_prints_numbers_and_the_settings(self):
        code, out = self.run_script("stats")
        self.assertEqual(code, 0)
        self.assertIn("answers: 3 (3 still valid) for 1 question(s)", out)
        self.assertIn("variants=3", out)
        self.assertNotIn("選課", out)

    def test_stats_prints_one_line_for_each_question_and_still_no_question_text(self):
        k2, qh2 = ac.make_key("如何辦理休學", live=True, subdomain=None, context=CTX)
        ac.store(k2, qh2, STREAM, "答案", qtext="如何辦理休學")
        code, out = self.run_script("stats")
        self.assertEqual(code, 0)
        self.assertIn("(complete), played 0x, newest 0 min ago", out)
        self.assertIn("1 answer (needs 2 more)", out)
        self.assertEqual(out.count("\nset "), 2)
        self.assertNotIn("選課", out)
        self.assertNotIn("休學", out)

    def test_stats_with_questions_shows_the_first_forty_characters_of_each(self):
        k2, qh2 = ac.make_key("如何辦理休學，" + "很長的問題" * 20, live=True, subdomain=None, context=CTX)
        ac.store(k2, qh2, STREAM, "答案", qtext="如何辦理休學，" + "很長的問題" * 20)
        code, out = self.run_script("stats", "--questions")
        self.assertEqual(code, 0)
        self.assertIn("| 如何辦理休學，很長的問題很長的問題", out)
        self.assertNotIn("很長的問題" * 8, out)                                                    # cut at forty characters
        self.assertIn("(no text kept)", out)                                                      # the three answers stored here carry no question text

    def test_clear_one_question_then_everything(self):
        self.assertIn("deleted 3 answer(s) of that question", self.run_script("clear", "--question", "選課上限幾學分？")[1])
        self.assertEqual(ac.stats()["answers"], 0)
        for _ in range(3):
            ac.store(self.k, self.qh, STREAM, "答案")
        self.assertIn("deleted 3 answer(s)", self.run_script("clear")[1])
        self.assertEqual(ac.stats()["answers"], 0)


if __name__ == "__main__":
    unittest.main()
