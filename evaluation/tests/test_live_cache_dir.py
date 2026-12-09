"""
Offline checks for LIVE_CACHE_DIR (plan 13.22, step 1): the live cache folder can be moved with one environment variable, and unset or empty
keeps the old default. config reads the variable once at import, so each case runs in a fresh interpreter. No LLM, no network.
"""
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import helpers

ROOT = helpers.ROOT
PROBE = ("import os; os.environ['LIVE_BROWSER']='off'; from rag.live import config as c; "
         "print(c.CACHE_DIR); print(c.CACHE_DB); print(c.CACHE_DIR / 'pdf')")


def _probe(**env):
    base = {k: v for k, v in os.environ.items() if k != "LIVE_CACHE_DIR"}
    out = subprocess.run([sys.executable, "-c", PROBE], cwd=ROOT, env={**base, **env}, capture_output=True, text=True, timeout=60)
    assert out.returncode == 0, out.stderr
    return [Path(x) for x in out.stdout.split("\n") if x.strip()]


class LiveCacheDirTest(unittest.TestCase):
    DEFAULT = ROOT / "rag" / "live" / "_cache"

    def test_unset_keeps_the_default(self):
        d, db, pdf = _probe()
        self.assertEqual((d, db, pdf), (self.DEFAULT, self.DEFAULT / "live.sqlite", self.DEFAULT / "pdf"))

    def test_empty_or_blank_keeps_the_default(self):
        for v in ("", "   "):
            self.assertEqual(_probe(LIVE_CACHE_DIR=v)[0], self.DEFAULT)

    def test_variable_moves_the_sqlite_file_and_the_pdf_folder_together(self):
        with tempfile.TemporaryDirectory() as t:
            d, db, pdf = _probe(LIVE_CACHE_DIR=t)
            self.assertEqual(d, Path(t).resolve())
            self.assertEqual(db, Path(t).resolve() / "live.sqlite")
            self.assertEqual(pdf, Path(t).resolve() / "pdf")

    def test_a_relative_path_becomes_absolute(self):
        d = _probe(LIVE_CACHE_DIR="some/relative/dir")[0]
        self.assertTrue(d.is_absolute())
        self.assertEqual(d, (ROOT / "some" / "relative" / "dir").resolve())

    def test_importing_config_creates_nothing(self):
        with tempfile.TemporaryDirectory() as t:
            target = Path(t) / "not_yet"
            _probe(LIVE_CACHE_DIR=str(target))
            self.assertFalse(target.exists())      # the folder appears only when a LiveCache is opened


if __name__ == "__main__":
    unittest.main()
