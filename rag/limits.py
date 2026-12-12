"""Limits on how long a question may take and how many are worked on at once. Every one of them is off unless it is set (the old behaviour).

Four numbers, each from the file `limits.json` (next to the answer cache, so in `data/cache/` under Docker), else from an environment variable, else the default:

    file key                   environment variable       default   meaning
    max_running                MAX_RUNNING_QUESTIONS      0 (off)   questions answered for real at the same moment; the others wait their turn
    max_queue                  MAX_QUEUED_QUESTIONS       100       how many may wait; the next one is told at once that the assistant is busy (0: nobody waits)
    queue_wait_seconds         QUEUE_WAIT_SECONDS         300       the longest one waits for its turn
    question_timeout_seconds   QUESTION_TIMEOUT_SECONDS   0 (off)   the longest a question may take, counted from the start of the request, waiting included

The file is read again while the server runs (at most every REFRESH_SECONDS, when a question starts or a waiting one checks), so an operator changes a number
with no restart: `make limits MAX=50`. A restart loses the conversations (they live in memory) and cuts every answer that is being written, which is what
this avoids. Raising max_running lets waiting questions in at once; lowering it never stops a question that already runs, new ones wait until the number
has fallen under the new limit. A key whose value is not usable (not a number, negative, a boolean) is ignored and the next source decides; a file that
is not valid JSON is ignored as a whole and the last good values stay (one log line). 0 in the file switches max_running or question_timeout_seconds off
even when the environment sets them.

Only a question that is answered for real takes a place: an answer played back from the cache never waits and is not counted.
"""
from __future__ import annotations

import asyncio
import json
import os
import sys
import time
from collections import deque
from dataclasses import dataclass
from pathlib import Path

REFRESH_SECONDS = 2.0        # how often the file is looked at again (a test sets 0)
POLL_SECONDS = 2.0           # how often a waiting question looks at the limits again, so that a raised limit lets it in without anyone finishing
FILE_NAME = "limits.json"

# key in the file, environment variable, default, and what a usable value is
_SPEC = {
    "max_running":              ("MAX_RUNNING_QUESTIONS", 0, True, 0),
    "max_queue":                ("MAX_QUEUED_QUESTIONS", 100, True, 0),
    "queue_wait_seconds":       ("QUEUE_WAIT_SECONDS", 300.0, False, 1e-9),
    "question_timeout_seconds": ("QUESTION_TIMEOUT_SECONDS", 0.0, False, 0),
}
QUESTION_TIMEOUT_ENV = _SPEC["question_timeout_seconds"][0]


def _log(what: str, **fields) -> None:
    print("[limit] " + " ".join([what] + [f"{k}={v}" for k, v in fields.items()]), file=sys.stderr, flush=True)


def parse(key: str, value):
    """The usable number for this key, or None if `value` is not one (missing, empty, a boolean, not a number, below the minimum, a fraction where a whole
    number is needed). Used for the file, the environment and what `scripts/limits.py` is asked to write."""
    _, _, whole, minimum = _SPEC[key]
    if isinstance(value, bool) or value is None:
        return None
    try:
        number = float(value.strip()) if isinstance(value, str) else float(value)
    except (ValueError, TypeError, AttributeError):
        return None
    if number != number or number in (float("inf"), float("-inf")) or number < minimum:
        return None
    if whole:
        if number != int(number):
            return None
        return int(number)
    return number


@dataclass(frozen=True)
class Settings:
    max_running: int
    max_queue: int
    queue_wait: float
    question_timeout: float
    sources: dict                 # key -> "file" | "env" | "default"


def limits_path() -> Path:
    """`limits.json` next to the answer cache (the folder Docker mounts as data/cache)."""
    from rag import answer_cache
    return answer_cache.cache_path().parent / FILE_NAME


_file = {"checked": None, "path": None, "stamp": None, "values": {}, "warned": None}


