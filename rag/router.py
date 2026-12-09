"""
rag/router.py
Two-layer query router for the Phase E LangGraph pipeline.

Layer 1: Keyword matching — deterministic, no LLM call
Layer 2: LLM fallback — for queries with no clear keyword signal

QueryType:
  PROCEDURE — multi-step procedure (休學, 復學, 離校...) → ProcedureSkill + moltke priority
  CONTACT   — office contact info (電話, 分機, email, 幾樓) → OfficeLookupSkill
  RESOURCE  — wants a specific form/document itself, not the whole process
              (休學申請表在哪裡下載) → resource_node (grep → form → direct link,
              no multi-step explanation)
  KNOWLEDGE — factual / regulation query (學分上限, 退費比例) → grep + get_page agent loop
  RECENT    — what is new on the university's sites in some period (今天有什麼公告, 最近的活動)
"""

from __future__ import annotations

import sys
from dataclasses import dataclass
from enum import Enum
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))  # so that `python rag/router.py` can still import `rag`

from rag.capabilities.recent.timeintent import has_time_expression


class QueryType(str, Enum):
    PROCEDURE = "procedure"
    CONTACT   = "contact"
    RESOURCE  = "resource"
    KNOWLEDGE = "knowledge"
    RECENT    = "recent"


@dataclass
class RouteResult:
    query_type: QueryType
    method: str  # "keyword" or "llm"


# ── Layer 1 keyword lists ────────────────────────────────────────────────────

_PROCEDURE_KEYWORDS = [
    # How-to phrasing
    "如何辦理", "如何申請", "怎麼辦理", "怎麼申請",
    "辦理流程", "申請流程", "辦理手續", "申請步驟",
    "辦理程序", "申請程序",
    # Academic status changes (always multi-step)
    "休學", "復學", "退學", "轉學",
    # Other procedure topics
    "請假", "離校", "畢業申請", "延畢", "補辦",
]

_CONTACT_KEYWORDS = [
    # Phone / extension
    "電話", "分機", "聯絡電話",
    # How to contact
    "怎麼聯絡", "如何聯絡", "聯絡方式",
    # Email
    "email", "信箱", "e-mail",
    # Location
    "幾樓", "在哪裡", "在哪", "地址", "辦公室在",
    # Office hours
    "辦公時間", "上班時間",
]

# Wants the artifact itself (a downloadable form), not the process it's part
# of — distinguishes "休學申請表在哪裡下載" (RESOURCE) from "如何辦理休學"
# (PROCEDURE), which structurally overlap on "在哪裡"/"下載"-adjacent phrasing
# with CONTACT's own "在哪裡"/"在哪" keywords. Ties across categories fall
# through to the LLM layer (see _keyword_route) rather than trying to make
# the keyword layer perfectly disambiguate every case — same "keyword first,
# LLM only when ambiguous" principle already used for PROCEDURE vs CONTACT.
_RESOURCE_KEYWORDS = [
    "在哪裡下載", "去哪裡下載", "哪裡下載", "在哪下載", "去哪下載",
    "在哪裡拿", "去哪裡拿", "哪裡拿",
    "在哪裡領", "去哪裡領", "哪裡領",
    "在哪裡索取", "哪裡索取",
    "下載連結", "下載點", "下載",
]

# What is being asked about when a question is about news. A word from this list counts only together with a time expression,
# so that "最新的休學辦法" (a time word, no such topic) and "學生活動中心的電話" (such a word, no time) are not read as news.
_RECENT_CONTENT_WORDS = ["新消息", "消息", "公告", "活動", "講座", "更新", "新聞"]

# KNOWLEDGE is the default — no keyword list needed


# ── Layer 1: deterministic keyword matching ──────────────────────────────────

def _recent_hits(query: str) -> int:
    """1 when the question names both a time and something that gets announced, otherwise 0. It is one hit however many words match,
    so a question that also clearly asks for something else is a tie and goes to the LLM layer."""
    return int(any(word in query for word in _RECENT_CONTENT_WORDS) and has_time_expression(query))


def _dedupe_substring_matches(matched: list[str]) -> list[str]:
    """
    Drop a matched keyword if it's a substring of another matched keyword
    in the same list (e.g. "在哪" matched inside "在哪裡") — otherwise the
    same textual signal gets counted twice and skews proc_hits/cont_hits.
    """
    return [kw for kw in matched if not any(kw != other and kw in other for other in matched)]


def _keyword_route(query: str) -> QueryType | None:
    """
    Return QueryType if keyword signal is clear; None if ambiguous.
    Ties (2+ categories with the same top hit count) → None, let LLM decide.
    """
    q = query  # keep original case for Chinese matching

    proc_matched = _dedupe_substring_matches([kw for kw in _PROCEDURE_KEYWORDS if kw in q])
    cont_matched = _dedupe_substring_matches([kw for kw in _CONTACT_KEYWORDS   if kw in q])
    res_matched  = _dedupe_substring_matches([kw for kw in _RESOURCE_KEYWORDS if kw in q])
    hits = {
        QueryType.PROCEDURE: len(proc_matched),
        QueryType.CONTACT:   len(cont_matched),
        QueryType.RESOURCE:  len(res_matched),
        QueryType.RECENT:    _recent_hits(q),
    }
    best_type, best_hits = max(hits.items(), key=lambda kv: kv[1])
    if best_hits == 0:
        return None  # no signal at all — ambiguous
    if list(hits.values()).count(best_hits) > 1:
        return None  # tie between 2+ categories — ambiguous
    return best_type


