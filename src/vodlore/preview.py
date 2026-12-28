"""What a shared link shows of a page, and the icon in the tab (D-118).

A chat program that shows a link reads the page's head and runs no JavaScript, so the export
writes the site's name and one sentence into each page. A picture needs the site's public
address, which only the operator knows: `preview` under `[site]` is that picture's address.
"""

import html

from . import feed

ABOUT = {
    "index.html": ("", "{n} videos{since}, by day and by title."),
    "words.html": ("Words", "Search every word said in {n} videos. Each hit opens the video at that second."),
    "map.html": ("Map", "Where it happened: routes, places and countries on a map."),
    "stats.html": ("Stats", "Hours live, words said and the longest streams, year by year."),
    "year.html": ("Year", "One year in numbers: its days live, its countries and its chosen moments."),
    "trip.html": ("Trips", "Each trip or series in numbers: its days, its hours and what was said."),
    "moments.html": ("Moments", "Chosen moments. Each opens the video at that second."),
}
TITLE = "<title>{}</title>"
ICON = '<link rel="icon" href="data:,">'
ACCENT = "#4ea1ff"                  # the shell's own, app.css


def picture(site):
    """`[site] preview`, checked before anything is written."""
    address = site.get("preview", "")
    if address and not (isinstance(address, str) and address.startswith(("https://", "http://"))):
        raise SystemExit(f"vodlore.toml: site.preview = {address!r}: the whole address of a picture, "
                         'like "https://example.org/extra/preview.jpg"')
    return address


def head(page, text, site, n, since):
    """The page's HTML with its name, sentence and icon in the head."""
    name, about = ABOUT[page]
    archive = site.get("title") or "Archive"
    title = html.escape(f"{name} \N{EM DASH} {archive}" if name else archive)
    about = html.escape(about.format(n=f"{n:,}", since=f" since {since}" if since else ""))
    tags = [TITLE.format(title), f'<meta name="description" content="{about}">',
            f'<meta property="og:title" content="{title}">', f'<meta property="og:description" content="{about}">',
            '<meta property="og:type" content="website">', f'<meta property="og:site_name" content="{html.escape(archive)}">']
    if address := picture(site):
        tags += [f'<meta property="og:image" content="{html.escape(address)}">',
                 '<meta name="twitter:card" content="summary_large_image">']
    if page == "index.html" and feed.address(site):
        tags.append(f'<link rel="alternate" type="application/atom+xml" title="{title}" href="{feed.NAME}">')
    old = TITLE.format(name or "Archive")
    if text.count(old) != 1 or text.count(ICON) != 1:
        raise RuntimeError(f"{page}: its head has no {old} or no {ICON}")
    return text.replace(old, "\n".join(tags)).replace(ICON, '<link rel="icon" href="icon.svg">')


def icon(site):
    """A play mark in the site's accent colour (theme.py has checked that it is one)."""
    colors = site.get("colors", {})
    accent = colors.get("accent") or colors.get("dark", {}).get("accent") or ACCENT
    return ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32">'
            f'<rect width="32" height="32" rx="7" fill="{accent}"/><path d="M11 8l14 8-14 8z" fill="#fff"/></svg>\n')
