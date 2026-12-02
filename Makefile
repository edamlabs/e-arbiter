##### CONFIG #####
PROJECT  ?= e-arbiter
PACKAGE  ?= src/earbiter
MODULE   ?= earbiter
TESTARGS ?= -m "not integration"
ARGS      = $(filter-out $@,$(MAKECMDGOALS))

### the floor comes from e-arkhetypo common at this commit; bump it deliberately, then `make common` and review the diff.
ARKHETYPO_URL ?= https://github.com/damvolkov/e-arkhetypo.git
ARKHETYPO_REF ?= c4f7b4bc6ad306471d4a35755a1bfa6cf738163d
COMMON_CACHE  ?= $(HOME)/.cache/e-arbiter/arkhetypo-$(ARKHETYPO_REF)
COMMON_ROOT   := $(COMMON_CACHE)/projects/python/common

RESET   := \033[0m
BOLD    := \033[1m
GREEN   := \033[0;32m
CYAN    := \033[0;36m
GRAY    := \033[0;90m

SHELL := bash
.DEFAULT_GOAL := help
MAKEFLAGS += --no-print-directory

##### TARGETS #####
.PHONY: help install sync lock common common-check lint type arch validate law harden hooks test integration cov docs docs-build check ci run changelog clean

help:
	@printf "$(BOLD)$(CYAN)$(PROJECT)$(RESET) $(GRAY)· uv · ruff · ty · tach · e-law · pytest · zensical$(RESET)\n\n"
	@awk 'BEGIN{FS=":.*##"} /^[a-z][a-zA-Z0-9_-]*:.*##/{printf "  $(GREEN)%-13s$(RESET) $(GRAY)%s$(RESET)\n",$$1,$$2}' $(MAKEFILE_LIST)

# — env —
install: ## sync deps + git hooks
	@uv sync
	@uv run prek install
	@printf "$(GREEN)✓ ready$(RESET)\n"

sync: ## sync all deps (main + dev)
	@uv sync

lock: ## refresh the uv lockfile
	@uv lock

# — common —
$(COMMON_CACHE):
	@git clone -q --filter=blob:none --no-checkout $(ARKHETYPO_URL) $(COMMON_CACHE)
	@git -C $(COMMON_CACHE) sparse-checkout set projects/python/common
	@git -C $(COMMON_CACHE) checkout -q $(ARKHETYPO_REF)

common: $(COMMON_CACHE) ## materialize the floor from e-arkhetypo common at ARKHETYPO_REF (scripts/common.py), and its shared root files
	@uv run python scripts/common.py $(COMMON_ROOT)
	@cp $(COMMON_ROOT)/.gitattributes .gitattributes
	@cp $(COMMON_ROOT)/.python-version .python-version
	@cp $(COMMON_ROOT)/.github/dependabot.yml .github/dependabot.yml
	@cp $(COMMON_ROOT)/.github/CODEOWNERS .github/CODEOWNERS

common-check: $(COMMON_CACHE) ## fail if the floor or the shared root files drifted from common at ARKHETYPO_REF
	@uv run python scripts/common.py --check $(COMMON_ROOT)
	@diff $(COMMON_ROOT)/.gitattributes .gitattributes \
	 && diff $(COMMON_ROOT)/.python-version .python-version \
	 && diff $(COMMON_ROOT)/.github/dependabot.yml .github/dependabot.yml \
	 && diff $(COMMON_ROOT)/.github/CODEOWNERS .github/CODEOWNERS \
	 && printf "$(GREEN)✓ shared root files in sync$(RESET)\n"

# — gates —
lint: ## ruff check + format
	@uv run ruff check --fix $(PACKAGE) scripts tests
	@uv run ruff format $(PACKAGE) scripts tests

type: ## ty type check
	@uv run ty check

arch: ## import architecture (tach)
	@uv run tach check

validate: ## pyproject.toml against its schema
	@uv run validate-pyproject pyproject.toml

law: ## the house laws (e-law, catalog eager) [P=paths]
	@uv run law check $(P)

harden: ## zizmor audit of the GitHub Actions workflows
	@uv run zizmor --persona=regular .github/workflows

hooks: ## every prek hook on every file
	@uv run prek run --all-files

# — tests —
test: ## unit tests [TESTARGS='-k expr']
	@uv run pytest tests $(TESTARGS) -n auto -q

integration: ## tests that need a real GPU, Docker daemon or engine
	@uv run pytest tests -m integration -q

cov: ## unit tests under the coverage gate (100 %)
	@uv run pytest tests $(TESTARGS) --cov --cov-report=term-missing

# — docs —
docs: ## serve the docs live
	@uv run zensical serve

docs-build: ## strict docs build to site/
	@uv run zensical build --strict

# — aggregate —
check: lint type arch validate law common-check test ## fast local gate
ci: lint type arch validate law harden common-check docs-build cov ## every gate CI runs

# — run —
run: ## run the CLI [args: forwarded]
	@uv run python -m $(MODULE) $(ARGS)

changelog: ## fold the branch fragment into CHANGELOG.md
	@taxis changelog fold --pr --yes

clean: ## caches and build artifacts
	@find . -type d \( -name __pycache__ -o -name .pytest_cache -o -name .ruff_cache \) -exec rm -rf {} + 2>/dev/null || true
	@rm -rf dist build *.egg-info .coverage .coverage.* site
	@printf "$(GREEN)✓ clean$(RESET)\n"

%:
	@:
