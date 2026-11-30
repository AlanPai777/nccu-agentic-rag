#!/usr/bin/env python3
"""
evaluation/batch.py

真實批次：一次依序跑 11 題（階段 A），離線計分並出總表，之後匯出儀表板的 .jsonl 與跨題報告。
設計與所有決定：plan/phase_k_evaluation_design.md 13.18。子代理回推與 Keypoint 判斷（階段 B）**不在這裡**，
由 run-eval-question skill 的批次模式一題一題做。

子命令（在專案根目錄）：
  python evaluation/batch.py plan   [--only 1,2]                       預檢並印出這批會做什麼（離線，不送任何請求）
  python evaluation/batch.py run    [--run] [--resume batchNN] ...      跑階段 A；沒有 --run 只是預演（同 plan）
  python evaluation/batch.py run --systems bm25_only,agent_tools --references batch06 [--run]
                                                                       對照組 B1、B2（計畫 13.22）：每題各跑一次，結果放 runs_bm25_only/、runs_agent_tools/；
                                                                       B3（現有系統）不重跑，匯出時從 batch06 的 cases_all.json 引用它的 run
  python evaluation/batch.py rerun  batchNN --only 7,8 --reason "…" [--systems agent_tools] [--run]   把這批裡某幾題再跑一次（新的 run，舊的保留）；沒有 --run 只是預演
  python evaluation/batch.py status batchNN                             每題做到哪一步（只看檔案，離線）
  python evaluation/batch.py export batchNN                             dashboard.jsonl 與 report.md（離線；run 算分時的 gold 和現在不同就停下，--allow-gold-mismatch 放行）

安全規則（寫死在程式裡，不靠記得）：
  * run 沒有 --run 一律是預演。--run 會呼叫 ollama，而且預設 live 開、會對 nccu.edu.tw 送請求，
    所以只有使用者這一輪明說「跑」才能加 --run。
  * 每題一個子程序，各自有逾時上限（預設 600 秒，到了連同 Chromium 子程序一起殺掉）。逾時、出錯都記成那題的結果，
    不自動重跑；碰到 402（ollama 額度用完）立刻整批停下，已存的題目保留，--resume 接著跑。
  * rerun 同樣沒有 --run 一律是預演；沿用這批 manifest 的 live 與 Chromium 設定（不能在重跑時改）；一定要寫 --reason（記進 manifest 與報告）。
    它只做階段 A 與帳務（新 run、manifest 的 attempts／reruns、cases_all.json、離線計分與 prepare）；回推與判斷另外做。
  * 這支程式不呼叫 Claude、不開子代理。
輸出：evaluation/batches/batchNN/{manifest.json, summary.md, logs/Qxx.log, dashboard.jsonl, report.md}；
  各題的 runs/runNN/ 在題目資料夾裡（和單題跑法相同）。
"""
import argparse
import datetime as dt
import json
import os
import re
import signal
import subprocess
import sys
import tempfile
from pathlib import Path

EVAL = Path(__file__).resolve().parent
ROOT = EVAL.parent
BATCHES = EVAL / "batches"
QUESTIONS_FILE = EVAL / "batch_questions.json"
DEFAULT_TIMEOUT = 600
_BATCH_RE = re.compile(r"^batch(\d+)$")
_QUOTA_RE = re.compile(r"\b402\b|Payment Required", re.I)
_MARKER_RE = re.compile(r"\[live:src ([^\]]*?) url=([^\]]+)\]")
_KV_RE = re.compile(r"(\w+)=(\S*)")

if str(EVAL) not in sys.path:
    sys.path.insert(0, str(EVAL))
from baselines import BASELINES, FULL, check_system, runs_name  # noqa: E402  (names only)


def esys(e: dict) -> str:
    """manifest／cases 的一筆屬於哪個系統；沒有 system 欄位 = full（現有的系統，也是 batch06 以前所有資料的樣子）。"""
    return e.get("system") or FULL


def ekey(e: dict) -> tuple[str, str]:
    return (e["question"], esys(e))


def manifest_systems(manifest: dict) -> list[str]:
    return list(manifest.get("systems") or [FULL])


def _sysfield(system: str) -> dict:
    """只有對照組才寫 system 欄位，full 的紀錄維持原本的樣子。"""
    return {} if system == FULL else {"system": system}


def _tag(system: str) -> str:
    return "" if system == FULL else f"（{system}）"


def _log_name(q: dict, system: str, suffix: str = "") -> str:
    return f"Q{q['id']:02d}{'' if system == FULL else '_' + system}{suffix}.log"


def _ordered(entries: dict, systems: list[str], root: Path) -> list[dict]:
    qs = load_questions(root=root)
    return [entries[(x["question"], sy)] for sy in systems for x in qs if (x["question"], sy) in entries]


# ---------- 小工具 ----------
def _read(p: Path):
    try:
        return json.loads(Path(p).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _write(p: Path, obj) -> None:
    """先寫暫存檔再換名，程式中途被殺也不會留下寫一半的 manifest。"""
    p = Path(p)
    p.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=p.parent, prefix=p.name + ".")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(json.dumps(obj, ensure_ascii=False, indent=2) + "\n")
    os.replace(tmp, p)


def _now() -> str:
    return dt.datetime.now().astimezone().isoformat(timespec="seconds")


def load_questions(only: set[int] | None = None, root: Path = EVAL) -> list[dict]:
    qs = _read(root / "batch_questions.json")["questions"]
    if only:
        unknown = only - {q["id"] for q in qs}
        if unknown:
            raise SystemExit(f"沒有這些題號：{sorted(unknown)}")
        qs = [q for q in qs if q["id"] in only]
    return qs


def new_batch_id(batches_dir: Path) -> str:
    nums = [int(m.group(1)) for p in batches_dir.glob("batch*") if p.is_dir() and (m := _BATCH_RE.match(p.name))] if batches_dir.exists() else []
    return f"batch{max(nums, default=0) + 1:02d}"


