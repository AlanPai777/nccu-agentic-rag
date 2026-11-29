"""
Offline tests of reading the list pages. The sites are a fake transport that serves the captured fixtures, the browser is a fake
that returns made-up html, the cache is a file in a temporary folder and the rate limiter has a clock of its own. Nothing is sent,
no browser starts and rag/live/_cache is not touched.

Run from the repository root:  python -m unittest rag.capabilities.recent.tests.test_collect
"""

import tempfile
import threading
import unittest
from concurrent.futures import Future
from pathlib import Path

import httpx

from rag.capabilities.recent import collect as C
from rag.capabilities.recent import registry
from rag.live.browser import RenderResult
from rag.live.cache import CacheRow, LiveCache
from rag.live.fetcher import Fetcher
from rag.live.ratelimit import RateLimiter

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"
PAGES = registry.preset_pages(registry.load())      # the pages read when a question names no unit
WWW, ACA, MOLTKE = PAGES
LISTS = {
    "www.nccu.edu.tw": "www_campus_announcements.html",
    "aca.nccu.edu.tw": "aca_news_all.html",
    "moltke.nccu.edu.tw": "moltke_conference_list.html",
}
NEW_LAYOUT = "<html><body><p>2026-11-20 a new layout</p></body></html>"
SHELL = "<html><body><div id='box'>&nbsp;</div></body></html>"


def fixture(name: str) -> bytes:
    return (FIXTURES / name).read_bytes()


class FakeSites:
    """Serves each host's robots.txt and list page. `robots` and `pages` hold what to answer instead, per host."""

    def __init__(self, robots=None, pages=None):
        self.robots, self.pages = robots or {}, pages or {}
        self.asked: list[str] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        host = request.url.host
        self.asked.append(f"{host}{request.url.path}")
        if request.url.path == "/robots.txt":
            answer = self.robots.get(host, (404, b"<html></html>"))
        else:
            answer = self.pages.get(host, (200, fixture(LISTS[host])))
        if callable(answer):
            return answer(request)
        if isinstance(answer, Exception):
            raise answer
        status, body = answer[0], answer[1]
        return httpx.Response(status, content=body, headers=answer[2] if len(answer) > 2 else {})

    def pages_asked(self) -> list[str]:
        return [a for a in self.asked if not a.endswith("/robots.txt")]


class FakeBrowser:
    def __init__(self, html: bytes = b"", status: int = 200, error: str = "", crash: bool = False):
        self.html, self.status, self.error, self.crash = html, status, error, crash
        self.asked: list[str] = []

    def __call__(self, url: str) -> Future:
        self.asked.append(url)
        if self.crash:
            raise RuntimeError("the browser is switched off")
        done: Future = Future()
        done.set_result(RenderResult(url, ok=not self.error, html=self.html, status=self.status, error=self.error))
        return done


