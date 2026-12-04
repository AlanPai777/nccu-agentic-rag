"""
Offline tests of when the recent rules reach the answering prompt. The model is replaced by a recorder, so what is checked is the
prompt it would be given, not what it would answer.

Run from the repository root:  python -m unittest rag.capabilities.recent.tests.test_answer_rules
"""

import unittest
from datetime import date
from unittest import mock

from langchain_core.messages import AIMessage, HumanMessage, ToolMessage

from rag.agentic.nodes import synthesis
from rag.capabilities.recent import message


class PromptTest(unittest.TestCase):
    def prompt_for(self, messages, query="今天有什麼公告", query_type="recent"):
        seen = []

        def model(prompt):
            seen.append(prompt)
            return AIMessage(content="答")

        with mock.patch.object(synthesis, "_invoke_synthesis_llm", side_effect=model):
            result = synthesis.synthesis_node({"query": query, "query_type": query_type, "messages": messages})
        self.assertTrue(result["answer"].startswith("答"))
        return seen[0]

    def plain(self, messages, query):
        return synthesis._SYNTHESIS_PROMPT.format(query=query, history=synthesis._render_full_messages(messages))

    def test_a_question_without_a_recent_list_has_the_prompt_it_always_had(self):
        messages = [ToolMessage("get_page 取得 內文", tool_call_id="1"), HumanMessage("[辦公室聯絡資訊] 王小明")]
        self.assertEqual(self.prompt_for(messages, "如何辦理休學", "procedure"), self.plain(messages, "如何辦理休學"))
        self.assertEqual(self.prompt_for([], "如何辦理休學", "knowledge"), self.plain([], "如何辦理休學"))

    def test_a_recent_list_adds_the_rules_once_at_the_end(self):
        messages = [HumanMessage(message.live_off(date(2026, 11, 25)))]
        prompt = self.prompt_for(messages * 2)
        self.assertEqual(prompt, self.plain(messages * 2, "今天有什麼公告") + "\n\n" + message.ANSWER_RULES)
        self.assertEqual(prompt.count("寫法範例"), 1)

    def test_a_compound_question_that_holds_a_recent_list_has_them_too(self):
        messages = [HumanMessage(f"{message.HEADER} 查詢日 2026-11-25"), ToolMessage("get_page 取得 休學", tool_call_id="1")]
        self.assertTrue(self.prompt_for(messages, "如何辦理休學，今天有什麼公告", "compound").endswith(message.ANSWER_RULES))

    def test_only_a_message_that_opens_with_the_words_counts(self):
        for messages in ([HumanMessage(f"前文 {message.HEADER}")], [ToolMessage(f"{message.HEADER} 網頁內文", tool_call_id="1")]):
            self.assertNotIn("寫法範例", self.prompt_for(messages), messages)

    def test_the_rules_say_what_was_agreed(self):
        rules = message.ANSWER_RULES
        for words in ("不可當作近期公告或活動", "網站置頂", "不在問的期間內", "不要寫「沒有其他」「沒有更多」", "問的期間內沒有項目",
                      "必須告知同學", "未查到", "不要另外列「更多公告請見」", "#### ", "照抄",
                      "讀到的列表分頁與內頁", "段落標題用清單名稱", "公告清單的日期是發布日", "之後的分頁可能還有",
                      "不分期間內外", "兩者不可互換", "只示範有指定期間時的格式"):
            self.assertIn(words, rules)

    def test_the_words_the_rules_quote_are_the_words_the_message_writes(self):
        self.assertIn("不在問的期間內", message.ADDED)
        self.assertIn("不在問的期間內", message.PINNED_OUTSIDE)
        self.assertEqual(message.PINNED, "（網站置頂）")
        self.assertIn("沒有指定期間", message._period(None))


if __name__ == "__main__":
    unittest.main()
