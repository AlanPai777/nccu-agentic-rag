"""
Offline tests of the list page parsers. They read the pages captured under ../fixtures and a few small pieces of html made for the
tests, so they need no network.

Run from the repository root:  python -m unittest rag.capabilities.recent.tests.test_parse
"""

import unittest
from datetime import date
from pathlib import Path

from rag.capabilities.recent import parse

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"
WWW = "https://www.nccu.edu.tw/p/403-1000-206-1.php?Lang=zh-tw"
ACA = "https://aca.nccu.edu.tw/zh/常用連結/最新消息1"
MOLTKE = "https://moltke.nccu.edu.tw/Registration/registration.do?action=conferenceList"


def fixture(name: str) -> str:
    return (FIXTURES / f"{name}.html").read_text(encoding="utf-8", errors="replace")


class CampusAnnouncementsTest(unittest.TestCase):
    def setUp(self):
        self.items = parse.parse_jl_table(fixture("www_campus_announcements"), WWW)

    def test_ten_rows_in_page_order(self):
        self.assertEqual(len(self.items), 10)
        self.assertEqual([i.date for i in self.items][:3], [date(2026, 11, 16), date(2026, 11, 25), date(2026, 11, 24)])

    def test_the_pinned_row_is_found_and_is_not_the_newest(self):
        pinned = [i for i in self.items if i.pinned]
        self.assertEqual(len(pinned), 1)
        self.assertIs(pinned[0], self.items[0])
        self.assertLess(pinned[0].date, max(i.date for i in self.items))

    def test_title_unit_and_absolute_link(self):
        second = self.items[1]
        self.assertEqual(second.title, "【徵才】資訊系張家銘老師誠徵計畫兼任助理數名")
        self.assertEqual(second.unit, "資訊科學系")
        self.assertEqual(second.url, "https://www.nccu.edu.tw/p/406-1000-24590,r206.php?Lang=zh-tw")
        self.assertEqual(second.kind, "announcement")

    def test_every_row_has_a_date_a_unit_and_a_link(self):
        for item in self.items:
            self.assertEqual(item.time, "")
            self.assertIsNotNone(item.date)
            self.assertTrue(item.unit)
            self.assertTrue(item.url.startswith("https://www.nccu.edu.tw/p/"))


class AcademicAffairsNewsTest(unittest.TestCase):
    def setUp(self):
        self.items = parse.parse_joomla_list(fixture("aca_news_all"), ACA)

    def test_fifteen_rows_newest_first(self):
        self.assertEqual(len(self.items), 15)
        dates = [i.date for i in self.items]
        self.assertEqual(dates, sorted(dates, reverse=True))
        self.assertEqual((dates[0], dates[-1]), (date(2026, 11, 24), date(2026, 8, 19)))

    def test_the_unit_comes_from_the_link_and_four_rows_have_none(self):
        self.assertEqual(self.items[0].unit, "通識教育中心")
        self.assertEqual(self.items[1].unit, "註冊組")
        self.assertEqual(sum(1 for i in self.items if not i.unit), 4)

    def test_links_are_absolute(self):
        for item in self.items:
            self.assertTrue(item.url.startswith("https://aca.nccu.edu.tw/zh/"), item.url)

    def test_unit_from_a_link(self):
        cases = {
            "https://aca.nccu.edu.tw/zh/最新消息/註冊組-2/5839-x": "註冊組",
            "https://aca.nccu.edu.tw/zh/最新消息/139-教學發展中心/5834-x": "教學發展中心",
            "https://aca.nccu.edu.tw/zh/最新消息/招生辦公室/5267-x": "招生辦公室",
            "https://aca.nccu.edu.tw/zh/關於本處/教務活動行事曆-關於本處/x-11": "",
            "https://aca.nccu.edu.tw/zh/最新消息": "",
        }
        for url, unit in cases.items():
            self.assertEqual(parse._joomla_unit(url), unit, url)


class ActivityListTest(unittest.TestCase):
    def setUp(self):
        self.items = parse.parse_moltke_events(fixture("moltke_conference_list"), MOLTKE)

    def test_ninety_three_events_each_once(self):
        self.assertEqual(len(self.items), 93)
        self.assertEqual(len({i.url for i in self.items}), 93)

    def test_the_first_event(self):
        first = self.items[0]
        self.assertEqual(first.title, "115-1學期藝中表演節目─故事工廠《3個諸葛亮》11/25 場次1")
        self.assertEqual(first.date, date(2026, 11, 25))
        self.assertEqual(first.kind, "event")
        self.assertEqual(first.category, "藝文活動")
        self.assertEqual(first.place, "藝文中心3樓 視聽館")
        self.assertEqual(first.time, "115年11月25日(三)，19:30-21:10")
        self.assertEqual(first.unit, "")
        self.assertIn("conferenceID=X26693", first.url)

    def test_every_event_has_a_time_kept_as_the_page_writes_it(self):
        self.assertTrue(all(i.time for i in self.items))
        self.assertIn("115年12月05日(六)10：00-12：00；13：30-16：30 每場5小時", [i.time for i in self.items])

    def test_dates_run_from_today_forward(self):
        dates = [i.date for i in self.items]
        self.assertEqual(dates, sorted(dates))
        self.assertEqual((dates[0], dates[-1]), (date(2026, 11, 25), date(2026, 12, 29)))

    def test_an_event_linked_twice_is_one_item(self):
        html = """<div class="container"><div class="row my-3">
            <h4><a href="registration.do?action=conferenceInfo&conferenceID=A1">Talk</a></h4>
            <i class="fa-calendar-days"></i>2026/12/01 (二)
            <a href="registration.do?action=conferenceInfo&conferenceID=A1">detail</a></div></div>"""
        items = parse.parse_moltke_events(html, MOLTKE)
        self.assertEqual([(i.title, i.date, i.time, i.place) for i in items], [("Talk", date(2026, 12, 1), "", "")])


class PagesThatAreNotListsTest(unittest.TestCase):
    def test_pages_without_items_give_an_empty_list_for_every_parser(self):
        for name in ("aca_news_root", "www_home", "aca_home"):
            for parser_name, parser in parse.PARSERS.items():
                self.assertEqual(parser(fixture(name), "https://x.nccu.edu.tw/"), [], f"{name} with {parser_name}")

    def test_empty_and_broken_input(self):
        for parser in parse.PARSERS.values():
            self.assertEqual(parser("", "https://x.nccu.edu.tw/"), [])
            self.assertEqual(parser("<html><body><table><tr><td>", "https://x.nccu.edu.tw/"), [])


class RowsWithMissingPartsTest(unittest.TestCase):
    def test_a_row_without_a_link_is_skipped_and_a_row_without_a_date_keeps_none(self):
        html = """<table class="listTB"><tr>
            <td data-th="日期">2026-11-01</td><td data-th="標題">no link here</td><td data-th="單位名稱">A</td></tr>
          <tr><td data-th="日期">soon</td><td data-th="標題"><a href="/p/1.php">title</a></td><td data-th="單位名稱">B</td></tr></table>"""
        items = parse.parse_jl_table(html, "https://www.nccu.edu.tw/x")
        self.assertEqual([(i.title, i.date, i.unit) for i in items], [("title", None, "B")])


if __name__ == "__main__":
    unittest.main()
