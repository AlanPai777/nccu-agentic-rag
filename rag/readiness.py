"""
rag/readiness.py
Whether the service can answer questions: the checks behind `GET /ready` in server.py.

It looks only at files on this machine (the page index and the corpus), so asking it often costs nothing and sends no request anywhere. It does not
test the model server: the hosted service would then be called every time a container health check runs, and starting the model is compose's job.
"""

from __future__ import annotations

import sqlite3
import sys
from dataclasses import dataclass
from pathlib import Path

from rag.index_tools import SCHEMA_VERSION
from rag.settings import NO_KEY_PLACEHOLDER, ROOT, SettingsError, fts_db_path, llm_protocol, ollama_settings, openai_settings

OUTPUT_DIR = ROOT / "output"
HOSTED_OLLAMA = "https://ollama.com"
BUILD_HINT = "python scripts/build_index.py --output <path>, then point NCCU_FTS_DB at it"


@dataclass
class Check:
    name: str
    ok: bool
    detail: str
    fix: str = ""


def _index_checks(db: Path) -> tuple[list[Check], list[str], dict]:
    checks: list[Check] = []
    warnings: list[str] = []
    info: dict = {"index_path": str(db)}
    if not db.exists():
        return [Check("index_file", False, f"{db} does not exist", BUILD_HINT)], warnings, info
    checks.append(Check("index_file", True, str(db)))
    try:
        conn = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    except sqlite3.Error as e:
        return checks + [Check("index_open", False, f"cannot be opened: {e}", BUILD_HINT)], warnings, info
    try:
        tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        missing = {"chunks_meta", "chunks_fts"} - tables
        if missing:
            return checks + [Check("index_tables", False, f"missing table(s): {', '.join(sorted(missing))}", BUILD_HINT)], warnings, info
        if conn.execute("SELECT 1 FROM chunks_meta LIMIT 1").fetchone() is None:
            return checks + [Check("index_rows", False, "the index has no rows", BUILD_HINT)], warnings, info
        checks.append(Check("index_open", True, "opens read-only, tables present, not empty"))

        version = conn.execute("PRAGMA user_version").fetchone()[0]
        info["index_schema_version"] = version
        if version == 0:
            warnings.append("The index has no version number (built before scripts/build_index.py). It works, a rebuilt one carries a version and a manifest.")
            checks.append(Check("index_version", True, "no version number (legacy index)"))
        elif version == SCHEMA_VERSION:
            checks.append(Check("index_version", True, f"version {version}"))
        else:
            checks.append(Check("index_version", False, f"version {version}, this program reads version {SCHEMA_VERSION}", BUILD_HINT))

        build = dict(conn.execute("SELECT key, value FROM build_info")) if "build_info" in tables else {}
        if build.get("records"):
            info["index_records"] = int(build["records"])
        if build.get("built_at"):
            info["index_built_at"] = build["built_at"]
        if build.get("sample") == "true":
            checks.append(Check("index_not_sample", False, "the index is a small sample (built with --limit or --subdomain)", BUILD_HINT))
        else:
            checks.append(Check("index_not_sample", True, "not a sample"))
    except sqlite3.Error as e:
        checks.append(Check("index_open", False, f"cannot be read: {e}", BUILD_HINT))
    finally:
        conn.close()
    return checks, warnings, info


def _corpus_checks(output_dir: Path) -> list[Check]:
    fix = "Run rag/preprocess_all.py, or mount the output folder (see docs/setup.md)"
    texts = next(iter(output_dir.glob("*/extracted_texts.jsonl")), None) if output_dir.is_dir() else None
    contacts = output_dir / "office_contacts_index.jsonl"
    return [
        Check("corpus_pages", texts is not None, "found" if texts else f"no <subdomain>/extracted_texts.jsonl under {output_dir}", "" if texts else fix),
        Check("corpus_contacts", contacts.exists(), "found" if contacts.exists() else f"{contacts} is missing", "" if contacts.exists() else fix),
    ]


def endpoint_kind(host: str) -> str:
    """What kind of model server this is, without naming it: `hosted` for the Ollama service, `custom` for anything else."""
    return "hosted" if host.rstrip("/") == HOSTED_OLLAMA else "custom"


def public_view(rep: dict) -> dict:
    """The part of a report that may leave the machine over HTTP (`GET /ready`): ready or not, the name and result of each check, the warnings, and a few
    harmless facts. No host name, no path (a check's `detail` carries one even when it passes), no fix text, no key flag. The full report stays
    in `make ready` and in the container log."""
    keep = ("llm_protocol", "index_records", "index_schema_version", "model", "model_endpoint", "live_available")
    return {
        "ready": rep["ready"],
        "checks": [{"name": c["name"], "ok": c["ok"]} for c in rep.get("checks", [])],
        "warnings": list(rep.get("warnings", [])),
        "info": {k: rep.get("info", {})[k] for k in keep if k in rep.get("info", {})},
    }


def _model_info() -> tuple[dict, list[Check]]:
    """Which model server the program will use, for the report. A setting that cannot be used is a failed check (not a traceback), so the container
    log says what to change. Whether a key is set is reported, never the key."""
    try:
        protocol = llm_protocol()
        if protocol == "openai":
            s = openai_settings()
            # An OpenAI compatible server is never "hosted" in the sense of endpoint_kind (that names the Ollama service)
            return {"llm_protocol": protocol, "model_host": s.base_url, "model_endpoint": "custom", "model": s.model,
                    "model_api_key": "set" if s.api_key != NO_KEY_PLACEHOLDER else "not set"}, []
        o = ollama_settings()
        return {"llm_protocol": protocol, "model_host": o.host, "model_endpoint": endpoint_kind(o.host), "model": o.model,
                "model_api_key": "set" if o.api_key else "not set"}, []
    except SettingsError as e:
        return {"model_api_key": "not set"}, [Check("model_settings", False, str(e), "Fix LLM_PROTOCOL, OPENAI_BASE_URL, OPENAI_MODEL or LLM_EXTRA in .env (see .env.example)")]


def report(db: Path | None = None, output_dir: Path | None = None, extra_info: dict | None = None) -> dict:
    """{"ready": bool, "checks": [...], "warnings": [...], "info": {...}}. Ready means every check passed. The model server's name is reported,
    its key never is."""
    idx_checks, warnings, info = _index_checks(Path(db) if db else fts_db_path())
    checks = idx_checks + _corpus_checks(Path(output_dir) if output_dir else OUTPUT_DIR)
    model_info, model_checks = _model_info()
    checks += model_checks
    info.update({**model_info, **(extra_info or {})})
    return {
        "ready": all(c.ok for c in checks),
        "checks": [{"name": c.name, "ok": c.ok, "detail": c.detail, **({"fix": c.fix} if c.fix else {})} for c in checks],
        "warnings": warnings,
        "info": info,
    }


def main() -> int:
    """Print what the report finds. Exit code 0 when ready, 1 when not. Used by docker/entrypoint.sh and `python -m rag.readiness`."""
    rep = report()
    for c in rep["checks"]:
        if not c["ok"]:
            print(f"NOT READY: {c['name']}: {c['detail']}" + (f"\n  fix: {c['fix']}" if c.get("fix") else ""), file=sys.stderr)
    for w in rep["warnings"]:
        print(f"warning: {w}", file=sys.stderr)
    if rep["ready"]:
        print(f"ready: index {rep['info'].get('index_path')}", file=sys.stderr)
    return 0 if rep["ready"] else 1


if __name__ == "__main__":
    sys.exit(main())
