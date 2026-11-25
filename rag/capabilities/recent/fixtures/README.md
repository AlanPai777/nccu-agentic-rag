# Fixtures of the recent-news feature

Real pages captured from nccu.edu.tw, kept so the parser and the node can be tested offline against the pages as they were.
Every file was made by `../scripts/capture_fixtures.py`, and each has a `.meta.json` next to it with the url, status, redirect chain, fetch time, size and a note.
All files were captured on 2026-11-25 with plain HTTP, one request each, no retries.

To capture again, or to compare with today's pages, run the script from the repository root. It is a dry run unless `--run` is given, and every real run sends requests to the university's servers, so ask the project owner first.

## Files

| Name | Status | Usable | What it is |
|---|---|---|---|
| `www_robots` | 200 | yes | Allows everything. |
| `aca_robots` | 200 | yes | Blocks only the Joomla system folders. |
| `moltke_robots` | 404 | yes | A 404 means no rules. The body is the server's error page. |
| `www_campus_announcements` | 200 | yes | Campus announcements list (14 pages, the first one captured). Date, title and unit per row. Pinned rows come first, so rows are not in date order. |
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
