"""
Offline tests of the window filter, the pinned rows, the fill rule and the coverage, on small made-up item lists.

Run from the repository root:  python -m unittest rag.capabilities.recent.tests.test_organize
"""

import unittest
from datetime import date, timedelta

from rag.capabilities.recent.organize import IN_WINDOW_CAP, MINIMUM_SHOWN, organize
from rag.capabilities.recent.parse import Item
from rag.capabilities.recent.timeintent import Window

TODAY = date(2026, 11, 25)
WEEK = Window(date(2026, 11, 19), TODAY, "span")


def news(title: str, day: date | None, pinned: bool = False) -> Item:
    return Item(title=title, url=f"https://www.nccu.edu.tw/{title}", date=day, kind="announcement", pinned=pinned)


def event(title: str, day: date | None) -> Item:
    return Item(title=title, url=f"https://moltke.nccu.edu.tw/{title}", date=day, kind="event")


def titles(items):
    return [i.title for i in items]


class WindowTest(unittest.TestCase):
    def test_inside_the_window_newest_first(self):
        items = [news("a", date(2026, 11, 20)), news("b", date(2026, 11, 25)), news("c", date(2026, 11, 23)), news("d", date(2026, 11, 24))]
        sel = organize(items, WEEK, "announcement")
        self.assertEqual(titles(sel.in_window), ["b", "d", "c", "a"])
        self.assertEqual((sel.in_window_total, sel.more, sel.added), (4, 0, []))

    def test_edges_of_the_window_are_inside(self):
        sel = organize([news("first", WEEK.start), news("last", WEEK.end), news("before", WEEK.start - timedelta(days=1))], WEEK, "announcement")
        self.assertEqual({i.title for i in sel.in_window}, {"first", "last"})

    def test_the_cap_cuts_the_list_and_counts_the_rest(self):
        sel = organize([news(f"n{i}", TODAY) for i in range(IN_WINDOW_CAP + 4)], WEEK, "announcement")
        self.assertEqual((len(sel.in_window), sel.in_window_total, sel.more), (IN_WINDOW_CAP, IN_WINDOW_CAP + 4, 4))

    def test_same_date_keeps_the_order_of_the_page(self):
        sel = organize([news("x", TODAY), news("y", TODAY), news("z", TODAY)], WEEK, "announcement")
        self.assertEqual(titles(sel.in_window), ["x", "y", "z"])

    def test_an_announcement_dated_after_today_is_not_shown(self):
        sel = organize([news("future", date(2026, 12, 25)), news("in", TODAY)], WEEK, "announcement", today=TODAY)
        self.assertEqual(titles(sel.shown()), ["in"])

    def test_undated_items_are_counted_and_not_shown(self):
        sel = organize([news("none", None), news("in", TODAY)], WEEK, "announcement")
        self.assertEqual((sel.undated, sel.total), (1, 2))
        self.assertEqual(titles(sel.shown()), ["in"])

    def test_an_empty_list(self):
        sel = organize([], WEEK, "announcement")
        self.assertEqual((sel.total, sel.shown(), sel.more, sel.coverage, sel.disclose), (0, [], 0, "unknown", True))


class FillTest(unittest.TestCase):
    def test_too_few_inside_are_filled_with_the_newest_older_ones(self):
        items = [news("in", date(2026, 11, 24)), news("old1", date(2026, 11, 10)), news("old3", date(2026, 9, 1)), news("old2", date(2026, 10, 1))]
        sel = organize(items, WEEK, "announcement")
        self.assertEqual(titles(sel.in_window), ["in"])
        self.assertEqual(titles(sel.added), ["old1", "old2"])
        self.assertEqual(len(sel.shown()), MINIMUM_SHOWN)

    def test_nothing_inside_fills_all_three(self):
        sel = organize([news(f"o{i}", date(2026, 10, 1 + i)) for i in range(5)], WEEK, "announcement")
        self.assertEqual(sel.in_window, [])
        self.assertEqual(titles(sel.added), ["o4", "o3", "o2"])

    def test_not_enough_older_items_shows_what_there_is(self):
        sel = organize([news("only", date(2026, 11, 1))], WEEK, "announcement")
        self.assertEqual(titles(sel.shown()), ["only"])


