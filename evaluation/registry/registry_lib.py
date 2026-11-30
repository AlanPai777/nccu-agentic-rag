"""
evaluation/registry/registry_lib.py

單位登記表（registry.json）的讀取、驗證與比對函式。各題的 gold 只寫「用哪個單位、要什麼」，
由這裡展開成允許的寫法；登記表只維護一份（evaluation/registry/build_registry.py 建置）。

gold 的 keypoint 這樣引用：
  {"id": "K10", "kind": "hard", "value_check": "registry_who",
   "registry": {"office": "oic", "need": "who", "conditional": true}}
need：
  who        答案要有該單位任何一位的「姓名或職稱 + 分機」（姓名接受登記表記的任何寫法，姓氏＋小姐／先生也算），
             或該單位的代表線（分機，或 8 碼的直撥電話）；姓名與分機對不上算 wrong
  pair       答案列出的該單位承辦人（姓名或職稱 + 分機）全部配對正確；任一組錯是 wrong，只給代表線或沒列算沒提。
             只由階段 3 的 Keypoint 判斷（keypoint 要寫 "kind": "semantic"），規則版不比對
  floor      答案在該單位名稱同一行或前後 40 字內寫出樓層（"unit" 可指定組別，如國際教育組）；寫了別的樓層算 wrong
  line       （hit／wrong／miss）答案要有登記表記的某一條電話，標籤和號碼要綁在一起（像姓名與分機）：標籤後面接的是別條或不在登記表的號碼判 wrong，沒寫判 miss（"line" 是該條的 key，如 "main_ext"）；電話只比數字（8 碼的電話比後 8 碼，前面的區碼 0 或 02
             有沒有寫都行，號碼中間的 - 或空白不影響；分機比 5 位數）
  any_line   "lines" 列的電話裡至少一條答對就算 hit（比法同 line）；一條都沒對但有標籤配錯算 wrong，否則 miss
  line_all   答案有給 "lines" 裡的電話，而且列出的該單位電話全部正確；別單位的號碼、號碼錯、名稱或用途配錯是 wrong；
             沒給 "lines" 裡的電話又沒有錯號碼算沒提。只由階段 3 的 Keypoint 判斷（要寫 "kind": "semantic"），規則版不比對
  form_link  答案要有登記表記的表單連結（"form"：表單編號）；"mention": "conditional" 時，答案沒提到這份表單就不適用
聯絡人以現場資料為準（2026-11-30）：人和分機現場有列才算對，同一人的全名、簡稱、職稱寫法兩邊都收；只在舊快照的人或分機是舊資料，
             寫出來算 wrong。登記表照舊保留快照，用來分辨「舊資料」和「查不到」。
conditional  true：答案沒有提到該單位（任何別名）時，這個 keypoint 不適用、不計入

不上網。
"""
import json
import re
import unicodedata
from pathlib import Path

from bs4 import BeautifulSoup

HERE = Path(__file__).resolve().parent
REGISTRY_JSON = HERE / "registry.json"
PAIR_WINDOW = 20      # 姓名（或職稱）與分機之間最多隔幾個字
FLOOR_WINDOW = 40     # 單位名稱與樓層之間最多隔幾個字
_EXT_RE = re.compile(r"(?<!\d)\d{5,6}(?!\d)")      # 分機 5 位數；營繕組技術人員是 6 位數
NEEDS = ("who", "floor", "form_link", "line", "pair", "any_line", "line_all")
SWITCHBOARD = "29393091"     # 政大總機：任何單位的直撥代表線都不算它


def norm(s: str) -> str:
    return re.sub(r"[\s\ue000-\uf8ff]+", "", unicodedata.normalize("NFKC", s or ""))  # 私用區字元（U+E000–U+F8FF，表單簽核欄的字型符號，肉眼看不到）不算內容，兩邊都拿掉


_TEXT: dict[str, str] = {}


def text_of(rel: str) -> str:
    """來源檔的純文字（相對 evaluation/registry/）；教務處頁面的 html 連結寫成 [文字](網址)。"""
    if rel not in _TEXT:
        raw = (HERE / rel).read_text(encoding="utf-8")
        if rel.endswith(("aca_leave_page.html", "aca_transfer_page.html", "osa_exit_procedure.html", "aca_double_major_page.html", "aca_credit_page.html", "aca_cross_school_page.html")):
            from gold_check import html_to_text
            _TEXT[rel] = html_to_text(raw)
        else:
            _TEXT[rel] = BeautifulSoup(raw, "html.parser").get_text(" ") if rel.endswith(".html") else raw
    return _TEXT[rel]


