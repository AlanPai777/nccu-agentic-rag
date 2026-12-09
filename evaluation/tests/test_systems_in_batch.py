"""
Offline checks for step 4 of plan 13.22: the comparison systems in run_system.py, batch.py and the dashboard export.
No LLM, no network: the child process of batch.py is a fake runner, run_system.py is run in a subprocess whose system is replaced by a stub.
"""
import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

os.environ["LIVE_BROWSER"] = "off"
os.environ.setdefault("LANGFUSE_TRACING_ENABLED", "false")
import helpers
from helpers import write  # noqa: F401

import batch
import run_system
from baselines import FULL, SYSTEMS, runs_name, system_of_dir
from dashboard import export_scores

FULLNAMES = ("qa", "qb")


def tmpdir(test) -> Path:
    d = Path(tempfile.mkdtemp())
    test.addCleanup(shutil.rmtree, d, True)
    return d


def jwrite(path, obj):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False), encoding="utf-8")


def fake_root(test, names=FULLNAMES) -> Path:
    root = tmpdir(test)
    jwrite(root / "batch_questions.json", {"questions": [{"id": i + 1, "question": n, "short": n, "group": "Factual Questions"}
                                                           for i, n in enumerate(names)]})
    for n in names:
        jwrite(root / n / "gold.json", {"query_id": n, "query": "問" + n, "query_type": "knowledge", "keypoints": []})
    return root


def system_runner(calls, status="ok", fail_for=()):
    """Fake child process: like run_system.py it writes prediction.json into <question>/runs[_system]/<run-id>/."""
    def runner(cmd, timeout, log_path, env=None):
        gold = Path(cmd[2])
        run_id = cmd[cmd.index("--run-id") + 1]
        system = cmd[cmd.index("--system") + 1] if "--system" in cmd else FULL
        calls.append({"cmd": cmd, "system": system, "log": log_path.name})
        run_dir = gold.parent / runs_name(system) / run_id
        if system != FULL:
            (run_dir / "live_cache").mkdir(parents=True)          # the real child creates its folder first, for the live cache
        log_path.parent.mkdir(parents=True, exist_ok=True)
        log_path.write_text("log")
        if (gold.parent.name, system) in fail_for:
            return {"returncode": 1, "timed_out": False, "elapsed": 2.0, "tail": "boom"}
        jwrite(run_dir / "prediction.json", {"run_id": run_id, "status": status, "model": "m", "answer_body": "答", "live": False,
                                             **({} if system == FULL else {"system": system})})
        return {"returncode": 0, "timed_out": False, "elapsed": 1.5, "tail": "ok"}
    return runner


class NamesTest(unittest.TestCase):
    def test_runs_name_and_system_of_dir(self):
        self.assertEqual([runs_name(s) for s in SYSTEMS], ["runs", "runs_bm25_only", "runs_agent_tools"])
        self.assertEqual(system_of_dir("runs/run03"), "full")
        self.assertEqual(system_of_dir("runs_bm25_only/run01"), "bm25_only")
        self.assertEqual(system_of_dir("runs_agent_tools\\run01"), "agent_tools")
        self.assertEqual(system_of_dir("tests/pipeline_setup/x"), "")
        self.assertEqual(system_of_dir("runs_other/run01"), "")
        with self.assertRaises(ValueError):
            runs_name("nope")


