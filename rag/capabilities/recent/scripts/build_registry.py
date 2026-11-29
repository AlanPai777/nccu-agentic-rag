"""Turn data/recent-pages.csv into data/recent-pages.jsonl.

The csv is the file a person edits and the jsonl is what the feature reads. A dry run only says whether the jsonl matches the csv.
Add --write to write it.

    python rag/capabilities/recent/scripts/build_registry.py            # dry run
    python rag/capabilities/recent/scripts/build_registry.py --write
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[4]))  # the repository root, so that `rag` can be imported when run as a script

from rag.capabilities.recent import registry  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--write", action="store_true", help="write the jsonl, without it nothing is written")
    args = parser.parse_args()

    pages = registry.read_csv()
    text = registry.to_jsonl(pages)
    current = registry.JSONL_PATH.read_text(encoding="utf-8") if registry.JSONL_PATH.exists() else None
    print(f"{len(pages)} pages in {registry.CSV_PATH.name}, {sum(p.preset for p in pages)} of them preset")
    if current == text:
        print("the jsonl is up to date")
        return 0
    print("the jsonl is missing" if current is None else "the jsonl differs from the csv")
    if args.write:
        registry.JSONL_PATH.write_text(text, encoding="utf-8")
        print(f"wrote {registry.JSONL_PATH}")
    else:
        print("dry run, nothing was written. Add --write to write it.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
