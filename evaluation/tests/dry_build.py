"""
測試用：執行一支 gold 建置程式但不寫任何檔案，把它會寫進 gold.json 的內容印出來。
  python evaluation/tests/dry_build.py evaluation/<題>/build_gold.py
寫檔、刪檔、複製都換成不做事；用 open() 寫檔會直接失敗。第 6 題的完整檢查（讀暫存檔）略過，它由 test_gold_files 對提交的 gold 另外檢查。
"""
import builtins
import contextlib
import io
import runpy
import shutil
import sys
from pathlib import Path

EVAL = Path(__file__).resolve().parents[1]


def main(script: Path) -> int:
    captured = []

    def write_text(self, data, *a, **k):
        if self.name in ("gold.json", "gold.draft.json"):
            captured.append(data)
        return len(data)

    real_open = io.open

    def guarded_open(file, mode="r", *a, **k):
        if set(mode) & set("wax+"):
            raise AssertionError(f"建置程式用 open() 寫檔：{file}")
        return real_open(file, mode, *a, **k)

    Path.write_text = write_text
    Path.write_bytes = lambda self, data: len(data)
    Path.unlink = Path.replace = Path.rename = Path.mkdir = lambda self, *a, **k: None
    for name in ("copy", "copy2", "copyfile", "copytree", "move", "rmtree"):
        setattr(shutil, name, lambda *a, **k: None)
    builtins.open = io.open = guarded_open
    sys.path.insert(0, str(EVAL))
    import gold_check
    gold_check.validate_gold = lambda path: []
    try:
        with contextlib.redirect_stdout(io.StringIO()):
            runpy.run_path(str(script), run_name="__main__")
    except SystemExit as e:
        if e.code not in (0, None):
            print(e.code, file=sys.stderr)
            return 1
    if len(captured) != 1:
        print(f"預期寫一次 gold，實際 {len(captured)} 次", file=sys.stderr)
        return 1
    sys.stdout.buffer.write(captured[0].encode("utf-8"))
    return 0


if __name__ == "__main__":
    sys.exit(main(Path(sys.argv[1]).resolve()))
