"""
server.py
FastAPI service exposing agentic_rag.py's graph over SSE to
CourseLangChain-frontend's AssistantChat.vue page (VITE_ASSISTANT_API_BASE).

The final answer is picked out of stream_mode="messages" by langgraph_node, not by
CourseLangChain/app.py's "no tool_calls = final answer" heuristic. agentic_rag.py's graph
has several nodes that call an LLM, and only synthesis_node's output is meant to reach the user.

    python server.py
    uvicorn server:app --host 0.0.0.0 --port 8001
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import os
import re
import sys
import time
from dataclasses import dataclass

from dotenv import load_dotenv
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, StreamingResponse
from langchain_core.messages import AIMessage, AIMessageChunk, HumanMessage
from langgraph.checkpoint.memory import InMemorySaver
from langfuse import observe

from agentic_rag import build_graph, initial_state
from rag.agentic.compaction import compact_previous_turn
from rag.agentic.nodes.self_eval import _SELF_EVAL_MAX_TURN
from rag.capabilities.recent import registry as recent_registry
from rag.capabilities.recent.message import has_recent_message, suggested_questions
from rag import answer_cache, limits, readiness
from rag.live import config as live_config
from rag.live.sources import build_sources

load_dotenv()  # rag/agentic/nodes/loop.py already does this on import; kept for direct runs

log = logging.getLogger("rag.server")

app = FastAPI()

# The assistant page is a deliberately different host from the course-
# scheduling frontend (config/assistant.ts: "不同 host，所以不走 /api 的
# dev proxy") -- CORS is required here even though CourseLangChain's app.py
# doesn't need it (that one stays same-origin behind an nginx /api proxy).
_frontend_origins = [
    o.strip()
    for o in os.environ.get("ASSISTANT_FRONTEND_ORIGIN", "http://localhost:3001").split(",")
    if o.strip()
]
app.add_middleware(
    CORSMiddleware,
    allow_origins=_frontend_origins,
    allow_methods=["GET"],
    allow_headers=["*"],
)

# InMemorySaver must be a single instance shared across every request --
# it's the in-process store LangGraph's checkpointer reads/writes, so a
# per-request instance would never see a previous turn's state.
_graph = build_graph(checkpointer=InMemorySaver())

# SSE heartbeat interval, same rationale as CourseLangChain/app.py: the
# reverse proxy's read-timeout tracks silence between writes, not total
# request length, and inference can stay quiet for minutes at a time.
_HEARTBEAT_SEC = 15
_STREAM_DONE = object()  # sentinel distinct from a legitimate None chunk

# The status lines are the plain-text "說明行" of the front end's progress list (rag/live/events.py draws the action blocks: every tool
# action and the form/contact nodes already show up there with real pages, so the lines below only say what the blocks cannot -- what kind
# of question this is, where the search is narrowed to, what a page mentioned, that the data is enough). Nodes with nothing to add return
# None and send no line.
_QUERY_TYPE_LABEL = {
    "procedure": "辦理流程", "contact": "聯絡資訊", "resource": "表單與連結", "knowledge": "一般資訊", "recent": "近期公告與活動",
    "compound": "多個問題",
}
_DONE_WORDS = {"夠了", "够了", "足夠", "足够", "完成", "done"}

# Reuses the exact marker format rag/agentic/tools/page.py's get_page_tool
# already stamps onto its own return value when it detects a form/office
# reference (rag/agentic/logic/{form_extraction,office_detection}.py) --
# read-only here, purely for display. Doesn't change what the agent does
# with that text.
_FORM_MARKER_RE = re.compile(r"\[偵測到表單編號: ([^\]]+)\]")
_OFFICE_MARKER_RE = re.compile(r"\[偵測到辦公室: ([^\]]+)\]")
# domain_router_node's message (rag/agentic/nodes/loop.py): "1. aca（描述）— …" is its first candidate.
_FIRST_SUBDOMAIN_RE = re.compile(r"^1\. ([A-Za-z0-9.\-]+)（", re.M)
_MAX_LINE = 80


def _short(text: str) -> str:
    text = text.strip().split("\n")[0].strip()
    return text if len(text) <= _MAX_LINE else text[:_MAX_LINE - 1] + "…"


def _status_text(node_name: str, delta: dict) -> str | None:
    """One node update -> one plain-text status line for the progress list, or None when the node has nothing to add.

    Prefers text a node already generated for its own purposes (rewrite_node's `rewritten`, agent_node's reply text, self_eval's note) --
    "one LLM output, two consumers"  -- and otherwise composes a sentence from real data in `delta`
    (the question type, the narrowed site, the forms/offices a page mentioned). No extra LLM call (model-written narration is deliberately not done yet). None of this changes what any node returns to the graph."""
    if node_name == "plan_node":
        label = _QUERY_TYPE_LABEL.get(str(delta.get("query_type") or "").lower())
        return f"判斷問題類型：{label}" if label else "判斷問題類型"
    if node_name == "multi_sub_query_node":
        return "拆解成多個問題，逐一查詢"
    if node_name == "rewrite_node" and delta.get("rewritten"):
        return f"搜尋詞：{_short(delta['rewritten'])}"
    if node_name == "domain_router_node":
        msgs = delta.get("messages") or []
        if not msgs:
            return None
        text = str(msgs[-1].content)
        hit = _FIRST_SUBDOMAIN_RE.search(text)
        if hit:
            from rag.live.site_names import site_name
            host = hit.group(1) if "." in hit.group(1) else f"{hit.group(1)}.nccu.edu.tw"
            return f"縮小搜尋範圍：{site_name(host)}"
        return "不限定單一網站，搜尋全部網站" if "無（" in text else None
    if node_name in ("agent_node", "recent_agent_node"):
        # agent_node's docstring notes resp.content is generated as a side effect of the bind_tools() call and then discarded -- it is
        # already in delta["messages"]. Empty when the model replied with tool_calls only (then the action blocks speak for it).
        msgs = delta.get("messages") or []
        text = str(getattr(msgs[-1], "content", "") or "").strip() if msgs else ""
        if not text:
            return None
        return "資料已足夠，整理答案" if text.strip("。.!！ ") in _DONE_WORDS else _short(text)
    if node_name == "tools":
        # The tool actions are drawn as blocks. What a block cannot show is what the page MENTIONED.
        hits = []
        for m in delta.get("messages") or []:
            content = str(getattr(m, "content", "") or "")
            form_hit, office_hit = _FORM_MARKER_RE.search(content), _OFFICE_MARKER_RE.search(content)
            if form_hit:
                hits.append(f"表單 {form_hit.group(1)}")
            if office_hit:
                hits.append(f"辦公室 {office_hit.group(1)}")
        return f"頁面提到：{'；'.join(hits)}" if hits else None
    if node_name == "resource_node":
        msgs = delta.get("messages") or []
        hit = _OFFICE_MARKER_RE.search(str(getattr(msgs[-1], "content", "") or "")) if msgs else None
        return f"表單提到辦公室：{hit.group(1)}" if hit else None
    if node_name == "self_eval_node" and delta.get("self_eval_note"):
        # self_eval_node's three failure branches (Stage 1 checklist, 情況A, 情況B) don't all populate `messages` -- 情況B only sets
        # self_eval_note, the one signal common to all three, so it is the thing to key off.
        msgs = delta.get("messages") or []
        return _short(str(msgs[-1].content) if msgs else delta["self_eval_note"])
    return None                                           # contact_node, synthesis_node, …: their blocks / the answer speak for them


def _is_retry_signal(node_name: str, delta: dict, current_turn: int) -> bool:
    """True exactly when self_eval_node just rejected the draft synthesis_node
    answer AND the graph is actually about to retry -- the caller should then
    tell the frontend to file that draft into the thinking log and clear the
    answer area before the next synthesis_node run starts streaming its
    replacement.

    current_turn < _SELF_EVAL_MAX_TURN mirrors _after_self_eval's own ceiling
    check (rag/agentic/nodes/self_eval.py) exactly: on the terminal turn,
    self_eval_node can still reject (self_eval_note truthy) but
    _after_self_eval routes to "end" instead of back to rewrite_node/
    plan_node, so no replacement synthesis is ever coming. Without this
    guard, that terminal rejection still emitted "reset", wiping the last
    (possibly perfectly good) streamed answer with nothing left to refill
    it -- confirmed via a live repro against "資科系系主任" running all the
    way to turn 20 and leaving the frontend blank."""
    return (
        node_name == "self_eval_node"
        and bool(delta.get("self_eval_note"))
        and current_turn < _SELF_EVAL_MAX_TURN
    )


def _thread_config(session_id: str | None) -> dict:
    # No session_id -> one-off id, same "ephemeral = no memory" fallback
    # CourseLangChain/main.py's _base_config uses (a checkpointer-backed
    # graph raises without SOME thread_id).
    return {"configurable": {"thread_id": session_id or f"ephemeral-{os.urandom(8).hex()}"}}


def _live_available() -> bool:
    """False when the operator turned live off for the whole server (LIVE_FETCH=off, or anything unrecognised): the front end's switch is then
    greyed out and every question runs from the snapshot."""
    return os.environ.get("LIVE_FETCH", "").strip().lower() in ("", "on")


def _effective_live(param: str | None) -> bool:
    """The "查現場" choice for one question: /ask?live=on|off. The kill switch beats it. With no parameter (curl, an old client) LIVE_FETCH alone
    decides -- unset means off, so nothing reaches nccu.edu.tw by accident; the front end's switch starts "on" and always sends the parameter.
    Always an explicit bool, so a question that turns live off still records the pages it read (rag/live/hook.py)."""
    if not _live_available():
        return False
    choice = (param or "").strip().lower()
    if choice in ("on", "off"):
        return choice == "on"
    return live_config.live_enabled(None)


def _slow_text(seconds: float, live: bool) -> str:
    """The waiting notice for a threshold (rag/live/config.py SLOW_WARN_SECONDS, LIVE_SLOW_WARN_SECONDS). Warn only, never abort."""
    waited = f"{seconds / 60:g} 分鐘" if seconds >= 60 else f"{seconds:g} 秒"
    if seconds >= 300:
        if live:
            return f"已等待 {waited}，官網可能回應很慢或沒有回應。你可以按停止，之後再問一次，或關閉「查現場」改用資料庫的資料。"
        return f"已等待 {waited}，系統回應很慢。你可以按停止後再問一次。"
    if live:
        return f"已等待 {waited}，比平常久一些，仍在向官網確認資料，請再稍候。"
    return f"已等待 {waited}，比平常久一些，仍在處理，請再稍候。"


async def _put_sources(config: dict, queue: asyncio.Queue) -> None:
    """After the graph finished (self_eval may have sent synthesis round again, so only now is the answer final): the sources the answer
    was written from, built from the ledger markers in the thread's messages. A failure here must not spoil an answer that already streamed."""
    try:
        values = (await _graph.aget_state(config)).values
        await queue.put(build_sources(values.get("messages") or [], bool(values.get("live"))))
    except Exception as e:  # noqa: BLE001
        log.warning("sources event not sent: %s: %s", type(e).__name__, e)


async def _put_suggestions(config: dict, queue: asyncio.Queue) -> None:
    """The further questions of a recent answer, for the front end to draw as buttons. The answer's own text of them is appended by the
    program after the model finished, so it is never streamed. Nothing is sent when no list page was read."""
    try:
        values = (await _graph.aget_state(config)).values
        items = suggested_questions(values.get("messages") or [], recent_registry.load())
        if items:
            await queue.put({"type": "suggestions", "items": items})
    except Exception as e:  # noqa: BLE001
        log.warning("suggestions event not sent: %s: %s", type(e).__name__, e)


@observe(name="server.pump")
async def _pump(
    question: str, subdomain_hint: str | None, session_id: str | None, config: dict, queue: asyncio.Queue,
    live: bool | None = None,
) -> None:
    """Run one turn, push every SSE-worthy event into the queue.

    Exceptions are queued rather than handled here -- the SSE consumer
    (_generate) is the one place that knows how to format them for the
    frontend's `error` field, matching CourseLangChain/app.py's split.
    """
    from langfuse import get_client
    get_client().update_current_span(metadata={"session_id": session_id, "subdomain_hint": subdomain_hint})
    current_turn = 0  # tracks state["turn"] as the two search loops advance it, so
    # _is_retry_signal can mirror _after_self_eval's own ceiling check below
    try:
        if session_id:
            # Collapse the PREVIOUS turn's raw scratch before this new one
            # starts -- an ephemeral (session_id-less) thread is always
            # fresh, so skip the wasted checkpoint read for those.
            compact_previous_turn(_graph, config)
        state = initial_state(question, subdomain_hint, live)
        # Tells the front end what this question really runs with (the operator's switch may have overridden its request).
        await queue.put({"type": "meta", "live": live_config.live_enabled(live), "live_available": _live_available(),
                         "snapshot_date": live_config.SNAPSHOT_ASOF})
        async for stream_mode, payload in _graph.astream(
            state, config=config, stream_mode=["updates", "messages", "custom"]
        ):
            if stream_mode == "messages":
                chunk, metadata = payload
                # isinstance check matters here, not just langgraph_node --
                # synthesis_node's return value itself adds a *complete*
                # AIMessage to state["messages"] (Item E, so the next turn
                # can read the prior conclusion), and stream_mode="messages"
                # surfaces that addition too, not just live token deltas.
                # Without this check the full text streams once as genuine
                # AIMessageChunk deltas, then AGAIN whole as that plain
                # AIMessage -- confirmed via a live repro against "如何辦理
                # 休學" (small chunks throughout, one final chunk containing
                # the entire answer a second time).
                if (
                    isinstance(chunk, AIMessageChunk)
                    and metadata.get("langgraph_node") == "synthesis_node"
                    and chunk.content
                ):
                    await queue.put({"data": chunk.content})
            elif stream_mode == "custom":
                # Progress events from rag/live/events.py (tools and nodes: {"type":"step",...}). Forwarded as they come. A front end
                # that does not know a "type" ignores it.
                if isinstance(payload, dict) and payload.get("type"):
                    await queue.put(payload)
            elif stream_mode == "updates":
                for node_name, delta in payload.items():
                    delta = delta or {}
                    if node_name in ("rewrite_node", "recent_agent_node") and "turn" in delta:
                        current_turn = delta["turn"]
                    # Reset before the status line explaining why -- the
                    # frontend files the just-cleared draft into its
                    # thinking log labeled with that reason, so ordering
                    # them clear-then-explain reads correctly top to bottom.
                    if _is_retry_signal(node_name, delta, current_turn):
                        await queue.put({"type": "reset"})
                    # The 【資料狀態】 footer is no longer streamed as answer text -- the same information goes out as the
                    # "sources" event below. The footer stays in state["answer"] (self_eval's disclosure check, the CLI and eval read it).
                    text = _status_text(node_name, delta)
                    if text:
                        await queue.put({"type": "status", "text": text})
        await _put_sources(config, queue)
        await _put_suggestions(config, queue)
    except Exception as e:  # noqa: BLE001 -- formatted for the user by _generate
        await queue.put(e)
    finally:
        await queue.put(_STREAM_DONE)


# ---- answer cache (rag/answer_cache.py) --------------------------------------------------------------------------------------------------
# A question asked again is answered from the events recorded the first time, in about a second. Only here: the graph, the command line and
# the evaluation do not know about it.


@dataclass
class _CachePlan:
    mode: str                                   # off, skip, bypass, hit, similar or miss: also the value of the X-Answer-Cache response header
    key: str | None = None
    qhash: str | None = None
    hit: answer_cache.Hit | None = None
    store: bool = False                         # keep the answer if it turns out complete (miss and bypass)
    replace: bool = False                       # bypass: a full set makes room by dropping its oldest answer
    qtext: str | None = None                    # the question text, kept next to the answer only while similar questions are compared
    ctx: str | None = None                      # the key without the question: which stored questions this one may be compared with


_prompts_digest: str | None = None


def _prompts_hash() -> str:
    """One hash of every prompt that shapes an answer, so that changing any of them makes the stored answers unusable."""
    global _prompts_digest
    if _prompts_digest is None:
        from rag import router
        from rag.agentic.logic import answer_language, form_extraction, form_gate, office_detection, rewrite
        from rag.agentic.nodes import loop, self_eval, synthesis
        from rag.capabilities.recent import agent as recent_agent, message as recent_message
        from rag.skills import office_lookup_skill as skill
        texts = [synthesis._SYNTHESIS_PROMPT, loop._AGENT_SYSTEM, rewrite._REWRITE_PROMPT, rewrite._JUDGE_PROMPT, self_eval._SELF_EVAL_PROMPT,
                 form_gate._GATE_PROMPT, form_extraction._FORM_JUDGE_PROMPT, office_detection._OFFICE_JUDGE_PROMPT, skill._CONTACT_EXTRACT_PROMPT,
                 skill._UNIT_CONTACT_PROMPT, recent_agent.SYSTEM, recent_message.ANSWER_RULES, router._LLM_SYSTEM, answer_language.ANSWER_LANGUAGE_RULE]
        _prompts_digest = hashlib.sha256("\x00".join(texts).encode("utf-8")).hexdigest()[:16]
    return _prompts_digest


def _cache_context() -> dict:
    """What else, besides the question, decides which answer comes out."""
    from rag.agentic.logic.answer_language import language_rule_on
    from rag.agentic.nodes import loop
    return {"model": loop.ACTIVE_MODEL, "protocol": loop.PROTOCOL, "prompts": _prompts_hash(), "lang": language_rule_on(loop.PROTOCOL),
            "snapshot": live_config.SNAPSHOT_ASOF}


def _cache_log(what: str, **fields) -> None:
    """One line per question on stderr: what the cache did, numbers and words only, never the question."""
    print("[cache] " + " ".join([what] + [f"{k}={v}" for k, v in fields.items()]), file=sys.stderr, flush=True)


async def _judge_similar(question: str, options: list[str]) -> int:
    """Ask the model which stored question, if any, is the same as this one in other words: its number from 1, or 0. A model that is slow, fails or
    answers with anything but a number counts as 0. Runs the call in a thread so that the server keeps serving other questions meanwhile."""
    from rag import llm_client
    messages = answer_cache.judge_messages(question, options)
    try:
        reply = await asyncio.wait_for(asyncio.to_thread(llm_client.simple_chat, messages, 24), timeout=answer_cache.semantic_timeout())
    except Exception as e:  # noqa: BLE001 -- includes the timeout
        log.warning("similar question check not used: %s", type(e).__name__)
        return 0
    return answer_cache.parse_choice(reply, len(options))


async def _similar_hit(question: str, key: str, ctx: str) -> tuple[answer_cache.Hit | None, str | None]:
    """(a stored answer to a question that means the same, the key of that question). The key is given even without an answer: the
    question has fewer answers than it needs, and the new wording's answer is added to it. Nothing to ask about = no model call at all."""
    options = await asyncio.to_thread(answer_cache.candidates, ctx, exclude_key=key)
    if not options:
        return None, None
    started = time.monotonic()
    choice = await _judge_similar(question, [text for _, text in options])
    spent = time.monotonic() - started
    _cache_log("judge", candidates=len(options), choice=choice, seconds=f"{spent:.1f}")
    if not choice:
        return None, None
    chosen = options[choice - 1][0]
    return await asyncio.to_thread(answer_cache.lookup, chosen), chosen


async def _cache_plan(question: str, subdomain: str | None, session_id: str | None, live: bool, nocache: str | None) -> _CachePlan:
    """What the cache does for this question. Never raises: a problem here means no cache, not a failed question."""
    if not answer_cache.enabled():
        return _CachePlan("off")
    try:
        key, qhash = answer_cache.make_key(question, live=live, subdomain=subdomain, context=_cache_context())
        if key is None:
            return _CachePlan("off")
        if session_id:                                     # only the first question of a conversation: a later one depends on what came before
            values = (await _graph.aget_state(_thread_config(session_id))).values or {}
            if values.get("messages"):
                return _CachePlan("skip")
        similar = answer_cache.semantic_enabled()
        ctx = answer_cache.context_hash(live=live, subdomain=subdomain, context=_cache_context())
        text = question.strip() if similar and len(question.strip()) <= answer_cache.MAX_QUESTION_CHARS else None
        if (nocache or "").strip().lower() in ("1", "on", "true", "yes"):
            return _CachePlan("bypass", key, qhash, store=True, replace=True, qtext=text, ctx=ctx)
        hit = await asyncio.to_thread(answer_cache.lookup, key)
        if hit:
            return _CachePlan("hit", key, qhash, hit=hit)
        if text and await asyncio.to_thread(answer_cache.count, key) == 0:    # no stored question is the same: is one the same in other words?
            hit, chosen = await _similar_hit(text, key, ctx)
            if hit:
                return _CachePlan("similar", key, qhash, hit=hit)
            if chosen:                                     # the same question as a stored one that has too few answers: answer for real, add to it
                return _CachePlan("miss", chosen, qhash, store=True, qtext=text, ctx=ctx)
        return _CachePlan("miss", key, qhash, store=True, qtext=text, ctx=ctx)
    except Exception as e:  # noqa: BLE001
        log.warning("answer cache not used: %s: %s", type(e).__name__, e)
        return _CachePlan("off")


async def _restore_session(session_id: str | None, question: str, answer: str) -> None:
    """A played-back answer did not run the graph, so the conversation has no memory of it. Write the question and the answer into the thread as a
    finished turn would have left them, so that a follow-up question understands what it follows."""
    if not session_id:
        return
    try:
        await _graph.aupdate_state(_thread_config(session_id), {"query": question, "answer": answer,
                                   "messages": [HumanMessage(content=question), AIMessage(content=answer)]}, as_node="self_eval_node")
    except Exception as e:  # noqa: BLE001
        log.warning("conversation not updated after a cached answer: %s: %s", type(e).__name__, e)


async def _replay(hit: answer_cache.Hit, started: float | None = None):
    """The recorded events at the pace of a real answer that was quick: the process within a few seconds, the first character by
    ANSWER_CACHE_FIRST_SECONDS and everything done after about ANSWER_CACHE_TOTAL_SECONDS (rag/answer_cache.py replay_schedule). `started` is when the
    request reached the server (time.monotonic()): what has passed since (looking in the cache, the comparison with similar questions, writing the
    question into the conversation, waiting for a busy server) is taken off both, so the user waits about the set times however busy the server is.
    The first character is never sooner than REPLAY_MIN_LEAD_SECONDS after the playback begins, so that the process rows can be seen."""
    first, total = answer_cache.first_seconds(), answer_cache.total_seconds()
    elapsed = max(0.0, time.monotonic() - started) if started is not None else 0.0
    if first > 0 and total > 0 and elapsed > 0:
        first = max(answer_cache.REPLAY_MIN_LEAD_SECONDS, first - elapsed)
        total = max(first, total - elapsed)
    for delay, ev in answer_cache.replay_schedule(hit.events, first, total):
        if delay > 0:
            await asyncio.sleep(delay)
        yield f"data: {json.dumps(ev)}\n\n"
    yield f"data: {json.dumps({'data': 'SPECIAL_END_TOKEN'})}\n\n"


async def _store_answer(plan: _CachePlan, config: dict, recorded: list[dict]) -> None:
    """After a question was answered for real: keep the answer if it is a complete one."""
    try:
        values = (await _graph.aget_state(config)).values or {}
        recent = values.get("query_type") == "recent" or has_recent_message(values.get("messages") or [])
        ok, reason = answer_cache.storable(recorded, values.get("answer"), recent, allow_fallback=answer_cache.allow_fallback())
        if not ok:
            _cache_log("skip", reason=reason)
            return
        outcome = await asyncio.to_thread(answer_cache.store, plan.key, plan.qhash, recorded, values["answer"], replace_oldest=plan.replace, qtext=plan.qtext, ctx=plan.ctx)
        _cache_log("store", outcome=outcome, **({"fallback": "yes"} if answer_cache.uses_fallback(recorded) else {}))
    except Exception as e:  # noqa: BLE001
        log.warning("answer not stored: %s: %s", type(e).__name__, e)


def _error_event(exc: Exception) -> dict:
    """The event for a failure while answering. The front end treats a payload with `error` as an error report and shows that text under "technical
    details", so the field stays, but it holds only the exception's class name: the exception's own text can name a host, an address or a file path
    and anyone can read it in the browser. The full text and the traceback go to the server log."""
    log.error("answering failed: %s", exc, exc_info=exc)
    name = type(exc).__name__
    return {"data": f"抱歉，系統發生錯誤，暫時無法處理您的要求。（{name}）", "error": f"{name}（詳細內容記錄在伺服器日誌）"}


def _limit_log(what: str, **fields) -> None:
    """One line on stderr when a limit acts: numbers and words only, never the question."""
    print("[limit] " + " ".join([what] + [f"{k}={v}" for k, v in fields.items()]), file=sys.stderr, flush=True)


def _timeout_event(seconds: float) -> dict:
    """The event for a question that ran out of time. Same shape as an error event, so the front end shows it the way it shows any failure."""
    return {"data": "這一題花的時間太久，已停止。請換個說法，或稍後再試。", "error": f"QuestionTimeout（超過 {int(seconds)} 秒）"}


def _busy_event() -> dict:
    """The event for a question that found no place and no room to wait (rag/limits.py)."""
    return {"data": "目前使用的人較多，請稍後再試。", "error": "QuestionBusy"}


async def _generate(question: str, subdomain_hint: str | None, session_id: str | None, live: bool | None = None, cache: _CachePlan | None = None,
                    request_started: float | None = None):
    config = _thread_config(session_id)
    queue: asyncio.Queue = asyncio.Queue()
    limit = limits.question_timeout()            # 0.0: no limit
    limit_from = request_started if request_started is not None else time.monotonic()

    # A place first (rag/limits.py): with no limit set it is given at once. While the question waits, the connection stays open with the usual keepalive.
    task = asyncio.ensure_future(limits.admission.acquire(limit_from + limit if limit else None))
    refused: Exception | None = None
    slot = False
    waited = 0.0
    try:
        while True:
            done, _ = await asyncio.wait({task}, timeout=_HEARTBEAT_SEC)
            if done:
                break
            yield ": keepalive\n\n"
        waited = task.result()
        slot = True
    except (limits.Busy, limits.QuestionTimedOut) as e:
        refused = e
    finally:
        if not task.done():                      # the browser left while the question was waiting
            task.cancel()
        elif not slot and not task.cancelled() and task.exception() is None:     # a place was given at the moment the browser left
            limits.admission.release()
    if refused is not None:
        if isinstance(refused, limits.Busy):
            _limit_log("busy", reason=refused.reason, running=limits.admission.running, queued=len(limits.admission.waiters))
            yield f"data: {json.dumps(_busy_event())}\n\n"
        else:
            _limit_log("timeout", seconds=int(limit), while_waiting="yes")
            yield f"data: {json.dumps(_timeout_event(limit))}\n\n"
        yield f"data: {json.dumps({'data': 'SPECIAL_END_TOKEN'})}\n\n"
        return
    try:
        if waited >= 0.05:
            _limit_log("queued", waited=round(waited, 1))
        pump = asyncio.create_task(_pump(question, subdomain_hint, session_id, config, queue, live))
        started = time.monotonic()
        pending_warnings = list(live_config.SLOW_WARN_SECONDS)       # each threshold fires once, and only while no answer text has appeared
        answering = False
        recorded: list[dict] = []                # the events of this run, kept for the answer cache
        failed = False

        try:
            while True:
                wait = _HEARTBEAT_SEC
                if limit:
                    left = limit - (time.monotonic() - limit_from)
                    if left <= 0:                # checked on every pass, so a question that keeps sending events is held to it too
                        failed = True
                        _limit_log("timeout", seconds=int(limit))
                        yield f"data: {json.dumps(_timeout_event(limit))}\n\n"
                        break
                    wait = min(wait, left)       # wake up when the time is up, not up to a heartbeat later
                try:
                    item = await asyncio.wait_for(queue.get(), timeout=wait)
                except asyncio.TimeoutError:
                    item = None
                    if wait >= _HEARTBEAT_SEC:
                        yield ": keepalive\n\n"
                if isinstance(item, dict) and "data" in item:
                    answering = True
                while pending_warnings and not answering and time.monotonic() - started >= pending_warnings[0]:
                    secs = pending_warnings.pop(0)
                    yield f"data: {json.dumps({'type': 'slow', 'seconds': secs, 'text': _slow_text(secs, live_config.live_enabled(live))})}\n\n"
                if item is None:
                    continue

                if item is _STREAM_DONE:
                    break
                if isinstance(item, Exception):
                    failed = True
                    yield f"data: {json.dumps(_error_event(item))}\n\n"
                    continue
                if cache is not None and isinstance(item, dict):
                    recorded.append(item)
                yield f"data: {json.dumps(item)}\n\n"
        finally:
            # A closed SSE connection (tab closed mid-turn) should stop the
            # graph too, not keep burning turns nobody is listening to.
            pump.cancel()

        if cache is not None and cache.store and not failed:    # reached only when the stream ran to its end, not when the browser left
            await _store_answer(cache, config, recorded)
        yield f"data: {json.dumps({'data': 'SPECIAL_END_TOKEN'})}\n\n"
    finally:
        limits.admission.release()               # the place goes back however the question ended


@app.get("/config")
async def get_config():
    """What the front end needs before the first question: whether its "查現場" switch can work at all (the operator's LIVE_FETCH=off kill
    switch greys it out) and the date of the snapshot ("資料庫") the answers fall back on."""
    return {"live_available": _live_available(), "snapshot_date": live_config.SNAPSHOT_ASOF}


@app.get("/health")
def health():
    """The process is up. Checks nothing else, so it answers while the index is missing."""
    return {"status": "ok"}


@app.get("/ready")
def ready():
    """Whether questions can be answered: the page index is there, readable, a whole build and the corpus is present (rag/readiness.py).
    200 when every check passes, 503 with the failed checks and what to do otherwise. Reads local files only, sends no request and calls no model."""
    result = readiness.report(extra_info={"live_available": _live_available()})
    return JSONResponse(readiness.public_view(result), status_code=200 if result["ready"] else 503)


@app.get("/ask")
async def ask(question: str, session_id: str | None = None, subdomain: str | None = None, live: str | None = None, nocache: str | None = None):
    """SSE chat endpoint. `session_id` ties multi-turn context to a
    LangGraph thread_id; omit it for a one-off, memory-less question.
    `live=on|off`: whether this question confirms pages with nccu.edu.tw while it answers; omitted = LIVE_FETCH decides (unset: off).
    `nocache=1`: answer for real this time and refresh the answer cache with the result. The response header X-Answer-Cache says what the cache
    did: hit (played back), similar (the answer of a question that means the same), miss, bypass (nocache), skip (a follow-up question) or off."""
    started = time.monotonic()
    effective_live = _effective_live(live)
    plan = await _cache_plan(question, subdomain, session_id, effective_live, nocache)
    if plan.hit is not None:
        _cache_log(plan.mode, played=plan.hit.served, age_min=plan.hit.age_min)
        await _restore_session(session_id, question, plan.hit.answer)
        body = _replay(plan.hit, started)
    else:
        if plan.mode != "off":
            _cache_log(plan.mode)
        body = _generate(question, subdomain, session_id, effective_live, cache=plan if plan.store else None, request_started=started)
    return StreamingResponse(
        body,
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "Connection": "keep-alive", "X-Answer-Cache": plan.mode},
    )


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="0.0.0.0", port=8001)
