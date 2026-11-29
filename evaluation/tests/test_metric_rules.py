"""
2026-11-29 的指標規則（指標版本 2026-11-29.all-keypoints）裡別的測試沒涵蓋的部分。離線，不呼叫 LLM。

  * Sentence Precision 按字的位置算：重疊、包含、完全相同的原文只算一次
  * Words 與 ROUGE-L 不把標點、空行當詞
  * 沒講到任何事實時 Keypoint Precision 沒有數值、F1 是 0
  * scores.stage2.json 存下明細（能重算出分數）與輸入指紋
  * verify_run：not_applicable 的 keypoint 也要判 in_context
"""
import copy
import hashlib
import tempfile
import unittest
from pathlib import Path

import helpers
from score_programmatic import context_scores, rouge_l, rouge_tokens

PRED = helpers.read(helpers.FIX / "cashier_clean_prediction.json")
TRACE = helpers.read(helpers.FIX / "cashier_clean_trace.json")
JUDGE = helpers.read(helpers.FIX / "cashier_clean_judge.json")


def _kp(kid, text):
    return {"id": kid, "references": [{"text": text}]}


def _ctx(text):
    return [{"role": "ToolMessage", "text": text}]


class SentencePrecisionTest(unittest.TestCase):
    def test_overlapping_contained_and_repeated_quotes_count_each_character_once(self):
        text = "甲乙丙丁戊己庚辛壬癸"                                     # 10 個字
        kps = [_kp("K1", "甲乙丙丁"), _kp("K2", "甲乙丙丁"), _kp("K3", "乙丙"), _kp("K4", "丁戊己")]
        ctx, _ = context_scores(kps, _ctx(text))
        self.assertEqual(ctx["sentence"]["p"], 0.6)                       # 甲～己 6 個字，不是 4+4+2+3
        self.assertEqual((ctx["detail"]["sentence"]["matched_chars"], ctx["detail"]["sentence"]["context_chars"]), (6, 10))
        self.assertEqual([(m["id"], m["start"], m["chars"]) for m in ctx["detail"]["sentence"]["matches"]],
                         [("K1", 0, 4), ("K2", 0, 4), ("K3", 1, 2), ("K4", 3, 3)])


class PunctuationTest(unittest.TestCase):
    def test_punctuation_and_blank_lines_are_not_words(self):
        self.assertEqual(rouge_tokens("分機：62120。\n\n（傳真）"), ["分機", "62120", "傳真"])
        self.assertEqual(rouge_l("分機 62120", "分機：62120。"), {"p": 1.0, "r": 1.0, "f": 1.0})
        self.assertEqual(rouge_l("分機\n\n\n62120", "分機 62120"), {"p": 1.0, "r": 1.0, "f": 1.0})
        self.assertEqual(rouge_l("，。（）", "分機"), {"p": 0.0, "r": 0.0, "f": 0.0})

    def test_words_metrics_ignore_punctuation(self):
        ctx, _ = context_scores([_kp("K1", "(分機)")], _ctx("[分機] - ( )"))
        self.assertEqual((ctx["words"]["p"], ctx["words"]["r"]), (1.0, 1.0))
        self.assertEqual(ctx["detail"]["words"]["common"], ["分機"])


class NothingStatedTest(unittest.TestCase):
    def test_precision_has_no_value_and_f1_is_zero(self):
        judge = copy.deepcopy(JUDGE)
        for k in judge["keypoints"]:
            k.update({"verdict": "irrelevant", "claims": [], "in_context": False})
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            helpers.build_run(d, prediction=PRED, trace=TRACE, judge=judge, prepare=True)
            s = helpers.score(d)
            s2 = helpers.read(d / "scores.stage2.json")
        self.assertIsNone(s["fact_unit"]["precision"])
        self.assertEqual((s["fact_unit"]["recall"], s["fact_unit"]["f1"]), (0.0, 0.0))
        self.assertEqual((s["claim_unit"]["precision"], s["claim_unit"]["f1"]), (0.0, 0.0))
        self.assertEqual(s["metrics_version"], "2026-11-29.all-keypoints")
        # 明細能重算出分數
        det = s2["detail"]
        self.assertAlmostEqual(det["sentence"]["matched_chars"] / det["sentence"]["context_chars"], s2["context"]["sentence"]["p"], places=4)
        w = det["words"]
        self.assertAlmostEqual(len(w["common"]) / len(w["context_words"]), s2["context"]["words"]["p"], places=4)
        self.assertAlmostEqual(len(w["common"]) / (len(w["common"]) + len(w["gold_only"])), s2["context"]["words"]["r"], places=4)
        g = det["rouge_l"]
        self.assertAlmostEqual(g["lcs"] / len(g["answer_words"]), s2["rouge_l"]["p"], places=4)
        self.assertAlmostEqual(g["lcs"] / len(g["gold_words"]), s2["rouge_l"]["r"], places=4)
        self.assertEqual(s2["inputs"]["gold_sha256"], hashlib.sha256(helpers.GOLD.read_bytes()).hexdigest())
        self.assertTrue(s2["inputs"]["packages"]["jieba"])


class VerifyRunTest(unittest.TestCase):
    def test_a_not_applicable_keypoint_without_in_context_fails(self):
        script = helpers.ROOT / ".claude" / "skills" / "run-eval-question" / "scripts" / "verify_run.py"
        if not script.exists():
            self.skipTest("the skill folder is not in this checkout")
        self.assertIn('in ("irrelevant", "wrong", "not_applicable") and ic is None', script.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
