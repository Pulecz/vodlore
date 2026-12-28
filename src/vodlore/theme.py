"""Operator colours: `[site.colors]` in vodlore.toml -> site/theme.css (D-078).

The page's colours are tokens (CSS custom properties) defined in the two theme blocks
of site/app.css. The config may replace any of them, in both themes or in one:

    [site.colors]            # both themes
    accent = "#e0a030"
    [site.colors.light]      # the light theme only (also: dark)
    accent = "#8a5a00"

theme.css is a separate small file loaded after app.css, so the stylesheet stays the
same for every archive and the default colours never flash before the operator's.
A name app.css does not define, or a value that is not a hex colour, stops the export:
a misspelt colour that is silently ignored looks like a broken feature.
"""

import difflib, re

BLOCK_RE = re.compile(r"(:root[^{]*)\{([^}]*)\}")
TOKEN_RE = re.compile(r"--([a-z0-9-]+)\s*:")
HEX_RE = re.compile(r"#(?:[0-9a-fA-F]{3}|[0-9a-fA-F]{6})")
HEADER = "/* Colours set by this site's owner; loaded after app.css. */\n"
# the show of a year (#show, D-144) and its picture to post (#year-picture, D-154) are dark in both themes
SELECTORS = {None: ':root, :root[data-theme="dark"], :root[data-theme="light"], #show, #year-picture',
             "dark": ':root, :root[data-theme="dark"], #show, #year-picture',
             "light": ':root[data-theme="light"]'}


def strip_comments(css):
    return re.sub(r"/\*.*?\*/", "", css, flags=re.S)


def tokens(css):
    """Names of the colour tokens a stylesheet's theme blocks define."""
    return {name for _, body in BLOCK_RE.findall(strip_comments(css))
            for name in TOKEN_RE.findall(body)}


def theme_css(site, known):
    """The text of theme.css for a `[site]` table. SystemExit on a bad entry."""
    colors = site.get("colors", {})
    if not isinstance(colors, dict):
        raise SystemExit("vodlore.toml: site.colors must be a table ([site.colors])")
    both = {k: v for k, v in colors.items() if k not in ("dark", "light")}
    out = [HEADER]
    # the one-theme tables come last: with equal weight, the later rule wins
    for theme, table in ((None, both), ("dark", colors.get("dark", {})),
                         ("light", colors.get("light", {}))):
        where = "site.colors" + (f".{theme}" if theme else "")
        if not isinstance(table, dict):
            raise SystemExit(f"vodlore.toml: {where} must be a table ([{where}])")
        for name, value in table.items():
            if name not in known:
                hint = difflib.get_close_matches(name, sorted(known), 1)
                raise SystemExit(
                    f"vodlore.toml: {where}.{name}: no such colour"
                    + (f" - did you mean {hint[0]!r}?" if hint else "")
                    + f" (known: {', '.join(sorted(known))})")
            if not isinstance(value, str) or not HEX_RE.fullmatch(value):
                raise SystemExit(f"vodlore.toml: {where}.{name} = {value!r}: "
                                 f'not a hex colour like "#4ea1ff"')
        if table:
            body = "".join(f"  --{k}: {v};\n" for k, v in table.items())
            out.append(f"{SELECTORS[theme]} {{\n{body}}}\n")
    return "".join(out)