class NearestFillTest(unittest.TestCase):
    """The fill takes the items nearest to the window, on either side, so a day in the middle of the list is served by the days around it."""

    def test_announcements_around_a_past_day_come_from_both_sides(self):
        window = Window(date(2026, 10, 14), date(2026, 10, 14), "explicit")
        items = [news("sep17", date(2026, 9, 17)), news("oct6", date(2026, 10, 6)), news("oct15", date(2026, 10, 15)), news("oct16", date(2026, 10, 16)), news("nov1", date(2026, 11, 1))]
        sel = organize(items, window, "announcement", today=TODAY)
        self.assertEqual(titles(sel.added), ["oct15", "oct16", "oct6"])
        self.assertEqual(titles(sel.shown()), ["oct16", "oct15", "oct6"])

    def test_events_around_a_day_with_none_come_from_both_sides(self):
        window = Window(date(2026, 12, 6), date(2026, 12, 6), "explicit")
        items = [event("d5a", date(2026, 12, 5)), event("d5b", date(2026, 12, 5)), event("d7a", date(2026, 12, 7)), event("d7b", date(2026, 12, 7)), event("d7c", date(2026, 12, 7))]
        sel = organize(items, window, "event", today=TODAY)
        self.assertEqual(titles(sel.added), ["d5a", "d7a", "d5b"])
        self.assertEqual(titles(sel.shown()), ["d5a", "d5b", "d7a"])

    def test_equally_near_items_take_turns_starting_with_the_earlier_side(self):
        window = Window(date(2026, 12, 6), date(2026, 12, 6), "explicit")
        items = [event("later", date(2026, 12, 7)), event("earlier", date(2026, 12, 5))]
        sel = organize(items, window, "event", today=TODAY)
        self.assertEqual(titles(sel.added), ["earlier", "later"])

    def test_a_nearer_item_wins_over_a_farther_one_on_the_other_side(self):
        window = Window(date(2026, 12, 10), date(2026, 12, 10), "explicit")
        items = [event("far", date(2026, 12, 20)), event("near", date(2026, 12, 11)), event("mid", date(2026, 12, 8))]
        self.assertEqual(titles(organize(items, window, "event", today=TODAY).added), ["near", "mid", "far"])

    def test_when_only_one_side_has_items_they_all_come_from_it(self):
        window = Window(TODAY, TODAY, "today")
        sel = organize([event(f"e{i}", date(2026, 12, 1 + i)) for i in range(5)], window, "event", today=TODAY)
        self.assertEqual(titles(sel.added), ["e0", "e1", "e2"])

    def test_the_distance_is_measured_from_the_closest_day_of_a_range(self):
        window = Window(date(2026, 12, 3), date(2026, 12, 6), "explicit")
        items = [event("before", date(2026, 12, 2)), event("after", date(2026, 12, 8)), event("far", date(2026, 12, 20))]
        sel = organize(items, window, "event", today=TODAY)
        self.assertEqual(titles(sel.added), ["before", "after", "far"])

    def test_an_item_already_shown_is_not_added_again(self):
        window = Window(date(2026, 12, 6), date(2026, 12, 6), "explicit")
        items = [news("in", date(2026, 12, 6)), news("pinned", date(2026, 12, 5), pinned=True), news("other", date(2026, 12, 4))]
        sel = organize(items, window, "announcement", today=date(2026, 12, 31))
        self.assertEqual(titles(sel.shown()).count("pinned"), 1)
        self.assertEqual(titles(sel.added), ["other"])

    def test_without_today_nothing_is_left_out_for_being_too_new(self):
        window = Window(date(2026, 10, 14), date(2026, 10, 14), "explicit")
        sel = organize([news("future", date(2026, 12, 25))], window, "announcement")
        self.assertEqual(titles(sel.added), ["future"])


class PinnedTest(unittest.TestCase):
    def test_a_pinned_row_outside_the_window_is_shown_and_sorted_by_its_date(self):
        items = [news("pinned", date(2026, 11, 16), pinned=True), news("a", date(2026, 11, 25)), news("b", date(2026, 11, 24)), news("c", date(2026, 11, 23))]
        sel = organize(items, WEEK, "announcement")
        self.assertEqual(titles(sel.pinned_extra), ["pinned"])
        self.assertEqual(titles(sel.shown()), ["a", "b", "c", "pinned"])

    def test_a_pinned_row_counts_toward_the_minimum(self):
        items = [news("pinned", date(2026, 11, 1), pinned=True), news("in", TODAY), news("older", date(2026, 11, 10)), news("oldest", date(2026, 11, 2))]
        sel = organize(items, WEEK, "announcement")
        self.assertEqual(titles(sel.shown()), ["in", "older", "pinned"])
        self.assertEqual(titles(sel.added), ["older"])

    def test_a_pinned_row_inside_the_window_is_shown_once(self):
        sel = organize([news("pinned", TODAY, pinned=True), news("a", TODAY), news("b", TODAY), news("c", TODAY)], WEEK, "announcement")
        self.assertEqual(titles(sel.shown()).count("pinned"), 1)
        self.assertEqual(sel.pinned_extra, [])

    def test_a_pinned_row_inside_the_window_but_beyond_the_cap_is_still_shown(self):
        items = [news(f"n{i}", TODAY) for i in range(IN_WINDOW_CAP)] + [news("pinned", date(2026, 11, 20), pinned=True)]
        sel = organize(items, WEEK, "announcement")
        self.assertIn("pinned", titles(sel.shown()))

    def test_there_is_no_limit_on_pinned_rows(self):
        items = [news(f"p{i}", date(2026, 9, 1 + i), pinned=True) for i in range(6)] + [news("in", TODAY)]
        sel = organize(items, WEEK, "announcement")
        self.assertEqual(len(sel.pinned_extra), 6)

    def test_a_pinned_row_older_than_the_window_is_not_an_added_fill(self):
        sel = organize([news("pinned", date(2026, 11, 1), pinned=True), news("a", TODAY), news("b", TODAY), news("c", TODAY)], WEEK, "announcement")
        self.assertEqual(sel.added, [])
        self.assertIn("pinned", titles(sel.shown()))


