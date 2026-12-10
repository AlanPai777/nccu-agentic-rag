"""
rag/agentic/logic/answer_language.py
The language rule appended to the final answer's prompt (synthesis_node), and the switch for it.

Some models (Qwen3.8 on llama-server, which is reached through LLM_PROTOCOL=openai) answer in Simplified Chinese although the pages, the prompt and the
users are Traditional. The rule says which language to answer in, going by the original question. It is the last thing in the prompt because that is
where such an instruction works best, as with the recent-announcement rules. It is NOT part of `_SYNTHESIS_PROMPT`, so with the rule off the prompt
stays byte for byte what it was.

`ANSWER_LANGUAGE_RULE`: `on` turns the rule on and any other non-empty value (`off`, `0`, ...) turns it off, for every protocol. Unset or empty leaves
it to the protocol: on for `openai`, off for everything else (the Ollama path, gemma, keeps the prompt it always had). Read at call time.
Only the final answer is covered. The search keywords, the contact extraction and the other prompts are left as they were until a run shows they need it.
"""

from __future__ import annotations

import os

ANSWER_LANGUAGE_RULE = (
    "回答語言：依「原始問題」的語言回答。原始問題是中文（包含用簡體字寫的問題）時，一律使用繁體中文（臺灣用語），不得使用簡體字；"
    "原始問題是英文時，使用英文回答。"
)


def language_rule_on(protocol: str | None = None) -> bool:
    """Whether the rule is added. `protocol` is the one the graph uses (rag/settings.py `llm_protocol()`), which decides only when the variable is not set."""
    value = os.environ.get("ANSWER_LANGUAGE_RULE", "").strip().lower()
    if not value:
        return protocol == "openai"
    return value == "on"


def with_language_rule(prompt: str, protocol: str | None = None) -> str:
    """`prompt` with the rule at its end, or unchanged when the rule is off."""
    return prompt + "\n\n" + ANSWER_LANGUAGE_RULE if language_rule_on(protocol) else prompt
