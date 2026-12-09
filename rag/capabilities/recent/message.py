"""
rag/capabilities/recent/message.py
The text that carries the recent items into the conversation, for the model that writes the answer and for the ledger that lists
what was read, and the rules the answering model follows when such a message is there.

Facts are stated here by the program, so the model only has to retell them: how far each page reaches, whether a period holds
nothing, and what must be said because it was not read. A count of the items in a period is written only when the page covered the
whole period, because otherwise the number is only what happened to be on the page.

Titles, units, places and times are words taken from web pages. They are put on one line each, behind an indent, and cannot pass as a
ledger marker. The only lines that start with a marker are the ones written here, one for each page that was read.
"""

from __future__ import annotations

import re
from datetime import date

from langchain_core.messages import HumanMessage

from rag.capabilities.recent import collect as C
from rag.capabilities.recent import registry
from rag.capabilities.recent.organize import Selection, organize
from rag.capabilities.recent.parse import Item
from rag.capabilities.recent.timeintent import Window
from rag.live import config, ledger
from rag.live.clock import taipei_minute

HEADER = "[近期項目]"
_WEEKDAYS = "一二三四五六日"
_KIND_NAMES = {"announcement": "公告，日期是發布日", "event": "活動，日期是舉辦日"}
PINNED = "（網站置頂）"
PINNED_OUTSIDE = "（網站置頂，不在問的期間內）"
ADDED = "（不在問的期間內，是離期間最近的項目）"


# Added to the end of the answering prompt only when the conversation holds a recent message, so every other question keeps its prompt
# as it was. The example is written with placeholders on purpose, to give a small model less to copy into an answer. That it follows
# these rules cannot be checked without running it.
ANSWER_RULES = """【近期公告與活動】對話歷史裡有開頭為「[近期項目」的區塊。回答近期公告或活動的部分時，
另外遵守下面的規則（問題的其他部分仍照上面的規則）：

甲. 近期的公告與活動只能取自這個區塊，以及這次用讀頁工具讀到的列表分頁與內頁。
    搜尋工具查到的其他內容是舊資料，不可當作近期公告或活動。
乙. 依清單分段，段落標題用清單名稱：照抄區塊裡以「#### 」開頭的那一行（含「看完整列表」連結）。
    只列和問題有關的類別：問公告列公告，問活動列活動，問消息或更新兩者都列。
丙. 每一則照抄區塊裡以「- 」開頭的那一行，活動連同下面縮排的那一行。日期、標題、網址都不要改寫，
    不要改成「・」或其他格式，不要把網址另外寫出來。期間內的優先，筆數多時挑重點列。
丁. 標「（網站置頂）」的要寫明是置頂。標「不在問的期間內」的要和期間內的分開，
    明說它不是那段期間的。區塊寫「沒有指定期間」時，不分期間內外，置頂項目只標置頂。
戊. 不要計算或宣稱總數，不要寫「沒有其他」「沒有更多」。
    只有區塊寫明「問的期間內沒有項目」時，才可以說那個單位在那段期間沒有。
己. 區塊寫「必須告知同學」的內容一定要寫進答案，並附該單位的列表頁連結。
    「未查到」的單位要說沒有查到，不能說沒有公告。
    「沒有查」是這次沒有去讀，「沒有查到」是讀了但沒有成功，兩者不可互換。
庚. 結尾只寫一行「其他單位沒有查。」，不要另外列「更多公告請見」或網址清單。
    這部分的來源用段落標題的連結即可。
辛. 這部分不需要步驟、承辦人或表單。
壬. 公告清單的日期是發布日。標題或內頁沒有寫明舉辦日期時，不可說活動在那一天舉行。
癸. 讀過分頁時，寫明查到哪一天。讀到最舊的一頁沒有早於要找的日期時，要講明之後的分頁可能還有。

寫法範例（內容是虛構的，只示範有指定期間時的格式，不可抄進答案）：
#### 某清單甲　[看完整列表](列表網址)

- 01/02　[○○○](公告網址)

#### 某清單乙　[看完整列表](列表網址)

問的期間內沒有項目。以下是最近的（不是那段期間的）：

- 01/01　（網站置頂）[○○○](公告網址)

#### 某清單丙　[看完整列表](列表網址)

這次沒有查到，不代表沒有更新。

其他單位沒有查。"""


def has_recent_message(messages: list) -> bool:
    return any(isinstance(m, HumanMessage) and str(m.content).startswith(HEADER) for m in messages)


