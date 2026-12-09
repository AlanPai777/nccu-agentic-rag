"""
rag/capabilities/recent/registry.py
Which list pages exist and how to read each one.

data/recent-pages.csv is the source. A person edits it, one row per list page, so a unit that has both announcements and events
has two rows. scripts/build_registry.py turns it into data/recent-pages.jsonl, which is what the feature reads at run time, and
a test fails when the two differ. The csv is the file that is kept in version control as the source, because without it the
jsonl cannot be rebuilt.

Columns
    unit         the name shown to the asker
    aliases      the words by which a question names the unit, separated by "|", or empty when it cannot be named
    parent       the names of the office the unit belongs to, separated by "|" with the one to show first, or empty. A question that
                 names the office reads every page under it
    host         the host of the page, which must be the host of list_url
    list_url     the address of the list page
    kind         "announcement" (dates are publication dates) or "event" (dates are the dates on which events take place)
    parser       a name from parse.PARSERS
    preset       "yes" when the page is read for a question that names no unit, "no" when only a question that names the unit reads it.
                 A question that names units reads their pages only
    pagination   how later pages are addressed, or empty when it was not looked at
    verified_on  the day a person last confirmed that the row works
    evidence     what was seen and how it was confirmed, so that a later reader can judge it again
    note         anything else worth knowing about the page
"""

from __future__ import annotations

import csv
import json
from dataclasses import asdict, dataclass
from datetime import date
from pathlib import Path
from urllib.parse import urlsplit

from rag.capabilities.recent.parse import PARSERS
from rag.live.allowlist import is_allowed

DATA_DIR = Path(__file__).resolve().parent / "data"
CSV_PATH = DATA_DIR / "recent-pages.csv"
JSONL_PATH = DATA_DIR / "recent-pages.jsonl"

COLUMNS = ("unit", "aliases", "parent", "host", "list_url", "kind", "parser", "preset", "pagination", "verified_on", "evidence", "note")
KINDS = ("announcement", "event")


@dataclass(frozen=True)
class Page:
    unit: str
    aliases: str
    parent: str
    host: str
    list_url: str
    kind: str
    parser: str
    preset: bool
    pagination: str
    verified_on: str
    evidence: str
    note: str


def _check(row: dict, line: int) -> Page:
    def fail(why: str) -> ValueError:
        return ValueError(f"{CSV_PATH.name} row {line}: {why}")

    for name in ("unit", "host", "list_url", "kind", "parser", "preset", "verified_on", "evidence"):
        if not (row.get(name) or "").strip():
            raise fail(f"column {name} is empty")
    if not is_allowed(row["list_url"]):
        raise fail(f"{row['list_url']} is not an address that may be fetched")
    if urlsplit(row["list_url"]).hostname != row["host"]:
        raise fail(f"host {row['host']} is not the host of list_url")
    if row["kind"] not in KINDS:
        raise fail(f"kind {row['kind']!r} is not one of {KINDS}")
    if row["parser"] not in PARSERS:
        raise fail(f"parser {row['parser']!r} is not one of {sorted(PARSERS)}")
    if row["preset"] not in ("yes", "no"):
        raise fail("preset must be yes or no")
    try:
        date.fromisoformat(row["verified_on"])
    except ValueError:
        raise fail("verified_on must be a date written YYYY-MM-DD") from None
    return Page(preset=row["preset"] == "yes", **{k: row.get(k, "") for k in COLUMNS if k != "preset"})


def read_csv(path: Path = CSV_PATH) -> list[Page]:
    with open(path, encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f)
        if tuple(reader.fieldnames or ()) != COLUMNS:
            raise ValueError(f"{path.name} must have the columns {COLUMNS}, it has {reader.fieldnames}")
        pages = [_check(row, line) for line, row in enumerate(reader, start=2)]
    urls = [p.list_url for p in pages]
    if len(set(urls)) != len(urls):
        raise ValueError(f"{path.name} lists a page twice")
    return pages


def to_jsonl(pages: list[Page]) -> str:
    """The text of the jsonl file for these pages. Always the same text for the same pages, so that a test can compare it with the file."""
    return "".join(json.dumps(asdict(p), ensure_ascii=False) + "\n" for p in pages)


def load(path: Path = JSONL_PATH) -> list[Page]:
    with open(path, encoding="utf-8") as f:
        return [Page(**json.loads(line)) for line in f if line.strip()]


def preset_pages(pages: list[Page]) -> list[Page]:
    return [p for p in pages if p.preset]


def _words(field: str) -> list[str]:
    return [w.strip() for w in field.split("|") if w.strip()]


def office_name(page: Page) -> str:
    """The name of the office a unit belongs to, or "" when the registry gives none."""
    names = _words(page.parent)
    return names[0] if names else ""


def named_pages(pages: list[Page], query: str) -> tuple[list[Page], list[str]]:
    """The pages of the units a question names, in the order of the registry, and the offices that were read through their units. An
    office is spread over its units only when the question names none of them, so 學務處身心健康中心 reads the one centre."""
    named = [p for p in pages if any(w in query for w in _words(p.aliases))]
    offices = {office_name(p) for p in pages
               if any(w in query for w in _words(p.parent)) and not any(office_name(n) == office_name(p) for n in named)}
    chosen = [p for p in pages if p in named or office_name(p) in offices]
    return chosen, sorted(offices)
