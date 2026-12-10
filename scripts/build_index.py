"""Build the page index from output/. See rag/index_tools.py and plan/prep_before_refactor_plan.md (step 2).

    python scripts/build_index.py --output data/index/nccu-pages.fts5.sqlite
    python scripts/build_index.py --subdomain aca --limit 3000 --output /tmp/sample.sqlite     # small sample
    python scripts/build_index.py --dry-run                                                     # only show the plan

It sends no request and calls no model. The default output is the path in NCCU_FTS_DB (rag/fts_proto3.db when unset), and an existing file is never overwritten.
"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from rag import index_tools as it  # noqa: E402
from rag.settings import ROOT, fts_db_path  # noqa: E402


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--output", help="index file to write (default: NCCU_FTS_DB). Relative paths start at the repository root")
    ap.add_argument("--subdomain", action="append", help="only this subdomain (repeatable). Makes the result a sample")
    ap.add_argument("--limit", type=int, help="only the first N lines of each input file. Makes the result a sample")
    ap.add_argument("--dry-run", action="store_true", help="show the inputs and the target, build nothing")
    args = ap.parse_args(argv)

    target = Path(args.output).expanduser() if args.output else fts_db_path()
    target = target if target.is_absolute() else ROOT / target
    inputs = it.find_inputs(subdomains=args.subdomain)
    total_bytes = sum(p.stat().st_size for p in inputs)
    print(f"Inputs : {len(inputs)} file(s), {total_bytes / 1e6:.0f} MB, under {it.OUTPUT_DIR}")
    print(f"Target : {target}{'  (exists, will be refused)' if target.exists() else ''}")
    if args.subdomain or args.limit:
        print("Sample : yes, the manifest will say so")
    print(f"Needs  : about {total_bytes * 3.9 / 1e9:.1f} GB free for the whole corpus (3.6 GB measured earlier), and 15 to 20 minutes (estimate, not measured here)")
    if args.dry_run:
        return 0
    try:
        r = it.build_index(target, inputs, limit=args.limit)
    except it.IndexBuildError as e:
        print(f"ERROR: {e}", file=sys.stderr)
        return 1
    print(f"Done   : {r.records} records, {r.size_bytes / 1e6:.0f} MB, {r.seconds} s")
    print(f"Index  : {r.target}\nManifest: {r.manifest}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