def _clean(text: str) -> str:
    return ledger.sanitize(re.sub(r"\s+", " ", text or "")).strip()


def _link(url: str) -> str:
    return _clean(url).replace(" ", "%20")


def _period(window: Window | None) -> str:
    if window is None:
        return "沒有指定期間，列最新的項目"
    if window.start == window.end:
        return window.start.isoformat()
    return f"{window.start.isoformat()} 到 {window.end.isoformat()}"


def _opening(today: date, window: Window | None) -> list[str]:
    return [
        f"{HEADER} 查詢日 {today.isoformat()}（星期{_WEEKDAYS[today.weekday()]}）。問的期間：{_period(window)}。",
        "下面是這次現場讀取各網站列表頁的結果。",
        f"搜尋工具查到的是約 {config.SNAPSHOT_ASOF} 的舊資料，不可當作近期公告或近期活動。",
        "下面沒有列出的單位沒有查，不代表沒有更新。",
    ]


def _day(day: date, today: date) -> str:
    return f"{day:%m/%d}" if day.year == today.year else f"{day:%Y/%m/%d}"


def _balanced(text: str, opening: str, closing: str) -> bool:
    depth = 0
    for ch in text:
        depth += (ch == opening) - (ch == closing)
        if depth < 0:
            return False
    return depth == 0


def _markdown_link(title: str, url: str) -> str:
    """A link the front end can render. Brackets or parentheses that do not pair up would end the link early, so only then are they
    escaped, which keeps the ordinary title and address as they are."""
    if not _balanced(title, "[", "]"):
        title = title.replace("[", "\\[").replace("]", "\\]")
    if not _balanced(url, "(", ")"):
        url = url.replace("(", "%28").replace(")", "%29")
    return f"[{title}]({url})"


def _heading(unit: str, url: str) -> str:
    return f"#### {_clean(unit)}　{_markdown_link('看完整列表', _link(url))}"


def _item_line(item: Item, selection: Selection, today: date) -> str:
    """One item as the markdown the answer should show, so the model only has to copy it. The date comes first: the front end tells a
    list of recent items from other lists by that."""
    outside = item in selection.pinned_extra and selection.coverage != "latest"
    if item.pinned:
        label = PINNED_OUTSIDE if outside else PINNED
    else:
        label = ADDED if item in selection.added else ""
    link = _markdown_link(_clean(item.title), _link(item.url))
    unit = _clean(item.unit) if item.kind != "event" and item.unit else ""
    parts = [_day(item.date, today)] + ([unit] if unit else []) + [label + link]
    line = "- " + "　".join(parts)
    if item.kind == "event":
        facts = [f"{name}：{_clean(value)}" for name, value in (("類型", item.category), ("時間", item.time), ("地點", item.place)) if value]
        if facts:
            line += "\n  - " + "　".join(facts)
    return line


def _coverage_lines(result: C.PageResult, selection: Selection, window: Window | None) -> list[str]:
    url = _link(result.page.list_url)
    reach = f"讀了列表第 1 頁，抓到 {selection.total} 則"
    if selection.covered_from:
        reach += f"，這一頁最舊到 {selection.covered_from.isoformat()}"
    if result.page.kind == "event":
        dated = [it.date for it in result.items if it.date]
        if dated:
            reach += f"，清單是今天起的活動，列到 {max(dated).isoformat()}"
    lines = [f"涵蓋：{reach}。"]
    if window is not None and selection.coverage == "full":
        if selection.in_window_total == 0:
            lines.append("問的期間內沒有項目（這一頁完整涵蓋了問的期間）。")
        elif selection.more:
            lines.append(f"問的期間內有 {selection.in_window_total} 則（涵蓋完整），這裡列出 {len(selection.in_window)} 則。")
        else:
            lines.append(f"問的期間內有 {selection.in_window_total} 則（涵蓋完整）。")
    if selection.disclose:
        why = {"none": "這一頁沒有涵蓋到問的期間", "partial": "這一頁只涵蓋到問的期間的一部分",
               "unknown": "讀不到有日期的項目"}.get(selection.coverage, "沒有完整查到問的期間")
        lines.append(f"必須告知同學：{why}，沒有查到的部分不能說沒有，請附上列表頁 {url}")
    if selection.total and selection.undated * 2 >= selection.total:
        lines.append(f"必須告知同學：多數項目讀不到日期，網頁版型可能改了，請附上列表頁 {url}")
    return lines


