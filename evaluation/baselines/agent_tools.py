"""
evaluation/baselines/agent_tools.py

B2 of plan 13.22: an agent with tools and nothing else. The model decides by itself what to search, which page to read, whether to follow links
or fetch a form, and when it has enough; then the SAME synthesis step as the full system writes the answer.

Same as the full system (imported, not copied): the model, the tools grep_texts_tool, extract_links_tool and get_form_tool, the live layer
(apply_page), the page index, synthesis_node. Different on purpose:
  - the system prompt is the full system's `_AGENT_SYSTEM` with its 「自動化機制說明」 section cut out and nothing added (derive_prompt). That
    section tells the agent that forms and contact lists are fetched for it by graph nodes, which do not exist here. Whether the model uses
    get_form and the staff pages by itself, from the tool descriptions alone, is part of what this baseline measures.
  - search_texts takes the agent's own search words and returns the top 5 pages as a list, with what the full system's judge saw for each
    (subdomain, title, score, 200 characters), but no judge: the agent chooses.
  - get_page_tool is the full system's tool without the office detection (an LLM call whose marker only routes to contact_node). The line that
    lists form ids found in the page stays: it is a regular expression, and get_form needs the id.
  - no plan_node, no query rewrite, no domain router, no subdomain hint, no resource_node, no contact_node, no self_eval.
  - no turn cap of its own. It stops when the agent calls no tool, or when the last 3 tool rounds were the same call (the full system's
    doom-loop rule, its constant imported). The full system sets no recursion limit either, so both run under LangGraph's own default (in the
    installed 1.2.11 that is 10007 steps, env LANGGRAPH_DEFAULT_RECURSION_LIMIT; older versions had 25), which in practice means no cap. The
    only other safety net is the batch's per-question timeout (600 s). A GraphRecursionError or any other error is never caught here: the run
    is recorded as a failure.
"""
from __future__ import annotations

import json
from typing import Annotated

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage
from langchain_core.tools import tool
from langgraph.graph import END, START, StateGraph
from langgraph.prebuilt import InjectedState, ToolNode

from .base import SEARCH_TOP_K, TOP_PAGES, Baseline, distinct_pages, fts_path, page_header, read_page
from rag.agent_tools import extract_form_ids
from rag.agentic.logic.rewrite import _strip_md_links
from rag.agentic.nodes import loop as _loop
from rag.agentic.state import AgentState
from rag.agentic.tools.form import get_form_tool
from rag.agentic.tools.grep import grep_texts_tool
from rag.agentic.tools.page import extract_links_tool
from rag.keyword_store import KeywordStore

SECTION_START = "**自動化機制說明"
SECTION_END = "**範例1"


def derive_prompt(original: str) -> str:
    """The full system's agent prompt without the 「自動化機制說明」 section (from its heading up to the first example). Raises when the
    headings are not found exactly once each, so a change to the full system's prompt cannot pass unnoticed."""
    if original.count(SECTION_START) != 1 or original.count(SECTION_END) != 1:
        raise ValueError("the full system's agent prompt no longer has the expected section headings; re-check how B2's prompt is derived")
    a, b = original.index(SECTION_START), original.index(SECTION_END)
    if a >= b:
        raise ValueError("the automation section is not before the first example any more; re-check how B2's prompt is derived")
    return original[:a] + original[b:]


AGENT_SYSTEM = derive_prompt(_loop._AGENT_SYSTEM)


@tool
def search_texts(query: str) -> str:
    """BM25全文搜尋：給一個搜尋詞，回傳最相關的前5個頁面候選（子網域、標題、網址、前200字預覽，不是完整內容）。看起來有希望的候選，用get_page讀全文才能確認。"""
    hits = KeywordStore(db_path=fts_path()).search(query, top_k=SEARCH_TOP_K, subdomain=None)
    pages = distinct_pages(hits, TOP_PAGES)
    if not pages:
        return f"search_texts('{query}') 無候選結果"
    lines = [f"search_texts('{query}') 找到{len(pages)}筆候選:"]
    for i, c in enumerate(pages, start=1):
        preview = _strip_md_links(c.get("text_clean") or "")[:200]
        lines.append(f"{i}. [{c.get('subdomain', '')}] {c.get('title', '')} (score={c.get('bm25_score')})\n   URL: {c['url']}\n   {preview}")
    return "\n".join(lines)


@tool
def get_page_tool(url: str, state: Annotated[dict, InjectedState]) -> str:
    """取得已知URL的完整頁面內容。只在已有明確URL時呼叫。"""
    page = read_page(url, state.get("subdomain_hint"), state.get("live"))
    if "error" in page:
        return f"get_page 失敗: {page['error']}"
    text = page.get("text", "")
    header = page_header(page)
    form_ids = sorted(extract_form_ids(text))
    if form_ids:
        header += f"\n[偵測到表單編號: {', '.join(form_ids)}]"
    return f"{header}\n\n全文：\n{text}"


TOOLS = [search_texts, grep_texts_tool, get_page_tool, extract_links_tool, get_form_tool]
_llm_with_tools = _loop._llm.bind_tools(TOOLS)


def _invoke_agent(messages: list):
    return _llm_with_tools.invoke(messages)


def agent_node(state: AgentState) -> dict:
    messages = state["messages"]
    if not any(isinstance(m, SystemMessage) for m in messages):
        messages = [SystemMessage(content=AGENT_SYSTEM)] + messages
    return {"messages": [_invoke_agent(messages)]}


def _after_agent(state: AgentState) -> str:
    return "tools" if getattr(state["messages"][-1], "tool_calls", None) else "end"


def repeated_calls(messages: list) -> bool:
    """The full system's doom-loop rule (rag/agentic/nodes/loop.py::_after_tools): the last _MAX_STUCK tool rounds were all the same call."""
    ai = [m for m in messages if isinstance(m, AIMessage) and m.tool_calls]
    if len(ai) < _loop._MAX_STUCK:
        return False
    sigs = [tuple(sorted((tc["name"], json.dumps(tc["args"], sort_keys=True)) for tc in m.tool_calls)) for m in ai[-_loop._MAX_STUCK:]]
    return len(set(sigs)) == 1


def _after_tools(state: AgentState) -> str:
    return "end" if repeated_calls(state["messages"]) else "agent"


def build_graph():
    g = StateGraph(AgentState)
    g.add_node("agent", agent_node)
    g.add_node("tools", ToolNode(TOOLS))
    g.add_edge(START, "agent")
    g.add_conditional_edges("agent", _after_agent, {"tools": "tools", "end": END})
    g.add_conditional_edges("tools", _after_tools, {"agent": "agent", "end": END})
    return g.compile()


class AgentTools(Baseline):
    system_id = "agent_tools"

    def retrieve(self, state: dict) -> dict:
        start = HumanMessage(content=f"原始問題：{state['query']}\n\n請判斷下一步該做什麼。")
        final = build_graph().invoke({**state, "messages": [start]})       # no recursion_limit passed, like the full system; an error propagates
        messages = final["messages"]
        calls = [{"name": c["name"], "args": c["args"]} for m in messages if isinstance(m, AIMessage) for c in (m.tool_calls or [])]
        rounds = sum(1 for m in messages if isinstance(m, AIMessage) and m.tool_calls)
        stopped = "agent" if isinstance(messages[-1], AIMessage) and not messages[-1].tool_calls else "repeated_calls"
        return {"messages": messages, "turn": rounds,
                "baseline": {"system": self.system_id, "tool_rounds": rounds, "tool_calls": calls, "stopped_by": stopped}}


def run(query: str, live: bool | None = None) -> dict:
    return AgentTools().run(query, live=live)
