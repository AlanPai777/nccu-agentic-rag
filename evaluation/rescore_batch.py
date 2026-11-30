"""
evaluation/rescore_batch.py — 指標規則改版後，把一個批次用現在的版本另算一份。不跑系統、不呼叫 LLM、不上網。

  python evaluation/rescore_batch.py evaluation/batches/batch07 --name rescored_all_keypoints

讀 <批次>/cases_all.json 列的每個 run，把 prediction.json、trace_input.json、trace.json、judge_input.json、judge.json（連同該題的 gold.json）複製到
<批次>/<name>/<題目>/<runs…>/<run>/，在複本上跑階段 2 與階段 3 算分，最後匯出 <name>/dashboard_all.jsonl。
原本的 run 資料夾與批次檔案一個都不改。<批次>/in_context_supplement.json 若存在，補判的 in_context 併進 judge.json 的複本；
每一筆都要對得上一個 run 裡判 not_applicable、原本沒有 in_context 的 keypoint，否則停下。
<批次>/judge_supplement.json 若存在（gold 改版後的補判與改判），同樣併進複本：每一筆的 "replaces" 是 null 表示原本沒有判過的新 keypoint，
是判定值表示改判（原判定要和它相同）；"verdict" 是 null 表示把這筆拿掉（gold 刪掉或合併的 keypoint，"replaces" 同樣要對得上）；對不上就停下。批次只有 cases.json／dashboard.jsonl（沒有 _all）時用那兩個檔。
人與子代理的判定照舊沿用；規則版逐條的判定若和原分數不同（登記表、gold 或程式改過），會列出來。
<name> 已經存在就停下，不覆寫。
"""
import argparse
import datetime
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

EVAL = Path(__file__).resolve().parent
sys.path.insert(0, str(EVAL))
sys.path.insert(0, str(EVAL / "dashboard"))
from baselines import FULL, SYSTEMS  # noqa: E402
import score_programmatic  # noqa: E402

COPIED = ("prediction.json", "trace_input.json", "trace.json", "judge_input.json", "judge.json")


