"""
Offline tests of rag/live/robots.py. Every request goes to a fake transport, the cache is a file in a temporary folder and the
rate limiter has a clock of its own, so nothing is sent, nothing under rag/live/_cache is touched and nothing waits.

Run from the repository root:  python -m unittest rag.capabilities.recent.tests.test_robots
"""

import tempfile
import unittest
from pathlib import Path

import httpx

from rag.live import config, robots
from rag.live.cache import CacheRow, LiveCache
from rag.live.fetcher import Fetcher
from rag.live.ratelimit import RateLimiter

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"
HOST = "https://aca.nccu.edu.tw"


def decide(text: str, path: str) -> bool:
    return robots.decide(robots.parse_rules(text), HOST + path)[0]


class MatchingTest(unittest.TestCase):
    def test_no_rules_allow_everything(self):
        self.assertTrue(decide("", "/anything"))

    def test_a_prefix_is_matched(self):
        text = "User-agent: *\nDisallow: /private/"
        self.assertFalse(decide(text, "/private/page"))
        self.assertTrue(decide(text, "/public/page"))
        self.assertTrue(decide(text, "/private"))

    def test_the_longest_match_wins_whatever_the_order(self):
        for text in ("User-agent: *\nDisallow: /a\nAllow: /a/b", "User-agent: *\nAllow: /a/b\nDisallow: /a"):
            self.assertTrue(decide(text, "/a/b/c"), text)
            self.assertFalse(decide(text, "/a/x"), text)

    def test_allow_wins_a_tie(self):
        for text in ("User-agent: *\nDisallow: /a\nAllow: /a", "User-agent: *\nAllow: /a\nDisallow: /a"):
            self.assertTrue(decide(text, "/a"), text)

    def test_a_star_matches_any_run(self):
        text = "User-agent: *\nDisallow: /a*b"
        self.assertFalse(decide(text, "/ab"))
        self.assertFalse(decide(text, "/axxb/more"))
        self.assertTrue(decide(text, "/axx"))

    def test_a_dollar_anchors_the_end(self):
        text = "User-agent: *\nDisallow: /*.pdf$"
        self.assertFalse(decide(text, "/files/a.pdf"))
        self.assertTrue(decide(text, "/files/a.pdf.html"))
        self.assertTrue(decide(text, "/files/a.pdf?x=1"))

    def test_a_dollar_inside_a_pattern_is_an_ordinary_character(self):
        self.assertFalse(decide("User-agent: *\nDisallow: /a$b", "/a$b"))

    def test_many_stars_do_not_make_matching_slow(self):
        self.assertTrue(decide("User-agent: *\nDisallow: /" + "*" * 200 + "zzz", "/" + "a" * 2000))

    def test_the_query_is_part_of_the_path(self):
        text = "User-agent: *\nDisallow: /index.php?Action="
        self.assertFalse(decide(text, "/index.php?Action=x"))
        self.assertTrue(decide(text, "/index.php"))

    def test_the_same_path_written_in_two_ways(self):
        encoded = "User-agent: *\nDisallow: /zh/%E6%9C%80%E6%96%B0"
        self.assertFalse(decide(encoded, "/zh/最新消息"))
        self.assertFalse(decide("User-agent: *\nDisallow: /zh/最新", "/zh/%e6%9c%80%e6%96%b0%e6%b6%88"))
        self.assertFalse(decide("User-agent: *\nDisallow: /%61bc", "/abc"))

    def test_an_encoded_slash_is_not_a_slash(self):
        self.assertTrue(decide("User-agent: *\nDisallow: /a/b", "/a%2Fb"))

    def test_an_empty_disallow_forbids_nothing(self):
        self.assertTrue(decide("User-agent: *\nDisallow:", "/anything"))

    def test_robots_txt_itself_is_always_allowed(self):
        self.assertTrue(decide("User-agent: *\nDisallow: /", "/robots.txt"))