def load() -> dict:
    return json.loads(REGISTRY_JSON.read_text(encoding="utf-8"))


# --- 驗證：登記表裡每一條引句都要在來源檔裡 --------------------------------------
def _sources(reg: dict):
    for okey, o in reg["offices"].items():
        for f in o["floors"]:
            for s in f["sources"]:
                yield f"{okey} 樓層 {f['value']}", s
        for ln in o["lines"]:
            for s in ln["sources"]:
                yield f"{okey} 代表線 {ln['value']}", s
        for w in o.get("where_to_find", []):
            if w.get("evidence"):
                yield f"{okey} where_to_find {w['role']}", w["evidence"]
        for e in o["staff"]:
            for key in ("names", "titles"):
                for n in e[key]:
                    for s in n["sources"]:
                        yield f"{okey} 分機 {e['ext']} {key} {n['value']}", s
            for s in e.get("ext_sources", []):
                yield f"{okey} 分機 {e['ext']} 分機", s
    for f in reg.get("forms", []):
        for n in f["names"]:
            for s in n["sources"]:
                yield f"表單 {f['id']} 名稱 {n['value']}", s
        for s in f["sources"]:
            yield f"表單 {f['id']}", s
        if f.get("live_check"):
            yield f"表單 {f['id']} 現場查證", f["live_check"]


def validate(reg: dict | None = None) -> list[str]:
    reg = reg or load()
    problems = []
    for what, s in _sources(reg):
        try:
            ok = norm(s["quote"]) in norm(text_of(s["file"]))
        except FileNotFoundError:
            problems.append(f"{what}：來源檔不存在 {s['file']}")
            continue
        if not ok:
            problems.append(f"{what}：{s['file']} 找不到「{s['quote']}」")
    return problems


# --- 展開 --------------------------------------------------------------------
def office(reg: dict, key: str) -> dict:
    return reg["offices"][key]


def office_aliases(o: dict) -> list[str]:
    return sorted({norm(a) for a in o["aliases"] + [o["name"]]}, key=len, reverse=True)


def name_strings(e: dict) -> set[str]:
    """登記表記的名字寫法（精確）。"""
    return {norm(n["value"]) for n in e["names"]}


def _is_live(item: dict) -> bool:
    return any(s["source"] == "live" for s in item["sources"])


def current(e: dict) -> dict | None:
    """一筆人員裡現在還有效的部分；整筆只在舊快照就回傳 None。名字寫法：同姓的名字在現場出現過就算現在的人（全名常只在快照）。
    這個分機換人了（status changed）時，只在快照的職稱屬於舊人，一起拿掉。沒有姓名的列看職稱有沒有現場出處。"""
    if not e["names"]:
        return e if any(_is_live(t) for t in e["titles"]) else None
    live = {n["value"][0] for n in e["names"] if _is_live(n)}
    if not live:
        return None
    titles = [t for t in e["titles"] if _is_live(t)] if e.get("status") == "changed" else e["titles"]
    return {**e, "names": [n for n in e["names"] if n["value"][0] in live], "titles": titles}


def current_staff(o: dict) -> list[dict]:
    return [c for c in (current(e) for e in o["staff"]) if c]


def stale_strings(o: dict) -> list[str]:
    """舊資料清單（給判斷者看）：「名字 分機」。"""
    out = []
    for e in o["staff"]:
        now = current(e)
        kept = name_strings(now) if now else set()
        out += [f"{n} 分機 {e['ext'] or '無'}" for n in sorted(name_strings(e) - kept)]
    return out


def generated_strings(e: dict) -> set[str]:
    """可以和分機配成一對的所有寫法：記的名字、姓氏＋小姐／先生、職稱。"""
    out = name_strings(e)
    for n in e["names"]:
        v = norm(n["value"])
        if v:
            out |= {v[0] + "小姐", v[0] + "先生"}
    out |= {norm(t["value"]) for t in e["titles"] if len(norm(t["value"])) >= 2}
    return {s for s in out if s}


def rep_exts(o: dict) -> set[str]:
    """代表線裡的 5 位分機（如「02-29393091轉67729」→67729，「63016」→63016）。"""
    out = set()
    for ln in o["lines"]:
        m = re.search(r"(?<!\d)(\d{5})$", norm(ln["value"]))
        if m:
            out.add(m.group(1))
    return out


