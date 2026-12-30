# 0016 - A box for everybody, and what stands before it

- **Date:** 2026-12-30
- **Commits:** this commit
- **Tier:** 3
- **Decisions:** D-225
- **Done when:** somebody without a login writes on any page, the owner reads it on the desk
  and puts it away, a flood keeps nobody with a login out, and all of it runs without an
  application at Discord.

> Plain English for someone who does not read Python or JavaScript fluently.

## What + why
A visitor who finds a mistake had no way to say so without knowing the owner. Now every page
has "Feedback" in its header. Everybody can write, and that means programs that write
advertisements, too. So most of this entry is about them.

The way was copied from the form of another project of the owner, which has taken texts from
strangers without a login since the autumn: a calculation, a hidden field, a limit for each
address, and a person who reads before anything is shown.

## Concepts explained
- **A proof of work.** The browser gets a riddle that can only be solved by trying: find a
  number so that the SHA-256 of the riddle and the number begins with 14 zero bits. One in
  16,384 numbers does. Trying takes a computer 0.05 seconds in the middle, and a phone six
  times slower 0.3. To check it, the server calculates twice. The first draft asked for 16
  bits, which was 1.8 seconds on that phone, and 4.5 at worst.
- **The riddle is made of the text.** It holds the hour and the SHA-256 of what is sent. So
  a solution is worth nothing for another text, and nothing after two hours. The server
  remembers no riddle. The same text twice is kept once, so a solution is not good for a
  hundred copies either.
- **A field that no person sees.** `website` is one pixel large and left out by the tab key
  and by screen readers. A program that fills in every field fills in this one. It is
  answered like everybody else, and nothing is kept.
- **Two heaps.** 300 texts without a login can wait, and 1,000 with one. When the first heap
  is full, only those without a login are turned away.
- **`SetCredential` beside `LoadCredential`.** systemd hands the secret of the Discord
  application to the program as a file. When the file is missing, it does not start the
  program at all (exit 243, tried on this computer). A second line gives it the word "none"
  in that case, and the program starts without a login.

## Key files walked
- `src/vodlore/feedback.py`: all of the server's part. `send` has the checks in their order,
  `list` the order of the rows, `put_away` the two presses.
- `src/vodlore/receive.py`: the doors to it, and `settings()` without Discord.
- `src/vodlore/sending.py`: `heard` asks for the desk, and `_heard` reads each row like the
  file of a stranger.
- `site/feedback.js`: `proofOf` is the calculation, the rest is the box.
- `admin_page/feedback.js`: the page of the desk.
- `tests/test_feedback.py`, `tests/test_feedback_page.py`.

## Pages beside the site
A game below `extra/` has visitors with something to say, too, and lies at the same address.
So the program takes `extra/<folder>/` as the page of a text. A login still leads back to
pages of the site alone, which is why there are two patterns, `PAGE` and `BESIDE`.

## Assumptions + risks  (the postmortem ledger)
- **No outside review has read this part.** It is the first door of the program that needs
  no login. The review of 2026-12-30 read the program as it was before. **Would break if**
  a text could reach a page of the site or the archive: nothing but its number does.
- **The calculation stops nobody who wants in.** A program written for this site solves it
  in 0.01 seconds. What holds then is the limit for each address in nginx, and the heap.
- **Many addresses fill the heap of 300** within minutes. Then feedback needs a login until
  somebody presses "Put all without a login away".
- **The address of a search holds the words of the search.** The box says that the address
  of the page goes with the text.
- **A page needs `https://` for the calculation,** since browsers give SHA-256 to no other.
  The program for the server asks for such an address anyway.

## How to verify
`uv run pytest tests/test_feedback.py`, then `uv run pytest -m browser
tests/test_feedback_page.py`.