def git_state(systems=(FULL,)) -> dict:
    """系統版本與評測資料夾是否有未提交的修改（有就寫進 manifest 並警告）。跑對照組時，它們的程式（evaluation/baselines）也算系統。"""
    paths = ["rag", "agentic_rag.py", "server.py"] + (["evaluation/baselines"] if any(x != FULL for x in systems) else [])
    try:
        rev = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=ROOT, capture_output=True, text=True, timeout=10).stdout.strip()
        dirty_sys = subprocess.run(["git", "status", "--porcelain", "--", *paths],
                                   cwd=ROOT, capture_output=True, text=True, timeout=10).stdout.strip()
        dirty_eval = subprocess.run(["git", "status", "--porcelain", "--", "evaluation"],
                                    cwd=ROOT, capture_output=True, text=True, timeout=10).stdout.strip()
        return {"commit": rev, "system_uncommitted": bool(dirty_sys), "evaluation_uncommitted": bool(dirty_eval)}
    except Exception:
        return {"commit": "unknown", "system_uncommitted": None, "evaluation_uncommitted": None}


# ---------- 預檢（離線） ----------
def preflight(questions: list[dict], live: bool, root: Path = EVAL, env: dict | None = None, systems=(FULL,)) -> tuple[list[str], list[str]]:
    """回傳 (errors, warnings)。errors 非空就不該開跑。完全離線：不呼叫 LLM、不上網，也不探測 ollama。"""
    env = os.environ if env is None else env
    errors, warnings = [], []
    import gold_check
    for q in questions:
        gp = root / q["question"] / "gold.json"
        if not gp.exists():
            errors.append(f"Q{q['id']} {q['question']}：找不到 gold.json")
            continue
        problems = gold_check.validate_gold(gp)
        if problems:
            errors.append(f"Q{q['id']} {q['question']}：gold 檢查不過（{problems[0]}…共 {len(problems)} 項）")
    if live:
        raw = env.get("LIVE_FETCH", "").strip().lower()
        if raw not in ("", "on"):
            errors.append(f"LIVE_FETCH={env.get('LIVE_FETCH')!r} 是總開關（off 或無法辨識），系統不會查現場；清空或設成 on")
    g = git_state(systems)
    if g["system_uncommitted"]:
        warnings.append("系統程式（rag/、agentic_rag.py、server.py" + ("、evaluation/baselines" if any(x != FULL for x in systems) else "") + "）有未提交的修改：這批結果的版本會標 +uncommitted")
    if g["evaluation_uncommitted"]:
        warnings.append("evaluation/ 有未提交的修改（gold、登記表或評測程式）")
    return errors, warnings


