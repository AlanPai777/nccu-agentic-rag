"""
匯出列的 `detail`（儀表板「每個指標怎麼算的」用的明細）。在暫存目錄用夾具造一個 run。離線，不呼叫 LLM。

  * 新版分數：明細重算得出列上的分數；計入項目整理後的字數接起來等於 Sentence Precision 的分母
  * 舊版分數（scores.stage2.json 沒有 detail）：匯出的列沒有這個欄位
  * 儀表板有放明細的區塊
"""
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

import helpers

sys.path.insert(0, str(helpers.EVAL / "dashboard"))
import export_scores  # noqa: E402

PRED = helpers.read(helpers.FIX / "cashier_clean_prediction.json")
ENTRY = {"id": 1, "question": "cashier_contact", "short": "出納組電話", "group": "Factual Questions", "dir": "runs/run01"}


class ExportDetailTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.root = Path(tempfile.mkdtemp())
        cls.run_dir = cls.root / "cashier_contact" / "runs" / "run01"
        cls.run_dir.mkdir(parents=True)
        shutil.copyfile(helpers.GOLD, cls.root / "cashier_contact" / "gold.json")
        helpers.build_run(cls.run_dir, prediction=PRED, trace=helpers.read(helpers.FIX / "cashier_clean_trace.json"),
                          judge=helpers.read(helpers.FIX / "cashier_clean_judge.json"), prepare=True)
        helpers.score(cls.run_dir)
        cls.row = export_scores.build_row(ENTRY, cls.root)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.root, ignore_errors=True)

    def test_the_breakdown_gives_back_the_scores_of_the_row(self):
        d, row = self.row["detail"], self.row
        s = d["sentence"]
        self.assertAlmostEqual(s["matched_chars"] / s["context_chars"], row["Sentences_Precision"], places=4)
        counted = [p for p in s["pages"] if p["counted"]]
        self.assertEqual(sum(p["clean"] for p in counted), s["context_chars"])
        self.assertEqual(sum(p["matched"] for p in counted), s["matched_chars"])
        for p in counted:
            self.assertEqual(sum(len(text) for text, _ in p["segments"]), p["clean"])
        self.assertTrue(all(p["why"] for p in s["pages"] if not p["counted"]))
        claims = [c for c in d["claims"] if c["counted"]]
        self.assertAlmostEqual(sum(bool(c["states"]) for c in claims) / len(claims), row["claim"]["precision"], places=4)
        self.assertAlmostEqual(sum(c["status"] == "supported" for c in claims) / len(claims), row["evidence"]["rate"], places=4)
        w = d["words"]
        self.assertAlmostEqual(len(w["common"]) / len(w["context_words"]), row["Words_Precision"], places=4)
        self.assertAlmostEqual(d["rouge"]["lcs"] / len(d["rouge"]["gold_words"]), row["rouge"]["r"], places=4)
        hard = [a for a in d["accuracy"] if a["verdict"] in ("hit", "miss", "wrong", "not_applicable")]
        self.assertEqual((sum(a["verdict"] == "hit" for a in hard), len(hard)), (row["accuracy"]["hit"], row["accuracy"]["total"]))

    def test_scores_without_saved_details_export_without_the_field(self):
        path = self.run_dir / "scores.stage2.json"
        original = path.read_bytes()
        self.addCleanup(path.write_bytes, original)
        s2 = json.loads(original)
        del s2["detail"]
        helpers.write(path, s2)
        row = export_scores.build_row(ENTRY, self.root)
        self.assertNotIn("detail", row)
        self.assertEqual(row["completeness"], self.row["completeness"])

    def test_the_page_carries_the_breakdown(self):
        page = (helpers.EVAL / "dashboard" / "index.html").read_text(encoding="utf-8")
        for needle in ("function breakdownSection(r)", "function compareExtra(ps, per)", "function sentencePages(r)", "Jump to Metrics"):
            self.assertIn(needle, page)


if __name__ == "__main__":
    unittest.main()
