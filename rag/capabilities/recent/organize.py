"""
rag/capabilities/recent/organize.py
Items + the window of a question -> what to show, with the fill rule.

For announcements (publication dates):
    - the items inside the window, newest first, at most IN_WINDOW_CAP of them, and how many more there are
    - when fewer than MINIMUM_SHOWN are inside, the newest items from before the window are added to reach MINIMUM_SHOWN,
      and they are marked as added, so that the answer can say they are older than what was asked for

For events (dates on which the event takes place):
    - the same, with the soonest first, and the items added to reach MINIMUM_SHOWN are the soonest ones after the window

Items with no date cannot be placed in or out of the window, so they are not shown and are counted.
Items dated after the window's end are not announcements of the past and are left out of an announcement list.

The numbers are choices. IN_WINDOW_CAP keeps the text given to the model short. MINIMUM_SHOWN is "at least three" as the project
owner put it.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from rag.capabilities.recent.parse import Item
from rag.capabilities.recent.timeintent import Window

IN_WINDOW_CAP = 10
MINIMUM_SHOWN = 3


@dataclass
class Selection:
    in_window: list[Item] = field(default_factory=list)   # shown, inside the window
    in_window_total: int = 0                              # how many items are inside the window
    more: int = 0                                         # inside the window but cut off by the cap
    added: list[Item] = field(default_factory=list)       # shown although outside the window, to reach the minimum
    undated: int = 0                                      # items that carry no date
    total: int = 0                                        # items on the page

    def shown(self) -> list[Item]:
        return self.in_window + self.added


def organize(items: list[Item], window: Window, kind: str, cap: int = IN_WINDOW_CAP, minimum: int = MINIMUM_SHOWN) -> Selection:
    """`kind` is "announcement" or "event". Items of the other kind are ignored, so a mixed list can be passed in whole."""
    wanted = [it for it in items if it.kind == kind]
    dated = [it for it in wanted if it.date is not None]
    selection = Selection(total=len(wanted), undated=len(wanted) - len(dated))

    # sorted() is stable, so items with the same date keep the order of the page, and a pinned row stays ahead of its date mates.
    newest_first = kind == "announcement"
    ordered = sorted(dated, key=lambda it: it.date, reverse=newest_first)

    inside = [it for it in ordered if window.contains(it.date)]
    selection.in_window_total = len(inside)
    selection.in_window = inside[:cap]
    selection.more = len(inside) - len(selection.in_window)

    missing = minimum - len(selection.in_window)
    if missing > 0:
        if kind == "announcement":
            candidates = [it for it in ordered if it.date < window.start]          # older, newest first
        else:
            candidates = [it for it in ordered if it.date > window.end]            # later, soonest first
        selection.added = candidates[:missing]
    return selection
