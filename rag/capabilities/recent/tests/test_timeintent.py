"""
Offline tests of the time window. No network, no clock: "today" is passed in. 2026-11-25 is a Wednesday.

Run from the repository root:  python -m unittest rag.capabilities.recent.tests.test_timeintent
"""

import os
import unittest
from datetime import date
from unittest import mock

from rag.capabilities.recent.timeintent import (
    RECENT_DAYS, Window, default_window, has_time_expression, parse_window, resolve_today,
)

WED = date(2026, 11, 25)


class RelativeWordsTest(unittest.TestCase):
    def test_today_and_yesterday_are_one_day(self):
        self.assertEqual(parse_window("今天有什麼新消息", WED), Window(WED, WED, "today"))
        self.assertEqual(parse_window("昨天有什麼公告", WED), Window(date(2026, 11, 24), date(2026, 11, 24), "yesterday"))

    def test_just_now_is_today(self):
        self.assertEqual(parse_window("剛剛有什麼更新", WED).kind, "today")

    def test_this_week_starts_on_monday(self):
        self.assertEqual(parse_window("本週有什麼活動", WED), Window(date(2026, 11, 23), WED, "week"))
        self.assertEqual(parse_window("這週有什麼活動", WED).start, date(2026, 11, 23))

    def test_this_week_on_a_monday_and_on_a_sunday(self):
        monday, sunday = date(2026, 11, 23), date(2026, 11, 29)
        self.assertEqual(parse_window("本週", monday), Window(monday, monday, "week"))
        self.assertEqual(parse_window("本週", sunday), Window(monday, sunday, "week"))

    def test_recent_words_are_the_last_seven_days(self):
        expected = Window(date(2026, 11, 19), WED, "recent")
        for word in ("最近", "近期", "最新"):
            self.assertEqual(parse_window(f"{word}有什麼公告", WED), expected, word)
        self.assertEqual(RECENT_DAYS, 7)

    def test_the_narrowest_word_decides(self):
        self.assertEqual(parse_window("今天和昨天和最近", WED).kind, "today")
        self.assertEqual(parse_window("昨天和最近", WED).kind, "yesterday")

    def test_no_time_gives_none_and_a_default_window(self):
        self.assertIsNone(parse_window("政大有什麼公告", WED))
        self.assertEqual(default_window(WED), Window(date(2026, 11, 19), WED, "default"))


class ExplicitDatesTest(unittest.TestCase):
    def day(self, text, today=WED):
        window = parse_window(text, today)
        self.assertIsNotNone(window, text)
        self.assertEqual(window.kind, "explicit", text)
        self.assertEqual(window.start, window.end, text)
        return window.start

    def test_ways_of_writing_one_date(self):
        target = date(2026, 10, 14)
        for text in ("10/14 有什麼公告", "10月14日有什麼公告", "115年10月14日", "2026年10月14日", "2026-10-14", "2026/10/14", "2026.10.14"):
            self.assertEqual(self.day(text), target, text)

    def test_republic_of_china_years(self):
        self.assertEqual(self.day("115年1月2日"), date(2026, 1, 2))
        self.assertEqual(self.day("99年1月2日"), date(2010, 1, 2))

    def test_a_date_without_a_year_takes_the_year_of_today(self):
        self.assertEqual(self.day("12/30", today=date(2026, 1, 5)), date(2026, 12, 30))
        self.assertEqual(self.day("3月5日", today=date(2027, 6, 1)), date(2027, 3, 5))

    def test_a_date_followed_by_a_weekday_in_brackets(self):
        self.assertEqual(self.day("12/11(五)前有什麼公告"), date(2026, 12, 11))

    def test_several_dates_make_a_range(self):
        window = parse_window("10/14到10/20有什麼公告", WED)
        self.assertEqual((window.start, window.end, window.kind), (date(2026, 10, 14), date(2026, 10, 20), "explicit"))

    def test_a_date_wins_over_a_relative_word(self):
        self.assertEqual(parse_window("今天還是 10/14 的公告", WED).kind, "explicit")

    def test_things_that_are_not_dates_are_not_read_as_dates(self):
        for text in ("13/45", "2/30", "第 1125 號", "公告 1234"):
            self.assertIsNone(parse_window(text, WED), text)

    def test_a_year_with_its_month_and_day_is_read_once(self):
        window = parse_window("2026年10月14日", WED)
        self.assertEqual((window.start, window.end), (date(2026, 10, 14), date(2026, 10, 14)))


class HasTimeExpressionTest(unittest.TestCase):
    def test_true_for_words_and_dates(self):
        for text in ("今天有什麼新消息", "最新的公告", "10/31 有什麼活動", "115年10月14日"):
            self.assertTrue(has_time_expression(text), text)

    def test_false_for_questions_without_a_time(self):
        for text in ("如何辦理休學", "選課上限幾學分", "出納組電話幾號"):
            self.assertFalse(has_time_expression(text), text)


class ResolveTodayTest(unittest.TestCase):
    def test_a_given_day_is_used(self):
        self.assertEqual(resolve_today("2026-11-25"), WED)

    def test_without_a_day_the_clock_is_used_and_can_be_fixed_by_the_environment(self):
        with mock.patch.dict(os.environ, {"LIVE_TODAY": "2026-03-04"}):
            self.assertEqual(resolve_today(None), date(2026, 3, 4))
            self.assertEqual(resolve_today(""), date(2026, 3, 4))


if __name__ == "__main__":
    unittest.main()
