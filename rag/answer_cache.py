"""
rag/answer_cache.py
A cache of finished answers for server.py's /ask, so that a question asked again is answered in a second and not in a minute or two.

What is stored: the events the browser received while the answer was made (progress rows, status lines, the answer text, sources), so that a
cached answer is played back in the same order and the front end needs no change. Only a complete, successful answer is stored (never an error, an
empty answer, a question about recent news, or one where a page could not be read), and only the first question of a conversation (a later one
depends on what came before it).

A question is the same when the normalised text, the live switch, the site hint, the model, the protocol, every prompt and the other settings that
shape an answer are the same, so changing the model or a prompt never serves an old answer. A different wording is a different question on purpose:
no guessing by similarity (休學 and 復學 differ by one character and have different answers).

Up to `ANSWER_CACHE_VARIANTS` answers (default 3) are kept for one question. While fewer are stored, the question is answered for real and the answer
is added. Once all are stored they are played back in turn, so repeated questions do not look canned. Each answer lives `ANSWER_CACHE_TTL` seconds
(default one day) from the time it was made; being played back does not extend it.

The file holds the answers and a hash of each question, not the question text. It is a file on disk, so it is a store of what users asked and were
told: ANSWER_CACHE=off turns it off. Nothing here may ever hurt a question: every failure is logged and means "no cache".

    ANSWER_CACHE             unset, empty or "on": on (the default); any other value: off
    ANSWER_CACHE_TTL         seconds an answer is kept (default 86400)
    ANSWER_CACHE_VARIANTS    answers kept per question (default 3, at least 1)
    ANSWER_CACHE_VERSION     change it to make every stored answer unusable (for a change the key cannot see, such as the search code)
    ANSWER_CACHE_DIR         folder of answers.sqlite (default: the live cache folder)
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import sqlite3
import time
import unicodedata
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path

log = logging.getLogger("rag.answer_cache")

SCHEMA_VERSION = 1
DEFAULT_TTL_SECONDS = 86400.0
DEFAULT_VARIANTS = 3
REPLAY_CHUNK_CHARS = 24

# Row states that say a page could not be read as asked. An answer built on them is a poorer one, and a bad moment of the network must not be
# kept for a day. (fixed_data is not here: the contact lists built into the program are a normal part of an answer.)
DEGRADED_STATES = frozenset({"snapshot_fallback", "live_incomplete", "failed"})
_TRAILING = "?？!！。.,，、;；:： "


# ---- settings, read when used so that a test or an operator can change them ----------------------------------------------------------------

def enabled() -> bool:
    return os.environ.get("ANSWER_CACHE", "").strip().lower() in ("", "on")


def ttl_seconds() -> float:
    try:
        value = float(os.environ.get("ANSWER_CACHE_TTL", "").strip() or DEFAULT_TTL_SECONDS)
    except ValueError:
        return DEFAULT_TTL_SECONDS
    return value if value > 0 else DEFAULT_TTL_SECONDS


def variants() -> int:
    try:
        value = int(os.environ.get("ANSWER_CACHE_VARIANTS", "").strip() or DEFAULT_VARIANTS)
    except ValueError:
        return DEFAULT_VARIANTS
    return max(1, value)


def cache_path() -> Path:
    raw = os.environ.get("ANSWER_CACHE_DIR", "").strip()
    if raw:
        return Path(raw).expanduser() / "answers.sqlite"
    from rag.live import config as live_config
    return live_config.CACHE_DIR / "answers.sqlite"


# ---- the question ----------------------------------------------------------------------------------------------------------------------

def normalize_question(text: str | None) -> str:
    """Width, case and spacing made the same, and the question mark (or other closing punctuation) at the end dropped."""
    out = re.sub(r"\s+", " ", unicodedata.normalize("NFKC", text or "").lower()).strip()
    while out and out[-1] in _TRAILING:
        out = out[:-1].rstrip()
    return out


def question_hash(question: str | None) -> str:
    return hashlib.sha256(normalize_question(question).encode("utf-8")).hexdigest()


def make_key(question: str | None, *, live: bool, subdomain: str | None, context: dict) -> tuple[str | None, str | None]:
    """(key, question hash). `context` is what else shapes an answer (model, protocol, prompts, ...), given by the caller. (None, None) for a question
    that is empty once normalised."""
    normal = normalize_question(question)
    if not normal:
        return None, None
    payload = {"schema": SCHEMA_VERSION, "q": normal, "live": bool(live), "sub": (subdomain or "").strip().lower(),
               "version": os.environ.get("ANSWER_CACHE_VERSION", "").strip(), **context}
    key = hashlib.sha256(json.dumps(payload, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()
    return key, hashlib.sha256(normal.encode("utf-8")).hexdigest()


# ---- what may be stored ----------------------------------------------------------------------------------------------------------------

def merge_tokens(events: list[dict]) -> list[dict]:
    """Neighbouring answer-text events joined into one (the stream sends a few characters at a time; stored whole it is a fraction of the size)."""
    out: list[dict] = []
    for ev in events:
        if set(ev) == {"data"} and isinstance(ev["data"], str) and out and set(out[-1]) == {"data"}:
            out[-1] = {"data": out[-1]["data"] + ev["data"]}
        else:
            out.append(dict(ev))
    return out


def replay_events(events: list[dict], chunk: int = REPLAY_CHUNK_CHARS):
    """The stored events in their order, the answer text cut into short pieces again so that it still arrives as a stream."""
    for ev in merge_tokens(events):
        if set(ev) == {"data"} and isinstance(ev["data"], str):
            text = ev["data"]
            for i in range(0, len(text), chunk):
                yield {"data": text[i:i + chunk]}
        else:
            yield ev


def storable(events: list[dict], answer: str | None, recent: bool) -> tuple[bool, str]:
    """Whether this finished answer may be kept, and if not, why (a short word for the log)."""
    if recent:
        return False, "recent"
    if any(isinstance(ev, dict) and ev.get("error") for ev in events):
        return False, "error"
    if not (answer or "").strip():
        return False, "empty_answer"
    if not any(set(ev) == {"data"} and str(ev["data"]).strip() for ev in events):
        return False, "no_text"
    for ev in events:
        if ev.get("state") in DEGRADED_STATES:
            return False, "degraded"
        for group in ev.get("groups") or []:                          # the sources event: groups of items, each with a state
            for item in group.get("items") or []:
                if item.get("state") in DEGRADED_STATES:
                    return False, "degraded"
    return True, "ok"


# ---- the file --------------------------------------------------------------------------------------------------------------------------

_TABLE = """CREATE TABLE IF NOT EXISTS answers (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    key TEXT NOT NULL,
    qhash TEXT NOT NULL,
    created_at REAL NOT NULL,
    expires_at REAL NOT NULL,
    served INTEGER NOT NULL DEFAULT 0,
    events TEXT NOT NULL,
    answer TEXT NOT NULL)"""


def _connect(path: Path | None = None) -> sqlite3.Connection:
    target = Path(path) if path else cache_path()
    target.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(target, timeout=10, isolation_level=None)        # autocommit: transactions are written out below
    conn.row_factory = sqlite3.Row
    conn.execute(_TABLE)
    conn.execute("CREATE INDEX IF NOT EXISTS answers_key ON answers(key)")
    return conn


@dataclass(frozen=True)
class Hit:
    id: int
    events: list
    answer: str
    age_min: int
    served: int


def lookup(key: str, *, now: float | None = None, path: Path | None = None) -> Hit | None:
    """A stored answer for `key`, or None: while fewer than `variants()` unexpired answers are stored the question is answered for real. Once there
    are enough, the one played back the fewest times is returned (and counted)."""
    try:
        now = time.time() if now is None else now
        with closing(_connect(path)) as conn:
            conn.execute("BEGIN IMMEDIATE")
            conn.execute("DELETE FROM answers WHERE expires_at <= ?", (now,))
            rows = conn.execute("SELECT id, created_at, served, events, answer FROM answers WHERE key = ? ORDER BY served ASC, id ASC", (key,)).fetchall()
            if len(rows) < variants():
                conn.execute("COMMIT")
                return None
            row = rows[0]
            conn.execute("UPDATE answers SET served = served + 1 WHERE id = ?", (row["id"],))
            conn.execute("COMMIT")
            return Hit(row["id"], json.loads(row["events"]), row["answer"], max(0, int((now - row["created_at"]) // 60)), row["served"] + 1)
    except Exception as e:  # noqa: BLE001 -- the cache must never hurt a question
        log.warning("answer cache lookup failed: %s: %s", type(e).__name__, e)
        return None


def store(key: str, qhash: str, events: list[dict], answer: str, *, replace_oldest: bool = False,
          now: float | None = None, path: Path | None = None) -> str:
    """Keep one more answer for `key`. "stored", "full" (enough are kept already) or "error". With `replace_oldest` a full set makes room by dropping its
    oldest answer (a question asked with nocache=1 refreshes the cache)."""
    try:
        now = time.time() if now is None else now
        with closing(_connect(path)) as conn:
            conn.execute("BEGIN IMMEDIATE")
            conn.execute("DELETE FROM answers WHERE expires_at <= ?", (now,))
            ids = [r["id"] for r in conn.execute("SELECT id FROM answers WHERE key = ? ORDER BY created_at ASC, id ASC", (key,)).fetchall()]
            room = variants()
            if len(ids) >= room:
                if not replace_oldest:
                    conn.execute("ROLLBACK")
                    return "full"
                for old in ids[:len(ids) - room + 1]:
                    conn.execute("DELETE FROM answers WHERE id = ?", (old,))
            conn.execute("INSERT INTO answers (key, qhash, created_at, expires_at, served, events, answer) VALUES (?, ?, ?, ?, 0, ?, ?)",
                         (key, qhash, now, now + ttl_seconds(), json.dumps(merge_tokens(events), ensure_ascii=False), answer))
            conn.execute("COMMIT")
            return "stored"
    except Exception as e:  # noqa: BLE001
        log.warning("answer cache store failed: %s: %s", type(e).__name__, e)
        return "error"


def clear(question: str | None = None, *, path: Path | None = None) -> int:
    """Delete every stored answer, or those of one question (whatever its live switch, site hint or model was). Returns how many were deleted."""
    target = Path(path) if path else cache_path()
    if not target.exists():
        return 0
    with closing(_connect(target)) as conn:
        if question is None:
            return conn.execute("DELETE FROM answers").rowcount
        return conn.execute("DELETE FROM answers WHERE qhash = ?", (question_hash(question),)).rowcount


def stats(*, now: float | None = None, path: Path | None = None) -> dict:
    """Numbers only: the file, how many answers (and how many are still valid), for how many questions, how old, how often played back."""
    target = Path(path) if path else cache_path()
    out = {"path": str(target), "exists": target.exists(), "answers": 0, "valid": 0, "questions": 0, "oldest_min": None, "newest_min": None,
           "served": 0, "bytes": 0}
    if not out["exists"]:
        return out
    now = time.time() if now is None else now
    out["bytes"] = target.stat().st_size
    with closing(_connect(target)) as conn:
        rows = conn.execute("SELECT key, created_at, expires_at, served FROM answers").fetchall()
    out["answers"] = len(rows)
    live = [r for r in rows if r["expires_at"] > now]
    out["valid"] = len(live)
    out["questions"] = len({r["key"] for r in live})
    out["served"] = sum(r["served"] for r in live)
    if live:
        ages = [int((now - r["created_at"]) // 60) for r in live]
        out["oldest_min"], out["newest_min"] = max(ages), min(ages)
    return out