# ---------- 子程序（含逾時） ----------
def run_child(cmd: list[str], timeout: int, log_path: Path, env: dict | None = None, cwd: Path = ROOT) -> dict:
    """跑一個子程序，輸出寫進 log_path。到了 timeout 就連整個行程群組（含 Chromium）一起殺。
    回傳 {"returncode", "timed_out", "elapsed", "tail"}。"""
    log_path.parent.mkdir(parents=True, exist_ok=True)
    started = dt.datetime.now()
    timed_out = False
    with open(log_path, "wb") as log:
        proc = subprocess.Popen(cmd, stdout=log, stderr=subprocess.STDOUT, cwd=cwd, env=env, start_new_session=True)
        try:
            proc.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            timed_out = True
            try:
                os.killpg(proc.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            proc.wait()
    tail = log_path.read_bytes()[-3000:].decode("utf-8", "replace")
    return {"returncode": proc.returncode, "timed_out": timed_out,
            "elapsed": round((dt.datetime.now() - started).total_seconds(), 1), "tail": tail}


def classify(res: dict, run_dir: Path) -> str:
    """ok｜timeout｜quota（ollama 額度用完，整批要停）｜error。"""
    if res["timed_out"]:
        return "timeout"
    if res["returncode"] == 0 and (run_dir / "prediction.json").exists():
        return "ok"
    if _QUOTA_RE.search(res["tail"]):
        return "quota"
    return "error"


def write_failure_stub(run_dir: Path, q: dict, status: str, res: dict, label: str, version: str, live: bool, browser: bool, timeout: int,
                       system: str = FULL):
    """逾時或出錯的題目也留一個 run：沒有答案，儀表板上看得到那題失敗了。
    run 資料夾可能已經在了（子程序先建好放 live 快取的 live_cache/），所以資料夾已存在沒關係，已經有 prediction.json 才是錯。"""
    run_dir.mkdir(parents=True, exist_ok=True)
    if (run_dir / "prediction.json").exists():
        raise FileExistsError(f"{run_dir / 'prediction.json'} 已存在，不覆蓋")
    _write(run_dir / "prediction.json", {
        **_sysfield(system), "status": status, "elapsed_seconds": res["elapsed"], "query_id": q["question"], "run_id": run_dir.name, "label": label,
        "finished_at": _now(), "system_version": version, "live": live, "browser": browser,
        "answer_raw": "", "answer_body": "", "stripped": {}, "context": [], "checks": {}, "trace": {},
        "failure": {"timeout_seconds": timeout if status == "timeout" else None, "returncode": res["returncode"],
                    "log_tail": res["tail"][-1500:]},
    })


# ---------- 階段 A ----------
def run_batch(batch_dir: Path, questions: list[dict], live: bool, browser: bool, timeout: int,
              runner=run_child, root: Path = EVAL, label: str = "", say=print, retry_failed: bool = False,
              systems=(FULL,), references: str | None = None) -> dict:
    import run_system
    systems = [check_system(x) for x in systems]
    manifest_path = batch_dir / "manifest.json"
    manifest = _read(manifest_path)
    if manifest is None:
        manifest = {"batch_id": batch_dir.name, "created_at": _now(), "git": git_state(systems), "live": live, "browser": browser,
                    "timeout_seconds": timeout, "model": None, "questions": []}
        if systems != [FULL]:
            manifest["systems"] = systems
        if references:
            manifest["references"] = {"batch": references}
    elif manifest_systems(manifest) != systems:
        raise SystemExit(f"這批的系統是 {manifest_systems(manifest)}，這次給的是 {systems}；接續時要一樣（要換系統請開新的批次）")
    done = {ekey(e): e for e in manifest["questions"]}
    stop = False
    for system in systems:
        if stop:
            break
        for q in questions:
            entry = done.get((q["question"], system))
            qdir = root / q["question"]
            rdir = qdir / runs_name(system)
            # 已有結果的題目接續時跳過：成功的，以及逾時／出錯的（那也是一個結果，不自動重跑；要補跑用 --retry-failed）。
            # 只有「額度用完所以根本沒跑」的題目會被補上。
            if entry and entry.get("run_id") and (rdir / entry["run_id"] / "prediction.json").exists() \
                    and (entry["status"] == "ok" or (entry["status"] in ("timeout", "error") and not retry_failed)):
                say(f"Q{q['id']} {q['question']}{_tag(system)}：已有 {entry['run_id']}（{entry['status']}），跳過")
                continue
            run_id = run_system.new_run_id(rdir)
            cmd = [sys.executable, str(EVAL / "run_system.py"), str(qdir / "gold.json"), "--run-id", run_id,
                   "--live", "on" if live else "off", "--browser", "on" if browser else "off",
                   "--label", f"{batch_dir.name} {label}".strip()]
            if system != FULL:
                cmd += ["--system", system]
            env = dict(os.environ, LIVE_LOG="info", LANGFUSE_TRACING_ENABLED="false")
            say(f"Q{q['id']} {q['question']}{_tag(system)}：開始（{run_id}，上限 {timeout} 秒）")
            res = runner(cmd, timeout, batch_dir / "logs" / _log_name(q, system), env)
            run_dir = rdir / run_id
            status = classify(res, run_dir)
            rec = {"id": q["id"], "question": q["question"], **_sysfield(system), "run_id": run_id, "status": status,
                   "elapsed_seconds": res["elapsed"], "at": _now()}
            if status == "quota":
                rec["run_id"] = None
                rec["note"] = "ollama 額度用完（402），這題沒有跑；整批停下，補額度後用 --resume 接著跑"
            elif status in ("timeout", "error"):
                write_failure_stub(run_dir, q, status, res, f"{batch_dir.name} {label}".strip(), git_state(systems)["commit"], live, browser, timeout, system)
                rec["note"] = f"逾時（{timeout} 秒）" if status == "timeout" else f"出錯，結束碼 {res['returncode']}；見 logs/{_log_name(q, system)}"
            else:
                pred = _read(run_dir / "prediction.json") or {}
                manifest["model"] = manifest["model"] or pred.get("model")
                manifest["git"]["run_system_version"] = pred.get("system_version")
            done[(q["question"], system)] = rec
            manifest["questions"] = _ordered(done, systems, root)
            _write(manifest_path, manifest)
            say(f"Q{q['id']} {q['question']}{_tag(system)}：{status}（{res['elapsed']} 秒）")
            if status == "quota":
                say("碰到 402，整批停下。")
                stop = True
                break
    return manifest


# ---------- 重跑（同一批次裡的某幾題再跑一次） ----------
def normalise_reruns(manifest: dict) -> list[dict]:
    """manifest['reruns'] 以前是一個物件，現在是清單（每次重跑一筆）；兩種都讀得懂。"""
    rr = manifest.get("reruns")
    if rr is None:
        return []
    if isinstance(rr, dict):
        rr = dict(rr)
        rr.setdefault("reason", rr.pop("after", ""))
        return [rr]
    return list(rr)


def rerun_batch(batch_dir: Path, questions: list[dict], timeout: int, reason: str, runner=run_child, root: Path = EVAL,
                label: str = "", say=print, scorer=None, systems=None) -> dict:
    """把這批裡的某幾題再跑一次，存成新的 run（不覆蓋舊的），更新 manifest 與 cases_all.json。只做階段 A 與帳務；
    回推、判斷由人與 Claude 另外做。live 與 Chromium 開關沿用這批的 manifest，不能在重跑時改。
    manifest 的規則：每題的 `run_id` 指向最新的成功 run；重跑失敗而舊的是成功的，就保留舊的，失敗的記在 `attempts`。
    `attempts` 是這題在這之前的每一次（run_id、狀態、耗時、時間）。
    這批有幾個系統（對照組）時，要用 `systems` 指定重跑哪幾個；只有一個系統就用那一個。"""
    import run_system
    if not reason or not reason.strip():
        raise SystemExit("重跑一定要寫理由（--reason），它會記進 manifest 與報告")
    manifest_path = batch_dir / "manifest.json"
    manifest = _read(manifest_path)
    if not manifest:
        raise SystemExit(f"找不到 {manifest_path}")
    live, browser = bool(manifest["live"]), bool(manifest["browser"])
    have = manifest_systems(manifest)
    if systems is None:
        if len(have) != 1:
            raise SystemExit(f"這批有 {len(have)} 個系統（{'、'.join(have)}），重跑要用 --systems 指定哪幾個")
        systems = have
    systems = [check_system(x) for x in systems]
    not_in = [x for x in systems if x not in have]
    if not_in:
        raise SystemExit(f"這批沒有這些系統：{'、'.join(not_in)}（這批的系統：{'、'.join(have)}）")
    by = {ekey(e): e for e in manifest["questions"]}
    missing = [(q, sy) for sy in systems for q in questions if (q["question"], sy) not in by]
    if missing:
        raise SystemExit("這批的 manifest 裡沒有這些題：" + "、".join(f"Q{q['id']}{_tag(sy)}" for q, sy in missing)
                         + "（別批補進來的題目，例如 Q1，請到它自己的批次重跑）")
    done_labels, rerun_new, done_keys = [], [], set()
    stop = False
    for system in systems:
        if stop:
            break
        for q in questions:
            key = (q["question"], system)
            entry, qdir = by[key], root / q["question"]
            rdir = qdir / runs_name(system)
            run_id = run_system.new_run_id(rdir)
            tag = f"{batch_dir.name} rerun {reason}".strip()
            cmd = [sys.executable, str(EVAL / "run_system.py"), str(qdir / "gold.json"), "--run-id", run_id,
                   "--live", "on" if live else "off", "--browser", "on" if browser else "off", "--label", f"{tag} {label}".strip()]
            if system != FULL:
                cmd += ["--system", system]
            env = dict(os.environ, LIVE_LOG="info", LANGFUSE_TRACING_ENABLED="false")
            say(f"Q{q['id']} {q['question']}{_tag(system)}：重跑開始（{run_id}，上限 {timeout} 秒；上一次是 {entry.get('run_id')} {entry['status']}）")
            res = runner(cmd, timeout, batch_dir / "logs" / _log_name(q, system, f"_rerun_{run_id}"), env)
            run_dir = rdir / run_id
            status = classify(res, run_dir)
            say(f"Q{q['id']} {q['question']}{_tag(system)}：{status}（{res['elapsed']} 秒）")
            if status == "quota":
                say("碰到 402，重跑停下；這題沒有跑，manifest 沒有改。")
                stop = True
                break
            if status in ("timeout", "error"):
                write_failure_stub(run_dir, q, status, res, tag, git_state(have)["commit"], live, browser, timeout, system)
            now = _now()
            new_rec = {"run_id": run_id, "status": status, "elapsed_seconds": res["elapsed"], "at": now}
            prev = {k: entry[k] for k in ("run_id", "status", "elapsed_seconds", "at") if k in entry}
            attempts = list(entry.get("attempts") or ([entry["first_attempt"]] if entry.get("first_attempt") else []))
            version = (_read(run_dir / "prediction.json") or {}).get("system_version") or git_state(have)["commit"]
            if status == "ok" or entry["status"] != "ok":
                attempts.append(prev)
                new = {"id": q["id"], "question": q["question"], **_sysfield(system), **new_rec, "attempts": attempts, "first_attempt": attempts[0],
                       "note": f"重跑（{now[:10]}，git {version}）：{reason}；舊的 run 都保留"}
                rerun_new.append(new)
            else:
                attempts.append({**new_rec, "note": f"重跑失敗（{status}），沿用較早成功的 {entry['run_id']}"})
                new = dict(entry, attempts=attempts, first_attempt=attempts[0])
            by[key] = new
            done_labels.append(f"Q{q['id']}{_tag(system)}")
            done_keys.add(key)
            manifest["questions"] = _ordered(by, have, root)
            _write(manifest_path, manifest)         # 每題做完就存，中途停下也不會丟
    if done_labels:
        rr = normalise_reruns(manifest)
        rr.append({"at": _now()[:10], "git": git_state(have)["commit"], "questions": done_labels, "reason": reason.strip(),
                   "note": "這些題用重跑的新 run（失敗的重跑除外，見每題的 attempts）；舊的 run 都保留"})
        manifest["reruns"] = rr
        _write(manifest_path, manifest)
        cases_path = batch_dir / "cases_all.json"
        cases = _read(cases_path)
        if cases and not manifest.get("references"):          # 有引用別批的批次，cases_all.json 是匯出時重組的，不在這裡改
            for c in cases["cases"]:
                if ekey(c) in done_keys:
                    c["dir"] = f"{runs_name(esys(c))}/{by[ekey(c)]['run_id']}"
            _write(cases_path, cases)
        if rerun_new:
            (scorer or score_offline)({"questions": rerun_new}, root=root, say=say)
    return manifest


# ---------- 階段 A 之後：離線計分與總表 ----------
def score_offline(manifest: dict, root: Path = EVAL, say=print) -> list[dict]:
    """對每個成功的 run 做階段 2 計分與階段 3 的 prepare（都離線）。回傳每題一行的摘要。"""
    rows = []
    for e in manifest["questions"]:
        row = {"id": e["id"], "question": e["question"], **_sysfield(esys(e)), "status": e["status"], "run_id": e.get("run_id"),
               "elapsed": e.get("elapsed_seconds")}
        if e["status"] == "ok":
            qdir = root / e["question"]
            run_dir = qdir / runs_name(esys(e)) / e["run_id"]
            for step, cmd in (("score_programmatic", [sys.executable, str(EVAL / "score_programmatic.py"), str(qdir / "gold.json"), str(run_dir / "prediction.json")]),
                              ("stage3 prepare", [sys.executable, str(EVAL / "stage3.py"), "prepare", str(qdir / "gold.json"), str(run_dir)])):
                r = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True, env=dict(os.environ, LIVE_BROWSER="off"))
                if r.returncode != 0:
                    row["error"] = f"{step} 失敗：{(r.stderr or r.stdout)[-300:]}"
                    break
            pred = _read(run_dir / "prediction.json") or {}
            s2 = _read(run_dir / "scores.stage2.json") or {}
            row["answer_chars"] = len(pred.get("answer_body") or "")
            acc = s2.get("accuracy") or {}
            row["accuracy"] = f"{acc.get('hit')}/{acc.get('hard_keypoints')}" if acc else None
            row["rouge_f"] = (s2.get("rouge_l") or {}).get("f")
            row["context_sentence_p"] = ((s2.get("context") or {}).get("sentence") or {}).get("p")
        rows.append(row)
    return rows


