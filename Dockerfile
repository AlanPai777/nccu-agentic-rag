# The assistant server (server.py) with the Chromium it uses to render pages. See plan/prep_before_refactor_plan.md.
#
#   docker build -t nccu-rag-assistant:local .
#
# The page index, the corpus (output/) and the live cache are NOT in the image: compose mounts them (compose.yaml).
ARG PYTHON_VERSION=3.14
FROM python:${PYTHON_VERSION}-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PLAYWRIGHT_BROWSERS_PATH=/opt/ms-playwright

WORKDIR /app

# Packages first, so a code change does not reinstall them.
COPY requirements-assistant.txt .
RUN pip install -r requirements-assistant.txt

# Chromium and the system libraries it needs. Runs as root here, the browser files are readable by every user.
RUN playwright install --with-deps chromium && rm -rf /var/lib/apt/lists/*

COPY rag ./rag
COPY scripts ./scripts
COPY server.py agentic_rag.py ./
COPY --chmod=755 docker/entrypoint.sh /usr/local/bin/entrypoint.sh

# Defaults for the paths compose mounts. Everything else is set from the environment (.env.example).
ENV NCCU_FTS_DB=/data/index/nccu-pages.fts5.sqlite \
    LIVE_CACHE_DIR=/data/cache

# Not root. compose can run it as another user (APP_UID, APP_GID) so that the mounted cache folder is writable.
RUN useradd --create-home --uid 1000 app && mkdir -p /data/index /data/cache && chown -R app /data
USER app

EXPOSE 8001
ENTRYPOINT ["/usr/local/bin/entrypoint.sh"]
# One process only: the conversation memory is in this process (InMemorySaver), a second worker would not see it.
# --no-access-log: /ask carries the question in its query string, and uvicorn's access log would write every question into "docker logs".
CMD ["uvicorn", "server:app", "--host", "0.0.0.0", "--port", "8001", "--no-access-log"]
