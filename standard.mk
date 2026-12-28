# SPDX-License-Identifier: GPL-3.0-or-later
# standard.mk - llm_vibecoding_standard targets. `include standard.mk` from the project
# Makefile, anywhere in it. Sets no default goal: it saves `.DEFAULT_GOAL` and restores it at
# its end, so the project's own first target (`help`) stays the default even when the include
# comes first (2.27.0, a stranger's dry run: a bare `make` ran docs-check). The target
# is `docs-check`, not `check`: it reads docs only and finishes in under a second. Chain it
# into your own `verify` if you like; never chain code checks into it.
# Settings live in `standard.toml` (2.22.0, README "Settings"): the width, typography, skip
# list, code files that keep their unicode, fork base, commit address, tier 1 bound, the close
# block, the space notes; the audit tool's checkout in the owner's global file. `make settings`
# prints what differs from the defaults. The STANDARD_* variables before 2.22.0 still count when
# set in the build file (after standard.toml, with a note), and `make hook` passes them on.
# The fast pass is auditer's, a separate audit tool (rule 17; its Python package is named
# fuguhiki): the hook runs it when `[auditer] path` in the global settings file names a
# checkout, and says it skipped it otherwise.
STANDARD_GOAL := $(.DEFAULT_GOAL)
STANDARD_OLD_VARS := SKIP WIDTH TYPOGRAPHY CODE_UNICODE COMMIT_EMAIL FORK_BASE TIER1_FILES TIER1_LINES
STANDARD_OLD = $(strip $(foreach v,$(STANDARD_OLD_VARS),$(if $(STANDARD_$(v)),STANDARD_$(v)='$(STANDARD_$(v))')))
.PHONY: docs-check hook fast-pass progress settings memory-cap handoff-done
docs-check: ## docs consistency per llm_vibecoding_standard; docs only, fails loudly
	@$(STANDARD_OLD) sh scripts/check-standard.sh

# The two values as typed (2.39.0): make runs a $(shell ...) in a value where it is used, and also where it passes a
# variable of its command line on to a recipe, which the unexport ends.
ifneq ($(filter handoff-done,$(MAKECMDGOALS)),)
unexport FILE SHA
endif
handoff-done: export STANDARD_HANDOFF_FILE = $(value FILE)
handoff-done: export STANDARD_HANDOFF_SHA = $(value SHA)
handoff-done: ## remove an applied handoff: FILE=<name> SHA=<its sha256 at the read applied from>; a changed file is kept
	@sh scripts/check-standard.sh --handoff-done "$$STANDARD_HANDOFF_FILE" "$$STANDARD_HANDOFF_SHA"

# A project that has a `start` of its own keeps it; `sh scripts/check-standard.sh --start` prints the same.
ifeq ($(shell grep -lE '^([^\#:=]* )?start( [^:=]*)?:([^=]|$$)' \
    $(filter-out %standard.mk,$(MAKEFILE_LIST)) Makefile 2>/dev/null),)
.PHONY: start
start: ## for the start of a session: decisions, open questions, open work, the owner's queue, the journal's pages
	@sh scripts/check-standard.sh --start
endif

progress: ## how far the project is: TASKS rows by heading and in total, what waits, what no row covers yet
	@sh scripts/check-standard.sh --progress

settings: ## the standard's settings that differ from the defaults, and where each came from
	@$(STANDARD_OLD) sh scripts/check-standard.sh --settings

memory-cap: ## print an optional memory cap for Claude Code's sessions, worked out for this PC; writes nothing (rule 35)
	@sh scripts/check-standard.sh --memory-cap

hook: ## install pre-commit (docs-check, fast pass) and commit-msg (tier 1 bound) hooks; again: accept changed scripts
	@$(STANDARD_OLD) sh scripts/check-standard.sh --hook make

fast-pass: ## the audit tool's fast pass over the staged index (rule 17); needs [auditer] path
	@a=$$(sh scripts/check-standard.sh --setting auditer.path) || exit 1; \
	test -n "$$a" || { echo "fast-pass: set [auditer] path in the global file first (README \"Settings\")" >&2; exit 1; }; \
	test -d "$$a/fuguhiki" || { echo "fast-pass: [auditer] path is $$a, which holds no fuguhiki/" >&2; exit 1; }; \
	PYTHONPATH="$$a" python -P -m fuguhiki own fast --repo .
.DEFAULT_GOAL := $(STANDARD_GOAL)