def _metrics_version() -> str:
    import score_programmatic
    return score_programmatic.METRICS_VERSION


def write_summary(batch_dir: Path, manifest: dict, rows: list[dict]) -> Path:
    L = [f"# {manifest['batch_id']} 階段 A 摘要", "",
         f"- 開始：{manifest['created_at']}；live：{manifest['live']}；瀏覽器：{manifest['browser']}；單題上限：{manifest['timeout_seconds']} 秒",
         f"- 模型：{manifest.get('model')}；git：{manifest['git'].get('commit')}"
         f"{'（系統有未提交修改）' if manifest['git'].get('system_uncommitted') else ''}"
         f"{'（evaluation/ 有未提交修改）' if manifest['git'].get('evaluation_uncommitted') else ''}", "",
         "| 題 | 題目 | 狀態 | run | 耗時(秒) | 答案字數 | Accuracy(規則) | ROUGE-L F | Context 句子 P（字串比對，只供比較） |", "|---|---|---|---|---|---|---|---|---|"]

    def f(v):
        return "-" if v is None else (f"{v:.2f}" if isinstance(v, float) else str(v))
    for r in rows:
        L.append(f"| Q{r['id']} | {r['question']} | {r['status']} | {(r['system'] + '/') if r.get('system') and r.get('run_id') else ''}{f(r.get('run_id'))} | {f(r.get('elapsed'))} | {f(r.get('answer_chars'))} | "
                 f"{f(r.get('accuracy'))} | {f(r.get('rouge_f'))} | {f(r.get('context_sentence_p'))} |")
    L += ["", f"指標版本 {_metrics_version()}：Context 句子 Recall 要等階段 3 由 Claude 判斷「有沒有讀到」才算（階段 A 之後只有字串比對的 Precision）；此版本之前的 Context 數字不能與之後的直接比較。"]
    bad = [r for r in rows if r["status"] != "ok" or r.get("error")]
    if bad:
        L += ["", "## 需要你看的", ""]
        for r in bad:
            L.append(f"- Q{r['id']} {r['question']}：{r['status']}" + (f"；{r['error']}" if r.get("error") else ""))
    have = manifest_systems(manifest)
    got = {(r["id"], r.get("system") or FULL) for r in rows}
    pending = [(e, sy) for sy in have for e in load_questions() if (e["id"], sy) not in got]
    if pending:
        L += ["", "還沒跑：" + "、".join(f"Q{p['id']}{_tag(sy)}" for p, sy in pending)]
    L += ["", "下一步：停在這裡等使用者說「開始評測」並同意開子代理（階段 B，一題一題）。", ""]
    out = batch_dir / "summary.md"
    out.write_text("\n".join(L), encoding="utf-8")
    return out


