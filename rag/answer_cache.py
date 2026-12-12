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

Similar questions (ANSWER_CACHE_SEMANTIC, on by default): when no stored question is the same, the model is asked once, strictly, whether one of the
stored questions of the same kind (same model, prompts, live switch and site hint) asks exactly the same thing in other words. If so and that question
has all its answers, they are played back; if it has fewer, the new wording is answered for real and its answer is added to that question, so that
three differently worded asks fill the set as three identical ones would. Anything else, a slow or failed model call, a strange reply: the question is answered for real. For this the question text is
stored next to its answers (with ANSWER_CACHE_SEMANTIC=off only a hash of it is).

The file holds the answers and the question (or only its hash, see above). It is a file on disk, so it is a store of what users asked and were
told: ANSWER_CACHE=off turns it off. Nothing here may ever hurt a question: every failure is logged and means "no cache".

    ANSWER_CACHE             unset, empty or "on": on (the default); any other value: off
    ANSWER_CACHE_TTL         seconds an answer is kept (default 86400)
    ANSWER_CACHE_VARIANTS    answers kept per question (default 3, at least 1)
    ANSWER_CACHE_VERSION     change it to make every stored answer unusable (for a change the key cannot see, such as the search code)
    ANSWER_CACHE_FIRST_SECONDS / ANSWER_CACHE_TOTAL_SECONDS   the pace of a played-back answer: the first character within this many seconds
                             (default 3) and all of it within about this many (default 10), counted from the moment the request reached the server; 0 plays it back at once
    ANSWER_CACHE_SEMANTIC    unset, empty or "on": ask the model about similar questions (the default); any other value: only the same question
    ANSWER_CACHE_SEMANTIC_TIMEOUT   seconds the model may take for that (default 6); a slower call counts as "not the same"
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
DEFAULT_SEMANTIC_TIMEOUT = 6.0
MAX_CANDIDATES = 25                # stored questions put in front of the model at most (the most recent ones)
MAX_QUESTION_CHARS = 300           # a longer question is not compared
DEFAULT_FIRST_SECONDS = 3.0
DEFAULT_TOTAL_SECONDS = 10.0
MIN_CHARS_PER_SECOND = 60.0      # a short answer is not stretched to fill the time
MAX_CHARS_PER_SECOND = 800.0     # a very long one is not squeezed into it
RESET_PAUSE_SECONDS = 0.5        # the pause where a rejected draft is cleared and the next one begins
REPLAY_MIN_LEAD_SECONDS = 0.5      # the first character is never sooner than this after the playback begins (the process rows need to be seen)

# Row states that say a page could not be read as asked. An answer built on them is a poorer one, and a bad moment of the network must not be
# kept for a day. (fixed_data is not here: the contact lists built into the program are a normal part of an answer.)
DEGRADED_STATES = frozenset({"snapshot_fallback", "live_incomplete", "failed"})
# The one of them that an operator may choose to keep (ANSWER_CACHE_ALLOW_FALLBACK=on): the live read of a page failed and the answer used the stored
# snapshot of it, and says so (the row and the source keep their state, so a played back answer says it too). A page that fails every time (a PDF on a
# host that never answers, a staff page that does not load) would otherwise keep its question from ever being warmed up. `failed` (nothing to read at all)
# and `live_incomplete` stay out whatever is set.
FALLBACK_STATE = "snapshot_fallback"
_TRAILING = "?？!！。.,，、;；:： "


# ---- settings, read when used so that a test or an operator can change them ----------------------------------------------------------------

def enabled() -> bool:
    return os.environ.get("ANSWER_CACHE", "").strip().lower() in ("", "on")


def allow_fallback() -> bool:
    """Whether an answer that fell back to the snapshot of a page it could not read live may be kept. Off unless it is exactly `on`."""
    return os.environ.get("ANSWER_CACHE_ALLOW_FALLBACK", "").strip().lower() == "on"


def uses_fallback(events: list[dict]) -> bool:
    """Whether the answer of these events says that a page was read from the snapshot because the live read failed."""
    for ev in events:
        if isinstance(ev, dict):
            if ev.get("state") == FALLBACK_STATE:
                return True
            for group in ev.get("groups") or []:
                if any(item.get("state") == FALLBACK_STATE for item in group.get("items") or []):
                    return True
    return False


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


def _seconds(name: str, default: float) -> float:
    try:
        value = float(os.environ.get(name, "").strip() or default)
    except ValueError:
        return default
    return value if value >= 0 else default


def first_seconds() -> float:
    """The first character of a played-back answer appears within this long. 0: no waiting at all."""
    return _seconds("ANSWER_CACHE_FIRST_SECONDS", DEFAULT_FIRST_SECONDS)


