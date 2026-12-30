#!/bin/sh
# SPDX-License-Identifier: GPL-3.0-or-later
# commit-msg.sh - three rules checked on the commit message plus the staged diff. Installed as
# .git/hooks/commit-msg by `make hook` / `just hook`; $1 is the message file.
# - Rule 15 bound: `Tier: 1` touches at most [commits] tier1_files (3) files and tier1_lines (50)
#   added+deleted lines outside *.md (standard.toml, read by scripts/check-standard.sh --setting;
#   STANDARD_TIER1_FILES / _LINES before 2.22.0); more is tier 2 or two commits.
#   A whitespace-only diff (a formatter run) is exempt from the bound (2.8.0, an adopter: a six-file
#   gofmt run was refused and split in two).
# - Rule 5: `Tier: 2` with a non-*.md file staged needs a docs/journal/NNNN-* file staged too
#   (the entry ships in the same commit; 2.3.0, from RESEARCH_adopters.md section 1). The
#   journal may sit under a subdirectory (an adopter nested in a larger repo, 2.6.0).
# - The standard's own helper files (standard.mk, standard.just, scripts/check-standard.sh,
#   scripts/commit-msg.sh) count for neither bound: vendoring them is not code (an adopter, 2.6.0).
#   Nor do `reeve.toml` (a dashboard's generated marker) and `*.svg` figures (2.18.0, adopters: a
#   64-line marker and a 141-line figure each forced a docs commit to tier 2), nor `standard.toml`,
#   the standard's settings (2.22.0).
# - Rule 10: a body with `Reasoning:` carries all three labels `What was wrong:`,
#   `Evidence:`, `Ruled out:` so `git log --grep` works (2.3.0); each starts its line, bare or as a
#   `- ` or `* ` bullet (2.27.0: a stranger's first commit wrote them as bullets and was refused).
# Tier-less messages pass the tier rules; merges and reverts are untouched.
# Each check runs only when its rule is adopted (`[rules] adopted` in standard.toml, 2.26.0).
set -u
say() { printf '%s\n' "$*"; } # not echo, which can turn a `\n` in a value into a line break (2.43.1)
msg=$1
rc=0
adopted=$(sh scripts/check-standard.sh --setting rules.adopted) || exit 1
want() { [ "$adopted" = all ] || case " $adopted " in *" $1 "*) ;; *) return 1 ;; esac; }
# Paths are read whole (2.31.0, an adopter's handoff): `--numstat -z` gives "added<TAB>deleted<TAB>path" per
# record, and for a rename or copy an empty path followed by the source and the destination records; the
# destination is the one counted. Plain --numstat wrote a rename as `docs/{a.md => b.md}` and awk cut a path at
# its first space, so a renamed or spaced *.md counted as code. Bytes, not characters: LC_ALL=C (BSD tr). A newline
# inside a path becomes \001, or it would end the record and hide the lines after it (2.39.0, auditer's review).
stat=$(git diff --cached --numstat -z | LC_ALL=C tr '\n\000' '\001\n' \
    | LC_ALL=C awk 'BEGIN { FS = "\t" }
           function tally(p) {
               if (p ~ /\.md$/) return
               if (p ~ /(^|\/)(standard\.mk|standard\.just|scripts\/(check-standard|commit-msg)\.sh)$/) return
               if (p ~ /(^|\/)(reeve|standard)\.toml$/ || p ~ /\.svg$/) return
               f++; if (a != "-") n += a + d
           }
           pend == 2 { pend = 1; next }
           pend == 1 { pend = 0; tally($0); next }
           { a = $1; d = $2; p = substr($0, length($1) + length($2) + 3)
             if (p == "") pend = 2; else tally(p) }
           END { printf "%d %d", f + 0, n + 0 }')
f=${stat% *}; n=${stat#* }
if want 15 && grep -qE '^Tier: *1([^0-9]|$)' "$msg" && [ -n "$(git diff --cached -w --ignore-blank-lines)" ]; then
    FILES=$(sh scripts/check-standard.sh --setting commits.tier1_files) || exit 1
    LINES=$(sh scripts/check-standard.sh --setting commits.tier1_lines) || exit 1
    if [ "$f" -gt "$FILES" ] || [ "$n" -gt "$LINES" ]; then
        say "commit-msg: Tier: 1 but $f files / $n changed lines outside *.md (bound $FILES / $LINES, rule 15)." >&2
        echo "commit-msg: this is tier 2 (journal entry), or split the commit." >&2
        rc=1
    fi
fi
if want 5 && grep -qE '^Tier: *2([^0-9]|$)' "$msg" && [ "$f" -gt 0 ]; then
    git diff --cached --name-only -z | LC_ALL=C tr '\n\000' '\001\n' | LC_ALL=C grep -qE '(^|/)docs/journal/[0-9]' \
        || { say "commit-msg: Tier: 2 with $f non-markdown files staged and no docs/journal/NNNN-* staged" >&2
             echo "commit-msg: rule 5: the journal entry ships in the same commit." >&2; rc=1; }
fi
if want 10 && grep -q '^Reasoning:' "$msg"; then
    for lbl in 'What was wrong:' 'Evidence:' 'Ruled out:'; do
        grep -qE "^([-*] )?$lbl" "$msg" || { say "commit-msg: Reasoning: without the label '$lbl' (rule 10)." >&2; rc=1; }
    done
fi
exit "$rc"