# ---------- status ----------
def question_stage(qdir: Path, entry: dict | None) -> str:
    if not entry:
        return "未跑"
    if entry["status"] != "ok":
        return entry["status"]
    d = qdir / runs_name(esys(entry)) / entry["run_id"]
    for name, label in (("scores.json", "已算分（階段 3）"), ("judge.json", "已判斷，待驗證與算分"), ("trace.json", "已回推，待判斷"),
                        ("trace_input.json", "待回推（階段 B 還沒開始）"), ("scores.stage2.json", "已程式計分，待 prepare")):
        if (d / name).exists():
            return label
    return "只有 prediction"


def cmd_status(batch_id: str, root: Path = EVAL, batches: Path = BATCHES, say=print) -> int:
    m = _read(batches / batch_id / "manifest.json")
    if not m:
        say(f"找不到 {batches / batch_id / 'manifest.json'}")
        return 2
    by = {ekey(e): e for e in m["questions"]}
    for sy in manifest_systems(m):
        for q in load_questions(root=root):
            e = by.get((q["question"], sy))
            say(f"Q{q['id']:<2d} {q['short']:<10s} {question_stage(root / q['question'], e)}"
                + (f"（{e['run_id']}，{e['elapsed_seconds']} 秒）" if e and e.get("run_id") else "") + _tag(sy))
    return 0


# ---------- export ----------
def cases_from_manifest(manifest: dict, root: Path = EVAL) -> dict:
    by = {ekey(e): e for e in manifest["questions"] if e.get("run_id")}
    cases = []
    for sy in manifest_systems(manifest):
        for q in load_questions(root=root):
            e = by.get((q["question"], sy))
            if not e:
                continue
            cases.append({"id": q["id"], "question": q["question"], "short": q["short"], "group": q["group"], **_sysfield(sy),
                          "dir": f"{runs_name(sy)}/{e['run_id']}"})
    return {"note": f"{manifest['batch_id']}：真實 run（由 manifest 產生）", "cases": cases}


def live_observations(pred: dict) -> dict:
    """從 prediction 的 context 標記行整理現場讀取的痕跡：各狀態的頁數、轉址（mf／mv）。"""
    from urllib.parse import unquote
    states, moved = {}, []
    for c in pred.get("context") or []:
        for kvs, url in _MARKER_RE.findall(c.get("text") or ""):
            kv = dict(_KV_RE.findall(kvs))
            st = kv.get("status", "?")
            states[st] = states.get(st, 0) + 1
            if kv.get("mf") or kv.get("mv"):
                moved.append({"status": st, "url": url, "moved_from": unquote(kv.get("mf", "")), "moved_to": unquote(kv.get("mv", ""))})
    return {"states": states, "moved": moved}


def attempts_of(qdir: Path, run_name: str, runs_folder: str = "runs") -> dict:
    """這題用的 run 是第幾次 live 真實 run。只算 live 開的 run（prediction.json 的 live 為 True）；live 關的早期 run 另計，不算在內。
    回傳 {n, total, offline, history}；history 是每個 run 的 (run_id, 狀態, 是不是用的這個)。"""
    live, offline = [], 0
    for d in sorted((qdir / runs_folder).glob("run*")):
        pred = _read(d / "prediction.json")
        if pred is None:
            continue
        if pred.get("live") is True:
            live.append((d.name, pred.get("status") or "ok"))
        else:
            offline += 1
    names = [n for n, _ in live]
    return {"n": (names.index(run_name) + 1) if run_name in names else None, "total": len(live), "offline": offline,
            "history": [(n, st, n == run_name) for n, st in live]}


def attempt_text(a: dict, short: bool = True) -> str:
    if a["n"] is None:
        return "—（不是 live 真實 run）"
    base = f"第 {a['n']} 次（共 {a['total']} 次）"
    if short:
        return base
    hist = "、".join(f"{n} {st}" + ("（用這個）" if used else "") for n, st, used in a["history"])
    return base + f"：{hist}" + (f"；另有 {a['offline']} 個 live 關的早期 run 不算" if a["offline"] else "")


