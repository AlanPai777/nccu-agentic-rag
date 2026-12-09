"""
rag/live/robots.py
Says whether a page may be fetched, according to the host's robots.txt, following RFC 9309.

    check(url, fetcher) -> Verdict

robots.txt is requested through the same Fetcher as the pages, so it gets the same rate limit, the same circuit breaker and the
same list of hosts whose certificate is not verified.

What the answer to the robots.txt request means
    200 with rules                          the rules are applied
    4xx, or a 200 that is empty, or a 200
    that is an HTML page (an error page
    dressed as a success)                   there are no rules, everything is allowed
    certificate cannot be verified          CERTIFICATE: the host cannot be talked to at all, which is reported as such
    anything else (5xx, 429, timeout,
    refused connection, a redirect that
    leaves the university, too large,
    breaker open)                           UNREACHABLE: the whole host is treated as disallowed

The standard treats 429 like any other 4xx. It is treated as unreachable here, because a server that says it is being asked too
often should not be asked for more.

Which rules apply: only the group for "*". The agent name this project sends is its own, so no site writes a group for it.
Crawl-delay is not read. The one host that asks for it has its pace written in config.HOST_POLICY.

The standard library's robotparser is not used. It does not understand "*" or "$" inside a path, and it lets the first matching
line win, while the standard says the longest match wins and Allow wins a tie.

Answers that settle the question (rules, or no rules) are kept in the live cache for a day. Failures are not kept, so the next
question tries again, and the circuit breaker limits how often a failing host is tried.
"""

from __future__ import annotations

import hashlib
import logging
import re
from dataclasses import dataclass
from urllib.parse import urlsplit

from rag.live.allowlist import is_allowed
from rag.live.cache import CacheRow
from rag.live.fetcher import Fetcher, LiveResult

log = logging.getLogger("rag.live")

CACHE_KIND = "robots"

ALLOWED = "allowed"
DISALLOWED = "disallowed"        # the host's rules say no
UNREACHABLE = "unreachable"      # the rules could not be obtained, so the host is treated as saying no
CERTIFICATE = "certificate"      # the certificate cannot be verified, so neither the rules nor the page can be read


@dataclass(frozen=True)
class Rule:
    allow: bool
    pattern: str         # normalised, may hold "*" and a final "$"


@dataclass(frozen=True)
class Verdict:
    state: str                       # ALLOWED, DISALLOWED, UNREACHABLE or CERTIFICATE
    detail: str = ""                 # the rule that decided, or why the rules could not be obtained
    from_cache: bool = False
    tls_unverified: bool = False     # robots.txt was read from a host whose certificate is not verified

    @property
    def allowed(self) -> bool:
        return self.state == ALLOWED


# --- the rules ---------------------------------------------------------------------------------

_UNRESERVED = frozenset("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-._~")
_PERCENT = re.compile(r"%([0-9A-Fa-f]{2})")


def _normalise(text: str) -> str:
    """The same spelling for the same path, so that a rule and an address can be compared: characters outside printable ASCII are
    percent-encoded as UTF-8, an encoded character that never needs encoding is decoded, and the other encodings use capitals."""
    encoded = "".join(c if 0x20 < ord(c) < 0x7F else "".join(f"%{b:02X}" for b in c.encode("utf-8")) for c in text)

    def fix(m: re.Match) -> str:
        char = chr(int(m.group(1), 16))
        return char if char in _UNRESERVED else f"%{m.group(1).upper()}"

    return _PERCENT.sub(fix, encoded)


def parse_rules(text: str) -> list[Rule]:
    """The allow and disallow lines of every group that names "*". A group is one or more user-agent lines followed by rules. Lines
    of other kinds (Sitemap, Crawl-delay) do not end a group."""
    rules: list[Rule] = []
    agents: list[str] = []
    rules_started = False
    for raw in text.lstrip("﻿").splitlines():
        line = raw.split("#", 1)[0].strip()
        if ":" not in line:
            continue
        key, value = (part.strip() for part in line.split(":", 1))
        key = key.lower()
        if key == "user-agent":
            if rules_started:                 # a user-agent line after rules opens a new group
                agents, rules_started = [], False
            agents.append(value)
        elif key in ("allow", "disallow"):
            rules_started = True
            if value and "*" in agents:       # an empty value forbids nothing and allows nothing
                rules.append(Rule(key == "allow", _normalise(value)))
    return rules


