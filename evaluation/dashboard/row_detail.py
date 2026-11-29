"""
evaluation/dashboard/row_detail.py — 儀表板「每個指標怎麼算的」需要的明細，由 export_scores.py 放進每一列的 `detail`。

只有 scores.stage2.json 帶 `detail` 的 run（指標版本 2026-11-29.all-keypoints 起）才有；較早版本的分數沒有這個欄位，匯出的列和以前一樣。
只整理已經存下來的結果，不重新判斷、不呼叫 LLM：
  accuracy  規則版逐條判定
  claims    每個主張、有沒有算進分母、對到哪些答對的 keypoint（算法同 stage3）、證據引文與出處
  sentence  Sentence Precision 的分子分母，和系統讀到的每一項：原始字數、整理後字數、計不計入、比中的原文位置
  words／rouge  兩邊的詞與對到的詞
"""
import score_programmatic


def claim_detail(trace_checked: dict, trace_input: dict, scores: dict, judge: dict) -> list[dict]:
    evidence_items = {e["id"]: e for e in trace_input.get("evidence_items", [])}
    claims = trace_checked.get("claims", [])
    counted = {c["id"] for c in claims if c.get("span_verified") and c.get("counted", True)}
    alias = {c["id"]: c["contained_in"] for c in claims if c.get("contained_in")}
    excluded = {e["id"] for e in scores.get("excluded_keypoints", [])}
    states: dict[str, list[str]] = {}
    for v in judge.get("keypoints", []):
        if v["id"] in excluded or v.get("verdict") != "relevant":
            continue
        for cid in v.get("claims", []):
            cid = alias.get(cid, cid)
            if cid in counted:
                states.setdefault(cid, []).append(v["id"])
    out = []
    for c in claims:
        evidence = []
        for e in c.get("evidence") or []:
            item = evidence_items.get(e.get("item")) or {}
            url = item.get("source_url") or next((s.get("url") for s in item.get("sources") or [] if isinstance(s, dict)), None)
            evidence.append({"item": e.get("item"), "quote": e.get("quote"), "verified": e.get("verified"),
                             "tool": item.get("tool") or item.get("kind"), "url": url})
        out.append({"id": c["id"], "text": c.get("answer_span"), "status": c.get("status_checked"), "why": c.get("why"),
                    "counted": c["id"] in counted, "contained_in": c.get("contained_in"), "states": states.get(c["id"], []),
                    "evidence": evidence})
    return out


def sentence_pages(sentence: dict, context: list[dict], references: list[dict]) -> list[dict]:
    """`references` 是匯出列的 prediction.references（和 context 同順序）。比中的位置是相對於「計入項目整理後接起來」的文字。"""
    covered_by: dict[int, set] = {}
    for m in sentence.get("matches", []):
        for i in range(m["start"], m["start"] + m["chars"]):
            covered_by.setdefault(i, set()).add(m["id"])
    pages, at = [], 0
    for item, ref in zip(context, references):
        text = item.get("text") or ""
        clean = score_programmatic.norm(text)
        page = {"index": ref["index"], "tool": ref.get("tool") or ref.get("role"), "title": ref.get("title"), "raw": len(text),
                "clean": len(clean), "counted": ref["counted"]}
        if ref["counted"]:
            segments, matched = [], 0
            for offset, ch in enumerate(clean):
                labels = sorted(covered_by.get(at + offset, ()), key=lambda k: (len(k), k))
                matched += bool(labels)
                if segments and segments[-1][1] == labels:
                    segments[-1][0] += ch
                else:
                    segments.append([ch, labels])
            page["segments"], page["matched"] = segments, matched
            at += len(clean)
        else:
            instruction = text.startswith(score_programmatic._NODE_PROMPT_PREFIXES)
            page["why"] = "系統給 LLM 的指示" if instruction else "由人員頁整理的聯絡清單，不重複算"
        pages.append(page)
    if at != sentence.get("context_chars", at):
        raise ValueError(f"計入項目整理後共 {at} 字，和分數用的分母 {sentence.get('context_chars')} 不同")
    return pages


def build_detail(stage2: dict, scores: dict, judge: dict, trace_checked: dict, trace_input: dict, context: list[dict],
                 references: list[dict]) -> dict:
    d = stage2["detail"]
    return {
        "accuracy": stage2["keypoints"]["accuracy_rule"],
        "claims": claim_detail(trace_checked, trace_input, scores, judge),
        "sentence": {"matched_chars": d["sentence"]["matched_chars"], "context_chars": d["sentence"]["context_chars"],
                     "matches": d["sentence"]["matches"], "pages": sentence_pages(d["sentence"], context, references)},
        "words": d["words"],
        "rouge": d["rouge_l"],
    }