def summary_table(batch_dir: Path, manifest: dict, root: Path = EVAL) -> list[str]:
    """每題一列的總表。有 cases_all.json（把別批的 run 補進來的 11 題清單，例如 Q1）就用它，否則用這批 manifest 的題目。"""
    import dashboard.export_scores as ex
    spec = _read(batch_dir / "cases_all.json") or cases_from_manifest(manifest, root)
    f = lambda x: "—" if x is None else f"{x:.2f}"
    multi = any(esys(c) != FULL for c in spec["cases"])          # 有對照組時加一欄系統
    L = ["## 總表", "",
         ("| 系統 " if multi else "") + "| Q | 題目 | run | 第幾次 | 狀態 | Completeness | Hallucination | Irrelevance | Sentence R | 有依據比例 | 規則 Accuracy | 不計分 |",
         ("|---" if multi else "") + "|---|---|---|---|---|---|---|---|---|---|---|---|"]
    versions = set()
    for c in spec["cases"]:
        r = ex.build_row(c, root)
        acc, ev = r.get("accuracy"), r.get("evidence") or {}
        excl = "、".join(x["id"] for x in (r.get("responses") or {}).get("excluded") or []) or ""
        versions.add(r.get("metrics_version"))
        att = attempts_of(root / c["question"], r["run_id"], c["dir"].split("/")[0])
        L.append((f"| {esys(c)} " if multi else "") + f"| {r['query']['query_id']} | {r['query']['short']} | {r['run_id'] or '—'} | {attempt_text(att)} | {r['status']} | {f(r['completeness'])} | {f(r['hallucination'])} | "
                 f"{f(r['irrelevance'])} | {f(r['Sentences_Recall'])} | {f(ev.get('rate'))} | {(str(acc['hit']) + '/' + str(acc['total'])) if acc else '—'} | {excl} |")
    L += ["", "- **第幾次**：這題用的 run 是第幾次 live 真實 run（只算 live 開的 run；每個 run 保留在 `evaluation/<題>/runs/`）。同一題多次跑的原因見下面「每題」。"
          "每題報告用的是該題最新的**成功**的 live run（最新的重跑失敗時沿用較早成功的那次），之前的 run 都保留。第 1 次以外是重跑：Q1 共 5 次 live run（run02–run06，batch01–batch05）是修聯絡人索引與頁尾問題的過程中逐次跑的（run01 是 live 關的早期 run，不算）；"
          "Q7、Q11 在 F36、F37 修好後重跑，Q8、Q9 第一次因 F35 出錯、修好後重跑（原因見 plan 的 F35–F39 與下面各題）。",
          f"- 每題用哪個 run、指標版本：{'、'.join(sorted(v for v in versions if v)) or '（沒有算分）'}；Q1 等不在這批 manifest 裡的題目來自 `cases_all.json`。"
          "各題的 run 不一定同一次跑（有重跑的題目用重跑的 run，見 manifest 的 reruns）。",
          "- 規則 Accuracy 與 Claude 判斷的 Completeness 是兩個獨立判斷；已知規則版有樓層與分機的誤判（議題 F34、F38），數字偏低。",
          "- 「不計分」欄是 gold 標了 excluded 的 keypoint（議題 F39），不進任何分母。", ""]
    return L


def write_report(batch_dir: Path, manifest: dict, root: Path = EVAL) -> Path:
    import dashboard.export_scores as ex  # noqa: F401  (確認匯出程式可 import)
    L = [f"# {manifest['batch_id']} 跨題報告", "",
         f"- live：{manifest['live']}；瀏覽器：{manifest['browser']}；模型：{manifest.get('model')}；git：{manifest['git'].get('commit')}"
         f"{'+uncommitted' if manifest['git'].get('system_uncommitted') else ''}；建立：{manifest['created_at']}",
         f"- 指標版本：{_metrics_version()}（Context 句子 Recall 由 Claude 判斷，不是字串比對；Sentence Precision 與 Words 指標仍是字串比對，Sentence F1 混合；此版本之前的 Context 數字不能直接比較）",
         "- 限制：每題只跑一次，LLM 有隨機性；現場頁面會隨時間變，`prediction.json` 是系統當時看到的唯一記錄；"
         "隔離回推是否真的隔離看每題 `trace.json` 的 judge 註記與稽核結果。", ""]
    for rr in normalise_reruns(manifest):
        L += [f"- 重跑（{rr['at']}，git {rr['git']}）：{'、'.join(rr['questions'])}。理由：{rr['reason']}。{rr.get('note', '')}", ""]
    L += summary_table(batch_dir, manifest, root)
    L += ["## 每題", ""]
    moved_all, state_all = [], {}
    for e in manifest["questions"]:
        qdir = root / e["question"]
        rname = runs_name(esys(e))
        L.append(f"### Q{e['id']} {e['question']}{_tag(esys(e))} — {e['status']}" + (f"（{e['run_id']}，{e['elapsed_seconds']} 秒）" if e.get("run_id") else ""))
        if e.get("run_id"):
            L.append(f"- 第幾次：{attempt_text(attempts_of(qdir, e['run_id'], rname), short=False)}")
        if e.get("note"):
            L.append(f"- {e['note']}")
        if e["status"] == "ok":
            d = qdir / rname / e["run_id"]
            pred = _read(d / "prediction.json") or {}
            sc = _read(d / "scores.json")
            s2 = _read(d / "scores.stage2.json")
            if sc:
                kp = sc.get("keypoint") or {}
                L.append(f"- 階段 3 已算分：Completeness {kp.get('completeness')}、Hallucination {kp.get('hallucination')}；"
                         f"漏斗 {json.dumps(sc.get('funnel'), ensure_ascii=False)[:300]}")
                for x in sc.get("excluded_keypoints", []):
                    L.append(f"- 不計分：{x['id']}（{x.get('issue')}，{x.get('reason')}；判 {x.get('judged')}）")
                for w in sc.get("warnings", []):
                    L.append(f"- warning：{w}")
                for dg in sc.get("disagreements", []):
                    L.append(f"- disagreement：{json.dumps(dg, ensure_ascii=False)[:300]}")
            elif s2:
                acc = s2.get("accuracy") or {}
                L.append(f"- 只有階段 2：Accuracy(規則) {acc.get('hit')}/{acc.get('hard_keypoints')}；階段 3 還沒做")
            obs = live_observations(pred)
            if obs["states"]:
                L.append("- 現場讀取：" + "、".join(f"{k}×{v}" for k, v in sorted(obs["states"].items())))
            for m in obs["moved"]:
                moved_all.append((e["id"], m))
                L.append(f"- 轉址：{m['status']}，{m['moved_from'] or m['url']} → {m['moved_to'] or m['url']}")
            for k, v in obs["states"].items():
                state_all[k] = state_all.get(k, 0) + v
        L.append("")
    L += ["## live 與轉址觀察（F19）", "",
          "- 全批現場讀取狀態：" + ("、".join(f"{k}×{v}" for k, v in sorted(state_all.items())) or "（沒有現場標記；live 可能沒開）"),
          "- 走到轉址的頁面：" + (f"{len(moved_all)} 個" if moved_all else "沒有（預期：只有第 1 題與提到出納組的第 8 題可能走到總務處人員頁）"),
          "- 渲染（Chromium）次數沒有寫進 prediction；要看見它，請讀 `logs/Qxx.log`（已開 `LIVE_LOG=info`）。", ""]
    out = batch_dir / "report.md"
    out.write_text("\n".join(L), encoding="utf-8")
    return out


