# Project task runner for the textbook static site.

SHELL := bash
.SHELLFLAGS := -euo pipefail -c
.DELETE_ON_ERROR:
.ONESHELL:
.SECONDEXPANSION:
MAKEFLAGS += --warn-undefined-variables
MAKEFLAGS += --no-builtin-rules

UV ?= uv
PYRIGHT ?= $(UV) run --frozen pyright
PANDOC ?= pandoc

PYTHON_PATHS := scripts tests
EPUB_CSS := epub.css
AUTHOR ?= Gemini Notebook
EPUB_LANG ?= en-AU
TITLE ?=
COVER ?=
BOOK ?=

EXCLUDED_EPUB_DIRS := \
	docs/% public/% scripts/% tests/% build/% dist/% htmlcov/% venv/% _%
MANUSCRIPTS := $(sort $(filter-out $(EXCLUDED_EPUB_DIRS),$(wildcard */*.md)))
EPUBS := $(if $(strip $(BOOK)),$(BOOK:%.md=%.epub),$(MANUSCRIPTS:%.md=%.epub))

.DEFAULT_GOAL := default
.PHONY: default help sync format check lint test build epub clean

help: ## Show available Make targets
	@awk 'BEGIN {FS = ":.*##"; printf "Usage: make <target>\n\nTargets:\n"} \
		/^[a-zA-Z0-9_.-]+:.*##/ {printf "  %-10s %s\n", $$1, $$2}' \
		$(MAKEFILE_LIST)

default: check test build	## Check, test and build pages

sync: ## Sync locked Python dependencies into .venv
	$(UV) sync --locked

format: ## Format Python sources
	$(UV) run --frozen ruff format $(PYTHON_PATHS)
	$(UV) run --frozen ruff check --fix $(PYTHON_PATHS)

check: ## Run lint, format, and type checks
	$(UV) run --frozen ruff format --check $(PYTHON_PATHS)
	$(UV) run --frozen ruff check $(PYTHON_PATHS)
	$(PYRIGHT)

lint: check ## Alias for check

test: ## Run unit and property-based tests
	$(UV) run --frozen pytest

build: ## Build the flattened static site into public/
	$(UV) run --frozen python scripts/build_site.py

epub: $(EPUBS) ## Build EPUB 3 e-books from textbook Markdown manuscripts
	@if [ -z "$(strip $(EPUBS))" ]; then \
		printf 'No textbook Markdown manuscripts found.\n'; \
	fi

%.epub: %.md $(EPUB_CSS) $$(wildcard $$(dir $$*)*.jpeg $$(dir $$*)*.jpg)
	@command -v "$(PANDOC)" >/dev/null 2>&1 || {
		printf 'Error: %s is required to build EPUB files.\n' "$(PANDOC)" >&2
		exit 1
	}
	has_yaml_key() {
		awk -v key="$$1" '
			BEGIN { found = 0 }
			NR == 1 && !/^---[[:space:]]*$$/ { exit 1 }
			NR > 1 && /^(---|\.\.\.)[[:space:]]*$$/ { exit 1 }
			NR > 1 && $$0 ~ "^" key ":[[:space:]]*[^[:space:]]" { found = 1; exit 0 }
			END { exit(found ? 0 : 1) }
		' "$<"
	}
	extract_h1() {
		awk '
			NR == 1 && /^---[[:space:]]*$$/ { in_yaml = 1; next }
			in_yaml && /^(---|\.\.\.)[[:space:]]*$$/ { in_yaml = 0; next }
			in_yaml { next }
			/^```/ { in_code = !in_code; next }
			!in_code && /^#[[:space:]]+/ {
				sub(/^#[[:space:]]+/, "")
				sub(/[[:space:]]+$$/, "")
				print
				exit 0
			}
		' "$<"
	}
	args=(-f markdown -t epub3)
	args+=(--toc --toc-depth=2 --split-level=1 --math-method=mathml)
	args+=(--css="$(EPUB_CSS)" --resource-path="$(dir $<):.")
	if [ -n "$(strip $(TITLE))" ]; then
		args+=(--metadata "title=$(TITLE)")
	elif ! has_yaml_key title; then
		title="$$(extract_h1)"
		if [ -z "$$title" ]; then
			title="$(notdir $*)"
		fi
		args+=(--metadata "title=$$title")
	fi
	if [ "$(origin AUTHOR)" = "command line" ]; then
		args+=(--metadata "author=$(AUTHOR)")
	elif ! has_yaml_key author; then
		args+=(--metadata "author=$(AUTHOR)")
	fi
	if [ "$(origin EPUB_LANG)" = "command line" ]; then
		args+=(--metadata "lang=$(EPUB_LANG)")
	elif ! has_yaml_key lang; then
		args+=(--metadata "lang=$(EPUB_LANG)")
	fi
	if [ -n "$(strip $(COVER))" ]; then
		if [ ! -f "$(COVER)" ]; then
			printf 'Error: cover image not found: %s\n' "$(COVER)" >&2
			exit 1
		fi
		args+=(--epub-cover-image="$(COVER)")
	elif ! has_yaml_key cover-image; then
		cover=""
		if [ -f "$*.jpeg" ]; then
			cover="$*.jpeg"
		elif [ -f "$*.jpg" ]; then
			cover="$*.jpg"
		else
			shopt -s nullglob
			jpegs=("$(dir $<)"*.jpeg "$(dir $<)"*.jpg)
			shopt -u nullglob
			if [ "$${#jpegs[@]}" -eq 1 ]; then
				cover="$${jpegs[0]}"
			fi
		fi
		if [ -n "$$cover" ]; then
			args+=(--epub-cover-image="$$cover")
		fi
	fi
	"$(PANDOC)" "$${args[@]}" -o "$@" "$<"

clean: ## Remove generated site output and tool caches
	rm -rf public .public-stage.* build dist .pytest_cache .ruff_cache .hypothesis .coverage htmlcov
