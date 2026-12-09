"""
rag/index_tools.py
Build the page index (the SQLite full-text index that search_texts and the domain router read) from `output/`, and compare two of them.

Building reuses `KeywordStore.build_index`, so the content is made by the same code, the same jieba segmentation and the same custom dictionary as before.
What this module adds is the part around it: the file is written under a temporary name and renamed when it is complete, an existing index is never
overwritten, and a manifest next to the index records what it was built from.

Command line entry points: scripts/build_index.py and scripts/compare_index.py.
"""

from __future__ import annotations

import hashlib
import json
import os
import sqlite3
import subprocess
import tempfile
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

import jieba

from rag import keyword_store
from rag.keyword_store import KeywordStore
from rag.settings import ROOT

# Bump when the tables or the meaning of a column change. Stored in the database (PRAGMA user_version) and in the manifest.
SCHEMA_VERSION = 1

OUTPUT_DIR = ROOT / "output"
INPUT_NAMES = ("extracted_texts.jsonl", "extracted_supplementary.jsonl")
QUERIES_FILE = ROOT / "rag" / "index_check_queries.txt"


class IndexBuildError(Exception):
    """The build cannot go ahead or the result failed a check. The message says what to do."""


def manifest_path(db: Path) -> Path:
    return db.with_name(db.name + ".manifest.json")


def find_inputs(output_dir: Path = OUTPUT_DIR, subdomains: list[str] | None = None) -> list[Path]:
    """Every extracted_texts.jsonl and extracted_supplementary.jsonl under output/<subdomain>/, in a fixed order."""
    wanted = set(subdomains) if subdomains else None
    found = []
    for name in INPUT_NAMES:
        for path in sorted(output_dir.glob(f"*/{name}")):
            if wanted is None or path.parent.name in wanted:
                found.append(path)
    return found


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def _git_commit() -> str | None:
    try:
        out = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True, timeout=10)
        return out.stdout.strip() or None
    except Exception:
        return None


def _limited_copy(paths: list[Path], limit: int, into: Path) -> list[Path]:
    """The first `limit` lines of each input, written under the same <subdomain>/<name> layout, because the subdomain of a record is read from its folder."""
    copies = []
    for src in paths:
        dst = into / src.parent.name / src.name
        dst.parent.mkdir(parents=True, exist_ok=True)
        with open(src, encoding="utf-8") as fin, open(dst, "w", encoding="utf-8") as fout:
            for i, line in enumerate(fin):
                if i >= limit:
                    break
                fout.write(line)
        copies.append(dst)
    return copies


@dataclass
class BuildResult:
    target: Path
    manifest: Path
    records: int
    seconds: float
    size_bytes: int
    sample: bool
    inputs: list[dict] = field(default_factory=list)


def build_index(target: Path, inputs: list[Path], *, limit: int | None = None, sample: bool = False, log=print) -> BuildResult:
    """Build the index at `target` from the given input files.

    Refuses when `target` exists. Writes `<target>.building` first and renames it, so a failed build leaves no index behind.
    `limit` keeps the first N lines of each input (a small sample for tests). A sample is marked as such in the manifest.
    """
    target = Path(target)
    if target.exists():
        raise IndexBuildError(f"{target} already exists and is not overwritten. Build to another file with --output, or move this one away first.")
    if not inputs:
        raise IndexBuildError("No input files found. Run rag/preprocess_all.py first, or check the output folder.")
    target.parent.mkdir(parents=True, exist_ok=True)
    building = target.with_name(target.name + ".building")
    building_manifest = manifest_path(building)
    for stale in (building, building_manifest):
        if stale.exists():
            stale.unlink()

    started = time.time()
    log(f"Hashing {len(inputs)} input file(s)...")
    described = [{"path": str(p.relative_to(ROOT)) if p.is_relative_to(ROOT) else str(p),
                  "bytes": p.stat().st_size, "sha256": _sha256(p)} for p in inputs]
    is_sample = sample or limit is not None

    try:
        with tempfile.TemporaryDirectory() as tmp:
            sources = _limited_copy(inputs, limit, Path(tmp)) if limit is not None else inputs
            log(f"Building {building} ...")
            indexed = KeywordStore(db_path=building).build_index(sources, force=True)

        conn = sqlite3.connect(building)
        try:
            meta = conn.execute("SELECT COUNT(*) FROM chunks_meta").fetchone()[0]
            fts = conn.execute("SELECT COUNT(*) FROM chunks_fts").fetchone()[0]
            if not (meta == fts == indexed):
                raise IndexBuildError(f"Row counts disagree: returned {indexed}, chunks_meta {meta}, chunks_fts {fts}. The index was not kept.")
            if indexed == 0:
                raise IndexBuildError("No record was indexed. The index was not kept.")
            conn.execute("CREATE TABLE build_info (key TEXT PRIMARY KEY, value TEXT)")
            conn.executemany("INSERT INTO build_info VALUES (?, ?)", [
                ("schema_version", str(SCHEMA_VERSION)), ("records", str(indexed)), ("sample", str(is_sample).lower()),
                ("built_at", datetime.now(timezone.utc).isoformat(timespec="seconds"))])
            conn.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
            conn.commit()
        finally:
            conn.close()

        seconds = round(time.time() - started, 1)
        userdict = keyword_store._USERDICT_PATH
        manifest = {
            "schema_version": SCHEMA_VERSION, "sample": is_sample, "limit_per_file": limit, "records": indexed,
            "built_at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "build_seconds": seconds,
            "jieba_version": jieba.__version__,
            "jieba_userdict_sha256": _sha256(userdict) if userdict.exists() else None,
            "git_commit": _git_commit(), "inputs": described,
        }
        building_manifest.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(building_manifest, manifest_path(target))
        os.replace(building, target)
    except BaseException:
        for leftover in (building, building_manifest):
            if leftover.exists():
                leftover.unlink()
        raise

    return BuildResult(target, manifest_path(target), indexed, seconds, target.stat().st_size, is_sample, described)