# ── Layer 2: LLM fallback ────────────────────────────────────────────────────

_LLM_SYSTEM = "你是 NCCU 學術事務 Q&A 系統的 query router，只回傳一個詞。"

_LLM_USER = """將以下問題分類為五種類型之一：
- procedure：需要完整辦理流程說明（如休學、復學、退學怎麼辦、要跑哪些手續）
- contact：詢問聯絡資訊（電話、分機、email、地址、樓層、辦公時間）
- resource：只是想要一份特定表單/文件本身（下載連結、去哪裡拿），不是要問完整辦理流程
           （例如「休學申請表在哪裡下載」是 resource，「如何辦理休學」是 procedure）
- knowledge：詢問法規、政策、事實（學分上限、退費比例、畢業條件等）
- recent：詢問網站上今天或最近有什麼新的公告、消息、活動、講座
          （例如「今天有什麼公告」是 recent，「最新的休學辦法是什麼」是 knowledge）

只回傳一個詞：procedure / contact / resource / knowledge / recent

問題：{query}"""


def _llm_route(query: str) -> QueryType:
    from rag.llm_client import chat_with_tools

    content, _ = chat_with_tools(
        messages=[{"role": "user", "content": _LLM_USER.format(query=query)}],
        tools=[],
        system_prompt=_LLM_SYSTEM,
        max_tokens=10,
    )
    text = (content or "").strip().lower()
    if "recent" in text:
        return QueryType.RECENT
    if "resource" in text:
        return QueryType.RESOURCE
    if "procedure" in text:
        return QueryType.PROCEDURE
    if "contact" in text:
        return QueryType.CONTACT
    return QueryType.KNOWLEDGE


# ── Public API ───────────────────────────────────────────────────────────────

def route(query: str, use_llm_fallback: bool = True) -> RouteResult:
    """
    Classify a query into one of the QueryType values.

    Args:
        query:            The user's natural-language question.
        use_llm_fallback: If False, ambiguous queries default to KNOWLEDGE
                          (useful for smoke tests that should not make API calls).
    """
    layer1 = _keyword_route(query)
    if layer1 is not None:
        return RouteResult(query_type=layer1, method="keyword")

    if use_llm_fallback:
        return RouteResult(query_type=_llm_route(query), method="llm")

    return RouteResult(query_type=QueryType.KNOWLEDGE, method="default")


# ── Smoke test ───────────────────────────────────────────────────────────────

if __name__ == "__main__":
    _TESTS = [
        # Expected: PROCEDURE
        ("如何辦理休學",         QueryType.PROCEDURE),
        ("如何申請復學",         QueryType.PROCEDURE),
        ("退學的流程是什麼",     QueryType.PROCEDURE),
        ("離校手續怎麼辦",       QueryType.PROCEDURE),
        # Expected: CONTACT
        ("出納組的電話是幾號",   QueryType.CONTACT),
        ("住宿組在幾樓",         QueryType.CONTACT),
        ("生僑組 email",         QueryType.CONTACT),
        ("國合處聯絡方式",       QueryType.CONTACT),
        # Expected: RESOURCE
        ("休學申請表在哪裡下載", QueryType.RESOURCE),
        ("退學申請書下載連結",   QueryType.RESOURCE),
        ("復學表格去哪裡拿",     QueryType.RESOURCE),
        # Expected: KNOWLEDGE
        ("選課最多可以修幾學分", QueryType.KNOWLEDGE),
        ("退費比例是多少",       QueryType.KNOWLEDGE),
        ("畢業條件有哪些",       QueryType.KNOWLEDGE),
        # Expected: RECENT
        ("今天有什麼公告",       QueryType.RECENT),
        ("最近有什麼活動",       QueryType.RECENT),
        ("政大最新消息",         QueryType.RECENT),
        # A time word without anything that gets announced stays what it was
        ("最新的休學辦法是什麼", QueryType.PROCEDURE),
    ]

    print(f"{'Query':<24} {'Expected':<12} {'Got':<12} {'Method':<8} {'OK'}")
    print("-" * 70)
    passed = 0
    for query, expected in _TESTS:
        result = route(query, use_llm_fallback=False)
        ok = "✓" if result.query_type == expected else "✗"
        if result.query_type == expected:
            passed += 1
        print(f"{query:<24} {expected.value:<12} {result.query_type.value:<12} {result.method:<8} {ok}")

    print(f"\n{passed}/{len(_TESTS)} passed (keyword layer only, no LLM)")
