"""
第 6 題的建置程式檢查完整的 gold；檢查失敗時，原本的 gold.json 要原封不動（以前會被刪掉）。
建置程式的輸出資料夾換成暫存資料夾，不碰真實檔案；不上網。
"""
import contextlib
import importlib.util
import io
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import helpers

SCRIPT = helpers.EVAL / "leave_and_library_phone" / "build_gold.py"


class LibraryPhoneBuilderWriteTest(unittest.TestCase):
    def setUp(self):
        spec = importlib.util.spec_from_file_location("build_gold_q6", SCRIPT)
        self.builder = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.builder)
        root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, root, True)
        self.folder = root / "leave_and_library_phone"
        self.folder.mkdir()
        (self.folder / "sources" / "live").mkdir(parents=True)
        self.gold = self.folder / "gold.json"
        self.gold.write_text("the gold that was already there\n", encoding="utf-8")
        self.builder.ROOT, self.builder.HERE = root, self.folder

    def build(self):
        with contextlib.redirect_stdout(io.StringIO()):
            return self.builder.main()

    def files(self):
        return sorted(p.name for p in self.folder.iterdir() if p.is_file())

    def test_a_failed_check_leaves_the_existing_gold_untouched(self):
        with mock.patch.object(self.builder.gold_check, "validate_gold", return_value=["broken on purpose"]):
            with self.assertRaises(SystemExit) as e:
                self.build()
        self.assertIn("broken on purpose", str(e.exception))
        self.assertEqual(self.gold.read_text(encoding="utf-8"), "the gold that was already there\n")
        self.assertEqual(self.files(), ["gold.json"])

    def test_a_passing_check_replaces_the_gold_with_the_committed_content(self):
        with mock.patch.object(self.builder.gold_check, "validate_gold", return_value=[]):
            self.assertEqual(self.build(), 0)
        self.assertEqual(helpers.read(self.gold), helpers.read(SCRIPT.parent / "gold.json"))
        self.assertEqual(self.files(), ["gold.json"])


if __name__ == "__main__":
    unittest.main()
