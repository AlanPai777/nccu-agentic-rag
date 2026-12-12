"""Limits on how long and how many questions the assistant works on. Every one of them is off unless it is set (the old behaviour).

QUESTION_TIMEOUT_SECONDS: the longest a question may take, counted from the start of the request. A number of seconds; empty, 0, a negative number or
anything that is not a number means no limit. Only a question that is answered for real is held to it: an answer played back from the cache already
ends within seconds.
"""
from __future__ import annotations

import os

QUESTION_TIMEOUT_ENV = "QUESTION_TIMEOUT_SECONDS"


def question_timeout() -> float:
    """Seconds a question may take, or 0.0 for no limit. Read on every call, so a test (or an operator who restarts) changes it without a reload."""
    raw = os.environ.get(QUESTION_TIMEOUT_ENV, "").strip()
    try:
        seconds = float(raw)
    except ValueError:
        return 0.0
    return seconds if seconds > 0 and seconds == seconds and seconds != float("inf") else 0.0
