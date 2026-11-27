"""
Offline tests of the registry: the csv is read and checked, and the jsonl that the feature reads equals what the csv gives.

Run from the repository root:  python -m unittest rag.capabilities.recent.tests.test_registry
"""

import csv
import tempfile
import unittest
from pathlib import Path

from rag.capabilities.recent import registry
from rag.capabilities.recent.parse import PARSERS

GOOD = {
    "unit": "校首頁", "aliases": "", "parent": "", "host": "www.nccu.edu.tw", "list_url": "https://www.nccu.edu.tw/p/1.php", "kind": "announcement",
    "parser": "jl_table", "preset": "yes", "pagination": "", "verified_on": "2026-11-25", "evidence": "seen", "note": "",
}


def read_rows(rows: list[dict], columns=registry.COLUMNS):
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "pages.csv"
        with open(path, "w", encoding="utf-8", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=columns, lineterminator="\n")
            writer.writeheader()
            writer.writerows(rows)
        return registry.read_csv(path)


class TheShippedRegistryTest(unittest.TestCase):
    def test_the_preset_pages_and_the_unit_pages(self):
        pages = registry.read_csv()
        preset = registry.preset_pages(pages)
        self.assertEqual([p.unit for p in preset], ["校首頁", "教務處", "活動網"])
        self.assertEqual([p.kind for p in preset], ["announcement", "announcement", "event"])
        units = [p for p in pages if not p.preset]
        self.assertEqual([p.unit for p in units], ["總務處", "課外活動組", "身心健康中心", "圖書館", "電算中心"])
        self.assertTrue(all(p.aliases and p.kind == "announcement" for p in units))

    def test_every_parser_named_exists(self):
        for page in registry.read_csv():
            self.assertIn(page.parser, PARSERS)

    def test_the_jsonl_equals_what_the_csv_gives(self):
        text = registry.to_jsonl(registry.read_csv())
        self.assertEqual(registry.JSONL_PATH.read_text(encoding="utf-8"), text, "run scripts/build_registry.py --write")

    def test_load_reads_the_same_pages_as_the_csv(self):
        self.assertEqual(registry.load(), registry.read_csv())

    def test_every_row_has_evidence_and_a_check_date(self):
        for page in registry.read_csv():
            self.assertTrue(page.evidence.strip())
            self.assertRegex(page.verified_on, r"^\d{4}-\d{2}-\d{2}$")


class CheckingRowsTest(unittest.TestCase):
    def assertRejected(self, row: dict, words: str):
        with self.assertRaises(ValueError) as ctx:
            read_rows([row])
        self.assertIn(words, str(ctx.exception))

    def test_a_good_row_is_read(self):
        page = read_rows([GOOD])[0]
        self.assertTrue(page.preset)
        self.assertEqual(page.parser, "jl_table")

    def test_missing_evidence_is_rejected(self):
        self.assertRejected({**GOOD, "evidence": " "}, "evidence")

    def test_an_address_that_may_not_be_fetched_is_rejected(self):
        self.assertRejected({**GOOD, "host": "example.com", "list_url": "https://example.com/list"}, "may be fetched")

    def test_a_host_that_is_not_the_host_of_the_address_is_rejected(self):
        self.assertRejected({**GOOD, "host": "aca.nccu.edu.tw"}, "host")

    def test_an_unknown_kind_parser_or_preset_is_rejected(self):
        self.assertRejected({**GOOD, "kind": "news"}, "kind")
        self.assertRejected({**GOOD, "parser": "nope"}, "parser")
        self.assertRejected({**GOOD, "preset": "maybe"}, "preset")

    def test_a_bad_check_date_is_rejected(self):
        self.assertRejected({**GOOD, "verified_on": "11/25"}, "verified_on")

    def test_the_same_page_twice_is_rejected(self):
        with self.assertRaises(ValueError):
            read_rows([GOOD, {**GOOD, "unit": "again"}])

    def test_wrong_columns_are_rejected(self):
        with self.assertRaises(ValueError):
            read_rows([{"unit": "x"}], columns=("unit",))

    def test_the_row_number_is_in_the_message(self):
        with self.assertRaises(ValueError) as ctx:
            read_rows([GOOD, {**GOOD, "list_url": "https://www.nccu.edu.tw/p/2.php", "kind": "x"}])
        self.assertIn("row 3", str(ctx.exception))


class JsonlTest(unittest.TestCase):
    def test_the_text_is_the_same_every_time_and_ends_with_a_newline(self):
        pages = read_rows([GOOD])
        self.assertEqual(registry.to_jsonl(pages), registry.to_jsonl(pages))
        self.assertTrue(registry.to_jsonl(pages).endswith("\n"))

    def test_non_ascii_text_is_kept_as_it_is(self):
        self.assertIn("校首頁", registry.to_jsonl(read_rows([GOOD])))


if __name__ == "__main__":
    unittest.main()
