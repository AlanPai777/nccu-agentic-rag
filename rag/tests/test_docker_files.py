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
LEFT_OUT = {"fitz", "pytesseract", "PIL", "llama_index"}
ASSISTANT_CODE = ["rag/agentic", "rag/live", "rag/capabilities"]
ASSISTANT_FILES = ["server.py", "agentic_rag.py", "rag/router.py", "rag/domain_router.py", "rag/agent_tools.py", "rag/preprocess.py", "rag/keyword_store.py",
                   "rag/settings.py", "rag/chat_model.py", "rag/index_tools.py", "rag/readiness.py", "rag/llm_client.py", "rag/skills/office_lookup_skill.py"]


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

    def test_the_access_log_is_off_because_the_question_is_in_the_url(self):
        """/ask?question=... would otherwise be written into docker logs by uvicorn, which is what the team's gateway also avoids."""
        cmd = re.search(r"(?m)^CMD (.*)$", self.text).group(1)
        self.assertIn("--no-access-log", cmd)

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
        class Loader(yaml.SafeLoader):          # compose's "!reset" tag (drop what the base file set) is not plain YAML
            pass
        Loader.add_constructor("!reset", lambda loader, node: None)
        return yaml.load((ROOT / name).read_text(encoding="utf-8"), Loader=Loader)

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

    def test_the_base_file_needs_no_key_and_passes_none(self):
        """A local model needs no key. A secret in the base file would make compose stop for everyone who has no OLLAMA_API_KEY."""
        c = self.load("compose.yaml")
        self.assertNotIn("secrets", c)
        self.assertNotIn("secrets", c["services"]["assistant"])
        self.assertNotIn("OLLAMA_API_KEY_FILE", c["services"]["assistant"]["environment"])
        self.assertEqual(c["services"]["assistant"]["environment"]["OLLAMA_HOST"], "${OLLAMA_HOST:-http://ollama:11434}")

    def test_the_cloud_file_takes_the_key_from_the_env_file_as_a_secret_file(self):
        """The key stays where a key belongs (.env). An environment variable would show in docker compose config and docker inspect, a secret file's
        content does not."""
        c = self.load("compose.cloud.yaml")
        self.assertEqual(c["secrets"]["ollama_api_key"], {"environment": "OLLAMA_API_KEY"})
        svc = c["services"]["assistant"]
        self.assertEqual(svc["secrets"], ["ollama_api_key"])
        self.assertEqual(svc["environment"]["OLLAMA_API_KEY_FILE"], "/run/secrets/ollama_api_key")
        self.assertEqual(svc["environment"]["OLLAMA_HOST"], "${OLLAMA_HOST:-https://ollama.com}")
        self.assertTrue(svc["environment"]["OLLAMA_MODEL"].endswith("-cloud}"))

    def test_no_compose_file_gives_the_key_to_a_container_as_an_environment_variable(self):
        for name in ("compose.yaml", "compose.cloud.yaml", "compose.dev.yaml", "compose.gpu.yaml", "compose.hostnet.yaml"):
            for svc_name, svc in (self.load(name).get("services") or {}).items():
                self.assertNotIn("OLLAMA_API_KEY", svc.get("environment") or {}, f"{name}: {svc_name}")

    def test_the_secrets_folder_stays_out_of_git_and_out_of_the_image(self):
        self.assertIn("secrets/", (ROOT / ".gitignore").read_text(encoding="utf-8").splitlines())
        self.assertIn("secrets", (ROOT / ".dockerignore").read_text(encoding="utf-8").splitlines())

    def test_make_up_cloud_adds_the_cloud_file_and_make_init_makes_no_key_file(self):
        mk = (ROOT / "Makefile").read_text(encoding="utf-8")
        self.assertIn("$(if $(CLOUD),-f compose.cloud.yaml)", mk)
        self.assertNotIn("ollama_api_key", mk)

    def test_the_host_network_file_is_for_tests_and_listens_on_the_loopback_only(self):
        """Sharing the host's network would otherwise open the server on every interface of the host."""
        svc = self.load("compose.hostnet.yaml")["services"]["assistant"]
        self.assertEqual(svc["network_mode"], "host")
        cmd = svc["command"]
        self.assertEqual(cmd[cmd.index("--host") + 1], "127.0.0.1")
        self.assertIn("TEST ONLY", (ROOT / "compose.hostnet.yaml").read_text(encoding="utf-8"))

    def test_every_way_of_starting_the_server_keeps_the_access_log_off(self):
        cmd = self.load("compose.hostnet.yaml")["services"]["assistant"]["command"]
        self.assertIn("--no-access-log", cmd)

    def test_the_live_log_setting_reaches_the_container(self):
        env = self.load("compose.yaml")["services"]["assistant"]["environment"]
        self.assertEqual(env["LIVE_LOG"], "${LIVE_LOG:-}")
        self.assertEqual(env["LLM_LOG"], "${LLM_LOG:-}")

    def test_the_openai_protocol_settings_reach_the_container_and_its_key_does_not(self):
        env = self.load("compose.yaml")["services"]["assistant"]["environment"]
        for name in ("LLM_PROTOCOL", "OPENAI_BASE_URL", "OPENAI_MODEL", "LLM_EXTRA"):
            self.assertEqual(env[name], "${%s:-}" % name)       # empty means unset: the Ollama default stays
        for name in ("compose.yaml", "compose.cloud.yaml", "compose.dev.yaml", "compose.gpu.yaml", "compose.hostnet.yaml", "compose.course.yaml", "compose.join.yaml"):
            for svc in (self.load(name).get("services") or {}).values():
                self.assertNotIn("OPENAI_API_KEY", svc.get("environment") or {}, name)

    def test_the_example_env_does_not_switch_the_protocol_on_and_quotes_the_json(self):
        text = (ROOT / ".env.example").read_text(encoding="utf-8")
        active = [ln.split("=", 1)[0] for ln in text.splitlines() if ln.strip() and not ln.lstrip().startswith("#") and "=" in ln]
        for name in ("LLM_PROTOCOL", "OPENAI_BASE_URL", "OPENAI_MODEL", "LLM_EXTRA", "OPENAI_API_KEY"):
            self.assertNotIn(name, active)
        self.assertIn("# LLM_EXTRA='{", text)

    def test_the_answer_language_switch_reaches_the_container_and_the_example_env_only_documents_it(self):
        env = self.load("compose.yaml")["services"]["assistant"]["environment"]
        self.assertEqual(env["ANSWER_LANGUAGE_RULE"], "${ANSWER_LANGUAGE_RULE:-}")        # empty is the default: on
        text = (ROOT / ".env.example").read_text(encoding="utf-8")
        self.assertIn("# ANSWER_LANGUAGE_RULE=off", text)
        active = [ln.split("=", 1)[0] for ln in text.splitlines() if ln.strip() and not ln.lstrip().startswith("#") and "=" in ln]
        self.assertNotIn("ANSWER_LANGUAGE_RULE", active)

    def test_the_network_mtu_is_an_option_that_defaults_to_dockers_own_1500(self):
        """The default is 1400, not Docker's 1500: a VPN or PPPoE path loses packets of 1500, so a container's request can wait for a minute or two."""
        net = self.load("compose.yaml")["networks"]["rag"]
        self.assertEqual(net["driver_opts"], {"com.docker.network.driver.mtu": "${NETWORK_MTU:-1400}"})
        self.assertEqual(net["name"], "nccu-rag")                       # another compose project joins it by this name
        text = (ROOT / ".env.example").read_text(encoding="utf-8")
        self.assertIn("# NETWORK_MTU=1300", text)
        active = [ln.split("=", 1)[0] for ln in text.splitlines() if ln.strip() and not ln.lstrip().startswith("#") and "=" in ln]
        self.assertNotIn("NETWORK_MTU", active)

    def test_the_answer_cache_settings_reach_the_container_and_nothing_in_the_example_env_is_switched_on(self):
        env = self.load("compose.yaml")["services"]["assistant"]["environment"]
        for name in ("ANSWER_CACHE", "ANSWER_CACHE_TTL", "ANSWER_CACHE_VARIANTS", "ANSWER_CACHE_VERSION", "ANSWER_CACHE_FIRST_SECONDS", "ANSWER_CACHE_TOTAL_SECONDS", "ANSWER_CACHE_SEMANTIC", "ANSWER_CACHE_SEMANTIC_TIMEOUT"):
            self.assertEqual(env[name], "${%s:-}" % name)            # empty means unset: the defaults of rag/answer_cache.py apply
        text = (ROOT / ".env.example").read_text(encoding="utf-8")
        active = [ln.split("=", 1)[0] for ln in text.splitlines() if ln.strip() and not ln.lstrip().startswith("#") and "=" in ln]
        for name in ("ANSWER_CACHE", "ANSWER_CACHE_TTL", "ANSWER_CACHE_VARIANTS", "ANSWER_CACHE_VERSION", "ANSWER_CACHE_FIRST_SECONDS", "ANSWER_CACHE_TOTAL_SECONDS"):
            self.assertNotIn(name, active)
            self.assertIn(f"# {name}=", text)

    def test_keeping_answers_that_fell_back_to_the_snapshot_reaches_the_container_and_is_off_in_the_example_env(self):
        env = self.load("compose.yaml")["services"]["assistant"]["environment"]
        self.assertEqual(env["ANSWER_CACHE_ALLOW_FALLBACK"], "${ANSWER_CACHE_ALLOW_FALLBACK:-}")        # empty means unset: not kept
        text = (ROOT / ".env.example").read_text(encoding="utf-8")
        active = [ln.split("=", 1)[0] for ln in text.splitlines() if ln.strip() and not ln.lstrip().startswith("#") and "=" in ln]
        self.assertNotIn("ANSWER_CACHE_ALLOW_FALLBACK", active)
        self.assertIn("# ANSWER_CACHE_ALLOW_FALLBACK=on", text)

    def test_the_limits_reach_the_container_and_none_is_switched_on_in_the_example_env(self):
        env = self.load("compose.yaml")["services"]["assistant"]["environment"]
        names = ("QUESTION_TIMEOUT_SECONDS", "MAX_RUNNING_QUESTIONS", "MAX_QUEUED_QUESTIONS", "QUEUE_WAIT_SECONDS")
        text = (ROOT / ".env.example").read_text(encoding="utf-8")
        active = [ln.split("=", 1)[0] for ln in text.splitlines() if ln.strip() and not ln.lstrip().startswith("#") and "=" in ln]
        for name in names:
            self.assertEqual(env[name], "${%s:-}" % name)                  # empty means unset: no limit, the defaults of rag/limits.py
            self.assertNotIn(name, active)
            self.assertIn(f"# {name}=", text)

    def test_make_limits_shows_sets_and_clears_the_limits_of_the_running_container(self):
        mk = (ROOT / "Makefile").read_text(encoding="utf-8")
        self.assertIn("limits:", mk)
        self.assertIn("scripts/limits.py", mk)
        for flag, option in (("MAX", "--max-running"), ("QUEUE", "--max-queue"), ("WAIT", "--queue-wait"), ("TIMEOUT", "--timeout")):
            self.assertIn(f"$(if $({flag}),{option} $({flag}))", mk)
        self.assertIn("$(if $(CLEAR),clear,", mk)

    def test_make_can_empty_the_answer_cache_of_the_running_container(self):
        mk = (ROOT / "Makefile").read_text(encoding="utf-8")
        self.assertIn("cache-clear:", mk)
        self.assertIn("cache-stats:", mk)
        self.assertIn("cache-list:", mk)
        self.assertIn("exec assistant python scripts/answer_cache.py stats --questions", mk)     # the list with the question text is a separate, deliberate command
        self.assertRegex(mk, r"\.PHONY:.*\bcache-list\b")
        self.assertIn("exec assistant python scripts/answer_cache.py clear", mk)          # a running container, so no restart is needed
        self.assertIn(".PHONY:", mk)

    def test_the_test_runner_keeps_the_answer_cache_off_so_that_no_test_is_served_an_old_answer(self):
        self.assertIn("ANSWER_CACHE=off", (ROOT / "scripts" / "run_tests.sh").read_text(encoding="utf-8"))

    def test_the_ollama_of_compose_gets_a_context_window_that_holds_a_whole_question(self):
        """A single call can carry 15,000 tokens or more, and an Ollama with the usual window of 4096 cuts the start of the prompt without saying so."""
        env = self.load("compose.yaml")["services"]["ollama"]["environment"]
        self.assertEqual(env["OLLAMA_CONTEXT_LENGTH"], "${OLLAMA_CONTEXT_LENGTH:-32768}")

    def test_the_example_env_leaves_the_model_server_to_the_defaults(self):
        """After "cp .env.example .env" the local Ollama of compose.yaml must still be the default, so the hosted host and model stay comments there."""
        active = [ln.split("=", 1)[0] for ln in (ROOT / ".env.example").read_text(encoding="utf-8").splitlines()
                  if ln.strip() and not ln.lstrip().startswith("#") and "=" in ln]
        self.assertNotIn("OLLAMA_HOST", active)
        self.assertNotIn("OLLAMA_MODEL", active)

    def test_the_course_file_joins_the_other_network_and_uses_their_ollama_by_its_internal_name(self):
        c = self.load("compose.course.yaml")
        svc = c["services"]["assistant"]
        self.assertEqual(svc["networks"]["nccu"]["aliases"], ["nccu-assistant"])
        self.assertIn("rag", svc["networks"])                      # still on its own network, the indexer and the dev port keep working
        self.assertEqual(c["networks"]["nccu"], {"name": "${NCCU_NETWORK:-nccu_default}", "external": True})
        self.assertEqual(svc["environment"]["OLLAMA_HOST"], "${OLLAMA_HOST:-http://nccu-llm.internal:11435}")
        self.assertEqual(svc["environment"]["OLLAMA_MODEL"], "${OLLAMA_MODEL:-gemma4:31b}")
        self.assertNotIn("ports", svc)
        self.assertNotIn("OLLAMA_API_KEY", svc["environment"])

    def test_the_course_file_does_not_use_the_container_name_of_their_tunnel(self):
        """An Ollama on loopback answers 403 to a Host header that is not localhost, an IP, or a name ending in .internal or .local."""
        text = (ROOT / "compose.course.yaml").read_text(encoding="utf-8")
        self.assertIn("nccu-llm.internal", text)
        self.assertNotIn("http://nccu-llm-tunnel", text)

    def test_make_up_course_adds_the_course_file_and_refuses_to_mix_with_cloud(self):
        mk = (ROOT / "Makefile").read_text(encoding="utf-8")
        self.assertIn("$(if $(COURSE),-f compose.course.yaml)", mk)
        self.assertIn("$(and $(CLOUD),$(COURSE))", mk)
        self.assertIn("$(error", mk)

    def test_the_join_file_only_joins_the_other_network(self):
        """It must not choose a model server: that is what makes CLOUD=1 and COURSE=1 exclusive, and JOIN=1 is for the case where they are not wanted together."""
        c = self.load("compose.join.yaml")
        svc = c["services"]["assistant"]
        self.assertEqual(list(c["services"]), ["assistant"])
        self.assertEqual(svc["networks"]["nccu"]["aliases"], ["nccu-assistant"])
        self.assertIn("rag", svc["networks"])
        self.assertEqual(c["networks"]["nccu"], {"name": "${NCCU_NETWORK:-nccu_default}", "external": True})
        self.assertEqual(set(svc), {"networks"})                  # no environment, no secrets, no ports: nothing about the model
        # the same network settings as the course file, so that both together (COURSE=1 JOIN=1) say the same thing
        course = self.load("compose.course.yaml")
        self.assertEqual(svc["networks"], course["services"]["assistant"]["networks"])
        self.assertEqual(c["networks"], course["networks"])

    def test_make_up_join_adds_the_join_file_and_can_be_used_with_cloud(self):
        mk = (ROOT / "Makefile").read_text(encoding="utf-8")
        self.assertIn("$(if $(JOIN),-f compose.join.yaml)", mk)
        self.assertNotIn("$(and $(CLOUD),$(JOIN))", mk)           # the two are meant to be used together
        self.assertIn("$(and $(CLOUD),$(COURSE))", mk)            # while CLOUD=1 with COURSE=1 is still refused
        self.assertIn("JOIN=1", mk.split("COMPOSE  ?=")[0])       # the header of the Makefile tells about it

    def test_the_gpu_file_only_touches_ollama(self):
        self.assertEqual(list(self.load("compose.gpu.yaml")["services"]), ["ollama"])


if __name__ == "__main__":
    unittest.main()
