#!/usr/bin/env python3
"""
scripts/limits.py
Look at or change the limits of rag/limits.py while the server runs: the server reads the file again within a couple of seconds, so a number set here
counts at once and nothing needs a restart (a restart would cut the answers being written and lose every conversation, which live in memory).

    python scripts/limits.py show                      the numbers in force now, where each comes from (file, environment, default) and the file;
                                                       a warning when the time limit is under 60 s (usually a test value that was not put back)
    python scripts/limits.py set --max-running 50      how many questions are answered for real at once; the others wait their turn (0: no limit)
                                --max-queue 100        how many may wait (0: nobody waits, the next one is told the assistant is busy)
                                --queue-wait 300       the longest one waits for its turn, in seconds
                                --timeout 600          the longest a question may take from the start of the request, waiting included (0: no limit)
    python scripts/limits.py clear                     delete the file: the environment and the defaults decide again

Only the numbers named are changed, the others in the file stay. With Docker:  make limits    make limits MAX=50 TIMEOUT=600    make limits CLEAR=1
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from rag import limits  # noqa: E402

SHORT_TIMEOUT_SECONDS = 60       # a new question takes 10 to 110 s: a time limit under this stops almost every one of them, which a test value left behind does
FLAGS = {"max_running": "--max-running", "max_queue": "--max-queue", "queue_wait_seconds": "--queue-wait", "question_timeout_seconds": "--timeout"}


def _show() -> int:
    path = limits.limits_path()
    s = limits.current()
    print(f"file: {path} ({'exists' if path.exists() else 'not created yet'})")
    rows = (("max_running", s.max_running, "0 = no limit"), ("max_queue", s.max_queue, "0 = nobody waits"),
            ("queue_wait_seconds", f"{s.queue_wait:g}", ""), ("question_timeout_seconds", f"{s.question_timeout:g}", "0 = no limit"))
    for key, value, note in rows:
        print(f"{key:26s} {value!s:>8}   from {s.sources[key]}" + (f"   ({note})" if note else ""))
    if 0 < s.question_timeout < SHORT_TIMEOUT_SECONDS:
        print(f"WARNING: question_timeout_seconds is {s.question_timeout:g}, under {SHORT_TIMEOUT_SECONDS} s. A question that is not in the answer cache usually takes "
              f"longer than that, so it is stopped and nothing is stored (a warm-up would store nothing). Is this a value left over from a test? "
              f"Back to the usual: make limits TIMEOUT=600")
    return 0


def _write(path: Path, data: dict) -> None:
    """A whole new file in the same folder, then moved over the old one: the server never reads half of it."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".limits-", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2, sort_keys=True)
            f.write("\n")
        os.chmod(tmp, 0o644)
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Look at or change the limits of the assistant while it runs.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("show", help="the numbers in force now and where each comes from")
    st = sub.add_parser("set", help="change the numbers named (the others in the file stay)")
    st.add_argument("--max-running", default=None)
    st.add_argument("--max-queue", default=None)
    st.add_argument("--queue-wait", default=None)
    st.add_argument("--timeout", default=None)
    sub.add_parser("clear", help="delete the file")
    args = ap.parse_args(argv)

    path = limits.limits_path()
    if args.cmd == "show":
        return _show()
    if args.cmd == "clear":
        existed = path.exists()
        path.unlink(missing_ok=True)
        print("deleted " + str(path) if existed else "there was no file")
        return 0

    given = {"max_running": args.max_running, "max_queue": args.max_queue, "queue_wait_seconds": args.queue_wait, "question_timeout_seconds": args.timeout}
    given = {k: v for k, v in given.items() if v is not None}
    if not given:
        print("nothing to set: give at least one of --max-running, --max-queue, --queue-wait, --timeout", file=sys.stderr)
        return 2
    values = {}
    for key, raw in given.items():
        value = limits.parse(key, raw)
        if value is None:
            print(f"{FLAGS[key]} {raw!r} is not usable (a number{', whole' if key in ('max_running', 'max_queue') else ''}, "
                  f"{'above 0' if key == 'queue_wait_seconds' else '0 or more'}); nothing was changed", file=sys.stderr)
            return 2
        values[key] = value
    old: dict = {}
    if path.exists():
        try:
            old = json.loads(path.read_text(encoding="utf-8"))
            if not isinstance(old, dict):
                raise ValueError("not an object")
        except (OSError, ValueError):
            print(f"the file {path} could not be read; it is replaced by the numbers given", file=sys.stderr)
            old = {}
    _write(path, {**old, **values})
    return _show()


if __name__ == "__main__":
    sys.exit(main())
