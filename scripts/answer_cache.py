#!/usr/bin/env python3
"""
scripts/answer_cache.py
Look at or empty the answer cache of server.py (rag/answer_cache.py) while the server runs: the server reads the file for every question, so what is
done here counts from the next question, and nothing needs a restart.

    python scripts/answer_cache.py stats                       how many answers are kept, how old, how often played back, one line per question (numbers only)
    python scripts/answer_cache.py stats --questions           the same, with the first 40 characters of each question (what users asked)
    python scripts/answer_cache.py clear                       delete every answer
    python scripts/answer_cache.py clear --question "選課上限幾學分"   delete the answers of one question (however it is spelled, for any live
                                                               switch or model)

With Docker:  make cache-stats    make cache-list    make cache-clear    make cache-clear Q="選課上限幾學分"
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from rag import answer_cache  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Look at or empty the answer cache.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    stats = sub.add_parser("stats", help="numbers about the cache, and one line for each question (how many answers it has, whether it is complete)")
    stats.add_argument("--questions", action="store_true", help="also show the first 40 characters of each question (what users asked)")
    clear = sub.add_parser("clear", help="delete answers")
    clear.add_argument("--question", default=None, help="only the answers of this question")
    args = ap.parse_args(argv)

    if args.cmd == "stats":
        s = answer_cache.stats()
        print(f"file: {s['path']} ({'exists' if s['exists'] else 'not created yet'})")
        print(f"answers: {s['answers']} ({s['valid']} still valid) for {s['questions']} question(s), played back {s['served']} time(s), {s['bytes']} bytes")
        if s["valid"]:
            print(f"age of the valid answers: {s['newest_min']} to {s['oldest_min']} minute(s)")
        print(f"question text kept for {s['with_text']} of the valid answers (used to find similar questions)")
        print(f"settings: on={answer_cache.enabled()} similar={answer_cache.semantic_enabled()} ttl={answer_cache.ttl_seconds():g}s variants={answer_cache.variants()} keep_fallback={answer_cache.allow_fallback()}")
        for i, e in enumerate(answer_cache.sets(include_text=args.questions), 1):
            n = e["answers"]
            state = "complete" if e["complete"] else f"needs {e['needs']} more"
            line = f"set {i}: {n} answer{'s' if n != 1 else ''} ({state}), played {e['served']}x, newest {e['newest_min']} min ago"
            if args.questions:
                line += f" | {e['text'] or '(no text kept)'}" + (f" (+{e['wordings'] - 1} other wording{'s' if e['wordings'] > 2 else ''})" if e["wordings"] > 1 else "")
            print(line)
        return 0
    removed = answer_cache.clear(args.question)
    print(f"deleted {removed} answer(s)" + (" of that question" if args.question else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