class RunSystemTest(unittest.TestCase):
    def test_runs_dir_and_version_paths(self):
        self.assertEqual(run_system.runs_dir(Path("q")), Path("q/runs"))
        self.assertEqual(run_system.runs_dir(Path("q"), "agent_tools"), Path("q/runs_agent_tools"))
        self.assertEqual(run_system.system_paths(), ["rag", "agentic_rag.py", "server.py"])      # the full system's version is unchanged
        self.assertIn("evaluation/baselines", run_system.system_paths("bm25_only"))

    def _run_child(self, root, system, run_id=None):
        """Run run_system.main() in a subprocess whose system is a stub; print the LIVE_CACHE_DIR it saw."""
        code = (
            "import os, sys, json\n"
            f"sys.path.insert(0, {str(helpers.EVAL)!r})\n"
            "import run_system\n"
            "from langchain_core.messages import ToolMessage\n"
            "import importlib\n"
            "def fake(query, live=None):\n"
            "    print('CACHE=' + os.environ.get('LIVE_CACHE_DIR', ''))\n"
            "    return {'messages': [ToolMessage(content='get_page 取得 1 字，標題: t，subdomain: s\\n\\n全文：\\n甲', name='get_page_tool', tool_call_id='1')],\n"
            "            'answer': '答案', 'baseline': {'system': " + repr(system) + ", 'pages': []}}\n"
            + ("import agentic_rag\nagentic_rag.run = fake\n" if system == "full" else f"importlib.import_module('baselines.{system}').run = fake\n") +
            "sys.argv = ['run_system.py'] + json.loads(os.environ['ARGS'])\n"
            "run_system.main()\n")
        args = [str(root / "qa" / "gold.json"), "--system", system] + (["--run-id", run_id] if run_id else [])
        env = dict(os.environ, ARGS=json.dumps(args))
        env.pop("LIVE_CACHE_DIR", None)
        return subprocess.run([sys.executable, "-c", code], cwd=helpers.ROOT, env=env, capture_output=True, text=True, timeout=180)

    def test_baseline_run_goes_to_its_own_folder_with_its_own_cache(self):
        root = fake_root(self)
        r = self._run_child(root, "bm25_only")
        self.assertEqual(r.returncode, 0, r.stderr[-1500:])
        run_dir = root / "qa" / "runs_bm25_only" / "run01"
        pred = json.loads((run_dir / "prediction.json").read_text(encoding="utf-8"))
        self.assertEqual(pred["system"], "bm25_only")
        self.assertEqual(pred["trace"]["baseline"], {"system": "bm25_only", "pages": []})
        self.assertEqual(pred["answer_body"], "答案")
        self.assertEqual(pred["context"][0]["tool"], "get_page_tool")
        self.assertIn(f"CACHE={run_dir / 'live_cache'}", r.stdout)                  # the live cache lives inside the run folder
        self.assertFalse((root / "qa" / "runs").exists())                           # nothing leaks into the full system's folder
        # a second run gets the next number in the same system's folder; a taken run id is refused, not overwritten
        self.assertEqual(self._run_child(root, "bm25_only").returncode, 0)
        self.assertTrue((root / "qa" / "runs_bm25_only" / "run02" / "prediction.json").exists())
        again = self._run_child(root, "bm25_only", run_id="run01")
        self.assertNotEqual(again.returncode, 0)
        self.assertIn("run01", again.stderr)

    def test_the_full_system_also_gets_its_own_cache_in_each_run(self):
        root = fake_root(self)
        for run_id in ("run01", "run02"):
            r = self._run_child(root, "full")
            self.assertEqual(r.returncode, 0, r.stderr[-1500:])
            run_dir = root / "qa" / "runs" / run_id
            self.assertIn(f"CACHE={run_dir / 'live_cache'}", r.stdout)              # not the shared rag/live/_cache, and not the other run's
            self.assertNotIn("baseline", json.loads((run_dir / "prediction.json").read_text(encoding="utf-8"))["trace"])
        again = self._run_child(root, "full", run_id="run01")
        self.assertNotEqual(again.returncode, 0)                                    # a taken run id is refused, not overwritten
        self.assertIn("run01", again.stderr)

    def test_full_system_prediction_has_no_baseline_trace(self):
        # the full system is not run here (it would call the LLM); this only checks the code path that decides the extra field
        src = (helpers.EVAL / "run_system.py").read_text(encoding="utf-8")
        self.assertIn('if system != FULL:\n        prediction["trace"]["baseline"]', src)


