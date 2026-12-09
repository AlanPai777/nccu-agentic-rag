"""
rag/capabilities/recent/timeintent.py
The time window that a question about recent news means, worked out against a known "today".

    今天 / 剛剛        today only
    昨天              yesterday only
    本週 / 這週        Monday of this week up to today
    本月 / 這個月      the first of this month up to today
    最近三天, 近7天, 過去兩週, 一週內, 近一個月   that many days (a week is 7 days, a month 30) ending today, today included
    10/14, 10月14日, 115年10月14日, 2026年10月14日, 2026-10-14   that day (several dates: from the earliest to the latest)

A question that only says 最近, 近期 or 最新 names no period. It gets no window: parse_window returns None and the caller shows the
newest items. The page already lists the newest first, so nothing needs to be worked out, and nothing can be missed.

An explicit date wins over a relative word, and a relative word wins over a span of days. A date without a year takes the year of
"today". Years of two or three digits are read as years of the Republic of China (add 1911). Everything is in whole days, in the
date of Asia/Taipei that the caller passes in.

A week as 7 days, a month as 30 days, and "剛剛" meaning today are choices, not measurements.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, timedelta

# When a question names several of these, the first one in this order decides. They are ordered from the narrowest window, because
# the narrowest one is the most specific thing the asker said.
_RELATIVE_ORDER = (
    ("today", ("今天", "今日", "剛剛")),
    ("yesterday", ("昨天", "昨日")),
    ("week", ("本週", "這週", "本周", "這周", "這禮拜", "本禮拜")),
    ("month", ("本月", "這個月", "這月")),
)

# These name no period, so they give no window. They still tell the router that the question is about news.
_VAGUE_WORDS = ("最近", "近期", "最新")

_NUMBER = r"(?:\d{1,3}|[零〇一二兩两三四五六七八九十]{1,3})"
_UNITS = r"天|日|個?週|個?周|個?星期|個?禮拜|個?月"
# A span needs a cue, either a word in front ("最近", "近", "過去", "這") or one behind ("內", "以來"). A bare "3天" could be anything.
_SPAN = re.compile(
    rf"(?:最近|近|過去|這)\s*(?P<n1>{_NUMBER})\s*(?P<unit1>{_UNITS})"
    rf"|(?P<n2>{_NUMBER})\s*(?P<unit2>{_UNITS})\s*(?:內|以來)"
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

_CN_DIGITS = {"零": 0, "〇": 0, "一": 1, "二": 2, "兩": 2, "两": 2, "三": 3, "四": 4, "五": 5, "六": 6, "七": 7, "八": 8, "九": 9}


@dataclass(frozen=True)
class Window:
    start: date          # first day, included
    end: date            # last day, included
    kind: str            # "explicit", "today", "yesterday", "week", "month" or "span"

    def contains(self, day: date) -> bool:
        return self.start <= day <= self.end


def resolve_today(today: str | None) -> date:
    """The date to work against. A missing value falls back to the clock, so a caller that has no "today" still gets a real one."""
    if today:
        return date.fromisoformat(today)
    from rag.live.clock import today_taipei  # imported here so that this module stays free of the live package until it is needed
    return date.fromisoformat(today_taipei())


def _number(text: str) -> int | None:
    """A count written in digits or in Chinese numerals up to 99, or None when it is not one."""
    if text.isdigit():
        return int(text)
    if "十" in text:
        head, _, tail = text.partition("十")
        tens = _CN_DIGITS.get(head) if head else 1
        ones = _CN_DIGITS.get(tail) if tail else 0
        return None if tens is None or ones is None else tens * 10 + ones
    return _CN_DIGITS.get(text)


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


def _span_days(query: str) -> int | None:
    """The number of days of a span such as 最近三天 or 兩週內, or None when the question holds none."""
    for m in _SPAN.finditer(query):
        count = _number(m.group("n1") or m.group("n2"))
        unit = m.group("unit1") or m.group("unit2")
        if not count:
            continue
        if unit in ("天", "日"):
            return count
        return count * (30 if unit.endswith("月") else 7)
    return None


def has_time_expression(query: str) -> bool:
    """True when the question says when, by a date, a relative word, a span or a vague word like 最近. The router uses it to tell a
    question about news from one about a rule that happens to contain a topic word."""
    return bool(
        _explicit_dates(query, date(2000, 1, 1)) or _relative_kind(query) or _span_days(query) or any(w in query for w in _VAGUE_WORDS)
    )


def parse_window(query: str, today: date) -> Window | None:
    """The window the question names, or None when it names no period (the caller then shows the newest items)."""
    dates = _explicit_dates(query, today)
    if dates:
        return Window(min(dates), max(dates), "explicit")
    kind = _relative_kind(query)
    if kind == "today":
        return Window(today, today, "today")
    if kind == "yesterday":
        day = today - timedelta(days=1)
        return Window(day, day, "yesterday")
    if kind == "week":
        return Window(today - timedelta(days=today.weekday()), today, "week")
    if kind == "month":
        return Window(today.replace(day=1), today, "month")
    days = _span_days(query)
    if days:
        return Window(today - timedelta(days=days - 1), today, "span")
    return None