def total_seconds() -> float:
    """A played-back answer is complete after about this long (never sooner than the first character). 0: no waiting at all."""
    return max(_seconds("ANSWER_CACHE_TOTAL_SECONDS", DEFAULT_TOTAL_SECONDS), first_seconds())


def semantic_enabled() -> bool:
    """Whether a question that matches no stored one is compared with the stored ones by the model. Needs the cache itself to be on."""
    return enabled() and os.environ.get("ANSWER_CACHE_SEMANTIC", "").strip().lower() in ("", "on")


def semantic_timeout() -> float:
    seconds = _seconds("ANSWER_CACHE_SEMANTIC_TIMEOUT", DEFAULT_SEMANTIC_TIMEOUT)
    return seconds if seconds > 0 else DEFAULT_SEMANTIC_TIMEOUT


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


def context_hash(*, live: bool, subdomain: str | None, context: dict) -> str:
    """Everything of the key except the question: two questions can only be the same question when this is the same."""
    payload = {"schema": SCHEMA_VERSION, "live": bool(live), "sub": (subdomain or "").strip().lower(),
               "version": os.environ.get("ANSWER_CACHE_VERSION", "").strip(), **context}
    return hashlib.sha256(json.dumps(payload, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()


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


def replay_events(events: list[dict], chunk: int = 24):
    """The stored events in their order, the answer text cut into short pieces again. No waiting; see replay_schedule for the pace."""
    for ev in merge_tokens(events):
        if set(ev) == {"data"} and isinstance(ev["data"], str):
            text = ev["data"]
            for i in range(0, len(text), chunk):
                yield {"data": text[i:i + chunk]}
        else:
            yield ev


def replay_schedule(events: list[dict], first: float, total: float, rng=None) -> list[tuple[float, dict]]:
    """(seconds to wait before it, event) for a played-back answer, so that it looks like a real one that was quick: the process rows and status lines
    come first, spread over the first `first` seconds (the thinking, shortened); the first character of the answer is out by `first`; the whole is done
    after about `total`. The answer in between is paced to fill the time: a few characters at a time with a little irregularity, between MIN and MAX
    characters per second (a short answer is not stretched, a very long one is not squeezed). A rejected draft (`reset`) is followed by a short pause.
    With `first` or `total` at 0 nothing waits."""
    import random
    rng = rng or random.Random()
    merged = merge_tokens(events)
    if first <= 0 or total <= 0:
        return [(0.0, ev) for ev in replay_events(merged)]

    plan: list[tuple[str, object]] = []                      # ("event", ev) or ("text", a few characters), in the order of the stream
    for ev in merged:
        if set(ev) == {"data"} and isinstance(ev["data"], str):
            text, i = ev["data"], 0
            while i < len(text):
                n = rng.randint(3, 7)
                plan.append(("text", text[i:i + n]))
                i += n
        else:
            plan.append(("event", ev))
    start = next((i for i, (kind, _) in enumerate(plan) if kind == "text"), len(plan))

    out: list[tuple[float, dict]] = []
    before = [ev for _, ev in plan[:start]]                  # what comes before the first character: the process of the answer
    gap = max(0.0, first - 0.5) / len(before) if before else 0.0
    out += [(gap, ev) for ev in before]
    rest = plan[start:]
    if not rest:
        return out
    pieces = [p for kind, p in rest if kind == "text"]
    resets = sum(1 for kind, p in rest if kind == "event" and p.get("type") == "reset")
    chars_after_first = sum(len(p) for p in pieces[1:])
    window = max(0.0, total - first - resets * RESET_PAUSE_SECONDS)
    rate = min(MAX_CHARS_PER_SECOND, max(MIN_CHARS_PER_SECOND, chars_after_first / window)) if chars_after_first and window > 0 else MAX_CHARS_PER_SECOND
    weights = [rng.uniform(0.6, 1.4) * len(p) for p in pieces[1:]]
    scale = (chars_after_first / rate) / sum(weights) if weights else 0.0
    later = iter(weights)
    elapsed = sum(d for d, _ in out)
    seen_text = False
    for kind, p in rest:
        if kind == "text":
            if not seen_text:
                delay, seen_text = max(0.0, first - 0.05 - elapsed), True          # the first character: by `first`, not before the thinking is done
            else:
                delay = next(later) * scale
            out.append((delay, {"data": p}))
        else:
            out.append((RESET_PAUSE_SECONDS if p.get("type") == "reset" else 0.1, p))
    return out


def storable(events: list[dict], answer: str | None, recent: bool, allow_fallback: bool = False) -> tuple[bool, str]:
    """Whether this finished answer may be kept, and if not, why (a short word for the log). `allow_fallback`: keep an answer whose only poor page state
    is snapshot_fallback (see FALLBACK_STATE)."""
    blocking = DEGRADED_STATES - {FALLBACK_STATE} if allow_fallback else DEGRADED_STATES
    if recent:
        return False, "recent"
    if any(isinstance(ev, dict) and ev.get("error") for ev in events):
        return False, "error"
    if not (answer or "").strip():
        return False, "empty_answer"
    if not any(set(ev) == {"data"} and str(ev["data"]).strip() for ev in events):
        return False, "no_text"
    for ev in events:
        if ev.get("state") in blocking:
            return False, "degraded"
        for group in ev.get("groups") or []:                          # the sources event: groups of items, each with a state
            for item in group.get("items") or []:
                if item.get("state") in blocking:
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
    have = {r["name"] for r in conn.execute("PRAGMA table_info(answers)").fetchall()}
    for column in ("qtext", "ctx"):                                      # files made before similar questions existed lack these two
        if column not in have:
            try:
                conn.execute(f"ALTER TABLE answers ADD COLUMN {column} TEXT")
            except sqlite3.OperationalError:                              # another process added it a moment ago
                pass
    conn.execute("CREATE INDEX IF NOT EXISTS answers_key ON answers(key)")
    conn.execute("CREATE INDEX IF NOT EXISTS answers_ctx ON answers(ctx)")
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
          qtext: str | None = None, ctx: str | None = None, now: float | None = None, path: Path | None = None) -> str:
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
            conn.execute("INSERT INTO answers (key, qhash, created_at, expires_at, served, events, answer, qtext, ctx) VALUES (?, ?, ?, ?, 0, ?, ?, ?, ?)",
                         (key, qhash, now, now + ttl_seconds(), json.dumps(merge_tokens(events), ensure_ascii=False), answer,
                          qtext, ctx))
            conn.execute("COMMIT")
            return "stored"
    except Exception as e:  # noqa: BLE001
        log.warning("answer cache store failed: %s: %s", type(e).__name__, e)
        return "error"


def count(key: str, *, now: float | None = None, path: Path | None = None) -> int:
    """How many unexpired answers are stored under `key`."""
    try:
        now = time.time() if now is None else now
        with closing(_connect(path)) as conn:
            return conn.execute("SELECT COUNT(*) FROM answers WHERE key = ? AND expires_at > ?", (key, now)).fetchone()[0]
    except Exception as e:  # noqa: BLE001
        log.warning("answer cache count failed: %s: %s", type(e).__name__, e)
        return 0


def candidates(ctx: str, *, exclude_key: str | None = None, now: float | None = None, path: Path | None = None) -> list[tuple[str, str]]:
    """(key, question text) of the stored questions that a new one could be the same as: made under the same `ctx`, not expired, with the question text
    kept. A question with fewer than `variants()` answers is a candidate too: a new wording judged to be the same is answered for real and its answer is
    added to that question, so that differently worded asks fill the set. The most recently stored first (a question is shown by its newest wording),
    at most MAX_CANDIDATES."""
    try:
        now = time.time() if now is None else now
        with closing(_connect(path)) as conn:
            rows = conn.execute("SELECT key, qtext FROM answers WHERE ctx = ? AND expires_at > ? AND qtext IS NOT NULL AND qtext != '' "
                                "ORDER BY created_at DESC, id DESC", (ctx, now)).fetchall()
        out, seen = [], set()
        for r in rows:
            if r["key"] in seen or r["key"] == exclude_key:
                continue
            seen.add(r["key"])
            out.append((r["key"], r["qtext"]))
            if len(out) >= MAX_CANDIDATES:
                break
        return out
    except Exception as e:  # noqa: BLE001
        log.warning("answer cache candidates failed: %s: %s", type(e).__name__, e)
        return []


# ---- asking the model whether a stored question is the same ---------------------------------------------------------------------------------

JUDGE_SYSTEM = """你是政治大學教務問答系統的「重複問題判斷員」。使用者剛問了一個新問題，下面有幾個以前問過、已經有答案的問題。
請判斷：其中有沒有一個，和新問題問的是「完全同一件事」，只是說法不同。

算「同一件事」的情況（只有說法不同）：
- 同義詞、換個說法、語氣不同、有沒有「請問」「想問」之類的客套話、簡稱和全名、錯字、標點不同、中英文夾雜不同。
  例：「如何辦理休學」和「休學要怎麼辦」；「選課上限幾學分」和「一學期最多可以修幾學分」。

只要下面任何一項不一樣，就「不是」同一件事，一律回 0：
- 辦理的事項不同。例：辦理休學 ≠ 辦理復學 ≠ 辦理退學 ≠ 辦理轉學。
- 單位或對象不同。例：出納組的電話 ≠ 註冊組的電話；教務處 ≠ 學務處。
- 身分或學制不同。例：大學部 ≠ 碩士班 ≠ 博士班 ≠ 在職專班；本國生 ≠ 外籍生。
- 問的資訊不同。例：選課「上限」≠ 選課「下限」；申請「表單」≠ 申請「流程」≠ 申請「期限」≠ 申請「費用」；電話 ≠ 地點 ≠ 信箱。
- 數字、學期、學年、日期、時間範圍不同。
- 其中一個問題比另一個多問了一件事，或只問了其中一部分。
- 一個是一般性的問題，另一個指定了特定的系所、課程或情況。

回答規則：只回一個阿拉伯數字，不要任何文字、標點或解釋。
- 有一個問題問的是完全同一件事：回它的編號。
- 沒有，或你不確定：回 0。
拿不準時一定回 0：誤用別人的答案，比多花一點時間重新查詢嚴重得多。"""


def judge_messages(question: str, options: list[str]) -> list[dict]:
    """The messages for the model: the new question and the numbered stored questions."""
    listing = "\n".join(f"{i}. {text}" for i, text in enumerate(options, 1))
    user = f"新問題：{question}\n\n以前問過的問題：\n{listing}\n\n只回一個數字（0 表示沒有完全相同的問題）："
    return [{"role": "system", "content": JUDGE_SYSTEM}, {"role": "user", "content": user}]


def parse_choice(reply: str | None, n: int) -> int:
    """The number the model chose, 1..n, or 0 for none: anything that is not exactly one whole number in range (an explanation, two numbers, a
    number out of range, nothing) is 0."""
    text = unicodedata.normalize("NFKC", reply or "").strip().strip("。.").strip()
    if not re.fullmatch(r"\d{1,3}", text):
        return 0
    value = int(text)
    return value if 1 <= value <= n else 0


def clear(question: str | None = None, *, path: Path | None = None) -> int:
    """Delete every stored answer, or those of one question (whatever its live switch, site hint or model was). Returns how many were deleted."""
    target = Path(path) if path else cache_path()
    if not target.exists():
        return 0
    with closing(_connect(target)) as conn:
        if question is None:
            return conn.execute("DELETE FROM answers").rowcount
        return conn.execute("DELETE FROM answers WHERE qhash = ?", (question_hash(question),)).rowcount


def sets(*, include_text: bool = False, now: float | None = None, path: Path | None = None) -> list[dict]:
    """One entry per question (its set of answers), the most recently answered first: how many answers it has, how often they were played back, how old
    the newest and the oldest are, and whether the set is complete (`variants()` answers: only then is it played back) or `needs` more. Numbers only,
    unless `include_text`: then also `text`, the first wording of the question (cut to 40 characters, None when no text is kept) and `wordings`, how
    many different wordings were answered into the set. The text is what a user asked, so it is shown only when asked for."""
    target = Path(path) if path else cache_path()
    if not target.exists():
        return []
    now = time.time() if now is None else now
    with closing(_connect(target)) as conn:
        rows = conn.execute("SELECT key, created_at, served, qtext FROM answers WHERE expires_at > ? ORDER BY created_at ASC, id ASC", (now,)).fetchall()
    grouped: dict[str, list] = {}
    for r in rows:
        grouped.setdefault(r["key"], []).append(r)
    need = variants()
    out = []
    for group in grouped.values():
        n = len(group)
        entry = {"answers": n, "served": sum(r["served"] for r in group), "newest_min": int((now - max(r["created_at"] for r in group)) // 60),
                 "oldest_min": int((now - min(r["created_at"] for r in group)) // 60), "complete": n >= need, "needs": max(0, need - n)}
        if include_text:
            wordings = list(dict.fromkeys(r["qtext"] for r in group if r["qtext"]))
            entry["text"] = wordings[0][:40] if wordings else None
            entry["wordings"] = len(wordings)
        out.append(entry)
    return sorted(out, key=lambda e: e["newest_min"])


def stats(*, now: float | None = None, path: Path | None = None) -> dict:
    """Numbers only: the file, how many answers (and how many are still valid), for how many questions, how old, how often played back."""
    target = Path(path) if path else cache_path()
    out = {"path": str(target), "exists": target.exists(), "answers": 0, "valid": 0, "questions": 0, "oldest_min": None, "newest_min": None,
           "served": 0, "bytes": 0, "with_text": 0}
    if not out["exists"]:
        return out
    now = time.time() if now is None else now
    out["bytes"] = target.stat().st_size
    with closing(_connect(target)) as conn:
        rows = conn.execute("SELECT key, created_at, expires_at, served, qtext FROM answers").fetchall()
    out["answers"] = len(rows)
    live = [r for r in rows if r["expires_at"] > now]
    out["valid"] = len(live)
    out["questions"] = len({r["key"] for r in live})
    out["with_text"] = sum(1 for r in live if r["qtext"])
    out["served"] = sum(r["served"] for r in live)
    if live:
        ages = [int((now - r["created_at"]) // 60) for r in live]
        out["oldest_min"], out["newest_min"] = max(ages), min(ages)
    return out
