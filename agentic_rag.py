"""
agentic_rag.py
Graph assembly and command line for the agentic RAG pipeline, the production entry point. It has no node logic of
its own. It assembles the node functions in rag/agentic/ into a graph (build_graph), runs it (run) and offers the CLI.

It sits at the repo root next to rag/classic_rag.py, the separate classic RAG system. Both direct execution and module
invocation work without any sys.path patch, since the repo root is this file's own directory:
    python agentic_rag.py "如何辦理休學"
    python -m agentic_rag "出納組的電話" --subdomain aca
    python agentic_rag.py "選課上限幾學分" --stream
    python agentic_rag.py "如何辦理休學" --no-eval
"""

from __future__ import annotations

import sys

from langgraph.graph import StateGraph, START, END
from langgraph.prebuilt import ToolNode
from langfuse import observe, get_client

from rag.llm_client import get_active_model, PROVIDER
from rag.eval import print_score_report, QUERY_CRITERIA_MAP, EVAL_CRITERIA

from rag.agentic.state import AgentState
from rag.agentic.nodes.plan import plan_node, _after_plan
from rag.agentic.nodes.loop import rewrite_node, domain_router_node, agent_node, _after_agent, _after_tools
from rag.agentic.nodes.resource import resource_node, _after_resource
from rag.agentic.nodes.contact import contact_node
from rag.agentic.nodes.synthesis import synthesis_node
from rag.agentic.nodes.compound import multi_sub_query_node
from rag.capabilities.recent.agent import add_recent_loop, after_synthesis
from rag.agentic.nodes.self_eval import self_eval_node, _after_self_eval
from rag.agentic.logic.rewrite import _render_messages
from rag.agentic.tools import TOOLS
from rag.live.clock import today_taipei


def build_graph(checkpointer=None):
    g = StateGraph(AgentState)
    g.add_node("plan_node", plan_node)
    g.add_node("rewrite_node", rewrite_node)
    g.add_node("domain_router_node", domain_router_node)
    g.add_node("agent_node", agent_node)
    g.add_node("tools", ToolNode(TOOLS))
    g.add_node("resource_node", resource_node)
    g.add_node("contact_node", contact_node)
    g.add_node("synthesis_node", synthesis_node)
    g.add_node("self_eval_node", self_eval_node)
    g.add_node("multi_sub_query_node", multi_sub_query_node)

    g.add_edge(START, "plan_node")
    g.add_conditional_edges("plan_node", _after_plan,
                             {"knowledge": "rewrite_node", "resource": "resource_node",
                              "contact": "contact_node", "recent": "recent_node", "compound": "multi_sub_query_node"})
    g.add_edge("multi_sub_query_node", "synthesis_node")
    g.add_edge("rewrite_node", "domain_router_node")
    g.add_edge("domain_router_node", "agent_node")
    g.add_conditional_edges("agent_node", _after_agent, {"tools": "tools", "end": "synthesis_node"})
    g.add_conditional_edges("tools", _after_tools, {"resource": "resource_node", "contact": "contact_node", "rewrite": "rewrite_node", "end": "synthesis_node"})
    g.add_conditional_edges("resource_node", _after_resource, {"contact": "contact_node", "rewrite": "rewrite_node"})
    g.add_edge("contact_node", "rewrite_node")
    add_recent_loop(g, "synthesis_node")      # recent_node and its own loop
    g.add_conditional_edges("synthesis_node", after_synthesis, {"judge": "self_eval_node", "end": END})
    g.add_conditional_edges("self_eval_node", _after_self_eval,
                             {"end": END, "rewrite": "rewrite_node", "recent": "recent_agent_node", "plan": "plan_node"})

    return g.compile(checkpointer=checkpointer)


def initial_state(query: str, subdomain_hint: str | None = None, live: bool | None = None) -> AgentState:
    """Shared per-turn starting state -- used by both the CLI's run() (no
    checkpointer, always a fresh conversation) and server.py (checkpointer-
    backed, one call per turn on a possibly-existing thread_id). Kept in one
    place so a future field never gets added to one caller and silently
    missed in the other."""
    return {
        "query": query, "subdomain_hint": subdomain_hint, "query_type": None, "turn": 0, "rewritten": "",
        "stuck_turns": 0, "messages": [], "answer": None, "self_eval_note": None,
        "eval_rejects": 0, "today": today_taipei(), "live": live,
    }


@observe(name="agentic_rag.run")
def run(query: str, subdomain_hint: str | None = None, stream: bool = False, live: bool | None = None) -> dict:
    graph = build_graph()
    initial = initial_state(query, subdomain_hint, live)

    if stream:
        final_state = dict(initial)
        for update in graph.stream(initial, stream_mode="updates"):
            for node_name, delta in update.items():
                delta = delta or {}  # a node returning {} (e.g. domain_router_node's no-op turns) surfaces as None here
                print(f"[{node_name}] {list(delta.keys())}", file=sys.stderr)
                for k, v in delta.items():
                    if k == "messages":
                        final_state["messages"] = final_state.get("messages", []) + v
                    else:
                        final_state[k] = v
        return final_state

    return graph.invoke(initial)


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("query")
    parser.add_argument("--subdomain", default=None)
    parser.add_argument("--stream", action="store_true")
    parser.add_argument("--no-eval", action="store_true", help="跳過 eval 評分")
    parser.add_argument("--live", choices=("on", "off"), default=None,
                        help="這一題要不要查現場（預設不指定：只看環境變數 LIVE_FETCH，沒設就是不查；LIVE_FETCH=off 時一律不查）")
    args = parser.parse_args()

    print(f"[agentic_rag] model={get_active_model()}  provider={PROVIDER}", file=sys.stderr)

    result = run(args.query, subdomain_hint=args.subdomain, stream=args.stream,
                 live=None if args.live is None else args.live == "on")

    print(f"\n{'='*70}")
    print(f"Query: {args.query!r}")
    print(f"{'='*70}")
    print(_render_messages(result.get("messages", [])))
    print(f"\n最終答案 ({result.get('turn', 0)}輪):")
    answer = result.get("answer")
    print(answer)

    if not args.no_eval:
        # 用使用者輸入的原始查詢字串精確比對 QUERY_CRITERIA_MAP,不是用
        # plan_node 的 query_type 分類結果——plan_node 目前分類不穩定
        # （見這次對話對「校長是誰」的分析），拿它來挑 eval criteria 會讓
        # 分類錯誤連帶污染評分結果本身。沒有精確命中就 fall back 回預設的
        # EVAL_CRITERIA（休學），跟改動前的行為一致。
        criteria = QUERY_CRITERIA_MAP.get(args.query, EVAL_CRITERIA)
        print_score_report(answer, criteria)

    # Langfuse batches/sends traces on a background thread -- a short-lived
    # CLI process can exit before that flush happens, silently dropping the
    # trace. No-ops if LangFuse isn't configured (LANGFUSE_PUBLIC_KEY unset).
    get_client().flush()
