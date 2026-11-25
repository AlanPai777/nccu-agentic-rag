"""
Offline tests of the time window. No network, no clock: "today" is passed in. 2026-11-25 is a Wednesday.

Run from the repository root:  python -m unittest rag.capabilities.recent.tests.test_timeintent
"""

import os
import unittest
from datetime import date
from unittest import mock

from rag.capabilities.recent import timeintent
from rag.capabilities.recent.timeintent import Window, has_time_expression, parse_window, resolve_today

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

    def test_this_month_starts_on_the_first(self):
        self.assertEqual(parse_window("本月有什麼公告", WED), Window(date(2026, 11, 1), WED, "month"))
        self.assertEqual(parse_window("這個月有什麼公告", WED).kind, "month")

    def test_the_narrowest_word_decides(self):
        self.assertEqual(parse_window("今天和昨天", WED).kind, "today")
        self.assertEqual(parse_window("昨天和本週", WED).kind, "yesterday")
        self.assertEqual(parse_window("今天和最近三天", WED).kind, "today")


class VagueWordsTest(unittest.TestCase):
    def test_words_that_name_no_period_give_no_window(self):
        for text in ("最近有什麼公告", "近期有什麼活動", "最新消息", "政大有什麼公告"):
            self.assertIsNone(parse_window(text, WED), text)

    def test_the_vague_words_still_count_as_time_expressions(self):
        for text in ("最近有什麼公告", "近期有什麼活動", "最新消息"):
            self.assertTrue(has_time_expression(text), text)


class SpansTest(unittest.TestCase):
    def span(self, text, days):
        window = parse_window(text, WED)
        self.assertIsNotNone(window, text)
        self.assertEqual(window.kind, "span", text)
        self.assertEqual(window.end, WED, text)
        self.assertEqual((window.end - window.start).days + 1, days, text)

    def test_days(self):
        self.span("最近三天有什麼公告", 3)
        self.span("近7天有什麼公告", 7)
        self.span("過去十四天", 14)
        self.span("最近 7 天", 7)
        self.span("這3天", 3)
        self.span("5天內的公告", 5)
        self.span("最近二十天", 20)

    def test_weeks_are_seven_days_and_months_thirty(self):
        self.span("過去兩週", 14)
        self.span("一週內有什麼公告", 7)
        self.span("近兩個星期", 14)
        self.span("近一個月", 30)
        self.span("最近三個月", 90)

    def test_a_count_without_a_cue_is_not_a_span(self):
        for text in ("第3天的活動", "報名要3天"):
            self.assertIsNone(parse_window(text, WED), text)
            self.assertFalse(has_time_expression(text), text)

    def test_zero_is_not_a_span(self):
        self.assertIsNone(parse_window("最近0天", WED))

    def test_chinese_numbers(self):
        for text, number in (("三", 3), ("兩", 2), ("十", 10), ("十五", 15), ("二十", 20), ("二十一", 21), ("12", 12)):
            self.assertEqual(timeintent._number(text), number, text)
        self.assertIsNone(timeintent._number("abc"))

    def test_a_span_does_not_swallow_a_date(self):
        window = parse_window("10月14日有什麼公告", WED)
        self.assertEqual((window.kind, window.start), ("explicit", date(2026, 10, 14)))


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

    def test_a_date_wins_over_a_relative_word_and_a_span(self):
        self.assertEqual(parse_window("今天還是 10/14 的公告", WED).kind, "explicit")
        self.assertEqual(parse_window("最近三天還是 10/14 的公告", WED).kind, "explicit")

    def test_things_that_are_not_dates_are_not_read_as_dates(self):
        for text in ("13/45", "2/30", "第 1125 號", "公告 1234"):
            self.assertIsNone(parse_window(text, WED), text)

    def test_a_year_with_its_month_and_day_is_read_once(self):
        window = parse_window("2026年10月14日", WED)
        self.assertEqual((window.start, window.end), (date(2026, 10, 14), date(2026, 10, 14)))


class HasTimeExpressionTest(unittest.TestCase):
    def test_true_for_words_dates_and_spans(self):
        for text in ("今天有什麼新消息", "最新的公告", "10/31 有什麼活動", "115年10月14日", "最近三天", "本月公告"):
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
