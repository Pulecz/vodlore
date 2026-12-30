# Contributing to vodlore

vodlore was vibecoded: pulec had it written by LLMs (see the README's first block). pulec
and the models are the whole team, and every session costs money. Read this before you open
anything.

## Expectations
- No response time is promised; an issue may wait weeks, and a PR may be closed unreviewed.
  Nothing here is a support contract.
- Replies are pulec's own words: an LLM drafts and checks the facts, pulec writes the final.
- Every outside PR is first reviewed by an automated check that runs nothing, before an LLM
  session reads it or anyone builds it.
- Supported: Arch Linux. Other platforms only where `DESIGN.md` has a decision for them.

## Issues
- Report on GitHub: https://github.com/Pulecz/vodlore/issues. Send a change as a pull
  request there.
- One problem per issue: what you did, what happened, what you expected, the commit (`git
  log -1 --format=%h`), your Arch version, `yt-dlp --version`, and your browser when it is
  about a page.
- **Name no streamer and no place where somebody lives or slept.** Show the problem with
  `make demo` or a made-up file.
- Written with an LLM? Say so, and check that it is true before you send it.
- A security problem, or a way around one of the protections of the streamer: read
  `SECURITY.md` before you report it.
- Before a PR, claim the issue ("working on this"); one PR per issue.

## A better translation, or another language
The site's words are one file per language, `site/lang/ko.json`: English on the left, the
translation on the right. `uv run pytest tests/test_language.py` names every line that is
missing. The Korean was written by a program and wants somebody who speaks it.

## Pull requests: the baseline for everyone, human or agent
A PR is merged as written only when it has all of these:
1. Tests: `make test`, `make test-js` and `make lint` pass, `make test-browser` too for a
   change of the site; new logic comes with tests, and the PR names the tests run.
2. Benchmarks: a speed, memory or size claim shows the numbers before and after.
3. How it was tested: what you tried by hand, on which Arch and hardware.
4. The issue: `Fixes #NN`, and why this fix.
5. Origin and licence: your own work or the source named, compatible with AGPL-3.0-or-later
   and with `LICENSE-EXCEPTION`; every commit signed off (`git commit -s`, the Developer
   Certificate of Origin).

Quality decides, not who wrote it. If another PR for the same issue does better, yours is
linked to it and you may add commits there. Nothing is merged automatically.

The code is written in a private repo and copied here, so a merged change goes there as well
and comes back with the next copy.

## Working with an LLM or a coding agent
Your agent follows [llm_slop_rules](https://github.com/Pulecz/llm_slop_rules), like
pulec's own sessions: point it at `AGENTS.md`. On top of the baseline: `Reasoning:` and
`Tier:` in commit bodies and a `Co-Authored-By:` trailer naming the model. It proposes
decisions in the PR text; pulec rules them.

## Carrying it on in a fork
vodlore is AGPL-3.0-or-later, so your fork stays free, also when it only runs on a server.
`CLAUDE.md` and `DESIGN.md` tell your agent why every part is the way it is. Put your own
name in the credit and keep the first block's warning.

## Credit
Merged contributors are named in the README's first block (up to three) or in `AUTHORS`,
read from the commit authors and the `Co-Authored-By` trailers, with how they worked: by
hand, or with which model.

