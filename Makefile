.DEFAULT_GOAL := help

COMPOSE_OVERRIDE := $(if $(wildcard docker/docker-compose.override.yml),-f docker/docker-compose.override.yml,)
COMPOSE                   := docker compose -f docker/docker-compose.yml $(COMPOSE_OVERRIDE)
DOCKER_PROMPT_ANEAL_IMAGE := prompt-aneal-service
DOCKER_PROMPT_WEB_IMAGE   := prompt-web-service
DOCKER_TAG                := $(shell grep -m 1 '^version' pyproject.toml | sed -E 's/.*"([^"]+)".*/\1/')
DOCKER_HUB_USER           ?= olkowa
DOCKER_PROMPT_ANEAL_HUB_REPO := $(DOCKER_HUB_USER)/prompt-aneal-service
DOCKER_PROMPT_WEB_HUB_REPO   := $(DOCKER_HUB_USER)/prompt-web-service
OUT ?= eval/runs/after.json

# BuildKit predefined proxy build args, passed through from the host so the
# builder can reach PyPI behind a corporate proxy. The daemon's proxy settings
# cover only daemon traffic, and build containers get no proxy env otherwise.
# Name-only --build-arg takes the value from the recipe environment, so proxy
# credentials never appear in the echoed command. Unset host values are
# omitted, so proxy-free hosts are unaffected.
export HTTP_PROXY  ?= $(http_proxy)
export HTTPS_PROXY ?= $(https_proxy)
export NO_PROXY    ?= $(no_proxy)
PROXY_ARGS := $(if $(HTTP_PROXY),--build-arg HTTP_PROXY) \
              $(if $(HTTPS_PROXY),--build-arg HTTPS_PROXY) \
              $(if $(NO_PROXY),--build-arg NO_PROXY)
.PHONY: help docker-build docker-up docker-down docker-logs docker-publish test test-unittest test-mutations regen-mutmut-baseline check-lint check-static-typing check-deadcode check-depcheck check-all eval-quality

help: ## Show this help
	@awk 'BEGIN {FS = ":.*##"; printf "\nUsage:\n  make \033[36m<target>\033[0m\n"} /^[a-zA-Z_-]+:.*?##/ { printf "  \033[36m%-15s\033[0m %s\n", $$1, $$2 }' $(MAKEFILE_LIST)

docker-build: ## Build the prompt-service and web-service images
	docker build $(PROXY_ARGS) --target runtime -f docker/Dockerfile.prompt-service -t $(DOCKER_PROMPT_ANEAL_IMAGE):$(DOCKER_TAG) .
	docker build $(PROXY_ARGS) --target runtime -f docker/Dockerfile.prompt-service -t $(DOCKER_PROMPT_ANEAL_IMAGE):latest .
	docker build $(PROXY_ARGS) --target runtime -f docker/Dockerfile.web-service -t $(DOCKER_PROMPT_WEB_IMAGE):$(DOCKER_TAG) .
	docker build $(PROXY_ARGS) --target runtime -f docker/Dockerfile.web-service -t $(DOCKER_PROMPT_WEB_IMAGE):latest .

docker-up: ## Start both services and wait until they are healthy
	$(COMPOSE) up -d --wait

docker-down: ## Stop and remove both containers and the network
	$(COMPOSE) down

docker-logs: ## Tail the service logs
	$(COMPOSE) logs -f --tail=100

# Tag and push a local image to Docker Hub (:$(DOCKER_TAG) and :latest).
# Args: local_image hub_repo
# Usage: $(call publish-image,$(DOCKER_PROMPT_ANEAL_IMAGE),$(DOCKER_PROMPT_ANEAL_HUB_REPO))
publish-image = \
	docker tag $(1):$(DOCKER_TAG) $(2):$(DOCKER_TAG) && \
	docker tag $(1):latest $(2):latest && \
	docker push $(2):$(DOCKER_TAG) && \
	docker push $(2):latest

