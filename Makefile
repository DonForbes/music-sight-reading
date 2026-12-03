# Build, test and run the sight-reading trainer from source. Run `make` for the target list.
#   make up                     # rebuild images and start the stack with a local Temporal dev server
#   make up LOCAL_TEMPORAL=0    # use the Temporal service from temporal.toml / .env instead

# 1 = also run the Temporal dev server from compose.yaml (the local-temporal profile).
LOCAL_TEMPORAL ?= 1
# Dev server address used by `make dev-backend`, `make dev-composer` and `make temporal-setup`.
TEMPORAL_ADDRESS ?= localhost:7233
# Temporal Cloud settings for `make temporal-setup-cloud`. By default the account (the suffix of
# your namespaces, e.g. a2dd6), the project and the region come from your Cloud deployment's
# settings in the git-ignored k8s/local/temporal.env; the region is only needed to create a namespace.
CLOUD_SETTINGS := k8s/local/temporal.env
TEMPORAL_ACCOUNT ?= $(shell sed -n 's/^TEMPORAL_NAMESPACE=[^.]*\.//p' $(CLOUD_SETTINGS) 2>/dev/null)
TEMPORAL_PROJECT ?= $(or $(shell sed -n 's/^TEMPORAL_PROJECT=//p' $(CLOUD_SETTINGS) 2>/dev/null),default)
TEMPORAL_REGION ?= $(shell sed -n 's/^TEMPORAL_REGION=//p' $(CLOUD_SETTINGS) 2>/dev/null)
# The backend's API key (checked, never changed), and the composer's own service account and API key.
TEMPORAL_API_KEY_NAME ?= $(shell sed -n 's/^TEMPORAL_API_KEY_NAME=//p' $(CLOUD_SETTINGS) 2>/dev/null)
COMPOSER_SERVICE_ACCOUNT_NAME ?= $(or $(shell sed -n 's/^COMPOSER_SERVICE_ACCOUNT_NAME=//p' $(CLOUD_SETTINGS) 2>/dev/null),music-composer-service-account)
COMPOSER_API_KEY_NAME ?= $(or $(shell sed -n 's/^COMPOSER_API_KEY_NAME=//p' $(CLOUD_SETTINGS) 2>/dev/null),music-composer-api-key)

# Docker Compose prefers a shell variable over .env, so a stale AI provider key exported in the
# shell would override the one in .env. Unset each key that .env sets, so the .env value wins.
LLM_KEYS := ANTHROPIC_API_KEY OPENAI_API_KEY
COMPOSE_ENV := env $(foreach key,$(LLM_KEYS),$(if $(shell grep -s '^$(key)=.' .env),-u $(key)))

ifeq ($(LOCAL_TEMPORAL),1)
COMPOSE := $(COMPOSE_ENV) docker compose --profile local-temporal
else
COMPOSE := $(COMPOSE_ENV) docker compose
endif

.DEFAULT_GOAL := help
.PHONY: help install build test check lint images up down logs ps \
	temporal-setup temporal-setup-cloud dev-temporal dev-backend dev-composer dev-ui k8s-init k8s-apply k8s-restart clean reset

help: ## Show this help
	@grep -E '^[a-zA-Z0-9_-]+:.*## ' $(MAKEFILE_LIST) | \
		awk 'BEGIN {FS = ":.*## "}; {printf "  \033[36m%-14s\033[0m %s\n", $$1, $$2}'

## Host build

install: ## Install backend and composer (uv) and UI (pnpm) dependencies
	cd backend && uv sync
	cd composer && uv sync
	cd ui && pnpm install --frozen-lockfile

build: install ## Build the backend environment and the UI bundle (ui/dist)
	cd ui && pnpm build

lint: install ## Lint the UI
	cd ui && pnpm lint

test: install ## Run backend, composer and setup-script tests, then lint and type-check/build the UI
	cd backend && uv run pytest
	cd composer && uv run pytest
	scripts/test-setup-temporal.sh
	cd ui && pnpm lint && pnpm build

check: test ## Alias for test

## Docker Compose

images: ## Rebuild the backend, composer and UI images from source
	$(COMPOSE) build