def ext_owners(reg: dict) -> dict[str, list[tuple[str, dict]]]:
    out: dict[str, list] = {}
    for okey, o in reg["offices"].items():
        for e in o["staff"]:
            if e["ext"]:
                out.setdefault(e["ext"], []).append((okey, e))
    return out


def allowed_for_judge(reg: dict, okey: str) -> dict:
    """給評審看的允許名單（人讀的摘要）。"""
    o = office(reg, okey)
    return {
        "單位": o["name"],
        "人員": [f"{'／'.join(sorted(name_strings(e))) or '（無姓名）'}（{'、'.join(sorted({norm(t['value']) for t in e['titles']}))}）分機 {e['ext'] or '無'}" for e in current_staff(o)],
        **({"舊資料（只在舊快照，寫出來算錯）": stale_strings(o)} if stale_strings(o) else {}),
        "代表線": [ln["value"] for ln in o["lines"]],
        "樓層": [f"{f['value']}（{'、'.join(f['units'])}）" for f in o["floors"]],
    }


def rep_phones(o: dict) -> set[str]:
    """代表線裡的直撥電話（取後 8 碼，如「(02)2939-6808」→29396808）；結尾是分機的線歸 rep_exts，總機不算。"""
    out = set()
    for ln in o["lines"]:
        if re.search(r"(?<!\d)\d{5}$", norm(ln["value"])):
            continue
        d = re.sub(r"\D", "", norm(ln["value"]))
        if len(d) >= 8 and d[-8:] != SWITCHBOARD:
            out.add(d[-8:])
    return out


def _phone_in(answer: str, core: str) -> bool:
    """答案有沒有寫出這支 8 碼電話：號碼中間的 -、空白、括號不影響，前面的區碼 886-2、02、2 有沒有寫都行。"""
    t = re.sub(r"(?<=\d)[-\s()]+(?=\d)", "", unicodedata.normalize("NFKC", answer or ""))
    return re.search(rf"(?<!\d)(?:886|0)?2?{core}(?!\d)", t) is not None


# --- 比對 --------------------------------------------------------------------
def mentions_office(answer: str, o: dict) -> bool:
    a = norm(answer)
    return any(al in a for al in office_aliases(o))


def _pairs(answer_norm: str, strings: set[str]):
    """(字串, 分機)：字串後 PAIR_WINDOW 字內的第一個分機。"""
    for s in strings:
        for m in re.finditer(re.escape(s), answer_norm):
            ext = _EXT_RE.search(answer_norm[m.end(): m.end() + PAIR_WINDOW + 5])
            if ext and ext.start() <= PAIR_WINDOW:
                yield s, ext.group()


def check_who(answer: str, reg: dict, okey: str) -> dict:
    o = office(reg, okey)
    a = norm(answer)
    owners = ext_owners(reg)
    hits, mismatches = [], []
    for e in current_staff(o):
        if not e["ext"]:
            continue
        for s in generated_strings(e):
            for m in re.finditer(re.escape(s), a):
                window = a[max(0, m.start() - PAIR_WINDOW): m.end() + PAIR_WINDOW + 5]
                if e["ext"] in window:
                    hits.append({"office": okey, "said": s, "ext": e["ext"]})
                    break
    # 分機對不上：登記表記的名字（精確寫法）後面緊接的分機，不是任何擁有這個名字的人的分機
    everyone = [(ok, e) for ok, oo in reg["offices"].items() for e in oo["staff"] if e["ext"]]
    by_name: dict[str, list] = {}
    for ok, e in everyone:
        for n in name_strings(e):
            by_name.setdefault(n, []).append((ok, e))
    for s, ext in _pairs(a, set(by_name)):
        holders = by_name[s]
        # 姓氏＋小姐／先生可能指任何一個單位的人（盧小姐可以是生僑組的盧誼甄，也可以是國合處的盧小姐）：只要有人用得到這個寫法且分機相符就不算錯
        owners_of_string = {c["ext"] for c in (current(e) for _, e in everyone) if c and s in generated_strings(c)}
        if ext not in owners_of_string and any(ok == okey for ok, _ in holders):
            now = sorted({e["ext"] for _, e in holders if (c := current(e)) and s in name_strings(c)})
            old = any(e["ext"] == ext for _, e in holders)             # 這一對在舊快照裡是對的：舊資料
            mismatches.append({"name": s, "said": ext, "expected": now, **({"stale": True} if old else {})})
    rep = sorted(x for x in rep_exts(o) if re.search(rf"(?<!\d){x}(?!\d)", unicodedata.normalize("NFKC", answer or "")))
    rep += sorted(x for x in rep_phones(o) if _phone_in(answer, x))
    known = set(owners) | {x for oo in reg["offices"].values() for x in rep_exts(oo)}
    unknown = sorted({x for x in _EXT_RE.findall(unicodedata.normalize("NFKC", answer or "")) if x not in known})
    row = {"office": okey, "matched": hits[:5], "representative_line": rep, "pair_mismatches": mismatches}
    if unknown:
        row["unknown_extensions"] = unknown
        row["needs_human_review"] = "答案有不在登記表的分機；若確認是合法分機，代表登記表漏了（例如系所分機不在登記表）"
    row["verdict"] = "wrong" if mismatches else ("hit" if hits or rep else "miss")
    return row