class GitStateTest(unittest.TestCase):
    def test_baselines_folder_counts_only_when_a_baseline_is_in_the_batch(self):
        seen = []

        def fake_run(cmd, **kw):
            seen.append(cmd)
            return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")
        with mock.patch.object(batch.subprocess, "run", fake_run):
            batch.git_state()
            self.assertNotIn("evaluation/baselines", seen[1])
            seen.clear()
            batch.git_state(("bm25_only",))
            self.assertIn("evaluation/baselines", seen[1])


class BatchSystemsTest(unittest.TestCase):
    def setUp(self):
        self.root = fake_root(self)
        self.bd = self.root / "batches" / "batch07"
        self.said = []

    def run_it(self, runner, systems=("bm25_only", "agent_tools"), **kw):
        return batch.run_batch(self.bd, batch.load_questions(root=self.root), False, False, 600, runner=runner, root=self.root,
                               say=self.said.append, systems=list(systems), **kw)

    def test_each_system_runs_every_question_into_its_own_folder(self):
        calls = []
        m = self.run_it(system_runner(calls), references="batch06")
        self.assertEqual(m["systems"], ["bm25_only", "agent_tools"])
        self.assertEqual(m["references"], {"batch": "batch06"})
        self.assertEqual([(e["question"], e["system"], e["run_id"], e["status"]) for e in m["questions"]],
                         [("qa", "bm25_only", "run01", "ok"), ("qb", "bm25_only", "run01", "ok"),
                          ("qa", "agent_tools", "run01", "ok"), ("qb", "agent_tools", "run01", "ok")])
        self.assertTrue(all("--system" in c["cmd"] for c in calls))
        self.assertEqual(sorted(c["log"] for c in calls), ["Q01_agent_tools.log", "Q01_bm25_only.log", "Q02_agent_tools.log", "Q02_bm25_only.log"])
        for s in ("bm25_only", "agent_tools"):
            self.assertTrue((self.root / "qa" / f"runs_{s}" / "run01" / "prediction.json").exists())
        self.assertFalse((self.root / "qa" / "runs").exists())
        self.assertEqual(json.loads((self.bd / "manifest.json").read_text())["questions"], m["questions"])

    def test_the_full_system_keeps_the_old_manifest_shape(self):
        calls = []
        m = self.run_it(system_runner(calls), systems=("full",))
        self.assertNotIn("systems", m)
        self.assertNotIn("references", m)
        self.assertTrue(all("system" not in e for e in m["questions"]))
        self.assertTrue(all("--system" not in c["cmd"] for c in calls))
        self.assertEqual(sorted(c["log"] for c in calls), ["Q01.log", "Q02.log"])

    def test_resume_skips_done_and_refuses_other_systems(self):
        calls = []
        self.run_it(system_runner(calls))
        calls.clear()
        self.run_it(system_runner(calls))
        self.assertEqual(calls, [])                                                   # everything is done
        with self.assertRaises(SystemExit):
            self.run_it(system_runner(calls), systems=("bm25_only",))
        with self.assertRaises(ValueError):
            self.run_it(system_runner(calls), systems=("nope",))

    def test_a_failed_baseline_run_leaves_a_stub_in_the_existing_folder(self):
        calls = []
        m = self.run_it(system_runner(calls, fail_for={("qa", "agent_tools")}), systems=("agent_tools",))
        e = m["questions"][0]
        self.assertEqual((e["system"], e["status"]), ("agent_tools", "error"))
        stub = json.loads((self.root / "qa" / "runs_agent_tools" / "run01" / "prediction.json").read_text(encoding="utf-8"))
        self.assertEqual((stub["status"], stub["system"]), ("error", "agent_tools"))
        self.assertTrue((self.root / "qa" / "runs_agent_tools" / "run01" / "live_cache").is_dir())     # the folder was already there; that is fine
        with self.assertRaises(FileExistsError):                                                        # but an existing prediction is never overwritten
            batch.write_failure_stub(self.root / "qa" / "runs_agent_tools" / "run01", {"id": 1, "question": "qa"}, "error",
                                     {"elapsed": 1, "returncode": 1, "tail": ""}, "l", "v", False, False, 1, "agent_tools")

    def test_quota_stops_every_system(self):
        calls = []

        def quota(cmd, timeout, log_path, env=None):
            calls.append(cmd)
            log_path.parent.mkdir(parents=True, exist_ok=True)
            log_path.write_text("402 Payment Required")
            return {"returncode": 1, "timed_out": False, "elapsed": 1.0, "tail": "402 Payment Required"}
        m = self.run_it(quota)
        self.assertEqual(len(calls), 1)
        self.assertEqual(m["questions"][0]["status"], "quota")

    def test_status_summary_and_report_name_the_system(self):
        calls = []
        self.run_it(system_runner(calls), references="batch06")
        said = []
        self.assertEqual(batch.cmd_status("batch07", root=self.root, batches=self.root / "batches", say=said.append), 0)
        self.assertEqual(len(said), 4)
        self.assertTrue(said[0].endswith("（bm25_only）") or "（bm25_only）" in said[0])
        self.assertIn("（agent_tools）", said[2])
        m = json.loads((self.bd / "manifest.json").read_text())
        rows = batch.score_offline({"questions": [dict(e, status="error") for e in m["questions"]]}, root=self.root)   # error rows are not scored
        self.assertEqual([r["system"] for r in rows], ["bm25_only", "bm25_only", "agent_tools", "agent_tools"])
        text = batch.write_summary(self.bd, m, rows).read_text(encoding="utf-8")
        self.assertIn("bm25_only/run01", text)


