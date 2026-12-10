"""The language rule on the final answer's prompt and its switch. The model is replaced by a function that keeps the prompt it is given."""
import os
import unittest
from unittest import mock

os.environ.setdefault("LANGFUSE_TRACING_ENABLED", "false")

from langchain_core.messages import HumanMessage  # noqa: E402

from rag.agentic.logic import answer_language as al  # noqa: E402

QUERY = "選課上限幾學分"


class SwitchTest(unittest.TestCase):
    def on(self, value, protocol=None):
        env = {k: v for k, v in os.environ.items() if k != "ANSWER_LANGUAGE_RULE"}
        if value is not None:
            env["ANSWER_LANGUAGE_RULE"] = value
        with mock.patch.dict(os.environ, env, clear=True):
            return al.language_rule_on(protocol)

    def test_without_a_setting_only_the_openai_protocol_has_the_rule(self):
        for value in (None, "", "   "):
            with self.subTest(value=value):
                self.assertTrue(self.on(value, "openai"))
                self.assertFalse(self.on(value, "ollama"))
                self.assertFalse(self.on(value, None))

    def test_on_turns_it_on_for_every_protocol_in_any_case_and_with_spaces(self):
        for v in ("on", "ON", " On "):
            for protocol in ("openai", "ollama", None):
                with self.subTest(value=v, protocol=protocol):
                    self.assertTrue(self.on(v, protocol))

    def test_any_other_value_turns_it_off_even_for_openai(self):
        for v in ("off", "OFF", "0", "false", "no", "yes", "onn", "1"):
            for protocol in ("openai", "ollama"):
                with self.subTest(value=v, protocol=protocol):
                    self.assertFalse(self.on(v, protocol))

    def test_the_prompt_is_unchanged_when_off_and_gets_the_rule_at_the_end_when_on(self):
        with mock.patch.dict(os.environ, {"ANSWER_LANGUAGE_RULE": "off"}):
            self.assertEqual(al.with_language_rule("P", "openai"), "P")
        with mock.patch.dict(os.environ, {"ANSWER_LANGUAGE_RULE": "on"}):
            self.assertEqual(al.with_language_rule("P", "ollama"), "P\n\n" + al.ANSWER_LANGUAGE_RULE)

    def test_the_rule_says_what_was_agreed(self):
        for needle in ("原始問題", "繁體中文", "臺灣用語", "不得使用簡體字", "簡體字寫的問題", "英文"):
            self.assertIn(needle, al.ANSWER_LANGUAGE_RULE)


class SynthesisPromptTest(unittest.TestCase):
    """What synthesis_node really sends to the model, for each protocol."""

    def captured(self, messages, env_value, protocol):
        from rag.agentic.nodes import synthesis
        env = {k: v for k, v in os.environ.items() if k != "ANSWER_LANGUAGE_RULE"}
        if env_value is not None:
            env["ANSWER_LANGUAGE_RULE"] = env_value
        seen = []

        def fake(prompt):
            seen.append(prompt)
            return mock.Mock(content="答")

        with mock.patch.dict(os.environ, env, clear=True), mock.patch.object(synthesis, "PROTOCOL", protocol), \
                mock.patch.object(synthesis, "_invoke_synthesis_llm", side_effect=fake):
            synthesis.synthesis_node({"query": QUERY, "messages": messages})
        self.assertEqual(len(seen), 1)
        legacy = synthesis._SYNTHESIS_PROMPT.format(query=QUERY, history=synthesis._render_full_messages(messages))
        return seen[0], legacy, synthesis._RECENT_ANSWER_RULES

    MSGS = [HumanMessage(content="頁面內容")]

    def test_the_ollama_path_sends_exactly_the_prompt_the_node_always_sent(self):
        sent, legacy, _ = self.captured(self.MSGS, None, "ollama")
        self.assertEqual(sent, legacy)

    def test_the_openai_path_gets_the_rule_at_the_end_and_nothing_else_changes(self):
        sent, legacy, _ = self.captured(self.MSGS, None, "openai")
        self.assertEqual(sent, legacy + "\n\n" + al.ANSWER_LANGUAGE_RULE)

    def test_an_explicit_value_beats_the_protocol(self):
        sent, legacy, _ = self.captured(self.MSGS, "on", "ollama")
        self.assertEqual(sent, legacy + "\n\n" + al.ANSWER_LANGUAGE_RULE)
        sent, legacy, _ = self.captured(self.MSGS, "off", "openai")
        self.assertEqual(sent, legacy)

    def test_with_recent_announcement_rules_the_language_rule_comes_last(self):
        from rag.capabilities.recent.message import HEADER
        msgs = [HumanMessage(content=HEADER + " 一則公告")]
        sent, legacy, recent = self.captured(msgs, None, "openai")
        self.assertEqual(sent, legacy + "\n\n" + recent + "\n\n" + al.ANSWER_LANGUAGE_RULE)
        sent, legacy, recent = self.captured(msgs, None, "ollama")
        self.assertEqual(sent, legacy + "\n\n" + recent)


class OnlyTheFinalAnswerIsCoveredTest(unittest.TestCase):
    def test_no_other_prompt_carries_the_rule(self):
        from rag.agentic.logic import form_extraction, form_gate, office_detection, rewrite
        from rag.agentic.nodes import loop, self_eval, synthesis
        from rag.skills import office_lookup_skill as skill
        from rag.capabilities.recent import agent as recent_agent
        prompts = {
            "synthesis prompt": synthesis._SYNTHESIS_PROMPT, "rewrite": rewrite._REWRITE_PROMPT, "judge": rewrite._JUDGE_PROMPT,
            "agent": loop._AGENT_SYSTEM, "self eval": self_eval._SELF_EVAL_PROMPT, "form gate": form_gate._GATE_PROMPT,
            "form judge": form_extraction._FORM_JUDGE_PROMPT, "office judge": office_detection._OFFICE_JUDGE_PROMPT,
            "contact roster": skill._CONTACT_EXTRACT_PROMPT, "unit contact": skill._UNIT_CONTACT_PROMPT, "recent agent": recent_agent.SYSTEM,
        }
        for name, text in prompts.items():
            with self.subTest(prompt=name):
                self.assertNotIn("回答語言", text)


if __name__ == "__main__":
    unittest.main()
