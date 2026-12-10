"""
rag/llm_usage.py
How many tokens each model call used, so that we can see how close a question comes to the model's context window.

Off by default. `LLM_LOG=info` (or `debug`) prints one line per model call to stderr:

    [llm] gemma4:31b-cloud prompt_tokens=3120 completion_tokens=212 seconds=4.8 source=agent_node

Only numbers, the model name and the name of the caller are written, never the question, the prompt or the answer.

Two places feed it: the chat model of the agent graph (a LangChain callback, see UsageCallback) and the raw client in rag/llm_client.py (it calls
`record` itself). Recording never raises: a failure here must not break a model call.
"""

from __future__ import annotations

import logging
import os
import threading
from typing import Any

from langchain_core.callbacks import BaseCallbackHandler

log = logging.getLogger("rag.llm")

_lock = threading.Lock()
_stats: dict[str, dict[str, int]] = {}
_handler: logging.Handler | None = None


def configure(level_name: str | None = None) -> logging.Handler | None:
    """Print the `rag.llm` logger to stderr when LLM_LOG is info, debug or warning. Returns the handler, or None when it stays off.
    The project configures no root logger, so without this the INFO lines would vanish. Calling it again does not add a second handler."""
    global _handler
    name = (os.environ.get("LLM_LOG", "") if level_name is None else level_name).strip().upper()
    if name not in ("DEBUG", "INFO", "WARNING"):
        return None
    if _handler is None:
        _handler = logging.StreamHandler()
        _handler.setFormatter(logging.Formatter("[llm] %(message)s"))
        log.addHandler(_handler)
    log.setLevel(getattr(logging, name))
    return _handler


def _num(value: Any) -> int | float | None:
    return value if isinstance(value, (int, float)) and not isinstance(value, bool) else None


def record(model: str, prompt_tokens: Any, completion_tokens: Any, seconds: Any = None, source: str = "") -> None:
    """One model call. Unknown numbers (None, or anything that is not a number) are left out."""
    try:
        p, c, s = _num(prompt_tokens), _num(completion_tokens), _num(seconds)
        if p is None and c is None:
            return
        with _lock:
            st = _stats.setdefault(str(model), {"calls": 0, "max_prompt": 0, "max_completion": 0, "total_prompt": 0})
            st["calls"] += 1
            st["max_prompt"] = max(st["max_prompt"], int(p or 0))
            st["max_completion"] = max(st["max_completion"], int(c or 0))
            st["total_prompt"] += int(p or 0)
        parts = [str(model)]
        if p is not None:
            parts.append(f"prompt_tokens={int(p)}")
        if c is not None:
            parts.append(f"completion_tokens={int(c)}")
        if s is not None:
            parts.append(f"seconds={s:.1f}")
        if source:
            parts.append(f"source={source}")
        log.info(" ".join(parts))
    except Exception:  # noqa: BLE001 -- never break a model call because of the log
        log.debug("could not record a model call", exc_info=True)


def stats() -> dict[str, dict[str, int]]:
    """Per model: number of calls, the largest prompt and completion seen, and the total of the prompts. Since the process started."""
    with _lock:
        return {m: dict(v) for m, v in _stats.items()}


def reset() -> None:
    with _lock:
        _stats.clear()


class UsageCallback(BaseCallbackHandler):
    """Attach to a LangChain chat model: `ChatOllama(..., callbacks=[UsageCallback()])`. The graph node that made the call (agent_node,
    synthesis_node...) is read from the metadata LangGraph passes when the call starts."""

    def __init__(self, model: str = "") -> None:
        self.model = model
        self._nodes: dict[Any, str] = {}

    def on_chat_model_start(self, serialized: Any, messages: Any, *, run_id: Any = None, metadata: dict | None = None, **kwargs: Any) -> None:
        try:
            self._nodes[run_id] = str((metadata or {}).get("langgraph_node") or "")
        except Exception:  # noqa: BLE001
            pass

    def on_llm_end(self, response: Any, *, run_id: Any = None, **kwargs: Any) -> None:
        try:
            node = self._nodes.pop(run_id, "")
            for generations in getattr(response, "generations", None) or []:
                for gen in generations:
                    msg = getattr(gen, "message", None)
                    usage = getattr(msg, "usage_metadata", None) or {}
                    meta = getattr(msg, "response_metadata", None) or {}
                    duration = _num(meta.get("total_duration"))
                    record(meta.get("model") or meta.get("model_name") or self.model,
                           usage.get("input_tokens"), usage.get("output_tokens"),
                           seconds=duration / 1e9 if duration is not None else None, source=node)
        except Exception:  # noqa: BLE001
            log.debug("could not read the usage of a model call", exc_info=True)


configure()