_FLOOR_RE = re.compile(r"(?:行政大樓)?(?:[一二三四五六七八九十]|\d{1,2})樓")


def check_floor(answer: str, reg: dict, okey: str, unit: str | None) -> dict:
    """樓層寫在單位名稱同一行（條列的一項）或前後 FLOOR_WINDOW 字內。寫了樓層但不是這個單位的任何一個樓層算 wrong。"""
    o = office(reg, okey)
    floors = [f for f in o["floors"] if unit is None or unit in f["units"]]
    exprs = [(norm(x), f["value"]) for f in floors for x in f["accepted"]]
    all_exprs = {norm(x) for f in o["floors"] for x in f["accepted"]}
    text = unicodedata.normalize("NFKC", answer or "")
    names = office_aliases(o) + ([norm(unit)] if unit else [])
    others = [al for k, oo in reg["offices"].items() if k != okey for al in office_aliases(oo)]
    nearby = []     # 單位名稱附近的文字：同一行裡前後 FLOOR_WINDOW 字；這一行沒有提到別的單位時，整行都算（條列的一項）
    for line in text.split("\n"):
        nl = norm(line)
        if not any(n in nl for n in names):
            continue
        if not any(al in nl for al in others):
            nearby.append(nl)
        for n in names:
            for m in re.finditer(re.escape(n), nl):
                nearby.append(nl[max(0, m.start() - FLOOR_WINDOW): m.end() + FLOOR_WINDOW])
    for chunk in nearby:
        for x, value in exprs:
            if x in chunk:
                return {"office": okey, "unit": unit, "matched": x, "floor": value, "verdict": "hit"}
    stated = sorted({m.group(0) for chunk in nearby for m in _FLOOR_RE.finditer(chunk)})
    expected = [f["value"] for f in floors]
    if stated and not any(norm(x) in all_exprs for x in stated) and not any(any(a in chunk for a in all_exprs) for chunk in nearby):
        return {"office": okey, "unit": unit, "expected": expected, "stated": stated, "verdict": "wrong"}
    return {"office": okey, "unit": unit, "expected": expected, "verdict": "miss"}


def form_mentioned(answer: str, form: dict) -> bool:
    a = norm(answer)
    names = [form["id"]] + [n["value"] for n in form["names"]]
    return any(norm(n) in a for n in names)


def check_form_link(answer: str, reg: dict, form_id: str, mention: str) -> dict:
    form = next(f for f in reg["forms"] if f["id"] == form_id)
    row = {"form": form_id, "url": form["url"]}
    if mention == "conditional" and not form_mentioned(answer, form):
        return {**row, "verdict": "not_applicable", "note": "答案沒有提到這份表單，不適用"}
    row["verdict"] = "hit" if norm(form["url"]) in norm(answer) else "miss"
    return row


def _line_core(ln: dict) -> list[str]:
    """一條電話要在答案裡出現的數字：明寫的 accepted；沒有的話，8 碼以上的電話取後 8 碼，分機取 5～6 位數。"""
    if ln.get("accepted"):
        return list(ln["accepted"])
    d = re.sub(r"\D", "", unicodedata.normalize("NFKC", ln["value"]))
    return [d[-8:] if len(d) >= 8 else d]


