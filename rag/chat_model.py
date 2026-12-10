"""
rag/chat_model.py
The chat model of the agent graph for the OpenAI protocol, and the output limit for either protocol. The Ollama model is still built in
rag/agentic/nodes/loop.py (`_build_llm`), as before; which of the two the graph uses is `LLM_PROTOCOL` (rag/settings.py, default `ollama`).

`langchain_openai` is imported only when the OpenAI protocol is asked for, so the default path imports exactly what it always did.
"""

from __future__ import annotations

from rag.llm_usage import UsageCallback
from rag.settings import OpenAISettings

# Synthesis answers run long (1000-2000+ tokens), and the hosted Ollama API needs a positive limit (-1 is refused), so every answer call sets one.
ANSWER_TOKEN_LIMIT = 8192


def build_openai_llm(settings: OpenAISettings):
    """A ChatOpenAI for an OpenAI compatible server. `extra` goes into the request body (`extra_body`), which is how a llama-server is told
    `chat_template_kwargs`. `stream_usage` asks the server to report token counts in the stream, which the usage log and Langfuse read."""
    from langchain_openai import ChatOpenAI
    return ChatOpenAI(model=settings.model, base_url=settings.base_url, api_key=settings.api_key, extra_body=settings.extra or None,
                      stream_usage=True, callbacks=[UsageCallback(settings.model)])


def with_answer_limit(llm, protocol: str):
    """`llm` with the output limit set for its protocol: Ollama's `num_predict` option, or `max_tokens` for the OpenAI API."""
    if protocol == "openai":
        return llm.bind(max_tokens=ANSWER_TOKEN_LIMIT)
    return llm.bind(options={"num_predict": ANSWER_TOKEN_LIMIT})
