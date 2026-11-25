"""
rag/capabilities/recent/timeintent.py
The time window that a question about recent news means, worked out against a known "today".

    今天             today only
    昨天             yesterday only
    本週 / 這週      Monday of this week up to today
    最近 / 近期 / 最新   the last RECENT_DAYS days, today included
    剛剛             today only
    10/14, 10月14日, 115年10月14日, 2026年10月14日, 2026-10-14   that day (several dates: from the earliest to the latest)

An explicit date wins over a relative word. A date without a year takes the year of "today". Years of two or three digits are read
as years of the Republic of China (add 1911). Everything is in whole days, in the date of Asia/Taipei that the caller passes in.

The window sizes for "最近", "近期", "最新" and the choice that "剛剛" means today are choices, not measurements. They only decide what
counts as "inside the window", and the fill rule in organize.py shows older items anyway when the window holds too few.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, timedelta

# A choice: a week is long enough to hold a few items on a quiet site and short enough to still mean "recent".
RECENT_DAYS = 7

# When a question names several relative words, the first one in this order decides. They are ordered from the narrowest window,
# because the narrowest one is the most specific thing the asker said.
_RELATIVE_ORDER = (
    ("today", ("今天", "今日")),
    ("today", ("剛剛",)),
    ("yesterday", ("昨天", "昨日")),
    ("week", ("本週", "這週", "本周", "這周", "這禮拜", "本禮拜")),
    ("recent", ("最近", "近期", "最新")),
)

# One alternative per way of writing a date. The alternatives are tried left to right at each position, so a date with a year is
# taken whole and its month and day are not read a second time. A bare "3/4" is read as a date, which is wrong for a fraction,
# and that is accepted because a question about news rarely holds a fraction.
_EXPLICIT = re.compile(
    r"""
      (?P<ymd_y>\d{2,4})\s*年\s*(?P<ymd_m>\d{1,2})\s*月\s*(?P<ymd_d>\d{1,2})\s*[日號号]?
    | (?P<iso_y>\d{4})[/.\-](?P<iso_m>\d{1,2})[/.\-](?P<iso_d>\d{1,2})
    | (?P<md_m>\d{1,2})\s*月\s*(?P<md_d>\d{1,2})\s*[日號号]
    | (?<![\d/.\-])(?P<sl_m>\d{1,2})/(?P<sl_d>\d{1,2})(?![\d/])
    """,
    re.VERBOSE,
)


@dataclass(frozen=True)
class Window:
    start: date          # first day, included
    end: date            # last day, included
    kind: str            # "explicit", "today", "yesterday", "week", "recent" or "default"

    def contains(self, day: date) -> bool:
        return self.start <= day <= self.end


def resolve_today(today: str | None) -> date:
    """The date to work against. A missing value falls back to the clock, so a caller that has no "today" still gets a real one."""
    if today:
        return date.fromisoformat(today)
    from rag.live.clock import today_taipei  # imported here so that this module stays free of the live package until it is needed
    return date.fromisoformat(today_taipei())


def default_window(today: date) -> Window:
    """The window for a question that asks for news but names no time."""
    return Window(today - timedelta(days=RECENT_DAYS - 1), today, "default")


def _explicit_dates(query: str, today: date) -> list[date]:
    found: list[date] = []
    for m in _EXPLICIT.finditer(query):
        g = m.groupdict()
        if g["ymd_y"]:
            year, month, day = int(g["ymd_y"]), int(g["ymd_m"]), int(g["ymd_d"])
            if year < 1000:
                year += 1911
        elif g["iso_y"]:
            year, month, day = int(g["iso_y"]), int(g["iso_m"]), int(g["iso_d"])
        elif g["md_m"]:
            year, month, day = today.year, int(g["md_m"]), int(g["md_d"])
        else:
            year, month, day = today.year, int(g["sl_m"]), int(g["sl_d"])
        try:
            found.append(date(year, month, day))
        except ValueError:
            continue  # "13/45" and the like are not dates, so they are not read as one
    return found


def _relative_kind(query: str) -> str | None:
    for kind, words in _RELATIVE_ORDER:
        if any(w in query for w in words):
            return kind
    return None


def has_time_expression(query: str) -> bool:
    """True when the question says when, by a relative word or by a date. The router uses it to tell a question about news from one
    about a rule that happens to contain a topic word."""
    if _relative_kind(query):
        return True
    return bool(_explicit_dates(query, date(2000, 1, 1)))


def parse_window(query: str, today: date) -> Window | None:
    """The window the question names, or None when it names no time (the caller then uses default_window)."""
    dates = _explicit_dates(query, today)
    if dates:
        return Window(min(dates), max(dates), "explicit")
    kind = _relative_kind(query)
    if kind is None:
        return None
    if kind == "today":
        return Window(today, today, "today")
    if kind == "yesterday":
        day = today - timedelta(days=1)
        return Window(day, day, "yesterday")
    if kind == "week":
        return Window(today - timedelta(days=today.weekday()), today, "week")
    return Window(today - timedelta(days=RECENT_DAYS - 1), today, "recent")
