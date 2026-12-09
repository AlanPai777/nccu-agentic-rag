# Shortcuts for the Docker setup. Needs Docker with Compose v2. See compose.yaml.
#
#   make index                 build the page index (once, about 20 minutes)
#   make up                    start the assistant         (LOCAL_MODEL=1: also a local Ollama.  DEV=1: open 127.0.0.1:8001 for a front end on this host.  GPU=1: NVIDIA cards for Ollama)
#   make quickstart            index, then up
#   make ready                 show the container's health and what is missing (index, corpus)
#   make logs / make down

COMPOSE  ?= docker compose
FILES    := -f compose.yaml $(if $(DEV),-f compose.dev.yaml) $(if $(GPU),-f compose.gpu.yaml)
PROFILES := $(if $(LOCAL_MODEL),--profile local-model)
DATA_DIR ?= ./data

.PHONY: help init build index up down logs ready quickstart

help:
	@sed -n '3,9p' Makefile

# A folder that does not exist yet is created by Docker as root, which the assistant cannot write to. Create them as the current user.
init:
	mkdir -p $(DATA_DIR)/index $(DATA_DIR)/cache
	@test -f secrets/ollama_api_key || (mkdir -p secrets && : > secrets/ollama_api_key && chmod 600 secrets/ollama_api_key && echo 'created an empty secrets/ollama_api_key (put the hosted Ollama key in it, or leave it empty for a local model)')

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
