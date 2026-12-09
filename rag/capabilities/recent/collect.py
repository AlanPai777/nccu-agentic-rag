"""
rag/capabilities/recent/collect.py
Reads the list pages of the registry. It does not depend on the graph, so a node can call it while a question is answered and a
scheduled job could call it later.

Each page goes through these steps:

    1. the cache     the items read from the page not long ago are used again, and nothing is requested
    2. robots.txt    a page the host does not allow, or whose rules cannot be obtained, is not requested
    3. fetch         plain HTTP. A browser is used once, through the same escalation as the other live reads, when the answer is
                     empty or 403, or when the page gives no item. No item can mean a list that a script fills in, which a browser
                     shows, or a changed layout or an empty list, where the browser finds nothing either and the page is reported.
    4. parse         with the parser the registry names
    5. cache         only the items of a page that gave some. As with the other live reads, a failure is not remembered, so while a
                     page gives no item every question renders it again.

All pages are read at the same time, and the caller waits at most RECENT_DEADLINE_SECONDS. A page that is not back by then is
reported as timed out, and the others are answered. Its thread goes on in the background and may still fill the cache.

What is cached is the parsed items, not the page, because the parsers need the html and the live cache keeps text. The cache key is
the page's address with a suffix, so that it does not collide with a page that get_page caches under the same address.
"""

from __future__ import annotations

import hashlib
import json
import logging
import threading
import time
from dataclasses import asdict, dataclass, field
from datetime import date

from rag.capabilities.recent.parse import PARSERS, Item
from rag.capabilities.recent.registry import Page
from rag.live import events, robots
from rag.live.allowlist import host_of
from rag.live.cache import CacheRow
from rag.live.escalate import fetch_reason, fetch_with_escalation
from rag.live.fetcher import Fetcher, LiveResult

log = logging.getLogger("rag.live")

# How long a question waits for the pages. A guess: a page took about two seconds when the fixtures were captured, and without a
# limit a host that hangs can hold an answer for minutes, because the fetcher retries.
RECENT_DEADLINE_SECONDS = 60.0
CACHE_KIND = "listing"
CACHE_SUFFIX = "#recent"

OK = "ok"
ROBOTS_DISALLOWED = "robots_disallowed"
ROBOTS_UNREACHABLE = "robots_unreachable"
CERTIFICATE = "certificate"
FETCH_FAILED = "fetch_failed"
UNREADABLE = "unreadable"        # the page came back and no item could be read from it
TIMED_OUT = "timed_out"

_ROBOTS_STATES = {robots.DISALLOWED: ROBOTS_DISALLOWED, robots.UNREACHABLE: ROBOTS_UNREACHABLE, robots.CERTIFICATE: CERTIFICATE}


@dataclass
class PageResult:
    page: Page
    state: str
    items: list[Item] = field(default_factory=list)
    fetched_at: float = 0.0          # when the page was received, also for items taken from the cache
    cached: bool = False
    age_min: int | None = None       # minutes since it was received, for items taken from the cache
    rendered: bool = False           # a browser was tried
    tls_unverified: bool = False
    detail: str = ""

    @property
    def ok(self) -> bool:
        return self.state == OK


def _browser_render(url: str):
    from rag.live.browser import get_owner  # imported here so that a question that needs no browser never loads it
    return get_owner().render(url)


def _decode(body: bytes) -> str:
    return body.decode("utf-8", errors="replace")


def _now(fetcher: Fetcher) -> float:
    return fetcher.cache.now() if fetcher.cache else time.time()