_LABEL_REACH = 12      # 標籤字眼與它後面的號碼之間最多隔幾個字


def _tokens(t: str) -> list[dict]:
    """一行文字（號碼中間的 - 與空白已去掉）裡長得像電話的數字，依位置排序：獨立的 8 位數（可帶區碼 0／02）或 5 位數（分機）。"""
    toks = [{"start": m.start(1), "end": m.end(1), "core": m.group(1)} for m in re.finditer(r"(?<!\d)(?:0?2)?(\d{8})(?!\d)", t)]
    toks += [{"start": m.start(1), "end": m.end(1), "core": m.group(1)} for m in re.finditer(r"(?<!\d)(\d{5})(?!\d)", t)]
    return sorted(toks, key=lambda x: x["start"])


def check_line(answer: str, reg: dict, okey: str, key: str) -> dict:
    """答案有沒有這條電話，並且標籤和號碼要綁在一起（像姓名與分機）。
    每個號碼看它前面最近的標籤字眼（lines[].labels，如「綜圖」「直撥」，_LABEL_REACH 個字內）：
      標籤後面接的是這條自己的號碼 → hit；接的是登記表別條或不在登記表的號碼 → 這條 wrong；
      沒有標籤的號碼 → 出現就算命中（沒說它屬於誰，不判錯）；「(02)總機 轉分機 63222」當一組：分機算給總機前面的標籤，總機本身另外算總機那條。
    寫了別條的號碼但同一行前面也出現那條的標籤（「總圖與綜圖分別是 63222 與 50107」）視為列舉，不判錯。沒有任何相關號碼 → miss。"""
    o = office(reg, okey)
    lines = {ln["key"]: ln for ln in o["lines"] if ln.get("key")}
    cores = {k: set(_line_core(ln)) for k, ln in lines.items()}
    label_keys: dict[str, set] = {}
    for k, ln in lines.items():
        for lb in ln.get("labels") or []:
            label_keys.setdefault(lb, set()).add(k)
    hit, wrong = None, []
    for raw in unicodedata.normalize("NFKC", answer or "").split("\n"):
        t = re.sub(r"(?<=\d)[-\s](?=\d)", "", raw)
        labs = [(m.start(), m.end(), lb) for lb in label_keys for m in re.finditer(re.escape(lb), t)]
        toks = _tokens(t)
        anchor: dict[int, int] = {}                       # 分機 token 的位置 → 它前面那個「總機」的起點（分機要用總機前面的標籤）
        for i, tok in enumerate(toks):
            nxt = toks[i + 1] if i + 1 < len(toks) else None
            if nxt and len(tok["core"]) == 8 and len(nxt["core"]) == 5 and re.match(r"\s*(?:轉|分機|ext)", t[tok["end"]:tok["end"] + 6]):
                anchor[nxt["start"]] = tok["start"]
                if tok["core"] in cores[key]:
                    hit = hit or {"matched": tok["core"]}
                tok["prefix"] = True
        for tok in toks:
            if tok.get("prefix"):
                continue
            pos = anchor.get(tok["start"], tok["start"])
            near = [x for x in labs if x[1] <= pos and pos - x[1] <= _LABEL_REACH]
            if not near:                                   # 沒有標籤：出現就算命中
                if tok["core"] in cores[key]:
                    hit = hit or {"matched": tok["core"]}
                continue
            lb = max(near, key=lambda x: x[1])[2]
            owners = label_keys[lb]
            if tok["core"] in set().union(*(cores[k] for k in owners)):
                if key in owners and tok["core"] in cores[key]:
                    hit = hit or {"matched": tok["core"]}
                continue
            belongs = [k for k, c in cores.items() if tok["core"] in c]
            if belongs and any(x[1] <= tok["start"] and any(b in label_keys[x[2]] for b in belongs) for x in labs):
                if tok["core"] in cores[key]:              # 列舉（前面也出現過那條的標籤）：不判錯
                    hit = hit or {"matched": tok["core"]}
                continue
            if key in owners:
                wrong.append(tok["core"])
    base = {"office": okey, "line": key, "value": lines[key]["value"]}
    if hit:
        return {**base, **hit, "verdict": "hit"}
    if wrong:
        return {**base, "wrong_numbers": sorted(set(wrong)), "verdict": "wrong"}
    return {**base, "verdict": "miss"}