def _read(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def _write(path: Path, obj) -> None:
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _run(script: str, *args) -> None:
    r = subprocess.run([sys.executable, str(EVAL / script), *map(str, args)], capture_output=True, text=True,
                       env=dict(os.environ, LIVE_BROWSER="off", PYTHONDONTWRITEBYTECODE="1"))
    if r.returncode != 0:
        raise RuntimeError(f"{script} 失敗（{args}）：{(r.stderr or r.stdout)[-800:]}")


def _headline(row: dict) -> dict:
    """README 裡新舊對照用的數值。"""
    sen = (row.get("context") or {}).get("sentence") or {}
    return {"Sentence R": row.get("Sentences_Recall"), "Completeness": row.get("completeness"), "Hallucination": row.get("hallucination"),
            "Evidence Support": (row.get("evidence") or {}).get("rate"), "Keypoint F1": (row.get("keypoint") or {}).get("f1"),
            "Accuracy": (row.get("accuracy") or {}).get("value"), "Sentence P": sen.get("p"), "Words P": row.get("Words_Precision"),
            "Words R": row.get("Words_Recall"), "ROUGE-L F": row.get("ROUGELScore")}


def averages(rows: list[dict]) -> dict:
    """每個系統各指標的各題平均；沒有數值的題目不計入。"""
    out = {}
    for s in SYSTEMS:
        mine = [_headline(r) for r in rows if r.get("system", FULL) == s]
        if not mine:
            continue
        out[s] = {}
        for k in mine[0]:
            v = [m[k] for m in mine if m[k] is not None]
            out[s][k] = sum(v) / len(v) if v else None
    return out


def rescore(batch_dir: Path, name: str, eval_root: Path = EVAL) -> dict:
    from export_scores import export                       # 匯入放在這裡：只有算完才需要

    cases_path = batch_dir / "cases_all.json"
    if not cases_path.exists():
        cases_path = batch_dir / "cases.json"
    cases = _read(cases_path)
    cases = cases["cases"] if isinstance(cases, dict) else cases
    sup_path = batch_dir / "in_context_supplement.json"
    supplement = _read(sup_path)["keypoints"] if sup_path.exists() else []
    judge_path = batch_dir / "judge_supplement.json"
    judged = _read(judge_path)["keypoints"] if judge_path.exists() else []
    out = batch_dir / name
    if out.exists():
        raise FileExistsError(f"{out} 已經存在，不覆寫")

    unused = {(e["question"], e["system"], e["run_id"], e["id"]): e for e in supplement}
    if len(unused) != len(supplement):
        raise ValueError("in_context_supplement.json 有重複的項目")
    unjudged = {(e["question"], e["system"], e["run_id"], e["id"]): e for e in judged}
    if len(unjudged) != len(judged):
        raise ValueError("judge_supplement.json 有重複的項目")
    rule_changes, warnings = [], []
    for c in cases:
        system = c.get("system", FULL)
        q, src = c["question"], eval_root / c["question"] / c["dir"]
        run = out / q / c["dir"]
        run.mkdir(parents=True)
        gold = out / q / "gold.json"
        if not gold.exists():
            shutil.copyfile(eval_root / q / "gold.json", gold)
        missing = [f for f in COPIED if not (src / f).exists()]
        if missing:
            raise FileNotFoundError(f"{src} 缺 {', '.join(missing)}")
        for f in COPIED:
            shutil.copyfile(src / f, run / f)
        judge = _read(run / "judge.json")
        run_id = _read(run / "prediction.json").get("run_id")
        added = 0
        for k in judge["keypoints"]:
            e = unused.pop((q, system, run_id, k["id"]), None)
            if e is None:
                continue
            if k.get("verdict") != "not_applicable" or k.get("in_context") is not None:
                raise ValueError(f"{q} {system} {k['id']}：補判只給判 not_applicable 且沒有 in_context 的 keypoint")
            k.update({f: e[f] for f in ("in_context", "context_quote", "context_reason") if f in e})
            added += 1
        for key in [k for k in unjudged if k[:3] == (q, system, run_id)]:
            e = unjudged.pop(key)
            new = {f: e[f] for f in ("id", "verdict", "claims", "reason", "in_context", "context_quote", "context_reason") if f in e}
            at = next((i for i, k in enumerate(judge["keypoints"]) if k["id"] == e["id"]), None)
            if (at is None) != (e["replaces"] is None) or (at is not None and judge["keypoints"][at]["verdict"] != e["replaces"]):
                raise ValueError(f"{q} {system} {e['id']}：judge_supplement 的 replaces 和原判定對不上")
            if e["verdict"] is None:
                if at is None:
                    raise ValueError(f"{q} {system} {e['id']}：要拿掉的判定不存在")
                del judge["keypoints"][at]
            elif at is None:
                judge["keypoints"].append(new)
            else:
                judge["keypoints"][at] = new
            added += 1
        if added:
            _write(run / "judge.json", judge)
        _run("score_programmatic.py", gold, run / "prediction.json")
        _run("stage3.py", "score", gold, run)
        scores = _read(run / "scores.json")
        warnings += [f"Q{c['id']} {system}：{w}" for w in scores.get("warnings", [])]
        old = src / "scores.stage2.json"
        if old.exists():
            before = {r["id"]: r.get("verdict") for r in _read(old)["keypoints"]["accuracy_rule"]}
            after = {r["id"]: r.get("verdict") for r in _read(run / "scores.stage2.json")["keypoints"]["accuracy_rule"]}
            rule_changes += [f"Q{c['id']} {system} {k}：{before.get(k)} → {v}" for k, v in after.items() if before.get(k) != v]
    if unused:
        raise ValueError(f"補判裡有 {len(unused)} 筆對不上任何 run：{sorted(unused)[:5]}")
    if unjudged:
        raise ValueError(f"judge_supplement 有 {len(unjudged)} 筆對不上任何 run：{sorted(unjudged)[:5]}")

    rows = export(cases_path, out / "dashboard_all.jsonl", root=out)
    new = averages(rows)
    old_path = batch_dir / "dashboard_all.jsonl"
    if not old_path.exists():
        old_path = batch_dir / "dashboard.jsonl"
    old = averages([json.loads(x) for x in old_path.read_text(encoding="utf-8").splitlines() if x.strip()]) if old_path.exists() else {}
    report = {"metrics_version": score_programmatic.METRICS_VERSION, "runs": len(rows), "supplement": len(supplement), "judge_supplement": len(judged),
              "rule_changes": rule_changes, "warnings": warnings, "new": new, "old": old}
    _write_readme(out / "README.md", batch_dir, name, report)
    return report


def _write_readme(path: Path, batch_dir: Path, name: str, r: dict) -> None:
    def f(x):
        return "—" if x is None else f"{x:.3f}"

    label = {"bm25_only": "B1 bm25_only", "agent_tools": "B2 agent_tools", FULL: "B3 full"}
    systems = [s for s in label if s in r["new"]]
    L = [f"# {batch_dir.name} 重算（{name}）", "",
         f"重算日期：{datetime.date.today().isoformat()}", "",
         f"指標版本 `{r['metrics_version']}`。同一批系統答案，" + ("用目前的 gold 與登記表，併入補判與改判後重算" if r["judge_supplement"] else "判定照舊，只有計分方式不同")
         + f"；`{batch_dir.name}` 原本的檔案沒有改。", "",
         f"- run：{r['runs']} 個",
         f"- 補判的 in_context：{r['supplement']} 筆（`{batch_dir.name}/in_context_supplement.json`）",
         *([f"- 補判與改判的 keypoint：{r['judge_supplement']} 筆（`{batch_dir.name}/judge_supplement.json`）"] if r["judge_supplement"] else []),
         "- 這個資料夾裡的 gold.json、prediction.json、trace*.json、judge*.json 是複本（judge.json 併入補判，judge_input.json 是當時給判斷者的原樣）",
         f"- 重現：`python evaluation/rescore_batch.py evaluation/batches/{batch_dir.name} --name <新的資料夾名>`",
         "- 儀表板載入 `dashboard_all.jsonl`", "",
         "## 各題平均：原版本 → 新版本", "",
         "| 指標 | " + " | ".join(label[s] for s in systems) + " |", "|---|" + "---|" * len(systems)]
    for k in (r["new"][systems[0]] if systems else []):
        L.append(f"| {k} | " + " | ".join(f"{f(r['old'].get(s, {}).get(k))} → {f(r['new'][s][k])}" for s in systems) + " |")
    L += ["", "沒有數值的題目不計入該指標的平均（Keypoint Precision 在沒講到任何事實時沒有數值）。兩欄的分母或判定規則不同，不能當成系統變好或變差。", "",
          f"## 規則版逐條判定與原分數不同的（{len(r['rule_changes'])}）", ""] + ([f"- {x}" for x in r["rule_changes"]] or ["無"])
    L += ["", f"## 算分警告（{len(r['warnings'])}）", ""] + ([f"- {x}" for x in r["warnings"]] or ["無"])
    path.write_text("\n".join(L) + "\n", encoding="utf-8")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("batch_dir", type=Path)
    ap.add_argument("--name", required=True, help="批次資料夾底下的新資料夾名稱")
    a = ap.parse_args(argv)
    r = rescore(a.batch_dir.resolve(), a.name)
    print((a.batch_dir.resolve() / a.name / "README.md").read_text(encoding="utf-8"))
    print(f"完成：{r['runs']} 個 run，補判 {r['supplement']}＋{r['judge_supplement']} 筆，警告 {len(r['warnings'])}，規則判定變動 {len(r['rule_changes'])}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
