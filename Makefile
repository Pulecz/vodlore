# vodlore - per-streamer VOD archive. `make` lists targets; nothing builds by default.

.DEFAULT_GOAL := help

# docs consistency target `docs-check` (see CLAUDE.md); sets no default goal.
# Its settings (width, the D-036 Unicode files) live in standard.toml.
include standard.mk

PORT ?= 8000
SITE ?= site

help: ## list targets
	@awk 'BEGIN {FS = ":.*##"} /^[a-zA-Z0-9_-]+:.*##/ {printf "  \033[1m%-14s\033[0m %s\n", $$1, $$2}' $(MAKEFILE_LIST)

test: ## run the python test suite
	uv run pytest -q

# deno/node are dev-only parity-test runners - the site itself needs no JS runtime,
# no build step, no npm (libs vendored).
test-js: ## run the JS wordlib tests (deno, falling back to node)
	@if command -v deno >/dev/null 2>&1; then \
		deno test --allow-read --unstable-detect-cjs tests/js/; \
	elif command -v node >/dev/null 2>&1; then \
		node --test tests/js/*.test.js; \
	else \
		echo "neither deno nor node on PATH"; exit 1; \
	fi

# The system Chromium (D-053) against a served export: the GDPR (no third-party
# request), white-label and CLI==page gates. Starts only when the bench marker reads
# free (D-054, VODLORE_BENCH_MARKER); reaches loopback only (D-055); fails, never skips.
test-browser: ## real-browser site tests (playwright, system chromium), file beside file
	@$(MAKE) --no-print-directory -j4 --output-sync=target $(patsubst tests/%.py,browser-%,$(shell grep -l "mark\.browser" tests/test_*.py))

browser-%:
	@uv run pytest -q -m browser tests/$*.py

lint: ## ruff check
	uv run ruff check .

check-site: ## validate the site shell, the setup page and the desk (tidy = hard gate; quick-lint-js if present)
	uv run python -m vodlore.checksite site
	uv run python -m vodlore.checksite setup_page
	uv run python -m vodlore.checksite admin_page

DEMO ?= demo
demo: ## a made-up streamer in demo/ and the site of their archive; nothing in it is real
	uv run python scripts/demo.py $(DEMO)

serve: ## preview server (Range + gzip; pages need HTTP, never file://)
	uv run python -m vodlore.serve --port $(PORT) --dir $(SITE)

.PHONY: help test test-js test-browser lint check-site demo serve
