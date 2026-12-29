# 0007 - The third review

- **Date:** 2026-12-30
- **Commits:** this commit, and those after it that name this entry
- **Tier:** 2
- **Decisions:** none

## What + why
The review of `ee254f9..a7cb27b` found that the repairs of the second one hold. What it
found new is repaired one by one, each with a test that fails on the code before.

**The length of an address** is asked before anything else is done with it, and its form
before its host is turned into ASCII, which takes Python very long for a long one.

**The room of people who are ignored** is their own now, and takes nothing from the others.
The team is stopped only by its own limit. An ignored person still sees what they saw.

**A file that the archive can not read.** The server asks the size of the text that the
archive will read, not of what was sent. What it still can not read, it names, and the
team sees it on its list.

**An update goes on**, whatever goes wrong with the server: an idea that can not be taken
out of a file becomes a question on the desk, and a full disk is told.

## Key files walked
- `src/vodlore/diary.py` - `outside`.

## Assumptions + risks  (the postmortem ledger)
- **Assumed:** the program for the server goes online nowhere before these commits were
  read, too (D-180).

## How to verify
`make test`; each new test says in its first line or its messages what it holds.