up: ## Rebuild from source and start the stack (waits until healthy)
	$(COMPOSE) up -d --build --wait

down: ## Stop the stack (keeps the Temporal data volume)
	$(COMPOSE) down

logs: ## Follow the stack's logs
	$(COMPOSE) logs -f

ps: ## Show the stack's containers
	$(COMPOSE) ps

## Temporal namespaces and Nexus endpoint

temporal-setup: ## Create the namespaces and Nexus endpoint on a dev server or self-hosted cluster, if missing
	scripts/setup-temporal.sh dev --address $(TEMPORAL_ADDRESS)

temporal-setup-cloud: ## Same on Temporal Cloud (temporal cloud CLI), in TEMPORAL_PROJECT and TEMPORAL_REGION from k8s/local/temporal.env
	scripts/setup-temporal.sh cloud --account "$(TEMPORAL_ACCOUNT)" --project "$(TEMPORAL_PROJECT)" \
		$(if $(TEMPORAL_REGION),--region $(TEMPORAL_REGION)) $(if $(TEMPORAL_API_KEY_NAME),--api-key-name $(TEMPORAL_API_KEY_NAME)) \
		--composer-service-account "$(COMPOSER_SERVICE_ACCOUNT_NAME)" --composer-api-key-name "$(COMPOSER_API_KEY_NAME)" \
		--composer-secret-file k8s/local/composer-temporal-secret.env

## Hot-reload development (run each in its own terminal)

dev-temporal: ## Start only the Temporal dev server in Docker, with its namespaces and Nexus endpoint
	docker compose --profile local-temporal up -d --wait temporal
	docker compose --profile local-temporal run --rm temporal-setup

dev-backend: ## Run the API and worker with auto-reload on :8000
	cd backend && uv sync && \
		TEMPORAL_ADDRESS=$(TEMPORAL_ADDRESS) TEMPORAL_NAMESPACE=music-sight-reading \
		uv run uvicorn sight_reading.api:app --reload --port 8000

dev-composer: ## Run the composer worker on the host (needs the provider's API key in the environment)
	cd composer && uv sync && \
		TEMPORAL_ADDRESS=$(TEMPORAL_ADDRESS) TEMPORAL_NAMESPACE=music-composer uv run python -m composer.worker

dev-ui: ## Run the Vite dev server on :5173 (proxies /api to :8000)
	cd ui && pnpm install --frozen-lockfile && pnpm dev

## Kubernetes

k8s-init: ## Create the git-ignored k8s/local overlay from its examples (keeps existing files)
	@for f in k8s/local/*.example; do \
		if [ -e "$${f%.example}" ]; then echo "exists: $${f%.example}"; \
		else cp "$$f" "$${f%.example}" && echo "created: $${f%.example}"; fi; \
	done
	@for key in SESSION_SECRET GOOGLE_ID_SECRET; do \
		if ! grep -q "^$$key=." k8s/local/auth-secret.env; then \
			sed -i.bak "/^$$key=$$/d" k8s/local/auth-secret.env && rm k8s/local/auth-secret.env.bak && \
			echo "$$key=$$(openssl rand -base64 32)" >> k8s/local/auth-secret.env && \
			echo "generated: $$key in k8s/local/auth-secret.env"; \
		fi; \
	done

k8s-apply: ## Deploy to the current kubectl context with the k8s/local overlay
	kubectl apply -k k8s/local

k8s-restart: ## Rolling restart of the backend, composer and UI so they pull the latest images
	kubectl -n sight-reading rollout restart deployment/sight-reading-backend deployment/sight-reading-composer deployment/sight-reading-ui
	kubectl -n sight-reading rollout status deployment/sight-reading-backend
	kubectl -n sight-reading rollout status deployment/sight-reading-composer
	kubectl -n sight-reading rollout status deployment/sight-reading-ui

## Cleanup

clean: ## Remove build output and caches
	rm -rf ui/dist ui/*.tsbuildinfo backend/.pytest_cache composer/.pytest_cache
	find backend composer -path '*/.venv' -prune -o -name __pycache__ -type d -exec rm -rf {} +

reset: ## Stop the stack AND delete the Temporal volume (wipes all user data)
	docker compose --profile local-temporal down -v
