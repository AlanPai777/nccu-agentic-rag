"""
每支 gold 建置程式現在產生的內容要和提交的 gold.json 一模一樣。
改 gold 一律改建置程式再重建；只改 gold.json 的話這裡會失敗（2026-11-30 聯絡人改版只改了 json，8 支建置程式因此過時，執行就把 gold 蓋回舊版）。
在子行程裡執行、不寫任何檔案、不上網。
"""
import os
import subprocess
import sys
import unittest

import helpers

BUILDERS = sorted(helpers.EVAL.glob("*/build_gold.py"))


class BuildersMatchGoldTest(unittest.TestCase):
    def test_every_gold_has_a_builder(self):
        self.assertEqual({p.parent.name for p in BUILDERS}, {p.parent.name for p in helpers.EVAL.glob("*/gold.json")})

    def test_every_builder_produces_the_committed_gold(self):
        env = dict(os.environ, LIVE_BROWSER="off", PYTHONDONTWRITEBYTECODE="1")
        for script in BUILDERS:
            with self.subTest(question=script.parent.name):
                r = subprocess.run([sys.executable, str(helpers.EVAL / "tests" / "dry_build.py"), str(script)],
                                   capture_output=True, env=env, cwd=helpers.EVAL.parent, timeout=300)
                self.assertEqual(r.returncode, 0, r.stderr.decode("utf-8", "replace")[-600:])
                made = r.stdout.decode("utf-8").splitlines()
                kept = (script.parent / "gold.json").read_text(encoding="utf-8").splitlines()
                first = next((i for i, (a, b) in enumerate(zip(made, kept)) if a != b), min(len(made), len(kept)))
                same = r.stdout == (script.parent / "gold.json").read_bytes().replace(b"\r\n", b"\n")
                self.assertTrue(same, f"建置程式和 gold.json 不同，第一處在第 {first + 1} 行：\n  建置程式 {made[first:first + 1]}\n  gold.json {kept[first:first + 1]}")


if __name__ == "__main__":
    unittest.main()
