"""
rescore_batch.py：在暫存目錄造一個一題一個 run 的批次，另算一份。離線，不呼叫 LLM。

  * 原本的 run 與批次檔案不改；補判併進複本
  * 補判對不上、或指到不是 not_applicable 的 keypoint → 停下
  * 目標資料夾已存在 → 停下
"""
import copy
import json
import shutil
import tempfile
import unittest
from pathlib import Path

import helpers
import rescore_batch

PRED = helpers.read(helpers.FIX / "cashier_clean_prediction.json")
TRACE = helpers.read(helpers.FIX / "cashier_clean_trace.json")
JUDGE = helpers.read(helpers.FIX / "cashier_clean_judge.json")


class RescoreTest(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.root, True)
        q = self.root / "cashier_contact"
        self.run_dir = q / "runs" / "run01"
        self.run_dir.mkdir(parents=True)
        shutil.copyfile(helpers.GOLD, q / "gold.json")
        judge = copy.deepcopy(JUDGE)
        judge["keypoints"][2].update({"verdict": "not_applicable", "claims": []})
        judge["keypoints"][2].pop("in_context", None)
        helpers.write(self.run_dir / "prediction.json", PRED)
        r = helpers.cli("stage3.py", "prepare", helpers.GOLD, self.run_dir)
        self.assertEqual(r.returncode, 0, r.stderr)
        helpers.write(self.run_dir / "trace.json", TRACE)
        helpers.write(self.run_dir / "judge.json", judge)
        self.batch = self.root / "batches" / "batch99"
        self.batch.mkdir(parents=True)
        helpers.write(self.batch / "cases_all.json", {"cases": [
            {"id": 1, "question": "cashier_contact", "short": "出納組電話", "group": "Factual Questions", "dir": "runs/run01", "system": "full"}]})

    def supplement(self, **over):
        e = {"question": "cashier_contact", "system": "full", "run_id": PRED["run_id"], "id": "K3", "in_context": False, "context_reason": "沒有"}
        helpers.write(self.batch / "in_context_supplement.json", {"keypoints": [{**e, **over}]})

    def snapshot(self):
        return {str(p.relative_to(self.root)): p.read_bytes() for p in self.root.rglob("*") if p.is_file()}

    def test_scores_a_copy_with_the_supplement_and_leaves_the_originals(self):
        self.supplement()
        before = self.snapshot()
        r = rescore_batch.rescore(self.batch, "again", eval_root=self.root)
        after = self.snapshot()
        self.assertEqual({k: after[k] for k in before}, before)
        self.assertTrue(all(k.startswith("batches/batch99/again/") for k in set(after) - set(before)))
        out = self.batch / "again" / "cashier_contact" / "runs" / "run01"
        self.assertIs(helpers.read(out / "judge.json")["keypoints"][2]["in_context"], False)
        s = helpers.read(out / "scores.json")
        self.assertEqual((s["keypoint"]["total"], s["keypoint"]["not_applicable"], s["warnings"] and [w for w in s["warnings"] if "in_context" in w]), (3, 1, []))
        row = json.loads((self.batch / "again" / "dashboard_all.jsonl").read_text(encoding="utf-8").splitlines()[0])
        self.assertAlmostEqual(row["completeness"], 2 / 3, places=4)
        self.assertEqual((r["runs"], r["supplement"], r["warnings"]), (1, 1, []))
        self.assertIn("2026-11-29.all-keypoints", (self.batch / "again" / "README.md").read_text(encoding="utf-8"))

    def test_without_a_supplement_the_missing_judgement_is_reported(self):
        r = rescore_batch.rescore(self.batch, "again", eval_root=self.root)
        self.assertTrue(any("K3" in w and "in_context" in w for w in r["warnings"]))

    def test_a_supplement_that_matches_nothing_stops(self):
        self.supplement(run_id="run99")
        with self.assertRaises(ValueError):
            rescore_batch.rescore(self.batch, "again", eval_root=self.root)

    def test_a_supplement_for_a_judged_keypoint_stops(self):
        self.supplement(id="K1")
        with self.assertRaises(ValueError):
            rescore_batch.rescore(self.batch, "again", eval_root=self.root)

    def judge_supplement(self, *entries):
        base = {"question": "cashier_contact", "system": "full", "run_id": PRED["run_id"]}
        helpers.write(self.batch / "judge_supplement.json", {"keypoints": [{**base, **e} for e in entries]})

    def test_a_judge_supplement_replaces_a_verdict_in_the_copy_only(self):
        self.supplement()
        self.judge_supplement({"id": "K1", "replaces": "relevant", "verdict": "wrong", "claims": ["c1"], "reason": "改判",
                               "in_context": False, "context_reason": "沒有"})
        before = self.snapshot()
        r = rescore_batch.rescore(self.batch, "again", eval_root=self.root)
        self.assertEqual({k: self.snapshot()[k] for k in before}, before)
        s = helpers.read(self.batch / "again" / "cashier_contact" / "runs" / "run01" / "scores.json")
        self.assertEqual((s["keypoint"]["wrong"], r["judge_supplement"]), (1, 1))

    def test_a_judge_supplement_that_does_not_match_the_old_verdict_stops(self):
        self.judge_supplement({"id": "K1", "replaces": "wrong", "verdict": "relevant", "claims": [], "reason": "x"})
        with self.assertRaises(ValueError):
            rescore_batch.rescore(self.batch, "again", eval_root=self.root)

    def test_a_judge_supplement_with_a_null_verdict_drops_the_judgement_of_a_removed_keypoint(self):
        self.supplement()
        self.judge_supplement({"id": "K1", "replaces": "relevant", "verdict": None})
        before = self.snapshot()
        rescore_batch.rescore(self.batch, "again", eval_root=self.root)
        self.assertEqual({k: self.snapshot()[k] for k in before}, before)
        judge = helpers.read(self.batch / "again" / "cashier_contact" / "runs" / "run01" / "judge.json")
        self.assertNotIn("K1", [k["id"] for k in judge["keypoints"]])

    def test_dropping_a_judgement_that_is_not_there_stops(self):
        self.supplement()
        self.judge_supplement({"id": "K99", "replaces": None, "verdict": None})
        with self.assertRaises(ValueError):
            rescore_batch.rescore(self.batch, "again", eval_root=self.root)

    def test_an_existing_folder_is_not_overwritten(self):
        (self.batch / "again").mkdir()
        with self.assertRaises(FileExistsError):
            rescore_batch.rescore(self.batch, "again", eval_root=self.root)


if __name__ == "__main__":
    unittest.main()
