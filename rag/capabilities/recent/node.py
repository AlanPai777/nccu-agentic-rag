"""
rag/capabilities/recent/node.py
The graph node for a question about recent news. It reads the preset list pages and puts one message about them into the
conversation, then hands over to the ordinary loop, so that the agent can open an item it wants to read and a question that was
sorted here by mistake is still answered.

It does the reading once per question. The graph can come back to the classification after the answer was judged, and a second copy
of the same list would only confuse the answer.
"""

from __future__ import annotations

from langchain_core.messages import HumanMessage
from langfuse import observe

from rag.agentic.state import AgentState
from rag.capabilities.recent import message, registry
from rag.capabilities.recent.collect import collect
from rag.capabilities.recent.timeintent import parse_window, resolve_today
from rag.live import events
from rag.live.config import live_enabled
from rag.live.hook import get_fetcher

PROGRESS_TITLE = "近期公告與活動"


def has_recent_message(messages: list) -> bool:
    return any(isinstance(m, HumanMessage) and str(m.content).startswith(message.HEADER) for m in messages)


@observe(name="recent_node")
def recent_node(state: AgentState) -> dict:
    # messages before the boundary belong to earlier turns of a conversation, whose list is not this question's
    this_turn = (state.get("messages") or [])[state.get("compacted_boundary") or 0:]
    if has_recent_message(this_turn):
        return {}

    today = resolve_today(state.get("today"))
    if not live_enabled(state.get("live")):
        return {"messages": [HumanMessage(content=message.live_off(today))]}

    window = parse_window(state["query"], today)
    pages = registry.preset_pages(registry.load())
    with events.group("page", PROGRESS_TITLE) as progress:      # progress events for the front end
        results = collect(pages, get_fetcher())
        for result in results:
            if result.ok:       # a page that was not read gets no row, the answer says why it is missing
                progress.row("done", url=result.page.list_url, title=result.page.unit, marker=message.marker(result))
    return {"messages": [HumanMessage(content=message.compose(results, window, today))]}