docker-publish: docker-build ## Push both images to Docker Hub + git tag v$(DOCKER_TAG)
	@if [ -n "$$(git status --porcelain)" ]; then \
		echo "ERROR: uncommitted changes - commit before publishing:"; \
		git status --short; exit 1; \
	fi
	docker login -u $(DOCKER_HUB_USER)
	$(call publish-image,$(DOCKER_PROMPT_ANEAL_IMAGE),$(DOCKER_PROMPT_ANEAL_HUB_REPO))
	$(call publish-image,$(DOCKER_PROMPT_WEB_IMAGE),$(DOCKER_PROMPT_WEB_HUB_REPO))
	@if git rev-parse -q --verify "refs/tags/v$(DOCKER_TAG)" >/dev/null; then \
		echo "git tag v$(DOCKER_TAG) already exists - skipping creation"; \
	else \
		echo "Creating annotated git tag v$(DOCKER_TAG)"; \
		git tag -a "v$(DOCKER_TAG)" -m "Release v$(DOCKER_TAG)"; \
	fi
	git push origin "v$(DOCKER_TAG)"

test: ## Run the unit and integration tests
	uv run pytest -q

test-unittest: ## Run the unit tests only (contracts and prompt-service)
	uv run pytest -q tests/contracts tests/prompt_service

# mutmut is version-pinned (mutmut==3.7.*) in lockstep with the source-string
# guards in verify/mutmut/mutmut_compat.py (TCB discipline): the shim fails
# loudly when the guarded upstream code changes, so a version bump must update
# the shim in the same change. Scope is the contracts/core/api/llm selection
# in [tool.mutmut] (pyproject.toml); the web-service UI layer and the thin
# click CLIs are outside.
#
# Enforcement: `mutmut run` exits 0 even with survivors, so the gate only
# means something because of the final step — scripts/mutmut_baseline.py
# distills mutants/mutmut-cicd-stats.json and FAILS on a survivor/kill-ratio
# regression against the committed baseline (ratchet: refresh deliberately
# via `make regen-mutmut-baseline`).
MUTMUT_PIN := 'mutmut==3.7.*'
test-mutations: ## L3: mutmut over contracts/core/api/llm (manual/nightly; ephemeral install via uv)
	@bash -o pipefail -c '\
	uv run --with $(MUTMUT_PIN) python -c "import verify.mutmut.mutmut_compat as compat; compat.apply(); from mutmut.__main__ import cli; raise SystemExit(cli())" run || exit 1; \
	uv run --with $(MUTMUT_PIN) mutmut results || exit 1; \
	uv run --with $(MUTMUT_PIN) mutmut export-cicd-stats || exit 1; \
	uv run python scripts/mutmut_baseline.py --gate'

# Deliberate baseline refresh: records the CURRENT mutation run as the new
# ratchet floor. Only run after inspecting the survivor list — a new survivor
# is either a test-suite gap to fix or a documented equivalent
# (verify/mutmut-equivalents.md) to acknowledge.
regen-mutmut-baseline: ## L3: rewrite verify/mutmut-baseline.json from the last test-mutations run
	uv run python scripts/mutmut_baseline.py --write verify/mutmut-baseline.json

check-lint: ## Run ruff check
	uv run ruff check .

check-static-typing: ## Run mypy --strict static type check on src/
	uv run mypy --strict src

# Decorators that register callables with a framework (click commands,
# FastAPI routes, pydantic validation, Streamlit caching): the decorated
# symbol is live even without a static call site.
VULTURE_IGNORE_DECORATORS := "@click.command,@click.option,@*.get,@*.post,@field_validator,@model_validator,@st.cache_data,@st.cache_resource"

check-deadcode: ## Run vulture dead-code scan on src/
	uv run vulture src --min-confidence 80 \
		--ignore-decorators $(VULTURE_IGNORE_DECORATORS)

check-depcheck: ## Run deptry dependency-hygiene scan
	uv run deptry .

# Side-effect-free gate aggregator — auto-fix/format targets must never join:
# a gate must not mutate the working tree. Steps echo a banner and run
# strictly sequentially, fail-fast by cost.
check-all: ## Run every check-* gate (CI entry point)
	@echo "==> [1/4] check-lint";          $(MAKE) --no-print-directory check-lint
	@echo "==> [2/4] check-static-typing"; $(MAKE) --no-print-directory check-static-typing
	@echo "==> [3/4] check-deadcode";      $(MAKE) --no-print-directory check-deadcode
	@echo "==> [4/4] check-depcheck";      $(MAKE) --no-print-directory check-depcheck

eval-quality: ## Pairwise prompt-quality gate against the pinned baseline (needs LLM credentials)
	uv run python scripts/prompt_eval.py --out $(OUT)