class Base(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "live.sqlite"
        self.now = [1_000_000.0]

    def fetcher(self, sites, cache=True):
        ticks = [0.0]
        limiter = RateLimiter(clock=lambda: ticks[0], sleep=lambda s: ticks.__setitem__(0, ticks[0] + s))
        store = LiveCache(self.path, clock=lambda: self.now[0]) if cache else None
        fetcher = Fetcher(limiter=limiter, cache=store, transport=httpx.MockTransport(sites), sleep=lambda s: None)
        self.addCleanup(fetcher.close)
        if store:
            self.addCleanup(store._db.close)
        return fetcher

    def one(self, page, sites, browser=None):
        return C.read_page(page, self.fetcher(sites), browser or FakeBrowser(crash=True))


class ReadingThePresetPagesTest(Base):
    def test_all_three_are_read_in_the_order_given_without_a_browser(self):
        sites, browser = FakeSites(), FakeBrowser()
        results = C.collect(PAGES, self.fetcher(sites), browser)
        self.assertEqual([r.page.unit for r in results], ["校首頁", "教務處", "活動網"])
        self.assertEqual([r.state for r in results], [C.OK] * 3)
        self.assertEqual([len(r.items) for r in results], [10, 15, 93])
        self.assertEqual([r.fetched_at for r in results], [self.now[0]] * 3)
        self.assertFalse(any(r.cached or r.rendered for r in results))
        self.assertEqual(browser.asked, [])
        self.assertEqual((len(sites.asked), len(sites.pages_asked())), (6, 3))

    def test_the_second_question_uses_the_cached_items_and_says_how_old_they_are(self):
        sites = FakeSites()
        fetcher = self.fetcher(sites)
        first = C.collect(PAGES, fetcher, FakeBrowser())
        self.now[0] += 200
        second = C.collect(PAGES, fetcher, FakeBrowser())
        self.assertEqual(len(sites.asked), 6)
        for before, after in zip(first, second):
            self.assertEqual((after.cached, after.age_min, after.fetched_at), (True, 3, before.fetched_at))
            self.assertEqual(after.items, before.items)

    def test_after_ten_minutes_the_pages_are_read_again_and_robots_is_not(self):
        sites = FakeSites()
        fetcher = self.fetcher(sites)
        C.collect(PAGES, fetcher, FakeBrowser())
        self.now[0] += 599
        self.assertTrue(all(r.cached for r in C.collect(PAGES, fetcher, FakeBrowser())))
        self.now[0] += 2
        again = C.collect(PAGES, fetcher, FakeBrowser())
        self.assertFalse(any(r.cached for r in again))
        self.assertEqual((len(sites.asked), len(sites.pages_asked())), (9, 6))

    def test_without_a_cache_every_question_reads_the_pages(self):
        sites = FakeSites()
        fetcher = self.fetcher(sites, cache=False)
        C.read_page(WWW, fetcher, FakeBrowser())
        C.read_page(WWW, fetcher, FakeBrowser())
        self.assertEqual(len(sites.pages_asked()), 2)

    def test_a_row_another_reader_left_under_the_address_does_not_collide(self):
        sites = FakeSites()
        fetcher = self.fetcher(sites)
        fetcher.cache.put(CacheRow(WWW.list_url, "page", WWW.list_url, self.now[0], 200, "h", "h", "page text", None, False))
        self.assertEqual(C.read_page(WWW, fetcher, FakeBrowser()).state, C.OK)
        self.assertEqual(fetcher.cache.get(WWW.list_url).text, "page text")

    def test_a_cached_row_that_cannot_be_understood_is_read_again(self):
        sites = FakeSites()
        fetcher = self.fetcher(sites)
        key = WWW.list_url + C.CACHE_SUFFIX
        fetcher.cache.put(CacheRow(key, C.CACHE_KIND, WWW.list_url, self.now[0], 200, "h", "h", "not json", None, False))
        result = C.read_page(WWW, fetcher, FakeBrowser())
        self.assertEqual((result.state, result.cached, len(result.items)), (C.OK, False, 10))


class RobotsTest(Base):
    def test_a_page_the_host_does_not_allow_is_not_requested(self):
        sites = FakeSites(robots={"www.nccu.edu.tw": (200, b"User-agent: *\nDisallow: /p/")})
        browser = FakeBrowser()
        result = self.one(WWW, sites, browser)
        self.assertEqual(result.state, C.ROBOTS_DISALLOWED)
        self.assertEqual((sites.pages_asked(), browser.asked), ([], []))

    def test_rules_that_cannot_be_obtained_stop_the_page(self):
        sites = FakeSites(robots={"www.nccu.edu.tw": (500, b"x")})
        self.assertEqual(self.one(WWW, sites).state, C.ROBOTS_UNREACHABLE)
        self.assertEqual(sites.pages_asked(), [])

    def test_a_certificate_that_cannot_be_verified(self):
        error = httpx.ConnectError("[SSL: CERTIFICATE_VERIFY_FAILED]", request=httpx.Request("GET", "https://www.nccu.edu.tw/"))
        self.assertEqual(self.one(WWW, FakeSites(robots={"www.nccu.edu.tw": error})).state, C.CERTIFICATE)

    def test_a_redirect_to_a_host_that_disallows_it_is_dropped(self):
        def moved(request):
            return httpx.Response(302, headers={"location": "https://other.nccu.edu.tw/list"})

        def site(request):
            if request.url.host == "other.nccu.edu.tw":
                if request.url.path == "/robots.txt":
                    return httpx.Response(200, content=b"User-agent: *\nDisallow: /")
                return httpx.Response(200, content=fixture(LISTS["www.nccu.edu.tw"]))
            return httpx.Response(404) if request.url.path == "/robots.txt" else moved(request)

        result = C.read_page(WWW, self.fetcher(site), FakeBrowser(crash=True))
        self.assertEqual((result.state, result.items), (C.ROBOTS_DISALLOWED, []))


class FailuresTest(Base):
    def test_not_found_and_server_errors_are_not_rendered(self):
        for status in (404, 500):
            browser = FakeBrowser(fixture(LISTS["www.nccu.edu.tw"]))
            result = self.one(WWW, FakeSites(pages={"www.nccu.edu.tw": (status, b"x")}), browser)
            self.assertEqual((result.state, result.rendered, browser.asked), (C.FETCH_FAILED, False, []), status)

    def test_a_changed_layout_is_rendered_once_and_then_reported_unreadable(self):
        browser = FakeBrowser(NEW_LAYOUT.encode())
        result = self.one(WWW, FakeSites(pages={"www.nccu.edu.tw": (200, NEW_LAYOUT.encode())}), browser)
        self.assertEqual((result.state, result.rendered, browser.asked), (C.UNREADABLE, True, [WWW.list_url]))

    def test_known_limit_a_page_that_gives_no_item_is_rendered_again_for_every_question(self):
        sites = FakeSites(pages={"www.nccu.edu.tw": (200, NEW_LAYOUT.encode())})
        fetcher = self.fetcher(sites)
        browser = FakeBrowser(NEW_LAYOUT.encode())
        C.read_page(WWW, fetcher, browser)
        C.read_page(WWW, fetcher, browser)
        self.assertEqual((len(browser.asked), len(sites.pages_asked())), (2, 2))

    def test_a_failure_is_not_cached(self):
        sites = FakeSites(pages={"www.nccu.edu.tw": (500, b"x")})
        fetcher = self.fetcher(sites)
        C.read_page(WWW, fetcher, FakeBrowser())
        sites.pages.clear()
        self.assertEqual(C.read_page(WWW, fetcher, FakeBrowser()).state, C.OK)

    def test_an_unexpected_error_in_one_page_does_not_take_down_the_others(self):
        bad = registry.Page(**{**WWW.__dict__, "parser": "no such parser"})
        results = C.collect([bad, ACA], self.fetcher(FakeSites()), FakeBrowser())
        self.assertEqual([r.state for r in results], [C.FETCH_FAILED, C.OK])
        self.assertIn("KeyError", results[0].detail)

    def test_a_page_that_does_not_come_back_in_time_is_reported_and_the_others_are_answered(self):
        release = threading.Event()

        def hang(request):
            release.wait(10)
            return httpx.Response(200, content=fixture(LISTS["aca.nccu.edu.tw"]))

        fetcher = self.fetcher(FakeSites(pages={"aca.nccu.edu.tw": hang}), cache=False)
        try:
            results = C.collect(PAGES, fetcher, FakeBrowser(), deadline=3.0)
            self.assertEqual([r.state for r in results], [C.OK, C.TIMED_OUT, C.OK])
        finally:
            release.set()


class BrowserTest(Base):
    def test_an_empty_answer_a_403_and_a_page_without_items_are_rendered_once(self):
        for name, answer in (("empty", (200, b"")), ("403", (403, b"no")), ("no items", (200, SHELL.encode()))):
            self.path = self.path.with_name(f"{name}.sqlite")
            browser = FakeBrowser(fixture(LISTS["www.nccu.edu.tw"]))
            result = self.one(WWW, FakeSites(pages={"www.nccu.edu.tw": answer}), browser)
            self.assertEqual((result.state, result.rendered, len(result.items)), (C.OK, True, 10), name)
            self.assertEqual(browser.asked, [WWW.list_url], name)

    def test_rendered_items_are_cached_so_the_next_question_does_not_render(self):
        browser = FakeBrowser(fixture(LISTS["www.nccu.edu.tw"]))
        fetcher = self.fetcher(FakeSites(pages={"www.nccu.edu.tw": (403, b"no")}))
        C.read_page(WWW, fetcher, browser)
        second = C.read_page(WWW, fetcher, browser)
        self.assertEqual((second.cached, second.rendered, len(browser.asked)), (True, True, 1))

    def test_a_shell_that_stays_empty_after_the_browser_is_unreadable(self):
        result = self.one(WWW, FakeSites(pages={"www.nccu.edu.tw": (200, SHELL.encode())}), FakeBrowser(SHELL.encode()))
        self.assertEqual((result.state, result.rendered), (C.UNREADABLE, True))

    def test_a_403_that_the_browser_cannot_get_past_is_a_failure(self):
        for browser in (FakeBrowser(b"<html>no</html>", status=403), FakeBrowser(error="render_error"), FakeBrowser(crash=True)):
            result = self.one(WWW, FakeSites(pages={"www.nccu.edu.tw": (403, b"no")}), browser)
            self.assertEqual((result.state, result.rendered, result.items), (C.FETCH_FAILED, True, []))

    def test_a_page_with_items_is_not_rendered(self):
        browser = FakeBrowser(crash=True)
        result = self.one(WWW, FakeSites(), browser)
        self.assertEqual((result.state, result.rendered, browser.asked), (C.OK, False, []))


if __name__ == "__main__":
    unittest.main()