def referenced_cases(manifest: dict, batches: Path = BATCHES, root: Path = EVAL) -> list[dict]:
    """這批引用別批的案例（對照組那批用來放 B3 的 run）：取被引用那批的 cases_all.json（沒有就用它 manifest 產生的清單），
    每筆標上 system（沒寫 = full）與 from_batch。run 本身不複製，仍在 evaluation/<題>/runs/，所以被引用的批次不會被動到。"""
    ref = (manifest.get("references") or {}).get("batch")
    if not ref:
        return []
    src = _read(batches / ref / "cases_all.json")
    if src is None:
        rm = _read(batches / ref / "manifest.json")
        if rm is None:
            raise SystemExit(f"引用的批次 {ref} 不存在（找不到 cases_all.json 或 manifest.json）")
        src = cases_from_manifest(rm, root)
    return [{**c, "system": esys(c), "from_batch": ref} for c in src["cases"]]


def cmd_export(batch_id: str, root: Path = EVAL, batches: Path = BATCHES, say=print, allow_gold_mismatch: bool = False) -> int:
    from dashboard import export_scores
    bdir = batches / batch_id
    m = _read(bdir / "manifest.json")
    if not m:
        say(f"找不到 {bdir / 'manifest.json'}")
        return 2
    cases = cases_from_manifest(m, root)
    refs = referenced_cases(m, batches, root)
    existing = [] if refs else (_read(bdir / "cases_all.json") or {}).get("cases", [])
    try:                                          # 寫任何檔案之前先確認每個 run 的分數是用現在的 gold 算的
        export_scores.check_gold(refs + cases["cases"] + existing, root, allow_gold_mismatch, say)
    except export_scores.GoldMismatchError as e:
        say(str(e))
        return 2
    if refs:
        ref = m["references"]["batch"]
        _write(bdir / "cases_all.json", {"note": f"{batch_id} 這批跑的系統（{'、'.join(manifest_systems(m))}），加上 {ref} 的案例（現有系統 B3 的 run，不重跑，也不複製；run 仍在各題的 runs/）；匯出時重組",
                                          "cases": refs + cases["cases"]})
    cpath = bdir / "cases.json"
    _write(cpath, cases)
    rows = export_scores.export(cpath, bdir / "dashboard.jsonl", root, allow_gold_mismatch, say=lambda s: None)   # 上面已經檢查並說明過
    rep = write_report(bdir, m, root)
    say(f"→ {bdir / 'dashboard.jsonl'}（{len(rows)} 題）\n→ {rep}")
    if (bdir / "cases_all.json").exists():
        all_rows = export_scores.export(bdir / "cases_all.json", bdir / "dashboard_all.jsonl", root, allow_gold_mismatch, say=lambda s: None)
        say(f"→ {bdir / 'dashboard_all.jsonl'}（{len(all_rows)} 列，含別批補進來的 run）")
    have = {ekey(c) for c in cases["cases"]}
    missing = [(q, sy) for sy in manifest_systems(m) for q in load_questions(root=root) if (q["question"], sy) not in have]
    if missing:
        say("沒有 run 的題目（不在 jsonl 裡）：" + "、".join(f"Q{q['id']}{_tag(sy)}" for q, sy in missing))
    return 0


# ---------- CLI ----------
def _print_plan(qs, live, browser, timeout, errors, warnings, say=print, systems=(FULL,), references=None):
    say(f"這批會依序跑 {len(qs)} 題：" + "、".join(f"Q{q['id']}" for q in qs))
    if list(systems) != [FULL]:
        say(f"  系統：{'、'.join(systems)}（每個系統各跑這些題一次，結果放各題資料夾的 " + "、".join(f"{runs_name(x)}/" for x in systems) + "）")
        if references:
            say(f"  B3（現有系統）不重跑：匯出時引用 {references} 的 run")
    say(f"  live={'開（會對 nccu.edu.tw 送請求）' if live else '關（固定快照）'}；Chromium 渲染={'開' if browser else '關'}；單題上限 {timeout} 秒；每題只跑一次")
    say("  會呼叫 ollama（Gemma）；不呼叫 Claude、不開子代理")
    for w in warnings:
        say(f"[警告] {w}")
    for e in errors:
        say(f"[錯誤] {e}")


