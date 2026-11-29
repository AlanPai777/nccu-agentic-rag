"""
rag/capabilities/recent/organize.py
Items + the window of a question -> what to show, what the page covered, and whether the answer must say so.

What is shown
    - with a window: the items inside it, at most IN_WINDOW_CAP of them
    - with no window (the question only said 最近, 近期 or 最新): the newest IN_WINDOW_CAP items
    - items the site pins are always shown, with their dates, whether or not they fall inside the window or the cap
    - when fewer than MINIMUM_SHOWN items are shown, the items nearest to the window are added to reach MINIMUM_SHOWN and marked as
      added, so that the answer can say they are not from the period that was asked about. They may lie on either side of the window,
      because a question about a day in the middle of the list is best served by the days around it. When two items are equally near
      and lie on opposite sides, the two sides take turns, so that both are shown. An announcement dated after today is never added,
      and an event dated before today is never added, which is why `today` is passed in.
    Announcements are shown newest first. Events are shown soonest first, because an event list holds the events that are still to come.

What the page covered
    A list page holds only the newest announcements, so a window that reaches back further than the page does cannot be answered in
    full. The coverage is worked out from the dates on the page: "full" when the window lies inside what the page holds, "partial" when
    only part of it does, "none" when none of it does, "unknown" when the page holds no dated item, and "latest" when there was no window.
    The edge of the page is not trusted. Items of the oldest date on the page may go on onto the next page, so a window that starts on
    that date is only partly covered.

    disclose is True when the answer must say what was not covered: when nothing of the window was covered, when nothing could be
    read, and when a date or a range of dates the asker named was only partly covered. A period like "the last 7 days" that is only
    partly covered needs no warning, because every item shown is still from that period. What the answer must never do then is call
    the shown items all there is, and in_window_total is only a lower bound.

Items with no date cannot be placed in or out of a window, so they are not shown and are counted.

The numbers are choices. IN_WINDOW_CAP keeps the text given to the model short. MINIMUM_SHOWN is "at least three" as the project
owner put it.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date

from rag.capabilities.recent.parse import Item
from rag.capabilities.recent.timeintent import Window

IN_WINDOW_CAP = 10
MINIMUM_SHOWN = 3


@dataclass
class Selection:
    in_window: list[Item] = field(default_factory=list)       # shown as the main items: inside the window, or the newest ones with no window
    in_window_total: int = 0                                  # how many items the page holds inside the window, a lower bound unless coverage is "full"
    more: int = 0                                             # on the page and in the main group, but cut off by the cap
    pinned_extra: list[Item] = field(default_factory=list)    # pinned items shown although they are not among the main items
    added: list[Item] = field(default_factory=list)           # shown although outside the window, to reach the minimum
    undated: int = 0                                          # items that carry no date
    total: int = 0                                            # items of the asked kind on the page
    covered_from: date | None = None                          # oldest date among the unpinned announcements, None for events
    coverage: str = "unknown"                                 # "latest", "full", "partial", "none" or "unknown"
    disclose: bool = False                                    # the answer must say what the page did not cover
    kind: str = "announcement"

    def shown(self) -> list[Item]:
        """Everything to show, announcements newest first and events soonest first. The sort is stable, so items with the same date
        keep the order of the page."""
        items = self.in_window + self.pinned_extra + self.added
        return sorted(items, key=lambda it: it.date, reverse=self.kind == "announcement")


def _coverage(dated: list[Item], window: Window, kind: str, today: date | None) -> tuple[str, date | None]:
    if kind == "announcement":
        unpinned = [it.date for it in dated if not it.pinned]
        if not unpinned:
            return "unknown", None
        oldest = min(unpinned)
        if window.end < oldest:
            return "none", oldest
        return ("full" if window.start > oldest else "partial"), oldest
    if not dated:
        return "unknown", None
    first, last = min(it.date for it in dated), max(it.date for it in dated)
    begins = today or first   # the list starts at today, so a day before the first event is covered when it is today or later
    if window.end < begins or window.start > last:
        return "none", None
    return ("full" if window.start >= begins and window.end < last else "partial"), None


def _nearest(ordered: list[Item], window: Window, taken: list[Item], missing: int, kind: str, today: date | None) -> list[Item]:
    """The `missing` items nearest to the window, on either side of it, leaving out the ones already shown. Nearness is the number of
    days between the item and the closest day of the window. Among items at the same distance the earlier side and the later side take
    turns, starting with the earlier side."""
    candidates: list[tuple[int, bool, Item]] = []
    for item in ordered:
        if window.contains(item.date) or item in taken:
            continue
        if today is not None and ((kind == "announcement" and item.date > today) or (kind == "event" and item.date < today)):
            continue
        earlier = item.date < window.start
        distance = (window.start - item.date).days if earlier else (item.date - window.end).days
        candidates.append((distance, earlier, item))

    chosen: list[Item] = []
    for distance in sorted({d for d, _, _ in candidates}):
        before = [item for d, earlier, item in candidates if d == distance and earlier]
        after = [item for d, earlier, item in candidates if d == distance and not earlier]
        while (before or after) and len(chosen) < missing:
            if before:
                chosen.append(before.pop(0))
            if after and len(chosen) < missing:
                chosen.append(after.pop(0))
        if len(chosen) >= missing:
            break
    return chosen


def organize(items: list[Item], window: Window | None, kind: str, cap: int = IN_WINDOW_CAP, minimum: int = MINIMUM_SHOWN,
             today: date | None = None) -> Selection:
    """`kind` is "announcement" or "event". Items of the other kind are ignored, so a mixed list can be passed in whole. `today` keeps
    the fill from adding an announcement of the future or an event of the past, and tells where an event list begins. Without it
    nothing is left out for being too new or too old."""
    wanted = [it for it in items if it.kind == kind]
    dated = [it for it in wanted if it.date is not None]
    selection = Selection(total=len(wanted), undated=len(wanted) - len(dated), kind=kind)

    # sorted() is stable, so items with the same date keep the order of the page.
    newest_first = kind == "announcement"
    ordered = sorted(dated, key=lambda it: it.date, reverse=newest_first)

    if window is None:
        selection.in_window = ordered[:cap]
        selection.in_window_total = len(ordered)
        selection.more = max(0, len(ordered) - cap)
        selection.pinned_extra = [it for it in ordered[cap:] if it.pinned]
        selection.coverage = "latest" if ordered else "unknown"
        selection.disclose = not ordered
        return selection

    inside = [it for it in ordered if window.contains(it.date)]
    selection.in_window = inside[:cap]
    selection.in_window_total = len(inside)
    selection.more = len(inside) - len(selection.in_window)
    selection.pinned_extra = [it for it in ordered if it.pinned and it not in selection.in_window]

    missing = minimum - len(selection.in_window) - len(selection.pinned_extra)
    if missing > 0:
        selection.added = _nearest(ordered, window, selection.in_window + selection.pinned_extra, missing, kind, today)

    selection.coverage, selection.covered_from = _coverage(dated, window, kind, today)
    selection.disclose = selection.coverage in ("none", "unknown") or (window.kind == "explicit" and selection.coverage == "partial")
    return selection
