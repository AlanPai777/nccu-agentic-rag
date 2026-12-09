"""
rag/settings.py
Where the program reads the settings that differ from one machine to another: the path of the page index and the model server.

They come from environment variables (a `.env` file is read too), so that the same code runs on a developer's computer, in a container and on a server
without editing files. The defaults are the values the program has always used. Each function reads the environment when it is called, so a test can
change a variable and see the effect.
"""

from __future__ import annotations

import logging
import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

log = logging.getLogger("rag.settings")

ROOT = Path(__file__).resolve().parent.parent

# The index that search_texts and the domain router read. It is a copy built outside the repository's tracked files, so it has a fixed name here.
DEFAULT_FTS_DB = ROOT / "rag" / "fts_proto3.db"

# The values the model client used before they were gathered here: the hosted Ollama service and the model it serves under this name.
DEFAULT_OLLAMA_HOST = "https://ollama.com"
DEFAULT_OLLAMA_MODEL = "gemma4:31b-cloud"


def fts_db_path() -> Path:
    """The page index. `NCCU_FTS_DB` replaces the default, and a relative path is taken from the repository root, as the search tool always did.
    The result is absolute, so it no longer matters which directory the program is started from."""
    raw = os.environ.get("NCCU_FTS_DB", "").strip()
    if not raw:
        return DEFAULT_FTS_DB
    path = Path(raw).expanduser()
    return path if path.is_absolute() else ROOT / path


@dataclass(frozen=True)
class OllamaSettings:
    host: str
    model: str
    api_key: str = field(repr=False)        # never in repr(), so a log line or a traceback that prints the object does not print the key

    @property
    def headers(self) -> dict[str, str]:
        """The request header that carries the key, or none at all when there is no key. A local Ollama needs no key, and the header
        "Authorization: Bearer " with nothing after it is refused by httpx before the request is sent ("Illegal header value")."""
        key = self.api_key.strip()
        return {"Authorization": f"Bearer {key}"} if key else {}


def ollama_settings() -> OllamaSettings:
    """The model server. Pointing `OLLAMA_HOST` at a local server needs the model name of that server as well: the hosted service names the same
    model with a `-cloud` suffix. An empty key is how a local server is used, since it asks for no key.

    The key comes from the file named by `OLLAMA_API_KEY_FILE` when that file has content, otherwise from `OLLAMA_API_KEY`. The file is what Docker
    uses (compose `secrets:`), because an environment variable shows in `docker compose config` and `docker inspect`, a file's content does not.
    A relative path starts at the repository root. A file that cannot be read is reported in the log (the path, not the content) and the variable is used."""
    api_key = os.environ.get("OLLAMA_API_KEY", "")
    raw = os.environ.get("OLLAMA_API_KEY_FILE", "").strip()
    if raw:
        path = Path(raw).expanduser()
        path = path if path.is_absolute() else ROOT / path
        try:
            from_file = path.read_text(encoding="utf-8").strip()
        except OSError as e:
            log.warning("OLLAMA_API_KEY_FILE %s cannot be read (%s), using OLLAMA_API_KEY", path, type(e).__name__)
            from_file = ""
        if from_file:
            api_key = from_file
    return OllamaSettings(
        host=os.environ.get("OLLAMA_HOST", DEFAULT_OLLAMA_HOST),
        model=os.environ.get("OLLAMA_MODEL", DEFAULT_OLLAMA_MODEL),
        api_key=api_key,
    )
