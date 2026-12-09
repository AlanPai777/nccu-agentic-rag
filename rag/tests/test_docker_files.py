"""The Docker files and the assistant's package list, checked without Docker, a network or a model. A build is a separate step (plan 4b)."""
import ast
import importlib.metadata as md
import re
import sys
import unittest
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent.parent
# Imported only by paths the image leaves out, see the header of requirements-assistant.txt
LEFT_OUT = {"fitz", "pytesseract", "PIL", "openai", "langchain_openai", "llama_index"}
ASSISTANT_CODE = ["rag/agentic", "rag/live", "rag/capabilities"]
ASSISTANT_FILES = ["server.py", "agentic_rag.py", "rag/router.py", "rag/domain_router.py", "rag/agent_tools.py", "rag/preprocess.py", "rag/keyword_store.py",
                   "rag/settings.py", "rag/index_tools.py", "rag/readiness.py", "rag/llm_client.py", "rag/skills/office_lookup_skill.py"]


def norm(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def requirement_names() -> list[str]:
    names = []
    for line in (ROOT / "requirements-assistant.txt").read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#"):
            names.append(line)
    return names


def third_party_imports() -> dict[str, str]:
    std = set(sys.stdlib_module_names)
    files = [p for d in ASSISTANT_CODE for p in (ROOT / d).rglob("*.py") if "/tests/" not in p.as_posix() and "/scripts/" not in p.as_posix()]
    files += [ROOT / f for f in ASSISTANT_FILES]
    found: dict[str, str] = {}
    for f in files:
        for n in ast.walk(ast.parse(f.read_text(encoding="utf-8"))):
            mods = [a.name for a in n.names] if isinstance(n, ast.Import) else [n.module] if isinstance(n, ast.ImportFrom) and n.level == 0 and n.module else []
            for m in mods:
                top = m.split(".")[0]
                if top not in std and top not in ("rag", "server", "agentic_rag"):
                    found.setdefault(top, f.relative_to(ROOT).as_posix())
    return found


class RequirementsTest(unittest.TestCase):
    def test_every_line_is_pinned_to_one_version(self):
        for line in requirement_names():
            self.assertRegex(line, r"^[A-Za-z0-9_.\-]+==[0-9][A-Za-z0-9_.\-]*$", line)

    def test_every_third_party_import_of_the_assistant_is_listed_or_knowingly_left_out(self):
        listed = {norm(line.split("==")[0]) for line in requirement_names()}
        owners = md.packages_distributions()
        for top, where in third_party_imports().items():
            if top in LEFT_OUT:
                continue
            dists = {norm(d) for d in owners.get(top, [])}
            self.assertTrue(dists & listed, f"{top} (imported in {where}) is not covered by requirements-assistant.txt")

    def test_the_parser_named_as_a_string_is_listed_too(self):
        # BeautifulSoup(..., "lxml") never imports lxml by name, so the scan above cannot see it
        self.assertIn("lxml", {norm(line.split("==")[0]) for line in requirement_names()})

    def test_the_package_the_old_list_lacked_is_here(self):
        self.assertIn("langchain-ollama", {norm(line.split("==")[0]) for line in requirement_names()})


class DockerfileTest(unittest.TestCase):
    def setUp(self):
        self.text = (ROOT / "Dockerfile").read_text(encoding="utf-8")

    def test_it_runs_as_a_user_that_is_not_root_with_one_server_process(self):
        self.assertRegex(self.text, r"(?m)^USER app$")
        cmd = re.search(r"(?m)^CMD (.*)$", self.text).group(1)
        self.assertIn("server:app", cmd)
        self.assertNotIn("--workers", cmd)

    def test_everything_it_copies_exists_and_nothing_secret_or_large_is_copied(self):
        for src in re.findall(r"(?m)^COPY (?:--chmod=\S+ )?(.+) \S+$", self.text):
            for item in src.split():
                self.assertTrue((ROOT / item).exists(), f"COPY of {item}, which does not exist")
                self.assertNotIn(item, (".env", "output", "data", ".", ".git"))

    def test_the_browser_version_follows_the_pinned_playwright(self):
        self.assertIn("playwright install --with-deps chromium", self.text)

    def test_the_entrypoint_script_exists_and_starts_the_command_it_is_given(self):
        sh = (ROOT / "docker" / "entrypoint.sh").read_text(encoding="utf-8")
        self.assertTrue(sh.startswith("#!/bin/sh"))
        self.assertIn('exec "$@"', sh)


class DockerIgnoreTest(unittest.TestCase):
    def test_secrets_and_the_large_folders_stay_out_of_the_build(self):
        lines = {ln.strip() for ln in (ROOT / ".dockerignore").read_text(encoding="utf-8").splitlines()}
        for must in (".env", "output", "data", ".git", "evaluation", "rag/fts_proto3.db"):
            self.assertIn(must, lines)
        self.assertIn("!.env.example", lines)

    def test_it_does_not_hide_anything_the_dockerfile_copies(self):
        lines = {ln.strip() for ln in (ROOT / ".dockerignore").read_text(encoding="utf-8").splitlines() if ln.strip() and not ln.startswith("#")}
        for needed in ("rag", "scripts", "server.py", "agentic_rag.py", "docker", "requirements-assistant.txt"):
            self.assertNotIn(needed, lines)


class ComposeTest(unittest.TestCase):
    def load(self, name):
        return yaml.safe_load((ROOT / name).read_text(encoding="utf-8"))

    def test_the_assistant_opens_no_port_on_the_host_by_default(self):
        self.assertNotIn("ports", self.load("compose.yaml")["services"]["assistant"])

    def test_the_dev_file_opens_the_loopback_only(self):
        ports = self.load("compose.dev.yaml")["services"]["assistant"]["ports"]
        self.assertEqual(len(ports), 1)
        self.assertTrue(ports[0].startswith("127.0.0.1:"), ports)

    def test_the_network_has_a_fixed_name_another_project_can_join(self):
        c = self.load("compose.yaml")
        self.assertEqual(c["networks"]["rag"]["name"], "nccu-rag")
        for svc in c["services"].values():
            self.assertEqual(svc["networks"], ["rag"])

    def test_the_index_is_mounted_read_only_and_the_corpus_too(self):
        vols = self.load("compose.yaml")["services"]["assistant"]["volumes"]
        self.assertTrue(any(v.endswith("/data/index:ro") for v in vols))
        self.assertTrue(any(v.endswith("/app/output:ro") for v in vols))

    def test_the_health_check_asks_ready(self):
        hc = self.load("compose.yaml")["services"]["assistant"]["healthcheck"]["test"]
        self.assertIn("/ready", " ".join(hc))

    def test_the_index_builder_and_the_local_model_only_start_when_asked(self):
        svc = self.load("compose.yaml")["services"]
        self.assertEqual(svc["indexer"]["profiles"], ["build-index"])
        self.assertEqual(svc["ollama"]["profiles"], ["local-model"])
        self.assertEqual(svc["ollama-pull"]["profiles"], ["local-model"])
        self.assertNotIn("depends_on", svc["assistant"])            # the hosted service needs no local Ollama

    def test_the_key_is_a_secret_file_and_not_an_environment_variable(self):
        """An environment variable shows in docker compose config and docker inspect, a secret file's content does not."""
        c = self.load("compose.yaml")
        env = c["services"]["assistant"]["environment"]
        self.assertNotIn("OLLAMA_API_KEY", env)
        self.assertEqual(env["OLLAMA_API_KEY_FILE"], "/run/secrets/ollama_api_key")
        self.assertEqual(c["services"]["assistant"]["secrets"], ["ollama_api_key"])
        self.assertIn("ollama_api_key", c["secrets"])
        self.assertEqual(env["OLLAMA_HOST"], "${OLLAMA_HOST:-http://ollama:11434}")

    def test_no_service_gets_the_key_through_the_environment(self):
        for name, svc in self.load("compose.yaml")["services"].items():
            self.assertNotIn("OLLAMA_API_KEY", svc.get("environment", {}), name)

    def test_the_secrets_folder_is_kept_out_of_git_and_out_of_the_image(self):
        self.assertIn("secrets/", (ROOT / ".gitignore").read_text(encoding="utf-8").splitlines())
        self.assertIn("secrets", (ROOT / ".dockerignore").read_text(encoding="utf-8").splitlines())

    def test_make_init_creates_the_empty_key_file_with_mode_600(self):
        mk = (ROOT / "Makefile").read_text(encoding="utf-8")
        self.assertIn("secrets/ollama_api_key", mk)
        self.assertIn("chmod 600", mk)

    def test_the_gpu_file_only_touches_ollama(self):
        self.assertEqual(list(self.load("compose.gpu.yaml")["services"]), ["ollama"])


if __name__ == "__main__":
    unittest.main()
