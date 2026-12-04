"""
Offline tests of the unit pages: their parsers on the saved pages, naming a unit in a question, what the node then reads, and the
further questions offered after an answer. The sites are fake, the model is replaced and nothing is sent.

Run from the repository root:  python -m unittest rag.capabilities.recent.tests.test_units
"""

import unittest
from datetime import date
from pathlib import Path
from unittest import mock

from langchain_core.messages import AIMessage, HumanMessage

from rag.agentic.nodes import synthesis
from rag.capabilities.recent import message, node, registry
from rag.capabilities.recent.organize import organize
from rag.capabilities.recent.parse import PARSERS, Item, _leading_older_rows
from rag.capabilities.recent.tests.test_node import Base
from rag.router import QueryType, _keyword_route
from langchain_core.messages import ToolMessage
from rag.live import ledger
from rag.live.sources import build_sources

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"
PAGES = registry.load()
BY_UNIT = {p.unit: p for p in PAGES}


def items_of(unit, name):
    page = BY_UNIT[unit]
    return PARSERS[page.parser]((FIXTURES / f"{name}.html").read_text(encoding="utf-8"), page.list_url)


class UnitParserTest(unittest.TestCase):
    def check(self, unit, name, count, pinned):
        items = items_of(unit, name)
        self.assertEqual(len(items), count)
        self.assertEqual([i.date.isoformat() for i in items if i.pinned], pinned)
        for item in items:
            self.assertTrue(item.title and item.date and item.url.startswith("https://"), item)
            self.assertNotIn("/tags/", item.url)
            self.assertEqual(item.kind, "announcement")
        return items

    def test_general_affairs_with_its_unit_and_its_unmarked_rows_at_the_top(self):
        items = self.check("總務處", "nccuga_news", 30, ["2026-10-28", "2026-10-20", "2026-10-20"])
        self.assertEqual((items[0].unit, items[3].unit, items[3].date), ("總務長室", "規劃組", date(2026, 11, 27)))

    def test_the_student_affairs_units_with_marked_rows(self):
        items = self.check("課外活動組", "osa_activity_news", 10,
                           ["2026-11-27", "2026-11-24", "2026-11-20", "2026-11-16", "2026-09-22", "2025-10-13"])
        self.assertTrue(items[0].title.startswith("【場地】"))
        self.check("身心健康中心", "osa_health_news", 10, ["2026-11-12", "2026-11-03", "2026-08-13"])

    def test_the_block_lists(self):
        library = self.check("圖書館", "lib_news", 12, ["2026-07-01", "2026-11-16"])
        self.assertTrue(library[0].title.startswith("【服務公告】入館證件提醒"))
        self.check("電算中心", "cc_news", 12, [])

    def test_the_academic_affairs_list_still_has_nothing_pinned(self):
        self.assertEqual([i for i in items_of("教務處", "aca_news_all") if i.pinned], [])

    def test_only_the_leading_rows_older_than_a_later_one_are_held(self):
        def rows(*days):
            return [Item("t", "u", date(2026, 11, d), "announcement") for d in days]

        self.assertEqual(_leading_older_rows(rows(3, 2, 9, 8, 1, 5)), [True, True, False, False, False, False])
        self.assertEqual(_leading_older_rows(rows(9, 8, 8, 1)), [False] * 4)
        self.assertEqual(_leading_older_rows([]), [])


class NamingTest(unittest.TestCase):
    def named(self, query):
        pages, offices = registry.named_pages(PAGES, query)
        return [p.unit for p in pages], offices

    def test_a_unit_is_found_by_any_of_its_words(self):
        for query, unit in (("圖書館最近有什麼公告", "圖書館"), ("達賢圖書館最近有什麼公告", "圖書館"), ("計中今天有什麼公告", "電算中心"),
                            ("課外組最近有什麼公告", "課外活動組"), ("總務處最近有什麼公告", "總務處"), ("教務處今天有什麼公告", "教務處")):
            self.assertEqual(self.named(query), ([unit], []), query)

    def test_two_units_are_both_read(self):
        self.assertEqual(self.named("電算中心和圖書館今天有什麼公告"), (["圖書館", "電算中心"], []))

    def test_an_office_reads_the_units_under_it(self):
        for query in ("學務處最近有什麼公告", "學生事務處最近有什麼公告"):
            self.assertEqual(self.named(query), (["課外活動組", "身心健康中心"], ["學務處"]), query)

    def test_a_unit_named_with_its_office_is_read_alone(self):
        self.assertEqual(self.named("學務處身心健康中心最近有什麼公告"), (["身心健康中心"], []))

    def test_a_question_that_names_nothing_registered(self):
        for query in ("今天有什麼公告", "研發處最近有什麼公告"):
            self.assertEqual(self.named(query), ([], []), query)


class NodeTest(Base):
    SAVED = {"www.lib.nccu.edu.tw": "lib_news", "osa.nccu.edu.tw": "osa_activity_news"}     # what the fake sites answer for the unit hosts

    def asked_after(self, query):
        for host, name in self.SAVED.items():
            self.sites.pages[host] = (200, (FIXTURES / f"{name}.html").read_bytes())
        text = self.content(node.recent_node(self.state(query)))
        return text

    def test_only_the_named_unit_is_requested(self):
        text = self.asked_after("圖書館最近有什麼公告")
        self.assertEqual({a.split("/")[0] for a in self.sites.asked}, {"www.lib.nccu.edu.tw"})     # its robots.txt and its list
        self.assertIn("圖書館（公告", text)
        self.assertNotIn("校首頁（", text)

    def test_an_office_says_that_the_rest_of_it_was_not_read(self):
        text = self.asked_after("學務處最近有什麼公告")
        self.assertIn("指名「學務處」，這次只查了登錄的 課外活動組、身心健康中心", text)