def cmd_rerun(a, batches: Path = BATCHES, root: Path = EVAL, runner=run_child, scorer=None, say=print) -> int:
    batch_dir = batches / a.batch
    m = _read(batch_dir / "manifest.json")
    if not m:
        say(f"找不到 {batch_dir / 'manifest.json'}")
        return 2
    if not a.reason or not a.reason.strip():
        say("重跑一定要寫理由（--reason）")
        return 2
    qs = load_questions({int(x) for x in a.only.split(",")}, root=root)
    live, browser = bool(m["live"]), bool(m["browser"])
    have = manifest_systems(m)
    wanted = [x.strip() for x in a.systems.split(",")] if getattr(a, "systems", None) else None
    if wanted is None and len(have) != 1:
        say(f"這批有 {len(have)} 個系統（{'、'.join(have)}），重跑要用 --systems 指定哪幾個")
        return 2
    systems = wanted or have
    bad = [x for x in systems if x not in have]
    if bad:
        say(f"這批沒有這些系統：{'、'.join(bad)}（這批的系統：{'、'.join(have)}）")
        return 2
    errors, warnings = preflight(qs, live, root=root, systems=have)
    by = {ekey(e): e for e in m["questions"]}
    absent = [(q, sy) for sy in systems for q in qs if (q["question"], sy) not in by]
    if absent:
        errors.append("這批的 manifest 裡沒有這些題：" + "、".join(f"Q{q['id']}{_tag(sy)}" for q, sy in absent))
    say(f"批次 {a.batch} 重跑 {len(qs)} 題" + (f"（系統：{'、'.join(systems)}）" if have != [FULL] else "") + "：" + "、".join(f"Q{q['id']}" for q in qs))
    say(f"  理由：{a.reason.strip()}")
    say(f"  live={'開（會對 nccu.edu.tw 送請求）' if live else '關（固定快照）'}；Chromium 渲染={'開' if browser else '關'}（沿用這批的設定）；單題上限 {a.timeout} 秒")
    for sy in systems:
        for q in qs:
            e = by.get((q["question"], sy))
            if e:
                say(f"  Q{q['id']} {q['question']}{_tag(sy)}：目前用 {e.get('run_id')}（{e['status']}），重跑會存成新的 run，舊的保留")
    say("  會呼叫 ollama（Gemma）；不呼叫 Claude、不開子代理；回推與判斷要另外做")
    for w in warnings:
        say(f"[警告] {w}")
    for e in errors:
        say(f"[錯誤] {e}")
    if errors:
        return 2
    if not a.run:
        say("\n預演結束，沒有送出任何請求。要真的跑，請使用者明說後加 --run。")
        return 0
    m = rerun_batch(batch_dir, qs, a.timeout, a.reason, runner=runner, root=root, label=a.label, say=say, scorer=scorer, systems=systems)
    say("重跑結束。接著要做回推與判斷，再用 `batch.py export` 重新匯出（summary.md 是第一次批次的摘要，不會更新）。")
    return 1 if any(e["status"] == "quota" for e in m["questions"]) else 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("plan", "run"):
        s = sub.add_parser(name)
        s.add_argument("--only", default=None, help="只跑這些題號，例如 1,2,5")
        s.add_argument("--live", choices=["on", "off"], default="on")
        s.add_argument("--browser", choices=["on", "off"], default=None, help="預設：live on 時開")
        s.add_argument("--timeout", type=int, default=DEFAULT_TIMEOUT)
        s.add_argument("--systems", default=FULL, help="跑哪些系統，逗號隔開：full（現有系統，預設）、bm25_only（B1）、agent_tools（B2）")
        s.add_argument("--references", default=None, metavar="BATCHNN",
                       help="引用這批的 cases_all.json 當 B3 的結果（對照組那批用；不能和 full 一起跑）")
        if name == "run":
            s.add_argument("--run", action="store_true", help="真的跑（呼叫 ollama；live on 時也會連 nccu.edu.tw）。沒有這個旗標只是預演")
            s.add_argument("--resume", default=None, metavar="BATCHNN", help="接續這個批次，跳過已成功的題目")
            s.add_argument("--label", default="")
            s.add_argument("--retry-failed", action="store_true", help="接續時連逾時、出錯的題目也重跑（預設不重跑）")
    rr = sub.add_parser("rerun", help="把這批裡的某幾題再跑一次（新的 run，舊的保留）；沒有 --run 只是預演")
    rr.add_argument("batch")
    rr.add_argument("--only", required=True, help="要重跑的題號，例如 7,8,9,11")
    rr.add_argument("--reason", required=True, help="為什麼重跑（寫進 manifest 與報告）")
    rr.add_argument("--timeout", type=int, default=DEFAULT_TIMEOUT)
    rr.add_argument("--systems", default=None, help="重跑哪些系統（這批有多個系統時一定要寫），逗號隔開")
    rr.add_argument("--label", default="")
    rr.add_argument("--run", action="store_true", help="真的跑（呼叫 ollama；這批 live 開時也會連 nccu.edu.tw）。沒有這個旗標只是預演")
    sub.add_parser("status").add_argument("batch")
    ex = sub.add_parser("export")
    ex.add_argument("batch")
    ex.add_argument("--allow-gold-mismatch", action="store_true", help="run 算分時的 gold 和現在不同時仍然匯出（舊分數會配上現在的 keypoint）")
    a = ap.parse_args(argv)

    if a.cmd == "status":
        return cmd_status(a.batch)
    if a.cmd == "export":
        return cmd_export(a.batch, allow_gold_mismatch=a.allow_gold_mismatch)
    if a.cmd == "rerun":
        return cmd_rerun(a)

    only = {int(x) for x in a.only.split(",")} if a.only else None
    qs = load_questions(only)
    live = a.live == "on"
    browser = (a.browser == "on") if a.browser else live
    systems = [x.strip() for x in a.systems.split(",") if x.strip()]
    bad = [x for x in systems if x not in (FULL,) + BASELINES]
    if bad or not systems or len(set(systems)) != len(systems):
        print(f"--systems 不對：{a.systems!r}（可用：{', '.join((FULL,) + BASELINES)}，不能重複）")
        return 2
    if a.references and FULL in systems:
        print("--references 是拿別批的 run 當 B3，不能同時重跑 full")
        return 2
    if a.references and not ((BATCHES / a.references / "cases_all.json").exists() or (BATCHES / a.references / "manifest.json").exists()):
        print(f"找不到被引用的批次 {a.references}")
        return 2
    errors, warnings = preflight(qs, live, systems=systems)
    _print_plan(qs, live, browser, a.timeout, errors, warnings, systems=systems, references=a.references)
    if errors:
        return 2
    if a.cmd == "plan" or not a.run:
        print("\n預演結束，沒有送出任何請求。要真的跑，請使用者明說後加 --run。")
        return 0

    batch_id = a.resume or new_batch_id(BATCHES)
    batch_dir = BATCHES / batch_id
    if a.resume and not (batch_dir / "manifest.json").exists():
        print(f"找不到 {batch_dir / 'manifest.json'}")
        return 2
    batch_dir.mkdir(parents=True, exist_ok=True)
    print(f"\n批次 {batch_id} 開始")
    manifest = run_batch(batch_dir, qs, live, browser, a.timeout, label=a.label, retry_failed=a.retry_failed,
                         systems=systems, references=a.references)
    rows = score_offline(manifest)
    print(f"摘要：{write_summary(batch_dir, manifest, rows)}")
    return 1 if any(e["status"] == "quota" for e in manifest["questions"]) else 0


if __name__ == "__main__":
    sys.exit(main())
