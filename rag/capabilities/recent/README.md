# Recent announcements and events

Answers questions such as 今天有什麼公告 or 昨天有什麼活動 by reading list pages of the university's sites while the question is asked.
How it fits into the pipeline is described in [docs/architecture.md](../../../docs/architecture.md#recent-announcements-and-events).

## The registry of list pages

`data/recent-pages.csv` is the file a person edits, one row for each list page. `data/recent-pages.jsonl` is generated from it and is
what the system reads. The columns are explained at the top of `registry.py`.

### Adding a page

Each step has one person responsible and a condition for going on.

| # | Step | Who | Go on when |
|---|---|---|---|
| 1 | Give the unit's name, the address of its list page, and whether it lists announcements or events | owner | |
| 2 | List the requests to be sent (the host's `robots.txt` and the page) | assistant or developer | the owner approves them |
| 3 | Read each page once and try every parser in `parse.PARSERS` on it | assistant or developer | `robots.txt` allows the page |
| 4 | Compare with the page on screen: number of rows, the first rows, which rows are pinned, whether the date is the publication date or the day of an event, and how later pages are addressed | **owner** | everything matches |
| 5 | If no parser reads it correctly, change one or write a new one | developer | the owner agrees to the code change |
| 6 | Save the page in `fixtures/` with its `.meta.json`, and describe it in `fixtures/README.md` | developer | |
| 7 | Add the row to `data/recent-pages.csv`: `aliases`, `parent`, `preset`, `verified_on`, `evidence` | developer | no alias also names another unit |
| 8 | Generate the jsonl (commands below) | developer | the dry run says it is up to date |
| 9 | Update the tests and run them | developer | all pass |
| 10 | Update the documents that list the units (`README.md`, this file, `docs/architecture.md`) | developer | |
| 11 | Optional: ask one question that names the unit, with the live check on | owner approves | only that unit is read and the answer matches its list |
| 12 | Commit | owner | |

```bash
python rag/capabilities/recent/scripts/build_registry.py            # compare only
python rag/capabilities/recent/scripts/build_registry.py --write
```

Things to expect:

- **Step 3 has no tool yet.** The pages of the five unit rows were read with a one-off script that is not kept in the repository.
  `scripts/capture_fixtures.py` can capture a page once its address is added to its list of targets. It is a dry run unless `--run`
  is given.
- **Step 4 matters even when a parser returns rows.** One list returned all its rows while the pinned ones, which carry no mark, were
  only recognised after the owner said so.
- **Step 9 always needs a change.** `tests/test_registry.py` writes out the names of the registered units and `tests/test_units.py`
  writes out the questions offered after an answer, so a new unit makes them fail. This is on purpose: an accidental change to the
  registry is noticed.
- A host can ask for a pause between requests (`osa` asks for 10 seconds), so naming an office with many units takes long.

### What the columns do

A question that names no unit reads the rows with `preset` set to `yes`. A question that names a unit, by one of its `aliases`, reads
that unit's rows only. A question that names an office listed under `parent` reads every unit under it, and the answer is told that
the rest of the office was not read. The model may still go on to read other pages. After the answer, the program offers one further
question for each unit that was not read. The `pagination` column is a note for a person. The system does not use it.

### Do not register a page when

- `robots.txt` does not allow it, or it needs a login.
- It is not clear what its dates mean.
- It is not on an `nccu.edu.tw` host.

### A page with a new layout

`parse.py` has one parser for each layout (`jl_table`, `joomla_list`, `mbox_list`, `moltke_events`). Try the existing ones on a new
page before writing another. A new layout needs a new function in `PARSERS` and a saved copy of the page to test it against.

### When a site changes or a page moves

The answer says that the page's structure could not be read, or that most items have no date. Open the page, compare it with the saved
copy in `fixtures/`, capture it again and fix the parser. For a moved page, change `list_url`, `host`, `verified_on` and `evidence`,
and follow steps 2 to 9. Until a broken page is fixed, every question that reads it renders it in a browser once.

## Tests

They are offline: no request to the university, no browser and no model. Run them from the repository root.

```bash
LIVE_BROWSER=off python -m unittest discover -s rag/capabilities/recent/tests -t .
```
