"""
evaluation/leave_and_library_phone/build_gold.py

建「如何辦理休學，圖書館的電話是多少」的 gold（複合題：第 5 題的休學流程 + 圖書館電話）。

A 部分（K1–K60）：整份從 evaluation/leave_of_absence/gold.json 匯入（那一份是唯一的定義，由它的 build_gold.py 建；這裡只複製，不改），
來源資料夾（sources/）也從那一題複製過來，這樣每題仍然自己帶著自己的證據（議題 F17：決定不去重）。
第 5 題之後新增的聯絡人配對 keypoint（K61–K66）在這一題改編號為 K68–K73（A_RENAME）。
B 部分（K74、K75）：圖書館電話。2026-11-30 起合併成兩條（原 K61–K67 一條電話一個 keypoint），比照聯絡人：給任一支一般電話算回答、列出的要全部正確。
電話全部引用登記表（`"registry": {"need": "any_line" / "line_all", ...}`；引句在登記表，各題共用）：
  - 登記表的圖書館電話來自：圖書館「各組聯絡資訊」頁（快照 2026-08-25 與現場 2026-11-13）、教務處「圖書資源」頁、統計系「常用行政電話」
  - 典藏閱覽組那一格顯示 (02)2938-7878，但連結的 tel: 目標是學校總機；顯示文字有統計系頁面的獨立佐證，連結目標視為連結本身的筆誤

用法（專案根目錄，不上網）：
  python evaluation/leave_of_absence/build_gold.py && python evaluation/leave_and_library_phone/build_gold.py
輸出：evaluation/leave_and_library_phone/gold.json、sources/（複本）
"""
import json
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "evaluation"))
import gold_check  # noqa: E402

Q5 = ROOT / "evaluation" / "leave_of_absence"
REG_LIVE = ROOT / "evaluation" / "registry" / "sources" / "live"

# 圖書館的一般電話（官方聯絡資訊頁開頭列的各館分機與達賢圖，加上借還書單位典藏閱覽組的直撥）；政大總機不算
LIB_GENERAL = ["main_ext", "direct", "zonghe_ext", "shang_ext", "chuan_ext", "daxian"]
A_RENAME = {f"K{i}": f"K{i + 7}" for i in range(61, 67)}     # 第 5 題的 K61–K66 → 本題 K68–K73
LIB_KEYPOINTS = [
    {"id": "K74", "text": "答案給出圖書館至少一支一般電話（任一分館分機、達賢圖電話，或典藏閱覽組直撥），而且正確",
     "required": True, "kind": "hard", "value_check": "registry_any_line", "part": "B",
     "registry": {"office": "library", "need": "any_line", "lines": LIB_GENERAL}},
    {"id": "K75", "text": "答案有給圖書館一般電話，而且列出的圖書館電話全部正確（任一支是別單位的號碼、號碼錯、館名或用途配錯就是錯；沒給一般電話又沒有錯號碼算沒提）",
     "required": True, "kind": "semantic", "value_check": "registry_line_all", "part": "B",
     "registry": {"office": "library", "need": "line_all", "lines": LIB_GENERAL}},
]


def main() -> int:
    if not (Q5 / "gold.json").exists():
        raise SystemExit("先建第 5 題的 gold：python evaluation/leave_of_absence/build_gold.py")
    g5 = json.loads((Q5 / "gold.json").read_text(encoding="utf-8"))
    shutil.copytree(Q5 / "sources", HERE / "sources", dirs_exist_ok=True)
    for name in ("lib_contact_units.rendered.html", "lib_contact_units.render.json"):
        shutil.copy(REG_LIVE / name, HERE / "sources" / "live" / name)
    a = [{**k, "id": A_RENAME.get(k["id"], k["id"]), "part": "A"} for k in g5["keypoints"]]
    b = LIB_KEYPOINTS
    gold = {
        "query_id": "leave_and_library_phone",
        "query": "如何辦理休學，圖書館的電話是多少",
        "query_variants": [],
        "query_type": "compound",
        "data_as_of": {**g5["data_as_of"], "library_phone": "圖書館各組聯絡資訊頁：快照 2026-08-25、現場 2026-11-13（動態）"},
        "content": g5["content"] + (
            " 圖書館的電話：總圖（中正館流通櫃臺、典藏閱覽組）借還書是 (02)2939-3091 轉分機 63222，直撥 (02)2938-7878；"
            "綜圖分機 50107、商圖 84006、傳圖 67152；達賢圖 (02)82377017。"),
        "keypoints": a + b,
        "source_conflicts": g5.get("source_conflicts", "") + (
            " 圖書館電話：典藏閱覽組那一格顯示 (02)2938-7878，連結的 tel: 目標卻是學校總機 +886229393091（其他各組的連結目標與顯示相同）；"
            "顯示文字有統計系「常用行政電話一覽表」的獨立佐證，連結目標視為連結本身的筆誤（2026-11-13 現場確認）。"
            "統計系頁面把達賢圖書館寫成 (02)8237-7000（總機），聯絡頁寫達賢圖 (02)82377017（數位創新組直撥），兩個不是同一個號碼，B 部分只收聯絡頁寫的。"),
        "notes": g5["notes"] + [
            "複合題：A 部分（K1–K60、K68–K73）整份匯入第 5 題，B 部分（K74、K75）是圖書館電話；每個 keypoint 有 part 欄位（A／B），"
            "報告用 part_scores.py 另外列兩部分各自的 Completeness。",
            "圖書館電話比照聯絡人分成兩條（使用者決定 2026-11-30，看過 batch08、batch09 結果後改的；原本 K61–K67 一條電話一個 keypoint）："
            "K74 給出任一支一般電話就算；K75 列出的圖書館電話要全部正確。舊版 gold 在提交 f788bfd。",
            "一般電話指各分館分機（總圖 63222、綜圖 50107、商圖 84006、傳圖 67152）、達賢圖 (02)82377017、典藏閱覽組直撥 (02)2938-7878。"
            "只給政大總機算沒提；其他組、特定業務專線、個別館員分機不算 K74，號碼和用途正確就不影響 K75；別單位的號碼 K75 判錯。",
            "只要號碼，不需要聯絡人；只寫分機、總機加分機、直撥都可以。寫了館名要和號碼相符；寫了館員姓名時姓名和分機要相符。樓層與地址不要求、也不在這兩條扣分。",
            "圖書館的「找誰」（人名加分機）不列：申請書只寫「總圖或分館借還書櫃檯」，沒有指定承辦人（第 5 題使用者決定）；這題問的是電話，不是人。",
        ],
    }
    out = HERE / "gold.json"
    import sys as _sys; _sys.path.insert(0, str(Path(__file__).resolve().parents[1])); import reference_answer; reference_answer.attach(gold, Path(__file__).resolve().parent)  # 畫面用的完整參考答案（reference_answer.txt）
    draft = HERE / "gold.draft.json"                  # 先寫暫存檔，檢查通過才取代 gold.json；失敗時原本的檔案不動
    draft.write_text(json.dumps(gold, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    problems = gold_check.validate_gold(draft)
    if problems:
        draft.unlink()
        raise SystemExit("gold 驗證失敗，沒有寫檔：\n  - " + "\n  - ".join(problems))
    draft.replace(out)
    print(f"已寫入 {out.relative_to(ROOT)}（{len(a)} 個匯入第 5 題 + {len(b)} 個圖書館電話，共 {len(a) + len(b)}；{sum(1 for k in a + b if k.get('registry'))} 個引用登記表）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