def check_any_line(answer: str, reg: dict, okey: str, keys: list[str]) -> dict:
    """keys 列的電話裡至少一條答對就算 hit；一條都沒對但有標籤配錯算 wrong。"""
    rows = [check_line(answer, reg, okey, k) for k in keys]
    base = {"office": okey, "lines": list(keys)}
    hits = [r["line"] for r in rows if r["verdict"] == "hit"]
    if hits:
        return {**base, "matched_lines": hits, "verdict": "hit"}
    wrong = sorted({n for r in rows for n in r.get("wrong_numbers", [])})
    if wrong:
        return {**base, "wrong_numbers": wrong, "verdict": "wrong"}
    return {**base, "verdict": "miss"}


def check_keypoint(kp: dict, answer: str, reg: dict) -> dict:
    """gold keypoint（含 registry 欄位）對一份答案的規則檢查；回傳 row，verdict 是 hit／miss／wrong／not_applicable。"""
    r = kp["registry"]
    if r["need"] == "form_link":
        return check_form_link(answer, reg, r["form"], r.get("mention", "always"))
    o = office(reg, r["office"])
    if r.get("conditional") and not mentions_office(answer, o):
        return {"office": r["office"], "verdict": "not_applicable", "note": "答案沒有提到這個單位，不適用，不計入"}
    if r["need"] == "pair":
        return {"office": r["office"], "verdict": "needs_llm", "note": "配對由階段 3 的 Keypoint 判斷，規則版不比對"}
    if r["need"] == "line_all":
        return {"office": r["office"], "verdict": "needs_llm", "note": "列出的電話是否全部正確由階段 3 的 Keypoint 判斷，規則版不比對"}
    if r["need"] == "any_line":
        return check_any_line(answer, reg, r["office"], r["lines"])
    if r["need"] == "who":
        return check_who(answer, reg, r["office"])
    if r["need"] == "line":
        return check_line(answer, reg, r["office"], r["line"])
    return check_floor(answer, reg, r["office"], r.get("unit"))


def validate_keypoint_refs(kp: dict, reg: dict) -> list[str]:
    """gold_check 用：keypoint 的 registry 欄位要指到登記表裡真的有的東西。"""
    kid, r, problems = kp.get("id"), kp.get("registry"), []
    if r.get("need") not in NEEDS:
        return [f"{kid} 的 registry.need 要是 {NEEDS}"]
    if r["need"] == "form_link":
        if r.get("form") not in {f["id"] for f in reg.get("forms", [])}:
            problems.append(f"{kid} 的表單 {r.get('form')} 不在登記表")
        if r.get("mention", "always") not in ("always", "conditional"):
            problems.append(f"{kid} 的 mention 要是 always 或 conditional")
        return problems
    if r.get("office") not in reg["offices"]:
        return [f"{kid} 的單位 {r.get('office')} 不在登記表"]
    o = reg["offices"][r["office"]]
    if r["need"] == "floor":
        if not o["floors"]:
            problems.append(f"{kid}：{r['office']} 沒有樓層資料")
        if r.get("unit") and not any(r["unit"] in f["units"] for f in o["floors"]):
            problems.append(f"{kid}：{r['office']} 沒有組別 {r['unit']} 的樓層")
    if r["need"] == "who" and not (o["staff"] or o["lines"]):
        problems.append(f"{kid}：{r['office']} 沒有人員或代表線")
    if r["need"] == "pair":
        if not o["staff"]:
            problems.append(f"{kid}：{r['office']} 沒有人員名冊")
        if kp.get("kind") != "semantic":
            problems.append(f"{kid}：need 是 pair 的 keypoint 要寫 kind semantic（規則版不比對配對）")
    if r["need"] == "line" and not any(ln.get("key") == r.get("line") for ln in o["lines"]):
        problems.append(f"{kid}：{r['office']} 沒有 key 為 {r.get('line')} 的電話")
    if r["need"] in ("any_line", "line_all"):
        keys = r.get("lines") or []
        if not keys:
            problems.append(f"{kid}：need 是 {r['need']} 要用 lines 列出至少一條電話的 key")
        problems += [f"{kid}：{r['office']} 沒有 key 為 {x} 的電話" for x in keys if not any(ln.get("key") == x for ln in o["lines"])]
        if r["need"] == "line_all" and kp.get("kind") != "semantic":
            problems.append(f"{kid}：need 是 line_all 的 keypoint 要寫 kind semantic（規則版不比對）")
    return problems
