"""The Docker documents must say what the repository really has: every variable, make flag and file they name exists, the README's setup uses the right
package list, and nothing in them looks like an address, an account or a key. Nothing here reads a model or a site."""
import os
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
DOCS = ["docs/docker.md", "docs/docker-operations.md"]


def text(*names):
    return "\n".join((ROOT / n).read_text(encoding="utf-8") for n in names)


def readme_setup() -> str:
    t = (ROOT / "README.md").read_text(encoding="utf-8")
    return t[t.index("## Setup"):t.index("## Live check")]


def configured_names() -> str:
    return text(".env.example", "compose.yaml", "compose.cloud.yaml", "compose.course.yaml", "compose.dev.yaml", "compose.hostnet.yaml", "Makefile")


VAR = re.compile(r"\b(OLLAMA_[A-Z_]+|OPENAI_[A-Z_]+|ANSWER_LANGUAGE_RULE|ANSWER_CACHE[A-Z_]*|QUESTION_TIMEOUT_SECONDS|MAX_RUNNING_QUESTIONS|MAX_QUEUED_QUESTIONS|QUEUE_WAIT_SECONDS|NETWORK_MTU|LLM_PROTOCOL|LLM_EXTRA|LIVE_[A-Z_]+|LLM_LOG|DATA_DIR|OUTPUT_DIR|INDEX_FILE|APP_UID|APP_GID|ASSISTANT_PORT|NCCU_NETWORK|NCCU_FTS_DB|"
                 r"ASSISTANT_FRONTEND_ORIGIN|LANGFUSE_TRACING_ENABLED)\b")


class DocsMatchTheRepositoryTest(unittest.TestCase):
    def test_every_variable_the_docs_name_is_set_somewhere_in_the_config(self):
        config = configured_names() + text("rag/settings.py")
        for name in sorted(set(VAR.findall(text(*DOCS) + readme_setup()))):
            self.assertIn(name, config, f"{name} is in the docs but not in .env.example, compose, the Makefile or rag/settings.py")

    def test_every_make_flag_the_docs_name_is_a_flag_of_the_makefile(self):
        mk = text("Makefile")
        for flag in sorted(set(re.findall(r"\b([A-Z_]+)=1\b", text(*DOCS) + readme_setup()))):
            if flag in ("LIVE_FETCH",):
                continue
            self.assertIn(f"$({flag})", mk, f"{flag}=1 is in the docs but the Makefile has no such flag")

    def test_every_file_of_the_repository_the_docs_name_exists(self):
        found = re.findall(r"`((?:docs|scripts|rag)/[A-Za-z0-9_./-]+\.(?:py|md|sh|yaml|txt))`|`(compose[a-z.]*\.yaml)`", text(*DOCS) + readme_setup())
        for a, b in found:
            name = a or b
            if name.endswith(".local.md"):                 # a note about one host, deliberately not in git
                continue
            self.assertTrue((ROOT / name).exists(), f"{name} is named in the docs and does not exist")

    def test_every_make_target_the_docs_name_exists(self):
        mk = text("Makefile")
        for target in sorted(set(re.findall(r"`make ([a-z][a-z-]*)", text(*DOCS) + readme_setup()))):
            self.assertRegex(mk, rf"(?m)^{target}:", f"make {target} is in the docs and not in the Makefile")


class ReadmeSetupTest(unittest.TestCase):
    def test_the_python_path_installs_the_assistant_list_and_never_the_old_one_alone(self):
        s = readme_setup()
        self.assertIn("pip install -r requirements-assistant.txt", s)
        self.assertNotIn("pip install -r requirements.txt\n", s)

    def test_the_gateway_snippet_forwards_only_config_and_ask(self):
        s = text("docs/docker-operations.md")
        self.assertIn("location = /assistant-api/config", s)
        self.assertIn("location = /assistant-api/ask", s)
        self.assertIn("location /assistant-api/ { return 404; }", s)
        self.assertNotIn("rewrite ^/assistant-api/(.*)$", s)

    def test_the_python_path_builds_the_index_and_the_docker_path_too(self):
        s = readme_setup()
        self.assertIn("python scripts/build_index.py", s)
        self.assertIn("make index", s)

    def test_the_package_the_old_list_lacks_is_in_the_one_the_readme_tells_to_install(self):
        self.assertIn("langchain-ollama", text("requirements-assistant.txt"))
        self.assertNotIn("langchain", text("requirements.txt").lower().replace("coursel" + "angchain", ""))


class NothingPrivateTest(unittest.TestCase):
    """The same idea as the course team's check-public.sh: no address, no account, no key in a document that gets shared."""

    def shared(self):
        return text(*DOCS) + readme_setup()

    def test_no_address_other_than_a_loopback_or_a_wildcard(self):
        allowed = {"127.0.0.1", "127.0.0.11", "0.0.0.0"}
        found = {ip for ip in re.findall(r"\b\d{1,3}(?:\.\d{1,3}){3}\b", self.shared()) if not ip.startswith("0.") or ip == "0.0.0.0"}
        self.assertEqual(found - allowed, set())

    def test_no_account_or_email_address(self):
        self.assertEqual(re.findall(r"[\w.+-]+@[\w-]+\.[\w.-]+", self.shared()), [])

    def test_nothing_shaped_like_a_key(self):
        self.assertEqual(re.findall(r"\b[0-9a-f]{32}\.[A-Za-z0-9_-]{20,}\b", self.shared()), [])           # the form of an Ollama key
        self.assertEqual(re.findall(r"\bsk-[A-Za-z0-9]{20,}\b", self.shared()), [])
        for line in self.shared().splitlines():
            m = re.search(r"OLLAMA_API_KEY=(\S+)", line)
            if m:
                self.assertIn(m.group(1).strip("`"), ("your_ollama_api_key_here", "dummy-key", ""), line)

    def test_the_host_notes_file_is_not_tracked(self):
        self.assertIn("docs/docker-operations.local.md", text(".gitignore").splitlines())


if __name__ == "__main__":
    unittest.main()