def _failure_reason(result: C.PageResult) -> str:
    reason = {
        C.ROBOTS_DISALLOWED: "該網站的 robots.txt 不允許自動讀取此頁",
        C.ROBOTS_UNREACHABLE: "無法取得該網站的 robots.txt，依規範視為不允許",
        C.CERTIFICATE: "該網站的憑證無法驗證",
        C.FETCH_FAILED: "連線失敗或網站回應錯誤",
        C.UNREADABLE: "頁面結構讀不出項目",
        C.TIMED_OUT: "網站逾時沒有回應",
    }[result.state]
    return reason + ("，用瀏覽器再試一次仍讀不到" if result.rendered else "")


def marker(result: C.PageResult) -> str:
    """The ledger line of a page that was read."""
    return ledger.make_marker(_link(result.page.list_url), ledger.LIVE_NEW, taipei_minute(result.fetched_at or None), config.SNAPSHOT_ASOF,
                              result.tls_unverified, cached=result.cached, age_min=result.age_min, title=result.page.unit)


def _block(result: C.PageResult, window: Window | None, today: date) -> list[str]:
    page = result.page
    heading = f"{_clean(page.unit)}（{_KIND_NAMES[page.kind]}）　列表頁：{_link(page.list_url)}"
    if not result.ok:
        return [heading, _heading(page.unit, page.list_url), f"未查到：{_failure_reason(result)}。", "必須告知同學：這個單位沒有查到，不代表沒有更新，請附上列表頁連結。"]
    selection = organize(result.items, window, page.kind, today=today)
    items = [_item_line(item, selection, today) for item in selection.shown()]
    return [marker(result), heading, _heading(page.unit, page.list_url)] + _coverage_lines(result, selection, window) + items


def _office_line(office: str, results: list[C.PageResult]) -> str:
    units = "、".join(r.page.unit for r in results if registry.office_name(r.page) == office)
    return f"必須告知同學：指名「{office}」，這次只查了登錄的 {units}，{office}的其他單位沒有查。"


def compose(results: list[C.PageResult], window: Window | None, today: date, offices: list[str] | None = None) -> str:
    lines = _opening(today, window)
    lines += [_office_line(office, results) for office in offices or []]
    for result in results:
        lines.append("")
        lines += _block(result, window, today)
    return "\n".join(lines)


SUGGESTIONS_SHOWN = 3      # more buttons than this make the choice harder, the units left out come up once these have been read


def suggested_questions(messages: list, pages: list[registry.Page]) -> list[str]:
    """Further questions to offer after an answer: one for each unit of the registry that the recent lists of this conversation did not
    read. A unit that belongs to an office is offered under the office's name. Each is a whole question, so asking it needs nothing from
    this one, and it is worded so that the keyword layer of the router takes it as recent. Empty when no list page was read."""
    heads = [str(m.content) for m in messages if isinstance(m, HumanMessage) and str(m.content).startswith(HEADER)]
    read = [p for p in pages if any(f"列表頁：{_link(p.list_url)}" in text for text in heads)]
    if not read:
        return []
    name = lambda page: registry.office_name(page) or page.unit
    done = {name(p) for p in read}
    # units that are read without being named come last, so the ones a reader has not met come first
    others = [name(p) for p in sorted(pages, key=lambda p: p.preset) if p.aliases and name(p) not in done]
    return [f"{unit}最近有什麼新公告" for unit in dict.fromkeys(others)][:SUGGESTIONS_SHOWN]


def suggestions(messages: list, pages: list[registry.Page]) -> str:
    """The same questions as lines of text for the end of an answer, or "" when there are none."""
    questions = suggested_questions(messages, pages)
    if not questions:
        return ""
    return "\n\n如果想知道更多，可以查看：\n" + "\n".join(f"・{q}" for q in questions)


def live_off(today: date) -> str:
    """For a question that did not ask for the site to be checked. Nothing was read, so there is no marker."""
    return "\n".join([
        f"{HEADER} 查詢日 {today.isoformat()}。這次沒有開啟查現場，所以沒有讀取任何網站。",
        f"近期公告與活動需要開啟查現場才能查。目前資料庫是約 {config.SNAPSHOT_ASOF} 的資料，不能代表近期狀況。",
        "必須告知同學：請開啟查現場後再問一次。",
    ])