def _from_cache(page: Page, fetcher: Fetcher) -> PageResult | None:
    if not fetcher.cache:
        return None
    row = fetcher.cache.get(page.list_url + CACHE_SUFFIX)
    if not row or row.kind != CACHE_KIND:
        return None
    try:
        stored = json.loads(row.text)
        items = [Item(**{**it, "date": date.fromisoformat(it["date"]) if it["date"] else None}) for it in stored["items"]]
    except (ValueError, KeyError, TypeError):
        return None                                  # a row written by an older version of the items is read again from the site
    age = max(0, int((_now(fetcher) - row.fetched_at) // 60))
    return PageResult(page, OK, items, row.fetched_at, True, age, bool(stored.get("rendered")), row.tls_unverified)


def _to_cache(result: PageResult, fetcher: Fetcher) -> None:
    if not fetcher.cache:
        return
    items = [{**asdict(it), "date": it.date.isoformat() if it.date else None} for it in result.items]
    text = json.dumps({"items": items, "rendered": result.rendered}, ensure_ascii=False)
    digest = hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]
    fetcher.cache.put(CacheRow(result.page.list_url + CACHE_SUFFIX, CACHE_KIND, result.page.list_url, result.fetched_at, 200,
                               digest, digest, text, None, result.tls_unverified))


def read_page(page: Page, fetcher: Fetcher, render=None) -> PageResult:
    """One list page. A problem with the page is a state of the result, not an exception."""
    cached = _from_cache(page, fetcher)
    if cached:
        return cached
    verdict = robots.check(page.list_url, fetcher)
    if not verdict.allowed:
        return PageResult(page, _ROBOTS_STATES[verdict.state], detail=verdict.detail)

    parse = PARSERS[page.parser]

    def fetch_static(url: str) -> LiveResult:
        return fetcher.fetch(url, kind=CACHE_KIND, use_cache=False, raw=True)

    def why_render(live: LiveResult) -> str | None:
        reason = fetch_reason(live)
        if reason:
            return reason
        if live.ok and not parse(_decode(live.body), page.list_url):
            return "no_items"
        return None

    outcome = fetch_with_escalation(page.list_url, fetch_static, render or _browser_render, why_render)
    static, rendered = outcome.static, outcome.rendered

    # a redirect may lead to another host, whose own rules were not asked yet
    if static.final_url and host_of(static.final_url) != host_of(page.list_url):
        there = robots.check(static.final_url, fetcher)
        if not there.allowed:
            return PageResult(page, _ROBOTS_STATES[there.state], detail=there.detail)

    tls = static.tls_unverified
    base = static.final_url or page.list_url
    if rendered is not None:
        usable = rendered.ok and bool(rendered.html) and rendered.status < 400
        items = parse(_decode(rendered.html), base) if usable else []
        if items:
            return _read(page, fetcher, items, _now(fetcher), True, tls)
        state = UNREADABLE if usable or static.ok else FETCH_FAILED
        return PageResult(page, state, rendered=True, tls_unverified=tls,
                          detail=rendered.error or (static.detail or static.error) or "no item after the browser")
    if not static.ok:
        if static.error == "tls":
            return PageResult(page, CERTIFICATE, detail=static.detail)
        return PageResult(page, FETCH_FAILED, tls_unverified=tls, detail=static.detail or static.error)
    # a static answer without items has been sent to the browser above, so this one has some
    return _read(page, fetcher, parse(_decode(static.body), base), static.fetched_at or _now(fetcher), False, tls)


def _read(page: Page, fetcher: Fetcher, items: list[Item], fetched_at: float, rendered: bool, tls: bool) -> PageResult:
    result = PageResult(page, OK, items, fetched_at, rendered=rendered, tls_unverified=tls)
    _to_cache(result, fetcher)
    return result


def collect(pages: list[Page], fetcher: Fetcher, render=None, deadline: float = RECENT_DEADLINE_SECONDS) -> list[PageResult]:
    """Every page, read at the same time, in the order given. Returns after `deadline` seconds at the latest."""
    results: dict[int, PageResult] = {}
    lock = threading.Lock()

    def work(position: int, page: Page) -> None:
        try:
            result = read_page(page, fetcher, render)
        except Exception as e:                       # noqa: BLE001 -- one page must never take down the question
            log.exception("reading a list page failed: %s", page.list_url)
            result = PageResult(page, FETCH_FAILED, detail=f"{type(e).__name__}: {e}"[:200])
        with lock:
            results[position] = result

    # started with the run's context so that anything the work reports reaches the same listener, and as daemon threads so that a
    # page that hangs cannot keep the program from ending
    threads = [events.start_thread_with_context(work, i, page) for i, page in enumerate(pages)]
    end = time.monotonic() + deadline
    for thread in threads:
        thread.join(max(0.0, end - time.monotonic()))
    with lock:
        done = dict(results)
    return [done.get(i) or PageResult(page, TIMED_OUT, detail=f"not back after {deadline:g} s") for i, page in enumerate(pages)]