def _matches(pattern: str, path: str) -> bool:
    anchored = pattern.endswith("$")
    body = pattern[:-1] if anchored else pattern
    # runs of "*" mean the same as one, and collapsing them keeps a strange file from making the match slow
    body = re.sub(r"\*+", "*", body)
    regex = ".*".join(re.escape(part) for part in body.split("*"))
    return re.match(regex + (r"\Z" if anchored else ""), path, re.DOTALL) is not None


def decide(rules: list[Rule], url: str) -> tuple[bool, Rule | None]:
    """(allowed, the rule that decided or None). The longest matching pattern wins, and an Allow wins against a Disallow of the
    same length. Nothing matching means allowed, and robots.txt itself is always allowed."""
    parts = urlsplit(url)
    path = _normalise((parts.path or "/") + (f"?{parts.query}" if parts.query else ""))
    if path == "/robots.txt":
        return True, None
    best: Rule | None = None
    for rule in rules:
        if not _matches(rule.pattern, path):
            continue
        if best is None or (len(rule.pattern), rule.allow) > (len(best.pattern), best.allow):
            best = rule
    return (True, None) if best is None else (best.allow, best)


# --- obtaining them ------------------------------------------------------------------------------

def robots_url(url: str) -> str:
    parts = urlsplit(url)
    return f"{parts.scheme}://{parts.netloc}/robots.txt"


def _rules_text(result: LiveResult) -> str | None:
    """The text of the rules in a definite answer ("" when there are none), or None when the answer settles nothing."""
    if result.ok:
        text = result.body.decode("utf-8", errors="replace").lstrip("﻿")
        return "" if text.lstrip().startswith("<") else text     # an HTML page in place of the file means there is no file
    if result.error in ("http_4xx", "soft_404"):
        return ""
    if result.error == "empty" and 200 <= result.status < 300:
        return ""
    return None


def _verdict(text: str, url: str, from_cache: bool, tls_unverified: bool) -> Verdict:
    allowed, rule = decide(parse_rules(text), url)
    detail = "" if rule is None else f"{'Allow' if rule.allow else 'Disallow'}: {rule.pattern}"
    return Verdict(ALLOWED if allowed else DISALLOWED, detail, from_cache, tls_unverified)


def check(url: str, fetcher: Fetcher) -> Verdict:
    """May `url` be fetched? Sends at most the request for the host's robots.txt, and none when a recent answer is cached."""
    if not is_allowed(url):
        return Verdict(DISALLOWED, "not an address of the university")
    address = robots_url(url)
    cache = fetcher.cache
    if cache:
        row = cache.get(address)
        if row and row.kind == CACHE_KIND:      # the cache is keyed by address, and a page row for the same address is not this
            return _verdict(row.text, url, True, row.tls_unverified)

    result = fetcher.fetch(address, kind=CACHE_KIND, raw=True)
    if result.error == "tls":
        log.warning("robots.txt: certificate not verified for %s: %s", address, result.detail)
        return Verdict(CERTIFICATE, result.detail)
    text = _rules_text(result)
    if text is None:
        why = result.detail or result.error
        log.warning("robots.txt unreachable, treating the host as disallowed: %s (%s)", address, why)
        return Verdict(UNREACHABLE, why, tls_unverified=result.tls_unverified)
    if cache:
        # the time is taken here because a 4xx answer carries none, and a row without one would expire the moment it is written
        digest = hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]
        cache.put(CacheRow(address, CACHE_KIND, result.final_url or address, cache.now(), result.status, result.raw_hash, digest,
                           text, None, result.tls_unverified))
    return _verdict(text, url, False, result.tls_unverified)
