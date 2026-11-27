"""
rag/capabilities/recent/parse.py
A list page's html -> items. One parser per page layout, chosen by the "parser" column of the registry.

Every parser reads only what the html holds, with fixed rules, and returns the items in page order. A page that holds no item gives
an empty list. The caller decides what that means: a page that is empty because it is a shell that needs a browser is a different
case from a page that really has no news, and the parser cannot tell them apart.

    jl_table       a table with the columns 日期, 標題 and 單位名稱 (the university's campus announcements)
    joomla_list    a Joomla category list of title and publication date (academic, general and student affairs news)
    mbox_list      a list of blocks with title and publication date (the library, the computer centre)
    moltke_events  the activity registration site's list of upcoming events

The layouts were read from pages captured under ../fixtures. A layout that changes will make a parser return fewer items or none,
and the tests that read the fixtures show it.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, replace
from datetime import date
from urllib.parse import unquote, urljoin, urlsplit

from bs4 import BeautifulSoup, Tag


@dataclass(frozen=True)
class Item:
    title: str
    url: str
    date: date | None         # publication date of an announcement, date the event takes place for an event
    kind: str                 # "announcement" or "event"
    unit: str = ""            # the unit named by the page, or worked out from the link, or "" when neither says
    pinned: bool = False      # shown first by the site whatever its date
    category: str = ""        # the type of an event, as the site names it
    place: str = ""           # where an event takes place
    time: str = ""            # when in the day an event takes place, in the words of the page


_ISO_DATE = re.compile(r"(\d{4})-(\d{2})-(\d{2})")
_SLASH_DATE = re.compile(r"(\d{4})/(\d{2})/(\d{2})")


def _text(node: Tag | None) -> str:
    return re.sub(r"\s+", " ", node.get_text(" ")).strip() if node else ""


def _to_date(match: re.Match | None) -> date | None:
    if not match:
        return None
    try:
        return date(int(match.group(1)), int(match.group(2)), int(match.group(3)))
    except ValueError:
        return None


def parse_jl_table(html: str, base_url: str) -> list[Item]:
    """Rows of a table whose cells are labelled 日期, 標題 and 單位名稱. A row with the small "置頂資訊" image is pinned: the site lists it
    first whatever its date, so rows are not in date order."""
    soup = BeautifulSoup(html, "html.parser")
    items: list[Item] = []
    for row in soup.select("table.listTB tr"):
        cells = {td.get("data-th"): td for td in row.find_all("td") if td.get("data-th")}
        if not {"日期", "標題"} <= cells.keys():
            continue
        link = cells["標題"].find("a", href=True)
        if link is None:
            continue
        items.append(Item(
            title=_text(link),
            url=urljoin(base_url, link["href"]),
            date=_to_date(_ISO_DATE.search(_text(cells["日期"]))),
            kind="announcement",
            unit=_text(cells.get("單位名稱")),
            pinned=row.find("i", class_="topimg") is not None,
        ))
    return items


def _joomla_unit(url: str) -> str:
    """The unit from a news link such as /zh/最新消息/註冊組-2/5839-title. The folder name is the unit with a number added by the site,
    either in front ("139-教學發展中心") or behind ("註冊組-2"), and the number is dropped. A link that is not under a unit's folder
    (a calendar page, for example) names no unit, so the result is empty and not a guess."""
    parts = [unquote(p) for p in urlsplit(url).path.split("/") if p]
    if len(parts) >= 4 and parts[1] == "最新消息":
        folder = re.sub(r"^\d+-", "", parts[2])
        return re.sub(r"-\d+$", "", folder)
    return ""


def parse_joomla_list(html: str, base_url: str) -> list[Item]:
    """Rows of a Joomla category list: a link as the title and a cell with the publication date. The title cell is a header cell on
    some sites and an ordinary cell on others. Some sites also have a cell naming the unit, which is used when it is there.

    A site marks a pinned row with the class "set-top". A list without that mark can still start with rows the site holds at the top,
    so see _leading_older_rows."""
    soup = BeautifulSoup(html, "html.parser")
    items: list[Item] = []
    marked: list[bool] = []
    for row in soup.select("tr"):
        link = _title_link(row.select_one(".list-title"))
        date_cell = row.select_one("td.list-date")
        if link is None or date_cell is None:
            continue
        url = urljoin(base_url, link["href"])
        unit_cell = row.select_one("td.list-category")
        items.append(Item(
            title=_text(link),
            url=url,
            date=_to_date(_ISO_DATE.search(_text(date_cell))),
            kind="announcement",
            # the cell repeats the name of the whole list before the unit's name
            unit=_text(unit_cell).removeprefix("訊息公告").strip() if unit_cell else _joomla_unit(url),
        ))
        marked.append(row.select_one(".set-top") is not None)
    pinned = marked if any(marked) else _leading_older_rows(items)
    return [replace(item, pinned=pin) for item, pin in zip(items, pinned)]


def _title_link(cell: Tag | None) -> Tag | None:
    """The link to the item itself. A title cell can also hold links to tags, which stand in a block of their own."""
    if cell is None:
        return None
    return next((a for a in cell.find_all("a", href=True) if a.find_parent(class_="tags") is None), None)


def _leading_older_rows(items: list[Item]) -> list[bool]:
    """Which rows are held at the top without a mark: the first rows that are older than some row further down. A list that runs from
    the newest to the oldest has none. This is a choice made from one page that the project owner confirmed. A row held at the top that
    is newer than everything below it cannot be told apart, and it stands where its date would put it anyway."""
    held = []
    for i, item in enumerate(items):
        later = [x.date for x in items[i + 1:] if x.date]
        if not item.date or not later or item.date >= max(later):
            break
        held.append(True)
    return held + [False] * (len(items) - len(held))


def parse_mbox_list(html: str, base_url: str) -> list[Item]:
    """The list of blocks that some unit sites use: each block holds a title link and a publication date, and a pinned one also an
    image of class "topimg". The list does not name a unit."""
    soup = BeautifulSoup(html, "html.parser")
    items: list[Item] = []
    for box in soup.select("div.mbox"):
        link = box.select_one(".mtitle a[href]")
        stamp = box.select_one("i.mdate")
        if link is None or stamp is None:
            continue
        items.append(Item(
            title=_text(link),
            url=urljoin(base_url, link["href"]),
            date=_to_date(_ISO_DATE.search(_text(stamp))),
            kind="announcement",
            pinned=box.select_one("i.topimg") is not None,
        ))
    return items


def parse_moltke_events(html: str, base_url: str) -> list[Item]:
    """The events of the activity registration site. Each event is one block that holds a heading with the link to its detail page,
    the date next to a calendar icon, the time next to a clock icon and the place next to a pin icon. The time is free text typed by
    the organiser (one range, several ranges, a note about the hours), so it is kept as written and not split into a start and an
    end. The list does not name the organising unit, so the unit is empty. An event can be linked twice in the page, so events are
    told apart by their link."""
    soup = BeautifulSoup(html, "html.parser")
    items: list[Item] = []
    seen: set[str] = set()
    for heading in soup.find_all("h4"):
        link = heading.find("a", href=re.compile("conferenceInfo"))
        if link is None:
            continue
        url = urljoin(base_url, link["href"])
        if url in seen:
            continue
        seen.add(url)
        block = heading
        while block.parent is not None and len(block.parent.find_all("h4")) == 1:
            block = block.parent
        calendar = block.find("i", class_="fa-calendar-days")
        clock = block.find("i", class_="fa-clock")
        place = block.find("i", class_="fa-location-dot")
        type_box = block.find(class_="event-type")
        items.append(Item(
            title=_text(link),
            url=url,
            date=_to_date(_SLASH_DATE.search(_text(calendar.parent))) if calendar else None,
            kind="event",
            category=_text(type_box),
            place=_text(place.parent) if place else "",
            time=_text(clock.parent) if clock else "",
        ))
    return items


PARSERS = {
    "jl_table": parse_jl_table,
    "joomla_list": parse_joomla_list,
    "mbox_list": parse_mbox_list,
    "moltke_events": parse_moltke_events,
}
