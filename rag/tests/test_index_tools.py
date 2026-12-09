"""Building and comparing the page index, on a few made-up records. Nothing here reads output/, a model or a site."""
import json
import sqlite3
import tempfile
import unittest
from pathlib import Path

from rag import index_tools as it


def write_inputs(root: Path, extra: dict | None = None) -> list[Path]:
    rows = {
        "aca": [{"url": "https://aca.nccu.edu.tw/a", "title": "休學", "text": "辦理休學需要填寫申請表", "source_type": "html"},
                {"url": "https://aca.nccu.edu.tw/b", "title": "復學", "text": "辦理復學需要檢附證明", "source_type": "html"}],
        "osa": [{"url": "https://osa.nccu.edu.tw/c", "title": "宿舍", "text": "退宿規定如下", "source_type": "html"}],
    }
    rows.update(extra or {})
    paths = []
    for sub, recs in rows.items():
        p = root / sub / "extracted_texts.jsonl"
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in recs) + "\n", encoding="utf-8")
        paths.append(p)
    return paths


class BuildTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.inputs = write_inputs(self.tmp / "output")

    def tearDown(self):
        self._tmp.cleanup()

    def build(self, name="idx.sqlite", **kw):
        return it.build_index(self.tmp / "out" / name, self.inputs, log=lambda *_: None, **kw)

    def test_builds_with_counts_version_and_manifest(self):
        r = self.build()
        self.assertEqual(r.records, 3)
        conn = sqlite3.connect(r.target)
        self.assertEqual(conn.execute("PRAGMA user_version").fetchone()[0], it.SCHEMA_VERSION)
        self.assertEqual(conn.execute("SELECT COUNT(*) FROM chunks_meta").fetchone()[0], 3)
        self.assertEqual(dict(conn.execute("SELECT subdomain, COUNT(*) FROM chunks_meta GROUP BY 1")), {"aca": 2, "osa": 1})
        self.assertEqual(dict(conn.execute("SELECT key, value FROM build_info"))["records"], "3")
        conn.close()
        m = it.read_manifest(r.target)
        self.assertEqual((m["records"], m["sample"], m["schema_version"]), (3, False, it.SCHEMA_VERSION))
        self.assertEqual(len(m["inputs"]), 2)
        self.assertEqual(len(m["inputs"][0]["sha256"]), 64)
        self.assertIsNotNone(m["jieba_userdict_sha256"])

    def test_the_built_index_can_be_searched_by_the_normal_search(self):
        from rag.keyword_store import KeywordStore
        r = self.build()
        hits = KeywordStore(db_path=r.target).search("休學", top_k=3)
        self.assertEqual(hits[0]["url"], "https://aca.nccu.edu.tw/a")

    def test_an_existing_target_is_refused_and_left_alone(self):
        r = self.build()
        before = r.target.read_bytes()
        with self.assertRaises(it.IndexBuildError):
            self.build()
        self.assertEqual(r.target.read_bytes(), before)

    def test_a_failed_build_leaves_no_index_and_no_temporary_file(self):
        target = self.tmp / "out" / "bad.sqlite"
        original = it.KeywordStore.build_index
        it.KeywordStore.build_index = lambda *a, **k: (_ for _ in ()).throw(RuntimeError("boom"))
        try:
            with self.assertRaises(RuntimeError):
                it.build_index(target, self.inputs, log=lambda *_: None)
        finally:
            it.KeywordStore.build_index = original
        self.assertEqual(list(target.parent.glob("bad.sqlite*")), [])

    def test_no_inputs_is_an_error_with_a_next_step(self):
        with self.assertRaises(it.IndexBuildError) as cm:
            it.build_index(self.tmp / "x.sqlite", [], log=lambda *_: None)
        self.assertIn("preprocess_all", str(cm.exception))

    def test_a_limit_makes_a_marked_sample(self):
        r = self.build(limit=1)
        self.assertEqual(r.records, 2)
        self.assertTrue(it.read_manifest(r.target)["sample"])

    def test_find_inputs_picks_both_kinds_and_can_filter_by_subdomain(self):
        out = self.tmp / "output"
        (out / "aca" / "extracted_supplementary.jsonl").write_text("{}\n", encoding="utf-8")
        names = [p.parent.name + "/" + p.name for p in it.find_inputs(out)]
        self.assertEqual(names, ["aca/extracted_texts.jsonl", "osa/extracted_texts.jsonl", "aca/extracted_supplementary.jsonl"])
        self.assertEqual([p.parent.name for p in it.find_inputs(out, ["osa"])], ["osa"])


class CompareTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def make(self, name, extra=None):
        root = self.tmp / name
        inputs = write_inputs(root / "output", extra)
        return it.build_index(root / "i.sqlite", inputs, log=lambda *_: None).target

    def test_the_same_inputs_are_identical(self):
        a, b = self.make("a"), self.make("b")
        c = it.compare_indexes(a, b, queries=["休學", "退宿"])
        self.assertTrue(c.identical)
        self.assertEqual(c.queries_run, 2)

    def test_a_changed_page_an_added_page_and_a_different_query_result_are_reported(self):
        a = self.make("a")
        b = self.make("b", {"aca": [{"url": "https://aca.nccu.edu.tw/a", "title": "休學", "text": "休學規定已經修改", "source_type": "html"},
                                    {"url": "https://aca.nccu.edu.tw/b", "title": "復學", "text": "辦理復學需要檢附證明", "source_type": "html"},
                                    {"url": "https://aca.nccu.edu.tw/new", "title": "新", "text": "休學休學休學新頁面", "source_type": "html"}]})
        c = it.compare_indexes(a, b, queries=["休學"])
        self.assertFalse(c.identical)
        self.assertEqual(c.changed, [("aca", "https://aca.nccu.edu.tw/a")])
        self.assertEqual(c.only_in_b, [("aca", "https://aca.nccu.edu.tw/new")])
        self.assertEqual(c.subdomain_rows_differ, {"aca": (2, 3)})
        self.assertEqual(len(c.query_differences), 1)

    def test_a_sample_is_a_subset_of_the_whole(self):
        root = self.tmp / "s"
        whole = self.make("whole")
        sample = it.build_index(root / "i.sqlite", write_inputs(root / "output"), limit=1, log=lambda *_: None).target
        self.assertTrue(it.compare_indexes(sample, whole, subset=True).identical)
        self.assertFalse(it.compare_indexes(sample, whole).identical)

    def test_a_sample_that_cut_one_of_two_rows_of_the_same_address_is_still_a_subset(self):
        """The same address can come from extracted_texts and extracted_supplementary. A sample that kept only the first is not a difference."""
        form = {"url": "https://moltke.nccu.edu.tw/form1", "title": "表單", "text": "申請表內容", "source_type": "pdf"}
        def inputs(root):
            paths = write_inputs(root / "output", {"aca": [form]})
            supp = root / "output" / "aca" / "extracted_supplementary.jsonl"
            supp.write_text(json.dumps(form, ensure_ascii=False) + "\n", encoding="utf-8")
            return paths + [supp]
        whole = it.build_index(self.tmp / "w" / "i.sqlite", inputs(self.tmp / "w"), log=lambda *_: None).target
        sample = it.build_index(self.tmp / "s" / "i.sqlite", inputs(self.tmp / "s")[:2], log=lambda *_: None).target
        self.assertTrue(it.compare_indexes(sample, whole, subset=True).identical)

    def test_comparing_does_not_change_either_file(self):
        a, b = self.make("a"), self.make("b")
        before = (a.read_bytes(), b.read_bytes())
        it.compare_indexes(a, b, queries=["休學"])
        self.assertEqual((a.read_bytes(), b.read_bytes()), before)

    def test_the_shipped_query_list_is_not_empty(self):
        self.assertGreaterEqual(len(it.load_queries()), 5)


if __name__ == "__main__":
    unittest.main()
