"""
Offline tests of the window filter and the fill rule, on small made-up item lists.

Run from the repository root:  python -m unittest rag.capabilities.recent.tests.test_organize
"""

import unittest
from datetime import date, timedelta

from rag.capabilities.recent.organize import IN_WINDOW_CAP, MINIMUM_SHOWN, organize
from rag.capabilities.recent.parse import Item
from rag.capabilities.recent.timeintent import Window

TODAY = date(2026, 11, 25)
WEEK = Window(date(2026, 11, 19), TODAY, "recent")


def news(title: str, day: date | None, **kw) -> Item:
    return Item(title=title, url=f"https://www.nccu.edu.tw/{title}", date=day, kind="announcement", **kw)


def event(title: str, day: date | None) -> Item:
    return Item(title=title, url=f"https://moltke.nccu.edu.tw/{title}", date=day, kind="event")


class AnnouncementsTest(unittest.TestCase):
    def test_inside_the_window_newest_first(self):
        items = [news("a", date(2026, 11, 20)), news("b", date(2026, 11, 25)), news("c", date(2026, 11, 23)), news("d", date(2026, 11, 24))]
        sel = organize(items, WEEK, "announcement")
        self.assertEqual([i.title for i in sel.in_window], ["b", "d", "c", "a"])
        self.assertEqual((sel.in_window_total, sel.more, sel.added), (4, 0, []))

    def test_edges_of_the_window_are_inside(self):
        sel = organize([news("first", WEEK.start), news("last", WEEK.end), news("before", WEEK.start - timedelta(days=1))], WEEK, "announcement")
        self.assertEqual({i.title for i in sel.in_window}, {"first", "last"})

    def test_the_cap_cuts_the_list_and_counts_the_rest(self):
        items = [news(f"n{i}", TODAY) for i in range(IN_WINDOW_CAP + 4)]
        sel = organize(items, WEEK, "announcement")
        self.assertEqual((len(sel.in_window), sel.in_window_total, sel.more), (IN_WINDOW_CAP, IN_WINDOW_CAP + 4, 4))
        self.assertEqual(sel.added, [])

    def test_too_few_inside_are_filled_with_the_newest_older_ones(self):
        items = [news("in", date(2026, 11, 24)), news("old1", date(2026, 11, 10)), news("old3", date(2026, 9, 1)), news("old2", date(2026, 10, 1))]
        sel = organize(items, WEEK, "announcement")
        self.assertEqual([i.title for i in sel.in_window], ["in"])
        self.assertEqual([i.title for i in sel.added], ["old1", "old2"])
        self.assertEqual(len(sel.shown()), MINIMUM_SHOWN)

    def test_nothing_inside_fills_all_three(self):
        items = [news(f"o{i}", date(2026, 10, 1 + i)) for i in range(5)]
        sel = organize(items, WEEK, "announcement")
        self.assertEqual(sel.in_window, [])
        self.assertEqual([i.title for i in sel.added], ["o4", "o3", "o2"])

    def test_not_enough_older_items_shows_what_there_is(self):
        sel = organize([news("only", date(2026, 11, 1))], WEEK, "announcement")
        self.assertEqual([i.title for i in sel.shown()], ["only"])

    def test_items_dated_after_the_window_are_not_announcements_of_the_past(self):
        sel = organize([news("future", date(2026, 12, 25)), news("in", TODAY)], WEEK, "announcement")
        self.assertEqual([i.title for i in sel.shown()], ["in"])

    def test_undated_items_are_counted_and_not_shown(self):
        sel = organize([news("none", None), news("in", TODAY)], WEEK, "announcement")
        self.assertEqual((sel.undated, sel.total), (1, 2))
        self.assertEqual([i.title for i in sel.shown()], ["in"])

    def test_same_date_keeps_the_order_of_the_page(self):
        items = [news("x", TODAY), news("y", TODAY), news("z", TODAY)]
        self.assertEqual([i.title for i in organize(items, WEEK, "announcement").in_window], ["x", "y", "z"])

    def test_a_pinned_row_with_an_old_date_does_not_stay_first(self):
        items = [news("pinned", date(2026, 11, 20), pinned=True), news("newer", date(2026, 11, 25))]
        self.assertEqual([i.title for i in organize(items, WEEK, "announcement").in_window], ["newer", "pinned"])

    def test_a_pinned_row_older_than_the_window_is_only_a_fill(self):
        items = [news("pinned", date(2026, 11, 1), pinned=True), news("a", TODAY), news("b", TODAY), news("c", TODAY)]
        sel = organize(items, WEEK, "announcement")
        self.assertEqual(sel.added, [])
        self.assertNotIn("pinned", [i.title for i in sel.shown()])


class EventsTest(unittest.TestCase):
    def test_inside_the_window_soonest_first(self):
        window = Window(TODAY, date(2026, 11, 27), "explicit")
        items = [event("late", date(2026, 11, 27)), event("early", TODAY), event("mid", date(2026, 11, 26))]
        sel = organize(items, window, "event")
        self.assertEqual([i.title for i in sel.in_window], ["early", "mid", "late"])

    def test_too_few_inside_are_filled_with_the_soonest_later_ones(self):
        window = Window(TODAY, TODAY, "today")
        items = [event("today", TODAY), event("d3", date(2026, 12, 3)), event("d1", date(2026, 12, 1)), event("d2", date(2026, 12, 2)), event("d4", date(2026, 12, 4))]
        sel = organize(items, window, "event")
        self.assertEqual([i.title for i in sel.in_window], ["today"])
        self.assertEqual([i.title for i in sel.added], ["d1", "d2"])

    def test_nothing_today_lists_the_soonest_upcoming(self):
        window = Window(TODAY, TODAY, "today")
        sel = organize([event(f"e{i}", date(2026, 12, 1 + i)) for i in range(5)], window, "event")
        self.assertEqual(sel.in_window, [])
        self.assertEqual([i.title for i in sel.added], ["e0", "e1", "e2"])

    def test_events_before_the_window_are_never_added(self):
        window = Window(TODAY, TODAY, "today")
        sel = organize([event("past", date(2026, 11, 1))], window, "event")
        self.assertEqual(sel.shown(), [])


class KindsTest(unittest.TestCase):
    def test_a_mixed_list_is_split_by_kind(self):
        items = [news("n", TODAY), event("e", TODAY)]
        self.assertEqual([i.title for i in organize(items, WEEK, "announcement").shown()], ["n"])
        self.assertEqual([i.title for i in organize(items, WEEK, "event").shown()], ["e"])
        self.assertEqual(organize(items, WEEK, "event").total, 1)

    def test_an_empty_list(self):
        sel = organize([], WEEK, "announcement")
        self.assertEqual((sel.total, sel.shown(), sel.more), (0, [], 0))


if __name__ == "__main__":
    unittest.main()
