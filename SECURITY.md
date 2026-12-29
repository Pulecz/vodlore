# Security policy

vodlore reads titles, captions and files of strangers and makes a website of them, and that
website is about a real person. So two kinds of problems can hurt somebody, and both are
reported privately first:

- **The usual kind:** a title, a caption, a route file, a helper's file or a link to a
  list that makes the program or a page do something it should not. `vodlore setup` and
  `vodlore admin` open a page on your own computer; anything on another page or computer
  that can use them is one too. `vodlore receive` writes a program for a server that
  everybody can reach: a way past its login, its team or its limits belongs here first
  of all.
- **Its own kind:** a way to read from a finished site what it promises to hide: where
  somebody slept or lives, a private place, a minute or a word that was taken out, a place
  before its time.

## How to report
On GitHub: the Security tab, "Report a vulnerability"
(https://github.com/Pulecz/vodlore/security/advisories/new).

Include what you found, how to reproduce it (a file or a request that triggers it), and
which commit (`git log -1 --format=%h`). **Show it on the made-up archive of `make demo`,
never on the site of a real streamer**, and never write down where a real person is.

## What happens next
- A reply that the report was seen; no fix time is promised. The code was vibecoded and may
  be dangerous by design (see the README's first block).
- The fix ships with a commit message that does not carry the recipe; a release follows.
- About a week after the release the details are published as an advisory, crediting you
  unless you ask not to be named.

Please do not publish the details before the advisory, or 90 days after your report,
whichever comes first.