class ExportTest(unittest.TestCase):
    """Export with references: the B3 runs stay where they are (another batch's list), the baselines come from the manifest."""

    def setUp(self):
        self.root = fake_root(self)
        self.batches = self.root / "batches"
        # an earlier batch (like batch06): the full system's runs, already exported by hand-made files
        for n in FULLNAMES:
            jwrite(self.root / n / "runs" / "run01" / "prediction.json", {"run_id": "run01", "status": "error", "live": True, "model": "m"})
        self.ref_cases = {"note": "ref", "cases": [{"id": i + 1, "question": n, "short": n, "group": "Factual Questions", "dir": "runs/run01"}
                                                   for i, n in enumerate(FULLNAMES)]}
        jwrite(self.batches / "batch06" / "cases_all.json", self.ref_cases)
        jwrite(self.batches / "batch06" / "manifest.json", {"batch_id": "batch06", "questions": []})
        self.bd = self.batches / "batch07"
        batch.run_batch(self.bd, batch.load_questions(root=self.root), False, False, 600, runner=system_runner([], status="error"),
                        root=self.root, say=lambda *_: None, systems=["bm25_only", "agent_tools"], references="batch06")

    def digest(self, d):
        return {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(d.iterdir()) if p.is_file()}

    def test_export_has_three_systems_per_question_and_leaves_the_reference_alone(self):
        before = self.digest(self.batches / "batch06")
        self.assertEqual(batch.cmd_export("batch07", root=self.root, batches=self.batches, say=lambda *_: None), 0)
        self.assertEqual(self.digest(self.batches / "batch06"), before)                  # batch06 is not modified
        rows = [json.loads(x) for x in (self.bd / "dashboard_all.jsonl").read_text(encoding="utf-8").splitlines()]
        self.assertEqual([(r["question"], r.get("system", "full"), r["source"]) for r in rows],
                         [("qa", "full", "real"), ("qb", "full", "real"),
                          ("qa", "bm25_only", "real"), ("qb", "bm25_only", "real"),
                          ("qa", "agent_tools", "real"), ("qb", "agent_tools", "real")])
        self.assertTrue(all("system" not in r for r in rows[:2]))                        # the full system's rows have no system field
        self.assertTrue(all("system" in r for r in rows[2:]))
        cases = json.loads((self.bd / "cases_all.json").read_text(encoding="utf-8"))["cases"]
        self.assertEqual([c.get("from_batch") for c in cases], ["batch06", "batch06", None, None, None, None])
        self.assertEqual([c["dir"] for c in cases][2:], ["runs_bm25_only/run01", "runs_bm25_only/run01", "runs_agent_tools/run01", "runs_agent_tools/run01"])
        # the batch's own dashboard.jsonl holds only what this batch ran
        own = [json.loads(x) for x in (self.bd / "dashboard.jsonl").read_text(encoding="utf-8").splitlines()]
        self.assertEqual({r["system"] for r in own}, {"bm25_only", "agent_tools"})
        report = (self.bd / "report.md").read_text(encoding="utf-8")
        self.assertIn("（bm25_only）", report)
        self.assertIn("| 系統 |", report)

    def test_export_row_checks(self):
        entry = {"id": 1, "question": "qa", "short": "s", "group": "g", "dir": "runs_bm25_only/run01"}
        with self.assertRaises(ValueError):                                              # dir says bm25_only, case says full
            export_scores.build_row(entry, self.root)
        row = export_scores.build_row({**entry, "system": "bm25_only"}, self.root)
        self.assertEqual(row["system"], "bm25_only")
        full = export_scores.build_row({"id": 1, "question": "qa", "short": "s", "group": "g", "dir": "runs/run01", "system": "full"}, self.root)
        self.assertNotIn("system", full)
        # the same question twice is fine when the systems differ, not otherwise
        spec = tmpdir(self) / "c.json"
        jwrite(spec, {"cases": [{**entry, "system": "bm25_only"}, {"id": 1, "question": "qa", "short": "s", "group": "g", "dir": "runs/run01"}]})
        self.assertEqual(len(export_scores.export(spec, spec.with_name("o.jsonl"), self.root)), 2)
        jwrite(spec, {"cases": [{**entry, "system": "bm25_only"}, {**entry, "system": "bm25_only"}]})
        with self.assertRaises(ValueError):
            export_scores.export(spec, spec.with_name("o.jsonl"), self.root)

    def test_summary_table_without_baselines_has_no_system_column(self):
        jwrite(self.batches / "batch09" / "cases_all.json", self.ref_cases)
        text = "\n".join(batch.summary_table(self.batches / "batch09", {"batch_id": "batch09", "questions": []}, self.root))
        self.assertNotIn("系統", text)


