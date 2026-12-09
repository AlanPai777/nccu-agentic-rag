"""
各題建置程式共用的聯絡人配對 keypoint（使用者決定 2026-11-30）：每個聯絡人 keypoint 後面配一條「列出的承辦人全部正確」。
判法見 run-eval-question 的 judging-rules「聯絡人與配對 keypoint」。
"""
PAIR_NOTE = "2026-11-30：每個聯絡人 keypoint 後面加了一條配對 keypoint（pair_of 指原條目；任一組錯判 wrong，只給代表線或沒列算沒提）；聯絡人以現場資料為準。"


def pair(kid: str, name: str, office: str, pair_of: str, conditional: bool = False) -> dict:
    """name 是題目裡稱呼單位的寫法（如「住宿組」）；conditional = 答案提到該單位才適用，和原條目一致。"""
    cond = f"答案提到{name}"
    lead = f"{cond}時，有列出" if conditional else "答案有列出"
    kp = {"id": kid, "text": f"{lead}{name}承辦人（姓名或職稱加分機），而且列出的每一組都正確。列幾位都可以；任一組錯就是錯；只給代表線或沒有列承辦人算沒提",
          "required": True, "kind": "semantic", "value_check": "registry_pair",
          "registry": {"office": office, "need": "pair", **({"conditional": True} if conditional else {})}, "pair_of": pair_of}
    if conditional:
        kp["applies_if"] = cond
    return kp
