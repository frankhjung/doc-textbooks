# Project task runner for the textbook static site.

SHELL := bash
.SHELLFLAGS := -euo pipefail -c
.DELETE_ON_ERROR:
MAKEFLAGS += --warn-undefined-variables
MAKEFLAGS += --no-builtin-rules

UV ?= uv
PYRIGHT ?= $(UV) run --frozen pyright
SHELLCHECK ?= shellcheck
SHFMT ?= shfmt

PYTHON_PATHS := scripts tests
SHELL_SCRIPTS := build.sh
SHFMT_FLAGS := -i 2 -ci -bn

.DEFAULT_GOAL := default	
.PHONY: help sync format check lint test build clean

help: ## Show available Make targets
	@awk 'BEGIN {FS = ":.*##"; printf "Usage: make <target>\n\nTargets:\n"} \
		/^[a-zA-Z0-9_.-]+:.*##/ {printf "  %-10s %s\n", $$1, $$2}' \
		$(MAKEFILE_LIST)

default: check test build	## Check, test and build pages

sync: ## Sync locked Python dependencies into .venv
	$(UV) sync --locked

format: ## Format Python and shell sources
	$(UV) run --frozen ruff format $(PYTHON_PATHS)
	$(UV) run --frozen ruff check --fix $(PYTHON_PATHS)
	$(SHFMT) $(SHFMT_FLAGS) -w $(SHELL_SCRIPTS)

check: ## Run lint, format, type, and shell checks
	$(UV) run --frozen ruff format --check $(PYTHON_PATHS)
	$(UV) run --frozen ruff check $(PYTHON_PATHS)
	$(PYRIGHT)
	$(SHELLCHECK) $(SHELL_SCRIPTS)
	$(SHFMT) $(SHFMT_FLAGS) -d $(SHELL_SCRIPTS)

lint: check ## Alias for check

test: ## Run unit and property-based tests
	$(UV) run --frozen pytest

build: ## Build the flattened static site into public/
	./build.sh

clean: ## Remove generated site output and tool caches
	rm -rf public build dist .pytest_cache .ruff_cache .hypothesis .coverage htmlcov