def _read_file() -> dict:
    now = time.monotonic()
    path = limits_path()
    if _file["checked"] is not None and _file["path"] == path and now - _file["checked"] < REFRESH_SECONDS:
        return _file["values"]
    _file["checked"] = now
    try:
        st = path.stat()
        stamp = (st.st_mtime_ns, st.st_size)
    except OSError:
        _file.update(path=path, stamp=None, values={})
        return _file["values"]
    if _file["path"] == path and _file["stamp"] == stamp:
        return _file["values"]
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            raise ValueError("not an object")
        _file.update(path=path, stamp=stamp, values=data, warned=None)
    except (OSError, ValueError) as e:                      # a half written or broken file: keep what worked, say so once for this version of it
        if _file["warned"] != stamp:
            _log("file unreadable", error=type(e).__name__, kept="the last good values")
            _file["warned"] = stamp
        _file.update(path=path, stamp=stamp)
    return _file["values"]


def current() -> Settings:
    """The limits in force now: the file, else the environment, else the default, for each of the four numbers."""
    from_file = _read_file()
    out, sources = {}, {}
    for key, (env, default, _, _) in _SPEC.items():
        value = parse(key, from_file.get(key))
        source = "file"
        if value is None:
            value, source = parse(key, os.environ.get(env, "")), "env"
        if value is None:
            value, source = default, "default"
        out[key], sources[key] = value, source
    return Settings(out["max_running"], out["max_queue"], float(out["queue_wait_seconds"]), float(out["question_timeout_seconds"]), sources)


def question_timeout() -> float:
    """Seconds a question may take, or 0.0 for no limit."""
    return current().question_timeout


def reset() -> None:
    """Forget the file's state and every question the admission counts (for tests)."""
    _file.update(checked=None, path=None, stamp=None, values={}, warned=None)
    admission.running = 0
    admission.waiters.clear()


class Busy(Exception):
    """No place and no room to wait, or the wait ran out: tell the user the assistant is busy."""

    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


class QuestionTimedOut(Exception):
    """The time the whole question may take ran out while it was still waiting for its turn."""


class Admission:
    """Counts the questions that are answered for real and lets the others wait in the order they came. Everything runs on the server's event loop, so
    the numbers need no lock."""

    def __init__(self):
        self.running = 0
        self.waiters: deque = deque()

    def _room(self, s: Settings) -> bool:
        return s.max_running == 0 or self.running < s.max_running

    def _dispatch(self) -> None:
        s = current()
        while self.waiters and self._room(s):
            fut = self.waiters.popleft()
            if fut.done():                                 # one that gave up
                continue
            self.running += 1
            fut.set_result(None)

    async def acquire(self, deadline: float | None = None) -> float:
        """A place for one question: the seconds it waited (0.0 when it went straight in). `deadline` is the time (time.monotonic) the whole question must
        be over by. Raises Busy when the queue is full or the wait runs out, QuestionTimedOut when the deadline comes first. The place is given back with
        release(), also when the question fails."""
        self._dispatch()
        s = current()
        if not self.waiters and self._room(s):
            self.running += 1
            return 0.0
        if len(self.waiters) >= s.max_queue:
            raise Busy("queue_full")
        started = time.monotonic()
        wait_until = started + s.queue_wait
        fut = asyncio.get_running_loop().create_future()
        self.waiters.append(fut)
        try:
            while True:
                self._dispatch()
                if fut.done():
                    return time.monotonic() - started
                stop = wait_until if deadline is None else min(wait_until, deadline)
                left = stop - time.monotonic()
                if left <= 0:
                    raise QuestionTimedOut() if deadline is not None and deadline <= wait_until else Busy("wait")
                await asyncio.wait({fut}, timeout=min(POLL_SECONDS, left))
        except BaseException:                              # also a browser that left (cancelled): give back a place that was granted but never used
            if fut in self.waiters:
                self.waiters.remove(fut)
            if fut.done() and not fut.cancelled():
                self.release()
            else:
                fut.cancel()
            raise

    def release(self) -> None:
        self.running = max(0, self.running - 1)
        self._dispatch()


admission = Admission()
