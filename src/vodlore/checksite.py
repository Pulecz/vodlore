"""Site validation: `tidy -errors` is the hard gate for every page in the shell
(a missing tidy FAILS rather than skips - a gate that silently passes is no gate);
a colour typed outside the stylesheet's theme blocks fails too (D-078);
quick-lint-js runs when installed and fails on findings, warn-skips otherwise.
Behavioural checks (third-party requests, white-label, page==CLI counts) live in
tests/test_browser.py. Run: python -m vodlore.checksite [SITE_DIR] or
`make check-site`."""

import re, shutil, subprocess, sys
from pathlib import Path

from .theme import BLOCK_RE, strip_comments

# tidy 5.8 predates aria-current on links, which is valid HTML and what a screen reader
# uses to name the current page (defect D7). This one line is dropped; any other
# warning fails, so a real one is not lost in noise everybody has learnt to skip.
KNOWN_NOISE = re.compile(r'Warning: <a> proprietary attribute "aria-current"$')
SUMMARY_RE = re.compile(r"^(Tidy found |\d+ warnings?,|No warnings)")
COLOUR_RE = re.compile(
    r"#[0-9a-fA-F]{3,8}\b|\b(?:rgb|hsl|hwb|lab|lch|oklab|oklch)a?\("
    r"|\b(?:white|black|red|green|blue|yellow|orange|gr[ae]y|silver|purple|pink|brown)\b")


def tidy_findings(stderr):
    """tidy's output lines that count, without the known noise and the summary."""
    return [ln.strip() for ln in stderr.splitlines() if ln.strip()
            and not KNOWN_NOISE.search(ln.strip()) and not SUMMARY_RE.match(ln.strip())]


def stray_colours(css):
    """Declarations outside the theme blocks that type a colour instead of a token."""
    rest = BLOCK_RE.sub("", strip_comments(css))
    decls = [d.strip() for body in re.findall(r"\{([^{}]*)\}", rest) for d in body.split(";")]
    # token names carry colour words nowhere, but a var() is never a typed colour
    return [d for d in decls if ":" in d
            and COLOUR_RE.search(re.sub(r"var\([^)]*\)", "", d.split(":", 1)[1]))]


def check_site(site_dir):
    site = Path(site_dir).absolute()             # a page called -x.html is a path to tidy, not an option
    pages = sorted(site.glob("*.html"))
    if not pages:
        raise SystemExit(f"{site}: no .html pages found")
    fails = 0

    if shutil.which("tidy"):
        for page in pages:
            p = subprocess.run(["tidy", "-quiet", "-errors", str(page)],
                               capture_output=True, text=True, stdin=subprocess.DEVNULL)
            found = tidy_findings(p.stderr)
            if found or p.returncode >= 2:  # 2 = errors
                fails += 1
                print(f"  FAIL  {page.name} (tidy):\n" + "\n".join(found or [p.stderr.strip()]))
            else:
                print(f"  ok    {page.name} (tidy)")
    else:
        fails += 1
        print("  FAIL  tidy not installed (Arch: pacman -S tidy) - HTML gate cannot run")

    for css in sorted(site.glob("*.css")):
        if css.name == "theme.css":  # the operator's own colours, in an exported site
            continue
        stray = stray_colours(css.read_text(encoding="utf-8"))
        if stray:
            fails += 1
            print(f"  FAIL  {css.name}: colour typed outside the theme blocks:\n"
                  + "\n".join(f"    {d}" for d in stray))
        else:
            print(f"  ok    {css.name} (colours are tokens)")

    if shutil.which("quick-lint-js"):
        js = [str(f) for f in sorted(site.glob("*.js"))]
        p = subprocess.run(["quick-lint-js", *js], capture_output=True, text=True)
        if p.returncode != 0:
            fails += 1
            print(f"  FAIL  quick-lint-js:\n{(p.stdout + p.stderr).strip()}")
        else:
            print(f"  ok    {len(js)} js file(s) (quick-lint-js)")
    else:
        print("  skip  quick-lint-js not installed")

    print("check-site: all good" if not fails else f"check-site: {fails} problem(s)")
    return fails


if __name__ == "__main__":
    sys.exit(check_site(sys.argv[1] if len(sys.argv) > 1 else "site") or None)
