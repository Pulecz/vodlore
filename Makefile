# vodlore - per-streamer VOD archive. `make` lists targets; nothing builds by default.

.DEFAULT_GOAL := help

# docs consistency target `docs-check` (see CLAUDE.md); sets no default goal.
# Its settings (width, the D-036 Unicode files) live in standard.toml.
include standard.mk

PORT ?= 8000
SITE ?= site

# The Arch package. The version is kept by hand in pyproject.toml, and dist/PKGBUILD has the same one.
# pacman ranks 0.6.0.dev1 above 0.6.0 and 0.6.0dev1 below, so that dot goes.
PKGNAME := vodlore
PKGVER := $(shell sed -n 's/^version = "\(.*\)"/\1/p' pyproject.toml | head -1 | sed 's/\.dev/dev/' | tr -d -)
DIST := dist
PKGBUILD_VER := $(shell sed -n 's/^pkgver=\([^ \#]*\).*/\1/p' $(DIST)/PKGBUILD)
TARBALL := $(DIST)/$(PKGNAME)-$(PKGVER).tar.gz
# what the package is built from, and the tracked files that package() takes by name
SHIPPED := src site setup_page admin_page stopwords.txt pyproject.toml LICENSE-EXCEPTION $(DIST)/PKGBUILD
ASSET_RE := (LICENSE-EXCEPTION|(docs|site)/[A-Za-z0-9_./-]+)

help: ## list targets
	@awk 'BEGIN {FS = ":.*##"} /^[a-zA-Z0-9_-]+:.*##/ {printf "  \033[1m%-14s\033[0m %s\n", $$1, $$2}' $(MAKEFILE_LIST)

# Single tests go to so many workers at once, never more than the computer has cores (D-226). A worker that is
# killed fails its test. All of them together stay below one limit of memory, where systemd can set one.
WORKERS ?= 12
SUITE_CAP ?= 12G
CAPPED = $(shell systemd-run --user --scope --quiet true 2>/dev/null && echo systemd-run --user --scope --quiet -p MemoryMax=$(SUITE_CAP) -p MemorySwapMax=0)
SIDE_BY_SIDE = -n auto --maxprocesses $(WORKERS) --dist worksteal
# only some of them, while one works on something: make test T=tests/test_feedback.py
T ?=

test: ## run the python test suite, many tests at once
	@python3 -I scripts/busy.py $(CAPPED) uv run pytest -q $(SIDE_BY_SIDE) $(T)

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
# request), white-label and CLI==page gates. Starts beside the checks of other projects and
# never beside a measurement (D-054, VODLORE_BENCH_MARKER); reaches loopback only (D-055); fails, never skips.
test-browser: ## real-browser site tests (playwright, system chromium), many at once
	@python3 -I scripts/busy.py $(CAPPED) uv run pytest -q -m browser $(SIDE_BY_SIDE) $(T)

lint: ## ruff check
	uv run ruff check .

check-site: ## validate the site shell, the setup page and the desk (tidy = hard gate; quick-lint-js if present)
	uv run python -m vodlore.checksite site
	uv run python -m vodlore.checksite setup_page
	uv run python -m vodlore.checksite admin_page

DEMO ?= demo
man: ## write the manual page docs/vodlore.1 out of the commands
	uv run python -m vodlore.usage > docs/vodlore.1.new && mv docs/vodlore.1.new docs/vodlore.1

demo: ## a made-up streamer in demo/ and the site of their archive; nothing in it is real
	uv run python scripts/demo.py $(DEMO)

serve: ## preview server (Range + gzip; pages need HTTP, never file://)
	uv run python -m vodlore.serve --port $(PORT) --dir $(SITE)

_verguard:
	@if [ "$(PKGVER)" != "$(PKGBUILD_VER)" ]; then \
	  echo "ERROR: pyproject.toml has version $(PKGVER), $(DIST)/PKGBUILD has $(PKGBUILD_VER). Set both."; \
	  exit 1; \
	fi

_bumpguard:
	@bump=$$(git log -1 --format=%H -G '^pkg(ver|rel)=' -- $(DIST)/PKGBUILD); \
	if [ -z "$$bump" ]; then \
	  echo "ERROR: no commit sets pkgver or pkgrel in $(DIST)/PKGBUILD."; exit 1; \
	fi; \
	changed=$$(git log --oneline "$$bump"..HEAD -- $(SHIPPED)); \
	if [ -n "$$changed" ]; then \
	  echo "ERROR: what the package is built from changed since pkgver or pkgrel was set ($$(git rev-parse --short $$bump)):"; \
	  echo "$$changed"; \
	  echo "Raise pkgver for a change of the code, pkgrel for one of the packaging alone."; \
	  exit 1; \
	fi

dist: _verguard _bumpguard ## pack what git tracks into dist/, for the Arch package
	@git ls-files --error-unmatch $(DIST)/PKGBUILD >/dev/null
	@git ls-files -z -- ':!$(DIST)' \
	| tar --null --transform 's,^,$(PKGNAME)-$(PKGVER)/,S' -czf $(TARBALL) --files-from=-
	@for f in $$(sed -n '/^package()/,/^}/p' $(DIST)/PKGBUILD | grep -oE '$(ASSET_RE)' | sort -u); do \
	  tar -tzf $(TARBALL) | grep -qx "$(PKGNAME)-$(PKGVER)/$$f" || \
	    { echo "ERROR: $(DIST)/PKGBUILD installs $$f, and $(TARBALL) does not have it: git add it."; exit 1; }; \
	done
	@echo "wrote $(TARBALL)"

build: dist ## build the Arch package in dist/, tests included
	cd $(DIST) && makepkg -f -C -c

install: dist ## build and install the Arch package (makepkg asks for your password)
	cd $(DIST) && makepkg -sircfC

uninstall: ## print the command that takes the package off
	@echo "take it off with:"
	@echo "  sudo pacman -Rns $(PKGNAME)"


.PHONY: help test test-js test-browser lint check-site demo serve dist build install uninstall _verguard _bumpguard