class LatestTest(unittest.TestCase):
    def test_no_window_shows_the_newest_items(self):
        items = [news(f"n{i}", TODAY - timedelta(days=i)) for i in range(IN_WINDOW_CAP + 3)]
        sel = organize(items, None, "announcement")
        self.assertEqual(titles(sel.in_window), [f"n{i}" for i in range(IN_WINDOW_CAP)])
        self.assertEqual((sel.coverage, sel.disclose, sel.more, sel.added), ("latest", False, 3, []))

    def test_no_window_still_shows_a_pinned_row_beyond_the_cap(self):
        items = [news(f"n{i}", TODAY - timedelta(days=i)) for i in range(IN_WINDOW_CAP + 3)]
        items.append(news("pinned", TODAY - timedelta(days=90), pinned=True))
        sel = organize(items, None, "announcement")
        self.assertEqual(titles(sel.pinned_extra), ["pinned"])
        self.assertEqual(titles(sel.shown())[-1], "pinned")

    def test_no_window_fills_nothing_when_the_page_is_short(self):
        sel = organize([news("a", TODAY)], None, "announcement")
        self.assertEqual((titles(sel.shown()), sel.added, sel.disclose), (["a"], [], False))

    def test_no_window_and_nothing_to_show_must_say_so(self):
        sel = organize([], None, "announcement")
        self.assertEqual((sel.coverage, sel.disclose), ("unknown", True))

    def test_for_events_the_soonest_come_first(self):
        sel = organize([event("late", date(2026, 12, 20)), event("soon", date(2026, 11, 26))], None, "event")
        self.assertEqual(titles(sel.in_window), ["soon", "late"])


class CoverageOfAnnouncementsTest(unittest.TestCase):
    """A page whose unpinned rows run from 2026-11-21 to 2026-11-25, as the first page of the campus announcements did."""

    def setUp(self):
        self.items = [news(f"d{d}", date(2026, 11, d)) for d in range(21, 26)] + [news("pinned", date(2026, 11, 16), pinned=True)]

    def run_window(self, start, end, kind):
        return organize(self.items, Window(start, end, kind), "announcement")

    def test_a_window_inside_the_page_is_full_and_needs_no_words(self):
        sel = self.run_window(date(2026, 11, 23), TODAY, "week")
        self.assertEqual((sel.coverage, sel.disclose, sel.covered_from), ("full", False, date(2026, 11, 21)))

    def test_today_is_full_even_when_there_is_nothing_today(self):
        # The page runs back to 11-21, so a day as new as today lies well inside it and "nothing today" can be said.
        sel = organize([news("old", date(2026, 11, 21))], Window(TODAY, TODAY, "today"), "announcement")
        self.assertEqual((sel.coverage, sel.disclose, sel.in_window), ("full", False, []))

    def test_a_span_that_reaches_back_further_is_partial_and_not_disclosed(self):
        sel = self.run_window(date(2026, 11, 19), TODAY, "span")
        self.assertEqual((sel.coverage, sel.disclose), ("partial", False))

    def test_a_named_date_that_is_partly_covered_is_disclosed(self):
        sel = self.run_window(date(2026, 11, 15), date(2026, 11, 22), "explicit")
        self.assertEqual((sel.coverage, sel.disclose), ("partial", True))

    def test_a_named_date_older_than_the_page_is_none_and_disclosed(self):
        sel = self.run_window(date(2026, 10, 14), date(2026, 10, 14), "explicit")
        self.assertEqual((sel.coverage, sel.disclose), ("none", True))

    def test_the_oldest_date_on_the_page_is_not_trusted(self):
        sel = self.run_window(date(2026, 11, 21), TODAY, "week")
        self.assertEqual(sel.coverage, "partial")
        self.assertEqual(self.run_window(date(2026, 11, 22), TODAY, "week").coverage, "full")

    def test_a_day_newer_than_everything_the_page_holds_in_its_past_is_none_even_for_a_relative_word(self):
        sel = self.run_window(date(2026, 11, 20), date(2026, 11, 20), "yesterday")
        self.assertEqual((sel.coverage, sel.disclose), ("none", True))

    def test_the_pinned_row_does_not_set_the_coverage(self):
        self.assertEqual(organize(self.items, Window(date(2026, 11, 17), TODAY, "span"), "announcement").covered_from, date(2026, 11, 21))

    def test_a_page_with_only_pinned_or_undated_rows_is_unknown(self):
        sel = organize([news("p", date(2026, 11, 1), pinned=True), news("u", None)], WEEK, "announcement")
        self.assertEqual((sel.coverage, sel.disclose), ("unknown", True))

    def test_the_total_is_only_a_lower_bound_when_the_coverage_is_partial(self):
        sel = self.run_window(date(2026, 11, 1), TODAY, "span")
        self.assertEqual((sel.coverage, sel.in_window_total), ("partial", 6))   # the five rows and the pinned one, whatever the page held beyond