class RerunSystemsTest(unittest.TestCase):
    def setUp(self):
        self.root = fake_root(self)
        self.batches = self.root / "batches"
        self.bd = self.batches / "batch07"
        jwrite(self.batches / "batch06" / "cases_all.json", {"note": "ref", "cases": []})
        batch.run_batch(self.bd, batch.load_questions(root=self.root), False, False, 600, runner=system_runner([]), root=self.root,
                        say=lambda *_: None, systems=["bm25_only", "agent_tools"], references="batch06")
        p = mock.patch.object(batch, "preflight", lambda qs, live, root=None, env=None, systems=None: ([], []))
        p.start()
        self.addCleanup(p.stop)

    def args(self, **kw):
        base = dict(batch="batch07", only="1", reason="again", timeout=600, label="", run=True, systems=None)
        return argparse.Namespace(**{**base, **kw})

    def go(self, **kw):
        calls, said, scored = [], [], []
        rc = batch.cmd_rerun(self.args(**kw), batches=self.batches, root=self.root, runner=system_runner(calls),
                             scorer=lambda m, root=None, say=None: scored.append([(e["question"], e.get("system")) for e in m["questions"]]),
                             say=said.append)
        return rc, calls, said, scored

    def test_several_systems_need_an_explicit_choice(self):
        rc, calls, said, _ = self.go()
        self.assertEqual((rc, calls), (2, []))
        self.assertTrue(any("--systems" in x for x in said))
        rc, calls, said, _ = self.go(systems="full")
        self.assertEqual((rc, calls), (2, []))                                            # not a system of this batch

    def test_rerun_one_system_adds_a_run_only_there(self):
        rc, calls, _, scored = self.go(systems="agent_tools")
        self.assertEqual(rc, 0)
        self.assertEqual([(c["system"], c["cmd"][c["cmd"].index("--run-id") + 1]) for c in calls], [("agent_tools", "run02")])
        self.assertTrue((self.root / "qa" / "runs_agent_tools" / "run02" / "prediction.json").exists())
        self.assertFalse((self.root / "qa" / "runs_bm25_only" / "run02").exists())
        m = json.loads((self.bd / "manifest.json").read_text())
        by = {(e["question"], e["system"]): e for e in m["questions"]}
        self.assertEqual(by[("qa", "agent_tools")]["run_id"], "run02")
        self.assertEqual(by[("qa", "agent_tools")]["attempts"][0]["run_id"], "run01")
        self.assertEqual(by[("qa", "bm25_only")]["run_id"], "run01")                      # the other system is untouched
        self.assertEqual(m["reruns"][0]["questions"], ["Q1（agent_tools）"])
        self.assertEqual(scored, [[("qa", "agent_tools")]])
        self.assertFalse((self.bd / "cases_all.json").exists())                           # rebuilt at export, not edited here


