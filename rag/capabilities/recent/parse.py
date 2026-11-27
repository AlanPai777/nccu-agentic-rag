"""
rag/capabilities/recent/parse.py
A list page's html -> items. One parser per page layout, chosen by the "parser" column of the registry.

Every parser reads only what the html holds, with fixed rules, and returns the items in page order. A page that holds no item gives
an empty list. The caller decides what that means: a page that is empty because it is a shell that needs a browser is a different
case from a page that really has no news, and the parser cannot tell them apart.

    jl_table       a table with the columns 日期, 標題 and 單位名稱 (the university's campus announcements)
    joomla_list    a Joomla category list of title and publication date (the academic affairs news)
    moltke_events  the activity registration site's list of upcoming events

The layouts were read from pages captured under ../fixtures. A layout that changes will make a parser return fewer items or none,
and the tests that read the fixtures show it.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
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
    """Rows of a Joomla category list: a link as the title and a cell with the publication date."""
    soup = BeautifulSoup(html, "html.parser")
    items: list[Item] = []
    for row in soup.select("tr"):
        link = row.select_one("th.list-title a[href]")
        date_cell = row.select_one("td.list-date")
        if link is None or date_cell is None:
            continue
        url = urljoin(base_url, link["href"])
        items.append(Item(
            title=_text(link),
            url=url,
            date=_to_date(_ISO_DATE.search(_text(date_cell))),
            kind="announcement",
            unit=_joomla_unit(url),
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
    "moltke_events": parse_moltke_events,
}