class EventsTest(unittest.TestCase):
    def setUp(self):
        self.events = [event(f"e{d}", date(2026, 12, d)) for d in (1, 2, 3, 4, 5)] + [event("today", TODAY)]

    def test_inside_the_window_soonest_first(self):
        window = Window(TODAY, date(2026, 11, 27), "explicit")
        sel = organize([event("late", date(2026, 11, 27)), event("early", TODAY), event("mid", date(2026, 11, 26))], window, "event", today=TODAY)
        self.assertEqual(titles(sel.in_window), ["early", "mid", "late"])

    def test_too_few_inside_are_filled_with_the_soonest_later_ones(self):
        sel = organize(self.events, Window(TODAY, TODAY, "today"), "event", today=TODAY)
        self.assertEqual(titles(sel.in_window), ["today"])
        self.assertEqual(titles(sel.added), ["e1", "e2"])

    def test_nothing_today_lists_the_soonest_upcoming(self):
        sel = organize([event(f"e{i}", date(2026, 12, 1 + i)) for i in range(5)], Window(TODAY, TODAY, "today"), "event", today=TODAY)
        self.assertEqual(sel.in_window, [])
        self.assertEqual(titles(sel.added), ["e0", "e1", "e2"])
        self.assertEqual((sel.coverage, sel.disclose), ("full", False))   # the list starts today, so there really is nothing today

    def test_events_before_the_window_are_never_added(self):
        sel = organize([event("past", date(2026, 11, 1))], Window(TODAY, TODAY, "today"), "event", today=TODAY)
        self.assertEqual(sel.shown(), [])

    def test_a_window_in_the_past_is_not_covered_by_an_event_list(self):
        sel = organize(self.events, Window(date(2026, 10, 14), date(2026, 10, 14), "explicit"), "event", today=TODAY)
        self.assertEqual((sel.coverage, sel.disclose), ("none", True))

    def test_a_window_beyond_the_last_event_is_not_covered(self):
        sel = organize(self.events, Window(date(2027, 1, 10), date(2027, 1, 10), "explicit"), "event", today=TODAY)
        self.assertEqual((sel.coverage, sel.disclose), ("none", True))

    def test_the_last_date_of_the_list_is_not_trusted(self):
        sel = organize(self.events, Window(date(2026, 12, 3), date(2026, 12, 5), "explicit"), "event", today=TODAY)
        self.assertEqual((sel.coverage, sel.disclose), ("partial", True))

    def test_a_week_that_began_before_today_is_partial_and_not_disclosed(self):
        sel = organize(self.events, Window(date(2026, 11, 23), date(2026, 11, 27), "week"), "event", today=TODAY)
        self.assertEqual((sel.coverage, sel.disclose), ("partial", False))


class KindsTest(unittest.TestCase):
    def test_a_mixed_list_is_split_by_kind(self):
        items = [news("n", TODAY), event("e", TODAY)]
        self.assertEqual(titles(organize(items, WEEK, "announcement").shown()), ["n"])
        self.assertEqual(titles(organize(items, WEEK, "event", today=TODAY).shown()), ["e"])
        self.assertEqual(organize(items, WEEK, "event").total, 1)


if __name__ == "__main__":
    unittest.main()