def read_manifest(db: Path) -> dict | None:
    p = manifest_path(Path(db))
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None


# ── comparing two indexes ────────────────────────────────────────────────────

def _open_ro(db: Path) -> sqlite3.Connection:
    if not Path(db).exists():
        raise IndexBuildError(f"{db} does not exist.")
    return sqlite3.connect(f"file:{db}?mode=ro", uri=True)


def _page_digests(db: Path) -> tuple[int, dict[str, int], dict[tuple[str, str], list[str]]]:
    """(total rows, rows per subdomain, {(subdomain, url): sorted digests of each row's text_clean}). A page can have more than one row, because
    the same address may come from extracted_texts and from extracted_supplementary. Reads the database only."""
    conn = _open_ro(db)
    try:
        per_sub: dict[str, int] = {}
        pages: dict[tuple[str, str], list[str]] = {}
        total = 0
        for sub, url, text in conn.execute("SELECT subdomain, url, text_clean FROM chunks_meta ORDER BY rowid"):
            total += 1
            per_sub[sub] = per_sub.get(sub, 0) + 1
            pages.setdefault((sub, url), []).append(hashlib.sha1((text or "").encode("utf-8")).hexdigest())
    finally:
        conn.close()
    return total, per_sub, {k: sorted(v) for k, v in pages.items()}


def _contained(small: list[str], big: list[str]) -> bool:
    """Every digest of `small` is in `big`, as many times as it occurs there."""
    left = list(big)
    for d in small:
        if d not in left:
            return False
        left.remove(d)
    return True


def load_queries(path: Path = QUERIES_FILE) -> list[str]:
    if not Path(path).exists():
        return []
    return [ln.strip() for ln in Path(path).read_text(encoding="utf-8").splitlines() if ln.strip() and not ln.startswith("#")]


@dataclass
class Comparison:
    rows: tuple[int, int]
    subdomain_rows_differ: dict[str, tuple[int, int]]
    only_in_a: list[tuple[str, str]]
    only_in_b: list[tuple[str, str]]
    changed: list[tuple[str, str]]
    query_differences: list[dict]
    queries_run: int
    subset: bool

    @property
    def identical(self) -> bool:
        return not (self.subdomain_rows_differ or self.only_in_a or self.only_in_b or self.changed or self.query_differences) and (self.subset or self.rows[0] == self.rows[1])


def compare_indexes(a: Path, b: Path, *, queries: list[str] | None = None, top_k: int = 5, subset: bool = False) -> Comparison:
    """Compare A with B. With `subset`, A is taken to be a sample of B: every row of A must be among B's rows, and what B has beyond them is not a difference.
    A difference is a fact to look at, it is not necessarily a fault: the two may have been built from different inputs."""
    rows_a, sub_a, pages_a = _page_digests(a)
    rows_b, sub_b, pages_b = _page_digests(b)
    sub_diff = {} if subset else {s: (sub_a.get(s, 0), sub_b.get(s, 0)) for s in sorted(set(sub_a) | set(sub_b)) if sub_a.get(s, 0) != sub_b.get(s, 0)}
    only_a = sorted(k for k in pages_a if k not in pages_b)
    only_b = [] if subset else sorted(k for k in pages_b if k not in pages_a)
    same = _contained if subset else (lambda x, y: x == y)
    changed = sorted(k for k in pages_a if k in pages_b and not same(pages_a[k], pages_b[k]))

    q_diff: list[dict] = []
    ran = 0
    if queries and not subset:
        sa, sb = KeywordStore(db_path=a), KeywordStore(db_path=b)
        for q in queries:
            ran += 1
            ua = [r["url"] for r in sa.search(q, top_k=top_k)]
            ub = [r["url"] for r in sb.search(q, top_k=top_k)]
            if ua != ub:
                q_diff.append({"query": q, "a": ua, "b": ub})
    return Comparison((rows_a, rows_b), sub_diff, only_a, only_b, changed, q_diff, ran, subset)
