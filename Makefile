# Shortcuts for the Docker setup. Needs Docker with Compose v2. See compose.yaml.
#
#   make index                 build the page index (once, about 20 minutes)
#   make up                    start the assistant         (CLOUD=1: the hosted Ollama, key from OLLAMA_API_KEY in .env.  LOCAL_MODEL=1: also a local Ollama.
#                                                           COURSE=1: join the course team's network and use their Ollama.  Not together with CLOUD=1.
#                                                           DEV=1: open 127.0.0.1:8001 for a front end on this host.  GPU=1: NVIDIA cards for Ollama)
#   make quickstart            index, then up
#   make ready                 show the container's health and what is missing (index, corpus)
#   make logs / make down

COMPOSE  ?= docker compose
FILES    := -f compose.yaml $(if $(CLOUD),-f compose.cloud.yaml) $(if $(COURSE),-f compose.course.yaml) $(if $(DEV),-f compose.dev.yaml) $(if $(GPU),-f compose.gpu.yaml)
# The two choose a different model server, and the one named last would win without saying so.
$(if $(and $(CLOUD),$(COURSE)),$(error CLOUD=1 and COURSE=1 both choose the model server, use one of them))
PROFILES := $(if $(LOCAL_MODEL),--profile local-model)
DATA_DIR ?= ./data

.PHONY: help init build index up down logs ready quickstart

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