class GroupTest(unittest.TestCase):
    def test_only_the_star_group_applies(self):
        text = "User-agent: Bot\nDisallow: /\n\nUser-agent: *\nDisallow: /x"
        self.assertTrue(decide(text, "/y"))
        self.assertFalse(decide(text, "/x"))

    def test_several_agents_share_a_group(self):
        self.assertFalse(decide("User-agent: Bot\nUser-agent: *\nDisallow: /x", "/x"))

    def test_two_star_groups_are_read_together(self):
        text = "User-agent: *\nDisallow: /a\n\nUser-agent: Bot\nDisallow: /b\n\nUser-agent: *\nDisallow: /c"
        self.assertEqual([r.pattern for r in robots.parse_rules(text)], ["/a", "/c"])

    def test_other_lines_do_not_end_a_group(self):
        text = "User-agent: *\nCrawl-delay: 10\nDisallow: /a\nSitemap: https://x/sitemap.xml\nDisallow: /b"
        self.assertEqual([r.pattern for r in robots.parse_rules(text)], ["/a", "/b"])

    def test_comments_case_and_a_byte_order_mark(self):
        text = "﻿# a comment\nUSER-AGENT: *   # who\ndisallow: /a # why\n"
        self.assertEqual([r.pattern for r in robots.parse_rules(text)], ["/a"])

    def test_without_a_star_group_nothing_applies(self):
        self.assertTrue(decide("User-agent: Bot\nDisallow: /", "/x"))


class RealFilesTest(unittest.TestCase):
    def read(self, name):
        return (FIXTURES / name).read_text(encoding="utf-8", errors="replace")

    def test_the_university_site_allows_everything(self):
        self.assertTrue(decide(self.read("www_robots.txt"), "/p/403-1000-206-1.php?Lang=zh-tw"))

    def test_academic_affairs_blocks_the_system_folders_and_not_the_news(self):
        text = self.read("aca_robots.txt")
        self.assertTrue(decide(text, "/zh/常用連結/最新消息1"))
        self.assertFalse(decide(text, "/administrator/index.php"))


class FakeSite:
    """Answers every robots.txt request the same way and remembers what was asked."""

    def __init__(self, status=200, body="User-agent: *\nDisallow: /private/", error=None, headers=None):
        self.status, self.body, self.error, self.headers = status, body, error, headers or {}
        self.asked: list[str] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.asked.append(str(request.url))
        if self.error is not None:
            raise self.error
        return httpx.Response(self.status, content=self.body.encode("utf-8"), headers=self.headers)


class CheckTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.now = [1_000_000.0]
        self.path = Path(folder.name) / "live.sqlite"

    def fetcher(self, site, cache=True):
        ticks = [0.0]
        limiter = RateLimiter(clock=lambda: ticks[0], sleep=lambda s: ticks.__setitem__(0, ticks[0] + s))
        store = LiveCache(self.path, clock=lambda: self.now[0]) if cache else None
        fetcher = Fetcher(limiter=limiter, cache=store, transport=httpx.MockTransport(site), sleep=lambda s: None)
        self.addCleanup(fetcher.close)
        if store:
            self.addCleanup(store._db.close)
        return fetcher

    def check(self, site, path="/zh/news", cache=True):
        return robots.check(HOST + path, self.fetcher(site, cache))

    def test_the_rules_of_the_host_are_asked_for_and_applied(self):
        site = FakeSite()
        self.assertEqual(self.check(site, "/zh/news").state, robots.ALLOWED)
        self.assertEqual(site.asked, [HOST + "/robots.txt"])
        refused = self.check(FakeSite(), "/private/x", cache=False)
        self.assertEqual((refused.state, refused.detail), (robots.DISALLOWED, "Disallow: /private/"))
        self.assertFalse(refused.allowed)

    def test_answers_that_mean_there_are_no_rules(self):
        cases = {
            "not found": FakeSite(404, "<html>404</html>"),
            "forbidden": FakeSite(403, ""),
            "empty": FakeSite(200, ""),
            "an error page dressed as a success": FakeSite(200, "  <!doctype html><html>Disallow: /</html>"),
        }
        for name, site in cases.items():
            self.assertEqual(self.check(site, "/private/x", cache=False).state, robots.ALLOWED, name)

    def test_a_redirect_to_an_error_page_means_there_are_no_rules(self):
        def site(request):
            if request.url.path == "/robots.txt":
                return httpx.Response(302, headers={"location": "/ErrorPages/404.html"})
            return httpx.Response(200, content=b"<html></html>")
        self.assertEqual(self.check(site, cache=False).state, robots.ALLOWED)

    def test_failures_treat_the_whole_host_as_disallowed(self):
        request = httpx.Request("GET", HOST + "/robots.txt")
        cases = {
            "server error": FakeSite(500, "x"),
            "unavailable": FakeSite(503, "x"),
            "asked too often": FakeSite(429, "x"),
            "timeout": FakeSite(error=httpx.ConnectTimeout("slow", request=request)),
            "refused": FakeSite(error=httpx.ConnectError("refused", request=request)),
            "redirect away": FakeSite(302, "", headers={"location": "https://example.com/robots.txt"}),
        }
        for name, site in cases.items():
            verdict = self.check(site, "/zh/news", cache=False)
            self.assertEqual(verdict.state, robots.UNREACHABLE, name)
            self.assertFalse(verdict.allowed, name)
            self.assertTrue(verdict.detail, name)

    def test_a_certificate_failure_is_reported_as_such(self):
        error = httpx.ConnectError("[SSL: CERTIFICATE_VERIFY_FAILED] unable to get local issuer certificate",
                                   request=httpx.Request("GET", HOST + "/robots.txt"))
        verdict = self.check(FakeSite(error=error), cache=False)
        self.assertEqual(verdict.state, robots.CERTIFICATE)
        self.assertFalse(verdict.allowed)

    def test_a_host_on_the_unverified_list_is_marked(self):
        self.assertIn("cashier.nccu.edu.tw", config.INSECURE_TLS_HOSTS)
        verdict = robots.check("https://cashier.nccu.edu.tw/page", self.fetcher(FakeSite(), cache=False))
        self.assertEqual((verdict.state, verdict.tls_unverified), (robots.ALLOWED, True))

    def test_an_address_outside_the_university_is_refused_without_a_request(self):
        site = FakeSite()
        verdict = robots.check("https://example.com/page", self.fetcher(site))
        self.assertEqual(verdict.state, robots.DISALLOWED)
        self.assertEqual(site.asked, [])

    def test_the_second_question_is_answered_from_the_cache_for_any_page_of_the_host(self):
        site = FakeSite()
        fetcher = self.fetcher(site)
        first = robots.check(HOST + "/zh/news", fetcher)
        second = robots.check(HOST + "/private/x", fetcher)
        self.assertEqual((first.from_cache, second.from_cache, second.state), (False, True, robots.DISALLOWED))
        self.assertEqual(len(site.asked), 1)

    def test_the_cache_outlives_the_fetcher_that_filled_it(self):
        site = FakeSite()
        self.check(site)
        self.assertTrue(self.check(site).from_cache)
        self.assertEqual(len(site.asked), 1)

    def test_no_rules_are_cached_too(self):
        site = FakeSite(404, "<html></html>")
        fetcher = self.fetcher(site)
        robots.check(HOST + "/a", fetcher)
        self.assertTrue(robots.check(HOST + "/b", fetcher).from_cache)
        self.assertEqual(len(site.asked), 1)

    def test_the_cached_answer_expires_after_a_day(self):
        site = FakeSite()
        fetcher = self.fetcher(site)
        robots.check(HOST + "/a", fetcher)
        self.now[0] += 86400 - 1
        self.assertTrue(robots.check(HOST + "/a", fetcher).from_cache)
        self.now[0] += 2
        self.assertFalse(robots.check(HOST + "/a", fetcher).from_cache)
        self.assertEqual(len(site.asked), 2)

    def test_a_failure_is_not_cached(self):
        site = FakeSite(500, "x")
        fetcher = self.fetcher(site)
        robots.check(HOST + "/a", fetcher)
        site.status = 200
        site.body = "User-agent: *\nDisallow: /private/"
        self.assertEqual(robots.check(HOST + "/a", fetcher).state, robots.ALLOWED)

    def test_a_page_row_for_the_same_address_is_not_taken_for_rules(self):
        site = FakeSite()
        fetcher = self.fetcher(site)
        fetcher.cache.put(CacheRow(HOST + "/robots.txt", "page", HOST + "/robots.txt", self.now[0], 200, "h", "h",
                                   "User-agent: *\nDisallow: /", None, False))
        self.assertEqual(robots.check(HOST + "/zh/news", fetcher).state, robots.ALLOWED)
        self.assertEqual(len(site.asked), 1)

    def test_it_works_without_a_cache(self):
        site = FakeSite()
        fetcher = self.fetcher(site, cache=False)
        robots.check(HOST + "/a", fetcher)
        robots.check(HOST + "/a", fetcher)
        self.assertEqual(len(site.asked), 2)

    def test_each_host_has_its_own_rules(self):
        site = FakeSite()
        fetcher = self.fetcher(site)
        robots.check(HOST + "/a", fetcher)
        robots.check("https://www.nccu.edu.tw/a", fetcher)
        self.assertEqual(site.asked, [HOST + "/robots.txt", "https://www.nccu.edu.tw/robots.txt"])


if __name__ == "__main__":
    unittest.main()
