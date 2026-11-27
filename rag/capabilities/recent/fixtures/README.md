# Fixtures of the recent-news feature

Real pages captured from nccu.edu.tw, kept so the parser and the node can be tested offline against the pages as they were.
Every file was made by `../scripts/capture_fixtures.py`, and each has a `.meta.json` next to it with the url, status, redirect chain, fetch time, size and a note.
All files were captured on 2026-11-25 with plain HTTP, one request each, no retries, except the five unit news pages named `*_news` for
general affairs, extracurricular activities, counselling and health, the library and the computer centre. Those were captured on
2026-11-27, each after its host's robots.txt, by a one-off script that used the system's own fetcher. Their meta files say so.

To capture again, or to compare with today's pages, run the script from the repository root. It is a dry run unless `--run` is given, and every real run sends requests to the university's servers, so ask the project owner first.

## Files

| Name | Status | Usable | What it is |
|---|---|---|---|
| `www_robots` | 200 | yes | Allows everything. |
| `aca_robots` | 200 | yes | Blocks only the Joomla system folders. |
| `moltke_robots` | 404 | yes | A 404 means no rules. The body is the server's error page. |
| `www_campus_announcements` | 200 | yes | Campus announcements list (14 pages, the first one captured). Date, title and unit per row. Pinned rows come first, so rows are not in date order. |
| `www_campus_announcements_p2` | 200 | yes | The second page of the same list, read with a plain GET at `/p/403-1000-206-2.php`. Ten rows dated 2026-11-16 to 2026-11-20, none repeated from page 1, and the page says it is page 2 of 14. The page links in the first page are script calls, so the address pattern was taken from the page's own script (`/p/403-1000-206-PAGE.php`) and then checked with this request. |
| `nccuga_news` | 200 | yes | General affairs news, 30 rows: title, publishing unit and publication time. The first three rows are older than rows below them and carry no mark. The project owner confirmed that they are pinned. |
| `osa_activity_news` | 200 | yes | Extracurricular activities news, 10 rows, 6 of them pinned (class `set-top`, shown with a heart). |
| `osa_health_news` | 200 | yes | Counselling and health news, 10 rows, 3 of them pinned. |
| `lib_news` | 200 | yes | Library news, 12 blocks, 2 of them pinned (image of class `topimg`). 2 pages. |
| `cc_news` | 200 | yes | Computer centre news, 12 blocks, none pinned. 26 pages. |
| `moltke_event_detail` | 200 | reference | The detail page of one event of the activity list. It holds what the list does not show, such as `承辦單位： 學務處藝文中心`, and the system's own text extraction keeps that line. It is what an agent reads when it calls `get_page` on an event's link. |
| `www_news_160` | 200 | no | The UAiTED news list, not the university's own news. The university's news list is page 195, which was not captured. |
| `aca_news_root` | 500 | no | The server answered with a template error (`behavior::tooltip not found`). The body is only the navigation. |
| `aca_news_registry` | 200 | maybe | One unit's news category, 10 rows, dates as `YYYY-MM-DD`. |
| `aca_news_all` | 200 | yes | All academic affairs news, 15 rows per page and 15 pages, the first captured. Title and publication date per row, newest first, no pinned rows. The unit is not a column, and 4 of the 15 links do not carry the unit in their path. |
| `aca_home` | 200 | maybe | Academic affairs home page. A latest-announcements box with title, update date and unit. The update date is not always the publication date. |
| `moltke_conference_list` | 200 | yes | Upcoming events of the activity registration site, static html, no login. Dates are the dates of the events. |
| `www_home` | 200 | maybe | University home page. Announcement boxes are filled in by script, so the static html holds no items. |
| `www_home_announcement_module` | 404 | no | The script call that fills the home page's announcement box, sent with GET. Empty body, so only the meta file exists. |
| `www_home_announcement_post` | 404 | no | The same call sent as POST, which is how the page's own script sends it. Also 404 with an empty body, so only the meta file exists. The box's content could not be read. |
| `www_home_script` | 200 | reference | The home page's combined script, saved as text and never run. It shows that the page loads its announcement boxes with `$.post`. |

"Usable" is a judgement made while choosing the sources of the first stage, not a property of the pages. The reasoning is in the plan.

## How the university home page shows announcements

Read from `www_home.html` and `www_home_script.js`, not from a rendered page.

- The home page has four tabs (latest, admissions, teacher recruitment, recruitment). Each tab starts as an empty container and the page's script fills it with a POST to `/app/index.php?Action=mobileloadmod&Type=mobile_rcg_mstr&Nbr=N`, where N is 206, 125, 42 and 40.
- The static html therefore holds no announcement items. A plain GET or POST of the module url from outside a browser answered 404 with an empty body, and the reason is not known. The list page that the "all announcements" link leads to is `www_campus_announcements`, which is static.
- A person who looks at the home page sees only the first 5 rows of that list page, with the date written as month and day, in the same order and with the same pinned row first. This was compared by eye against a screenshot, not by program.
- The longer description, with the annotated source of the relevant parts, is kept in the project's plan notes (`p7_site_structure_notes`).
