"""Compare two page indexes. See rag/index_tools.py. Opens both read-only.

    python scripts/compare_index.py rag/fts_proto3.db data/index/nccu-pages.fts5.sqlite
    python scripts/compare_index.py sample.sqlite rag/fts_proto3.db --subset     # A is a sample of B

Exit code 0 when nothing differs, 1 when something does. A difference is a fact to look at, not necessarily a fault.
"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from rag import index_tools as it  # noqa: E402


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("a")
    ap.add_argument("b")
    ap.add_argument("--subset", action="store_true", help="A is a sample of B: check only A's pages, skip the fixed queries")
    ap.add_argument("--queries", default=str(it.QUERIES_FILE), help="file of fixed queries, one per line")
    ap.add_argument("--top-k", type=int, default=5)
    ap.add_argument("--all", action="store_true", help="list every difference, not the first 10")
    args = ap.parse_args(argv)
    try:
        c = it.compare_indexes(Path(args.a), Path(args.b), queries=it.load_queries(Path(args.queries)), top_k=args.top_k, subset=args.subset)
    except it.IndexBuildError as e:
        print(f"ERROR: {e}", file=sys.stderr)
        return 1
    n = None if args.all else 10
    print(f"Rows            : A {c.rows[0]}  B {c.rows[1]}")
    print(f"Subdomains differ: {len(c.subdomain_rows_differ)}")
    for s, (x, y) in list(c.subdomain_rows_differ.items())[:n]:
        print(f"   {s}: A {x}  B {y}")
    for label, items in (("Pages only in A", c.only_in_a), ("Pages only in B", c.only_in_b), ("Pages with different text", c.changed)):
        print(f"{label}: {len(items)}")
        for sub, url in items[:n]:
            print(f"   [{sub}] {url}")
    print(f"Fixed queries   : {c.queries_run} run, {len(c.query_differences)} with a different top {args.top_k}")
    for d in c.query_differences[:n]:
        print(f"   {d['query']}\n      A {d['a']}\n      B {d['b']}")
    print("RESULT: identical" if c.identical else "RESULT: different")
    return 0 if c.identical else 1


if __name__ == "__main__":
    sys.exit(main())