# 前三批（batch06～08）用的 gold 與登記表在這個版本。之後 gold 改版（加聯絡人配對 keypoint 等），舊批次不再用新版重新匯出，
# 比對時從 git 取當時的檔案，只檢查匯出程式本身有沒有改變舊批次的結果。
OLD_GOLD_COMMIT = "54c6b98"


def at_commit(rel: str) -> bytes | None:
    r = subprocess.run(["git", "show", f"{OLD_GOLD_COMMIT}:evaluation/{rel}"], cwd=helpers.EVAL.parent, capture_output=True)
    return r.stdout if r.returncode == 0 else None


def without_accepted_forms(jsonl: bytes) -> list[dict]:
    """拿掉畫面上「哪些寫法算對」的清單：它照現在的規則列（2026-11-30 起不列只在舊快照的人），分數與判定不受它影響。"""
    rows = [json.loads(x) for x in jsonl.decode("utf-8").splitlines()]
    for row in rows:
        gt = row.get("ground_truth") or {}
        for k in gt.get("keypoints") or []:
            k.pop("alternatives", None)
        for seg in gt.get("answer") or []:
            seg.pop("forms", None)
    return rows


class RealDataTest(unittest.TestCase):
    def test_full_system_rows_of_batch06_are_unchanged(self):
        src = helpers.EVAL / "batches" / "batch06"
        if not (src / "cases_all.json").exists() or not (src / "dashboard_all.jsonl").exists():
            self.skipTest("batch06 is not in this checkout")
        old_registry = at_commit("registry/registry.json")
        if old_registry is None:
            self.skipTest(f"commit {OLD_GOLD_COMMIT} is not in this checkout")
        root = tmpdir(self)
        spec = json.loads((src / "cases_all.json").read_text(encoding="utf-8"))
        for case in spec["cases"]:
            question = root / case["question"]
            shutil.copytree(helpers.EVAL / case["question"] / case["dir"], question / case["dir"],
                            ignore=shutil.ignore_patterns("live_cache"))
            (question / "gold.json").write_bytes(at_commit(f"{case['question']}/gold.json"))
        (root / "registry.json").write_bytes(old_registry)
        out = root / "again.jsonl"
        with mock.patch.object(export_scores.registry_lib, "REGISTRY_JSON", root / "registry.json"):
            export_scores.export(src / "cases_all.json", out, root)
        self.assertEqual(without_accepted_forms(out.read_bytes()), without_accepted_forms((src / "dashboard_all.jsonl").read_bytes()))


if __name__ == "__main__":
    unittest.main()
