# Recent announcements and events

Answers questions such as 今天有什麼公告 or 昨天有什麼活動 by reading list pages of the university's sites while the question is asked.
How it fits into the pipeline is described in [docs/architecture.md](../../../docs/architecture.md#recent-announcements-and-events).

## The registry of list pages

`data/recent-pages.csv` is the file a person edits, one row for each list page. `data/recent-pages.jsonl` is generated from it and is
what the system reads. The columns are explained at the top of `registry.py`.

A question that names no unit reads the rows with `preset` set to `yes`. A question that names a unit, by one of its `aliases`, reads
that unit's rows only. A question that names an office listed under `parent` reads every unit under it, and the answer is told that
the rest of the office was not read. After the answer, the program offers one further question for each unit that was not read.
The `pagination` column is a note for a person. The system does not use it.

### Adding or changing a page

1. Look at the page itself and confirm that it is the list you mean, that its dates mean what you think (publication date or the day
   an event takes place), and that its host's robots.txt allows it.
2. Edit the row in `data/recent-pages.csv`. `verified_on` and `evidence` are required, so a later reader can judge the row again.
3. Generate the jsonl. The first command only compares, the second writes.

   ```bash
   python rag/capabilities/recent/scripts/build_registry.py
   python rag/capabilities/recent/scripts/build_registry.py --write
   ```

4. Run the tests below. Some of them expect the three preset pages that exist today, so adding a preset page means updating them.

### A page with a new layout

`parse.py` has one parser for each layout (`jl_table`, `joomla_list`, `mbox_list`, `moltke_events`). Try the existing ones on a new
page before writing another, and look at what they return, because a parser can find rows and still miss which ones are pinned. A new layout needs a new function in
`PARSERS` and a saved copy of the page in `fixtures/` to test it against. `scripts/capture_fixtures.py` makes such copies. It is a dry
run unless `--run` is given, and a real run sends requests to the university's servers, so ask the project owner first.

### When a site changes

The answer says that the page's structure could not be read, or that most items have no date. Open the page, compare it with the saved
copy in `fixtures/`, capture it again and fix the parser. Until then every recent question renders that page in a browser once.

## Tests

They are offline: no request to the university, no browser and no model. Run them from the repository root.

```bash
LIVE_BROWSER=off python -m unittest discover -s rag/capabilities/recent/tests -t .
```
