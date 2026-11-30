"""
匯出前比對每個 run 算分時記下的 gold 指紋：不一致就停下、任何檔案都不寫；舊 run 沒有指紋只警告；明確放行才匯出。
全部在暫存資料夾裡，不上網。
"""
import contextlib
import hashlib
import io
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

import helpers
import batch
import stage3

sys.path.insert(0, str(helpers.EVAL / "dashboard"))
from dashboard import export_scores  # noqa: E402

SOURCE_RUN = helpers.EVAL / "cashier_contact" / "runs" / "run10"     # 一個算過分的真實 run（只讀、複製到暫存資料夾）


class ExportGoldCheckTest(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.root, True)
        question = self.root / "cashier_contact"
        self.run_dir = question / "runs" / "run01"
        shutil.copytree(SOURCE_RUN, self.run_dir, ignore=shutil.ignore_patterns("live_cache"))
        self.gold = question / "gold.json"
        shutil.copyfile(helpers.EVAL / "cashier_contact" / "gold.json", self.gold)
        self.record(hashlib.sha256(self.gold.read_bytes()).hexdigest())
        self.case = {"id": 1, "question": "cashier_contact", "short": "出納組電話", "group": "Factual Questions", "dir": "runs/run01"}
        self.bdir = self.root / "batches" / "batch01"
        self.bdir.mkdir(parents=True)
        helpers.write(self.bdir / "manifest.json", {"batch_id": "batch01", "created_at": "t", "git": {"commit": "x"}, "live": False,
                                                    "browser": False, "timeout_seconds": 600, "model": "m",
                                                    "questions": [{"id": 1, "question": "cashier_contact", "run_id": "run01",
                                                                   "status": "ok", "elapsed_seconds": 1.0}]})
        helpers.write(self.root / "batch_questions.json",
                      {"questions": [{k: self.case[k] for k in ("id", "question", "short", "group")}]})
        self.said = []

    def record(self, sha, files=("scores.json", "scores.stage2.json")):
        """把算分時的 gold 指紋寫進 run 的分數檔；None = 舊 run，沒有這個欄位。"""
        for name in files:
            path = self.run_dir / name
            scores = helpers.read(path)
            scores.pop("inputs", None)
            if sha:
                scores["inputs"] = {"gold_sha256": sha}
            helpers.write(path, scores)

    def current(self):
        return hashlib.sha256(self.gold.read_bytes()).hexdigest()

    def change_gold(self):
        self.gold.write_bytes(self.gold.read_bytes() + b"\n")

    def export(self, **kw):
        return batch.cmd_export("batch01", root=self.root, batches=self.root / "batches", say=self.said.append, **kw)

    def written(self):
        return sorted(p.name for p in self.bdir.iterdir())

    def test_a_run_scored_with_the_current_gold_is_exported_without_a_warning(self):
        self.assertEqual(self.export(), 0)
        self.assertIn("dashboard.jsonl", self.written())
        self.assertFalse([s for s in self.said if "警告" in s])

    def test_a_changed_gold_stops_the_export_and_nothing_is_written(self):
        self.change_gold()
        self.assertEqual(self.export(), 2)
        self.assertEqual(self.written(), ["manifest.json"])
        self.assertIn("cashier_contact/runs/run01", "\n".join(self.said))

    def test_a_run_in_an_existing_cases_all_file_is_checked_before_anything_is_written(self):
        other = self.root / "cashier_contact" / "runs" / "run02"
        shutil.copytree(self.run_dir, other)
        for name in ("scores.json", "scores.stage2.json"):
            scores = helpers.read(other / name)
            scores["inputs"] = {"gold_sha256": "0" * 64}
            helpers.write(other / name, scores)
        helpers.write(self.bdir / "cases_all.json", {"note": "t", "cases": [{**self.case, "dir": "runs/run02"}]})
        self.assertEqual(self.export(), 2)
        self.assertEqual(self.written(), ["cases_all.json", "manifest.json"])

    def test_the_flag_exports_anyway_and_says_so(self):
        self.change_gold()
        self.assertEqual(self.export(allow_gold_mismatch=True), 0)
        self.assertIn("dashboard.jsonl", self.written())
        self.assertIn("--allow-gold-mismatch", "\n".join(self.said))

    def test_an_old_run_without_a_fingerprint_is_exported_with_a_warning(self):
        self.record(None)
        self.change_gold()
        self.assertEqual(self.export(), 0)
        self.assertIn("無法確認", "\n".join(self.said))

    def test_redoing_only_the_offline_scoring_after_a_gold_change_does_not_hide_the_old_final_score(self):
        self.change_gold()
        self.record(self.current(), files=("scores.stage2.json",))
        self.assertEqual(self.export(), 2)
        self.assertEqual(self.written(), ["manifest.json"])

    def test_an_older_final_score_falls_back_to_the_offline_fingerprint(self):
        self.record(None, files=("scores.json",))
        self.assertEqual(self.export(), 0)
        self.assertFalse([s for s in self.said if "警告" in s])
        self.change_gold()
        self.assertEqual(self.export(), 2)

    def test_the_final_scoring_records_the_gold_it_used(self):
        self.record(None, files=("scores.json",))
        with contextlib.redirect_stdout(io.StringIO()):
            stage3.cmd_score(self.gold, self.run_dir)
        self.assertEqual(helpers.read(self.run_dir / "scores.json")["inputs"], {"gold_sha256": self.current()})

    def test_exporting_a_case_list_directly_is_guarded_too(self):
        self.change_gold()
        cases = self.root / "cases.json"
        helpers.write(cases, {"cases": [self.case]})
        out = self.root / "out.jsonl"
        with self.assertRaises(export_scores.GoldMismatchError):
            export_scores.export(cases, out, self.root, say=self.said.append)
        self.assertFalse(out.exists())


if __name__ == "__main__":
    unittest.main()
