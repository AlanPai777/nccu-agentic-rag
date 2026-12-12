# Shortcuts for the Docker setup. Needs Docker with Compose v2. See compose.yaml.
#
#   make index                 build the page index (once, about 20 minutes)
#   make up                    start the assistant         (CLOUD=1: the hosted Ollama, key from OLLAMA_API_KEY in .env.  LOCAL_MODEL=1: also a local Ollama.
#                                                           COURSE=1: join the course team's network and use their Ollama.  Not together with CLOUD=1.
#                                                           JOIN=1: only join the course team's network (with CLOUD=1: hosted model, their network).
#                                                           DEV=1: open 127.0.0.1:8001 for a front end on this host.  GPU=1: NVIDIA cards for Ollama)
#   make quickstart            index, then up
#   make ready                 show the container's health and what is missing (index, corpus)
#   make logs / make down
#   make cache-stats           how many answers the answer cache keeps, and one line for each question: how many answers, complete or how many more are needed (numbers only)
#   make cache-list            the same with the first 40 characters of each question (what users asked)
#   make cache-clear           empty the answer cache while it runs; make cache-clear Q="選課上限幾學分" empties one question
#   make limits                the limits in force (how many questions run at once, how long one may take); make limits MAX=50 TIMEOUT=600 changes them with no restart, CLEAR=1 removes the file

COMPOSE  ?= docker compose
FILES    := -f compose.yaml $(if $(CLOUD),-f compose.cloud.yaml) $(if $(COURSE),-f compose.course.yaml) $(if $(JOIN),-f compose.join.yaml) $(if $(DEV),-f compose.dev.yaml) $(if $(GPU),-f compose.gpu.yaml)
# The two choose a different model server, and the one named last would win without saying so.
$(if $(and $(CLOUD),$(COURSE)),$(error CLOUD=1 and COURSE=1 both choose the model server, use one of them))
PROFILES := $(if $(LOCAL_MODEL),--profile local-model)
DATA_DIR ?= ./data

.PHONY: help init build index up down logs ready quickstart cache-stats cache-list cache-clear limits

help:
	@sed -n '3,9p' Makefile

# A folder that does not exist yet is created by Docker as root, which the assistant cannot write to. Create them as the current user.
init:
	mkdir -p $(DATA_DIR)/index $(DATA_DIR)/cache

build:
	$(COMPOSE) $(FILES) build

index: init
	$(COMPOSE) $(FILES) --profile build-index run --rm indexer

up: init
	$(COMPOSE) $(FILES) $(PROFILES) up -d

down:
	$(COMPOSE) $(FILES) --profile local-model down

logs:
	$(COMPOSE) $(FILES) logs -f assistant

ready:
	$(COMPOSE) $(FILES) ps assistant
	$(COMPOSE) $(FILES) exec assistant python -m rag.readiness

quickstart: index up

cache-stats:
	$(COMPOSE) $(FILES) exec assistant python scripts/answer_cache.py stats

cache-list:
	$(COMPOSE) $(FILES) exec assistant python scripts/answer_cache.py stats --questions

cache-clear:
	$(COMPOSE) $(FILES) exec assistant python scripts/answer_cache.py clear $(if $(Q),--question "$(Q)")

# MAX = questions answered for real at once, QUEUE = how many may wait, WAIT = seconds one waits, TIMEOUT = seconds one question may take; none given shows the numbers in force, CLEAR=1 deletes the file
limits:
	$(COMPOSE) $(FILES) exec assistant python scripts/limits.py $(if $(CLEAR),clear,$(if $(or $(MAX),$(QUEUE),$(WAIT),$(TIMEOUT)),set $(if $(MAX),--max-running $(MAX)) $(if $(QUEUE),--max-queue $(QUEUE)) $(if $(WAIT),--queue-wait $(WAIT)) $(if $(TIMEOUT),--timeout $(TIMEOUT)),show))
