"""Capture the pages that the recent-news tests read, as plain files with a meta file each.

Every file under ../fixtures/ was made by this script. The meta file records the url, the status, the redirect
chain and the fetch time, but not how the request was made. This script is that record, so the fixtures can be
re-captured, compared with today's pages, or rebuilt after the folder moves.

Every request goes to the university's servers, so the rules below are deliberate:

- Dry run by default. Without --run the script only prints what it would request and sends nothing.
- Only *.nccu.edu.tw is requested. Redirects are followed by hand and checked against that rule.
- One request per target, no retries. It is a GET, except for a target marked post, which the page's own script
  loads with POST. A POST has an empty body and never follows a redirect. A page that does not answer 200 is
  saved as it came and reported, never retried and never opened in a browser.
- Requests to the same host are at least two seconds apart.
- robots.txt is applied. A page is requested only when the host's saved or freshly fetched robots.txt allows it.
  A 4xx answer means no rules, any other failure means the host is treated as disallowed.

Usage, from the repository root:

    python rag/capabilities/recent/scripts/capture_fixtures.py                      # dry run, all targets
    python rag/capabilities/recent/scripts/capture_fixtures.py --only aca_home      # dry run, one target
    python rag/capabilities/recent/scripts/capture_fixtures.py --only aca_home --run
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib import robotparser
from urllib.parse import urljoin, urlsplit

import httpx

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[3]))  # the repository root, so that `rag` can be imported when run as a script

from rag.live.config import ALLOWED_DOMAIN, USER_AGENT  # noqa: E402  one source for the identity the live check uses

DEFAULT_OUT = HERE.parent / "fixtures"
HOST_GAP_SECONDS = 2.0
REQUEST_TIMEOUT_SECONDS = 60.0
MAX_REDIRECTS = 4
TAIPEI = timezone(timedelta(hours=8))
# The headers a browser's jQuery adds to $.post. Nothing else is added, and the body is empty.
XHR_HEADERS = {"X-Requested-With": "XMLHttpRequest", "Content-Type": "application/x-www-form-urlencoded; charset=UTF-8"}


@dataclass(frozen=True)
class Target:
    name: str   # file name stem inside the fixtures folder
    url: str
    kind: str   # "robots", "page" or "asset" (a script file, read as text and never run)
    note: str   # why this url is here, including what turned out not to work
    post: bool = False  # the page's own script loads this url with POST, so a GET answers 404


TARGETS = [
    Target("www_robots", "https://www.nccu.edu.tw/robots.txt", "robots", "Allows everything."),
    Target("aca_robots", "https://aca.nccu.edu.tw/robots.txt", "robots", "Blocks only the Joomla system folders."),
    Target("moltke_robots", "https://moltke.nccu.edu.tw/robots.txt", "robots", "Answers 404, which means no rules."),
    Target("www_campus_announcements", "https://www.nccu.edu.tw/p/403-1000-206-1.php?Lang=zh-tw", "page",
           "The campus announcements list: date, title and unit per row. Pinned rows come first, so the rows are not in date order."),
    Target("www_campus_announcements_p2", "https://www.nccu.edu.tw/p/403-1000-206-2.php?Lang=zh-tw", "page",
           "The second page of the campus announcements list. The first page's own script holds the address pattern "
           "/p/403-1000-206-PAGE.php, and this checks that a plain GET of page 2 works."),
    Target("nccuga_news", "https://nccuga.nccu.edu.tw/zh/訊息公告_", "page",
           "The general affairs office's news. Title, publishing unit and publication time. Three rows are held at the top without a mark."),
    Target("osa_activity_news", "https://osa.nccu.edu.tw/tw/課外活動組/最新消息", "page",
           "The extracurricular activities section's news. The title is in an ordinary cell, and pinned rows are marked set-top."),
    Target("osa_health_news", "https://osa.nccu.edu.tw/tw/身心健康中心/最新消息", "page",
           "The counselling and health centre's news, the same layout as osa_activity_news."),
    Target("lib_news", "https://www.lib.nccu.edu.tw/p/403-1000-12-1.php?Lang=zh-tw", "page",
           "The library's news: blocks with a title and a date, pinned ones with an image."),
    Target("cc_news", "https://cc.nccu.edu.tw/p/403-1001-11-1.php?Lang=zh-tw", "page",
           "The computer centre's news, the same layout as lib_news."),
    Target("moltke_event_detail", "https://moltke.nccu.edu.tw/Registration/registration.do?action=conferenceInfo&conferenceID=X26693", "page",
           "The detail page of one event of the activity list, to see what a page the agent reads with get_page holds, "
           "such as the organising unit that the list does not show."),
    Target("www_news_160", "https://www.nccu.edu.tw/p/403-1000-160-1.php?Lang=zh-tw", "page",
           "Not usable as university news: it is the UAiTED (Taiwan Comprehensive University System) news list."),
    Target("aca_news_root", "https://aca.nccu.edu.tw/zh/最新消息", "page",
           "Not usable: the server answered 500 (a template error) and the body is only the navigation."),
    Target("aca_news_registry", "https://aca.nccu.edu.tw/zh/最新消息/註冊組-2", "page",
           "One unit's news category: date and title per row, dates as YYYY-MM-DD."),
    Target("moltke_conference_list", "https://moltke.nccu.edu.tw/Registration/registration.do?action=conferenceList", "page",
           "The activity registration site's list of upcoming events. Dates are the dates of the events, not publication dates."),
    Target("aca_home", "https://aca.nccu.edu.tw/zh/", "page",
           "The academic affairs home page: a latest-announcements box with title, update date and unit."),
    Target("www_home", "https://www.nccu.edu.tw/", "page",
           "The university home page. Its announcement boxes are filled in by script, so the static html holds no items."),
    Target("www_home_announcement_module", "https://www.nccu.edu.tw/app/index.php?Action=mobileloadmod&Type=mobile_rcg_mstr&Nbr=206",
           "page", "The script call that fills the home page's announcement box, sent with GET. Answered 404 with an empty body "
                   "because the page's own script uses POST."),
    Target("www_home_announcement_post", "https://www.nccu.edu.tw/app/index.php?Action=mobileloadmod&Type=mobile_rcg_mstr&Nbr=206",
           "page", "The same call sent the way the home page's script sends it: POST with an empty body. This is what the home page's "
                   "announcement box shows. It also answered 404 with an empty body, so the box could not be read this way. The page "
                   "carries a bot-defence script, which may be the reason, but that was not checked.", post=True),
    Target("www_home_script", "https://www.nccu.edu.tw/var/file/js/combine_fr_1baf67f3e3.js", "asset",
           "The combined script of the university home page. It defines hajaxOpenUrl, which fills the announcement boxes."),
    Target("aca_news_all", "https://aca.nccu.edu.tw/zh/常用連結/最新消息1", "page",
           "The page that the academic affairs home page's \"more news\" link points to."),
]


def is_allowed_host(url: str) -> bool:
    host = (urlsplit(url).hostname or "").lower()
    return host == ALLOWED_DOMAIN or host.endswith("." + ALLOWED_DOMAIN)


def rules_from_saved(out: Path, host_stem: str) -> robotparser.RobotFileParser | None:
    """Rules from a robots.txt saved by an earlier run, or None when there is none. Rules follow the standard for robots.txt:
    a 200 answer is parsed, a 4xx answer means no rules, anything else means the host is treated as disallowed."""
    meta_path = out / f"{host_stem}_robots.meta.json"
    if not meta_path.exists():
        return None
    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    return rules_from_answer(meta.get("status"), (out / f"{host_stem}_robots.txt"))


def rules_from_answer(status: int | None, body_path: Path | None) -> robotparser.RobotFileParser:
    rp = robotparser.RobotFileParser()
    if status == 200 and body_path is not None and body_path.exists():
        rp.parse(body_path.read_text(encoding="utf-8", errors="replace").splitlines())
    elif status is not None and 400 <= status < 500:
        rp.parse(["User-agent: *", "Allow: /"])
    else:
        rp.parse(["User-agent: *", "Disallow: /"])
    return rp


def host_stem(url: str) -> str:
    return (urlsplit(url).hostname or "").split(".")[0]


class Requester:
    def __init__(self, client: httpx.Client):
        self.client = client
        self.last_hit: dict[str, float] = {}

    def wait(self, host: str) -> None:
        gap = HOST_GAP_SECONDS - (time.monotonic() - self.last_hit.get(host, -1e9))
        if gap > 0:
            time.sleep(gap)
        self.last_hit[host] = time.monotonic()

    def get(self, url: str, post: bool = False) -> dict:
        """One request. A GET follows redirects by hand, a POST never does: a redirect after a POST would turn into a GET
        and stop being the call the page makes, so it is reported as it came."""
        chain: list[list] = []
        current = url
        started = time.monotonic()
        for _ in range(MAX_REDIRECTS):
            if not is_allowed_host(current):
                return {"error": f"redirect leaves {ALLOWED_DOMAIN}: {current}", "chain": chain}
            self.wait(urlsplit(current).hostname or "")
            try:
                if post:
                    response = self.client.request("POST", current, content=b"", headers=XHR_HEADERS, follow_redirects=False)
                else:
                    response = self.client.get(current, follow_redirects=False)
            except Exception as exc:  # recorded in the meta file, never retried
                return {"error": f"{type(exc).__name__}: {exc}", "chain": chain}
            chain.append([current, response.status_code])
            if not post and response.status_code in (301, 302, 303, 307, 308) and response.headers.get("location"):
                current = urljoin(current, response.headers["location"])
                continue
            return {"status": response.status_code, "final_url": current, "content_type": response.headers.get("content-type"),
                    "body": response.content, "chain": chain, "elapsed": round(time.monotonic() - started, 2)}
        return {"error": "too many redirects", "chain": chain}


def save(out: Path, target: Target, result: dict, extra: dict) -> None:
    ext = {"robots": "txt", "asset": "js"}.get(target.kind, "html")
    meta = {"name": target.name, "url": target.url, "note": target.note,
            "fetched_at": datetime.now(TAIPEI).isoformat(timespec="seconds"),
            **{k: v for k, v in result.items() if k != "body"}, "kind": target.kind, **extra}
    body = result.get("body", b"")
    meta["bytes"] = len(body)
    if body:  # an empty answer leaves no body file, only the meta file that says what happened
        (out / f"{target.name}.{ext}").write_bytes(body)
    (out / f"{target.name}.meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--only", help="comma separated target names, default all")
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT, help="folder for the files, default ../fixtures")
    parser.add_argument("--run", action="store_true", help="send the requests, without it nothing is sent")
    args = parser.parse_args()

    known = {t.name for t in TARGETS}
    wanted = {n.strip() for n in args.only.split(",")} if args.only else known
    unknown = wanted - known
    if unknown:
        print(f"unknown target names: {sorted(unknown)}", file=sys.stderr)
        return 2
    chosen = [t for t in TARGETS if t.name in wanted]
    robots_first = [t for t in chosen if t.kind == "robots"] + [t for t in chosen if t.kind != "robots"]
    if args.run:
        args.out.mkdir(parents=True, exist_ok=True)

    rules: dict[str, robotparser.RobotFileParser] = {}
    rows = []
    client = httpx.Client(headers={"User-Agent": USER_AGENT}, timeout=REQUEST_TIMEOUT_SECONDS) if args.run else None
    requester = Requester(client) if client else None
    try:
        for target in robots_first:
            stem = host_stem(target.url)
            if target.kind == "robots":
                if not requester:
                    rows.append((target.name, target.url, "would request"))
                    continue
                result = requester.get(target.url)
                save(args.out, target, result, {})
                rules[stem] = rules_from_answer(result.get("status"), args.out / f"{target.name}.txt")
                rows.append((target.name, target.url, result.get("status") or result.get("error")))
                continue
            rp = rules.get(stem) or rules_from_saved(args.out, stem)
            if rp is None:
                rows.append((target.name, target.url, "skipped: no robots.txt result for this host, request its robots target first"))
            elif not rp.can_fetch(USER_AGENT, target.url):
                rows.append((target.name, target.url, "skipped: robots.txt disallows it"))
            elif not requester:
                rows.append((target.name, f"{'POST ' if target.post else ''}{target.url}", "would request"))
            else:
                result = requester.get(target.url, post=target.post)
                save(args.out, target, result, {"robots_allowed": True, "method": "POST" if target.post else "GET"})
                rows.append((target.name, f"{'POST ' if target.post else ''}{target.url}", result.get("status") or result.get("error")))
    finally:
        if client:
            client.close()

    sent = sum(1 for r in rows if isinstance(r[2], int) or (isinstance(r[2], str) and not r[2].startswith(("would", "skipped"))))
    for name, url, outcome in rows:
        print(f"{name} | {url} | {outcome}")
    print(f"{'requests sent' if args.run else 'requests that a run would send'}: "
          f"{sent if args.run else sum(1 for r in rows if r[2] == 'would request')}")
    if not args.run:
        print("dry run, nothing was sent. Add --run to send.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