class ServerEventTest(unittest.TestCase):
    def sent(self, messages):
        import asyncio

        import server

        async def run():
            queue = asyncio.Queue()
            graph = mock.Mock()
            graph.aget_state = mock.AsyncMock(return_value=mock.Mock(values={"messages": messages}))
            with mock.patch.object(server, "_graph", graph):
                await server._put_suggestions({}, queue)
            return [queue.get_nowait() for _ in range(queue.qsize())]

        return asyncio.run(run())

    def test_a_link_survives_odd_titles_and_addresses(self):
        self.assertEqual(message._markdown_link("【徵才】甲 [重要] (外補)", "https://x/a(1)"), "[【徵才】甲 [重要] (外補)](https://x/a(1))")
        self.assertEqual(message._markdown_link("甲]乙", "https://x/a)"), "[甲\\]乙](https://x/a%29)")
        self.assertEqual(message._day(date(2025, 10, 13), date(2026, 12, 4)), "2025/10/13")
        self.assertEqual(message._day(date(2026, 1, 2), date(2026, 12, 4)), "01/02")

    def test_the_activity_pages_are_a_site_apart_from_the_forms(self):
        urls = ("https://moltke.nccu.edu.tw/formservice_SSO/link.jsp?viewdetail=QP-T01-03-02",
                "https://moltke.nccu.edu.tw/Registration/registration.do?action=conferenceList")
        msgs = [ToolMessage(content="get_page 取得 1 字\n" + ledger.make_marker(u, "snapshot", "", "2026-01-01", title="t", kind="page") + "\n\n…",
                            tool_call_id=str(i)) for i, u in enumerate(urls)]
        groups = build_sources(msgs, False)["groups"]
        self.assertEqual([(g["host"], g["name"]) for g in groups],
                         [("moltke.nccu.edu.tw", "校務表單服務"), ("moltke.nccu.edu.tw", "活動網")])

    def test_the_server_sends_the_questions_after_a_recent_answer_only(self):
        listed = HumanMessage(f"{message.HEADER}\n圖書館（公告）　列表頁：{message._link(BY_UNIT['圖書館'].list_url)}")
        [event] = self.sent([listed])
        self.assertEqual((event["type"], event["items"][0]), ("suggestions", "總務處最近有什麼新公告"))
        self.assertEqual(self.sent([HumanMessage("如何辦理休學")]), [])


class SuggestionTest(unittest.TestCase):
    def offered(self, *units):
        heads = "\n".join(f"{BY_UNIT[u].unit}（公告，日期是發布日）　列表頁：{message._link(BY_UNIT[u].list_url)}" for u in units)
        text = message.suggestions([HumanMessage(f"{message.HEADER} 查詢日\n{heads}")], PAGES)
        return [line.removeprefix("・").removesuffix("最近有什麼新公告") for line in text.splitlines() if line.startswith("・")]

    def test_the_units_that_were_not_read_are_offered(self):
        self.assertEqual(self.offered("校首頁", "教務處", "活動網"), ["總務處", "學務處", "圖書館"])
        self.assertEqual(self.offered("圖書館"), ["總務處", "學務處", "電算中心"])
        self.assertEqual(self.offered("課外活動組", "身心健康中心"), ["總務處", "圖書館", "電算中心"])

    def test_every_offered_question_is_taken_as_recent_and_names_an_unread_unit(self):
        for name in self.offered("圖書館") + self.offered("總務處"):
            query = f"{name}最近有什麼新公告"
            self.assertEqual(_keyword_route(query), QueryType.RECENT, query)
            self.assertTrue(registry.named_pages(PAGES, query)[0], query)

    def test_nothing_is_offered_when_no_list_was_read(self):
        self.assertEqual(message.suggestions([HumanMessage(message.live_off(date(2026, 11, 27)))], PAGES), "")
        self.assertEqual(message.suggestions([HumanMessage("如何辦理休學")], PAGES), "")

    def test_the_lines_are_the_same_questions_as_the_list(self):
        listed = [HumanMessage(f"{message.HEADER}\n圖書館（公告）　列表頁：{message._link(BY_UNIT['圖書館'].list_url)}")]
        questions = message.suggested_questions(listed, PAGES)
        self.assertEqual(len(questions), message.SUGGESTIONS_SHOWN)          # four units are unread, three are offered
        self.assertEqual([x.removeprefix("・") for x in message.suggestions(listed, PAGES).splitlines() if x.startswith("・")], questions)
        self.assertEqual(message.suggested_questions([HumanMessage("如何辦理休學")], PAGES), [])

    def test_the_link_ends_every_item_line(self):
        items = items_of("圖書館", "lib_news")
        listed = organize(items, None, "announcement", today=date(2026, 11, 27))
        lines = [message._item_line(item, listed, date(2026, 11, 27)) for item in listed.shown()]
        self.assertTrue(any("（網站置頂）[" in line for line in lines))
        for line in lines:
            self.assertRegex(line, r"^- (\d{4}/)?\d\d/\d\d　.*\]\(https://\S+\)$")

    def test_the_answer_ends_with_them_by_program(self):
        listed = HumanMessage(f"{message.HEADER}\n圖書館（公告）　列表頁：{message._link(BY_UNIT['圖書館'].list_url)}")
        with mock.patch.object(synthesis, "_invoke_synthesis_llm", return_value=AIMessage(content="答")):
            with_list = synthesis.synthesis_node({"query": "q", "messages": [listed]})["answer"]
            without = synthesis.synthesis_node({"query": "q", "messages": []})["answer"]
        self.assertTrue(with_list.startswith("答\n\n如果想知道更多，可以查看："))
        self.assertEqual(without, "答")


if __name__ == "__main__":
    unittest.main()
