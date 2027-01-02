"""What a shared link shows of a page, and the icon in the tab (D-118).

A chat program that shows a link reads the page's head and runs no JavaScript, so the export
writes the site's name and one sentence into each page. A picture needs the site's public
address, which only the operator knows: `preview` under `[site]` is that picture's address.
"""

import html
import re
import struct
import zlib

from . import feed
from .diary import OUTSIDE_RE

ABOUT = {
    "index.html": ("", "{n} videos{since}, by day and by title."),
    "words.html": ("Words", "Search every word said in {n} videos. Each hit opens the video at that second."),
    "map.html": ("Map", "Where it happened: routes, places and countries on a map."),
    "country.html": ("Countries", "Every country, and what was seen there: towns, places and moments."),
    "stats.html": ("Stats", "Hours live, words said and the longest streams, year by year."),
    "year.html": ("Years", "Each year in numbers: its days live, its countries and its chosen moments."),
    "trip.html": ("Trips", "Each trip or series in numbers: its days, its hours and what was said."),
    "stream.html": ("One stream", "The video of a stream, and beside it what was said in it, line by line."),
    "moments.html": ("Moments", "Chosen moments. Each opens the video at that second."),
    "team.html": ("The team", "Where the team says yes or no to what people send."),
    "ideas.html": ("Ideas", "What this site can do, what it could do next, and what you would like."),
    "news.html": ("What's new", "What changed on this site, and what people asked for."),
    "help.html": ("How this site works", "A short part for each page, with examples to press."),
    "guess.html": ("Which country is this?", "Ten pictures a day, the same for everybody: tap on the globe where each one is."),
}
TITLE = "<title>{}</title>"
NEEDS = "This page needs JavaScript. All of it comes from this site itself."
NOSCRIPT = f'<noscript><p class="panel">{NEEDS}</p></noscript>'
ICON = '<link rel="icon" href="data:,">'
CALLED_RE = re.compile(r'(<a id="site-title" href="index\.html">)[^<]*(</a>)')
INSIDE_RE = re.compile(r"[^\s\"'<>\\/:?#][^\s\"'<>\\:]*")
NEW_TAB = ' target="_blank" rel="noopener noreferrer"'
ACCENT = "#4ea1ff"                  # the shell's own, app.css


def picture(site):
    """`[site] preview`, checked before anything is written."""
    address = site.get("preview", "")
    if address and not (isinstance(address, str) and address.startswith(("https://", "http://"))):
        raise SystemExit(f"vodlore.toml: site.preview = {address!r}: the whole address of a picture, "
                         'like "https://example.org/extra/preview.jpg"')
    return address

FOOTER = '<footer id="site-footer" hidden></footer>'      # of every page but the map, which fills its window; common.js writes the rest of it
FIRST = ("streams", "globe")


def _inside(path):
    return bool(INSIDE_RE.fullmatch(path)) and not any(part.startswith(".") for part in path.split("/"))


def _own(site):
    """The entries of `[[site.links]]`, the operator's own links (D-147). SystemExit on one that leads nowhere
    sure: it stands on every page of the site."""
    found = site.get("links", [])
    if not isinstance(found, list) or not all(isinstance(e, dict) for e in found):
        raise SystemExit("vodlore.toml: a link of your own is a block of its own that begins with [[site.links]], in two brackets")
    for n, e in enumerate(found, 1):
        where, title, href = f"vodlore.toml: site.links, number {n}", e.get("title"), e.get("href")
        if strange := set(e) - {"title", "href", "picture", "text"}:
            raise SystemExit(f"{where}: it has {sorted(strange)[0]!r}; a link has title and href, and picture and text if it is to be a card on the first page")
        if not isinstance(title, str) or not title.strip() or not title.isprintable():
            raise SystemExit(f"{where}: title is the text of the link, one line in quotes")
        if not isinstance(href, str) or not (OUTSIDE_RE.fullmatch(href) or _inside(href)):
            raise SystemExit(f"{where}: href = {href!r}: a path inside the site, like 'extra/guide/index.html', or an address that begins with https://")
        shot, text = e.get("picture"), e.get("text")
        if shot is not None and not (isinstance(shot, str) and _inside(shot) and shot.lower().endswith((".jpg", ".jpeg", ".png", ".webp"))):
            raise SystemExit(f"{where}: picture = {shot!r}: a .jpg, .png or .webp inside the site, like 'extra/guide/card.jpg'")
        if text is not None and not (isinstance(text, str) and text.strip() and text.isprintable() and shot):
            raise SystemExit(f"{where}: text is the line below the picture, in quotes; it needs a picture")
    return found


def links(site):
    """[(title, address)] of those without a picture: they stand at the bottom of every page."""
    return [(e["title"].strip(), e["href"]) for e in _own(site) if "picture" not in e]


def doors(site):
    """Those with a picture: each is a card on the first page (D-206)."""
    return [{"title": e["title"].strip(), "href": e["href"], "picture": e["picture"], "text": e.get("text", "").strip()} for e in _own(site) if "picture" in e]


def own_files(site):
    """[(what it is for, path inside the site)] of what these links need."""
    return [(f"{what} of {e['title'].strip()!r}", e[key]) for e in _own(site) for what, key in (("the link", "href"), ("the picture", "picture"))
            if key in e and not e[key].startswith("https://")]


def names(site):
    """Two names, each of a person: `[site] made_by`, whom to tell when something should go (D-149), on every
    page; `streamer`, whose streams these are, with `streamer_page`, an address of their own (D-202)."""
    for key in ("made_by", "streamer"):
        name = site.get(key, "")
        if not isinstance(name, str) or not name.isprintable() or len(name) > 60 or name != name.strip():
            raise SystemExit(f"vodlore.toml: site.{key} = {name!r}: one name, in quotes, of at most 60 letters")
    if page := site.get("streamer_page", ""):
        if not isinstance(page, str) or not OUTSIDE_RE.fullmatch(page):
            raise SystemExit(f"vodlore.toml: site.streamer_page = {page!r}: an address that begins with https://")
        if not site.get("streamer"):
            raise SystemExit("vodlore.toml: site.streamer_page needs site.streamer, the name that leads there")
    made_with(site.get("made_with"))


CODE_AT = ("github", "zabagit")          # the places of code that have a sign in site/icons.js


def made_with(what):
    """`[site.made_with]`: the program that the operator names at the bottom of every page, and where its code is (D-254)."""
    if what is None:
        return
    if not isinstance(what, dict):
        raise SystemExit("vodlore.toml: site.made_with is a part of its own, [site.made_with], with a name and where the code is")
    name = what.get("name")
    if not isinstance(name, str) or not name.strip() or not name.isprintable() or len(name) > 60 or name != name.strip():
        raise SystemExit(f"vodlore.toml: site.made_with.name = {name!r}: one name, in quotes, of at most 60 letters")
    for place, href in what.items():
        if place != "name" and place not in CODE_AT:
            raise SystemExit(f"vodlore.toml: site.made_with has {place!r}; it knows name, {' and '.join(CODE_AT)}")
        if place != "name" and not (isinstance(href, str) and OUTSIDE_RE.fullmatch(href)):
            raise SystemExit(f"vodlore.toml: site.made_with.{place} = {href!r}: an address that begins with https://")


def menu(page, text, own):
    """The page with the operator's links in its footer."""
    if not own or page == "map.html":
        return text
    if text.count(FOOTER) != 1:
        raise RuntimeError(f"{page}: it has no footer, or two")
    tags = " ".join(f'<a href="{html.escape(href)}"{NEW_TAB if href.startswith("https://") else ""}>{html.escape(title)}</a>' for title, href in own)
    return text.replace(FOOTER, f'<footer id="site-footer"><nav id="elsewhere" aria-label="elsewhere">{tags}</nav></footer>')


def first(page, text, site, seen):
    """`[site] first_page = "globe"`: who opens the site gets the globe with the countries (D-175). The page of the
    streams stays at its address, which so many links lead to; only without anything behind it it leads on.
    `seen`: there is a country to show."""
    if (want := site.get("first_page", FIRST[0])) not in FIRST:
        raise SystemExit(f"vodlore.toml: site.first_page = {want!r}: it is one of {', '.join(FIRST)}")
    if want == FIRST[0] or not seen:
        return text
    text = text.replace('<a href="index.html"', '<a href="index.html#home"')
    return text.replace('<html lang="en">', '<html lang="en" data-first="map.html?v=countries">') if page == "index.html" else text


def whose(site, said):
    """The first sentence of the site, as site/home.js has it."""
    who = site.get("streamer")
    return f"Every stream{f' of {who}' if who else ''}{', and what was said in them' if said else ''}"


def without_script(page, text, site, about, said, since):
    """Who reads a page without JavaScript is told whose streams these are and who made the site (D-276): a search engine,
    a program that shows where a link leads, somebody who switched it off."""
    if text.count(NOSCRIPT) != 1:
        raise RuntimeError(f"{page}: it has no place for who has no JavaScript")
    title, fan = site.get("title") or "Archive", site.get("made_by")
    name = ABOUT[page][0] or whose(site, said)
    lines = [about if ABOUT[page][0] else f"{title} is an archive with a search{f', from {since} until today' if since else ''}."]
    if fan:
        lines.append(f"Unofficial, made by a fan. Should something go away? Tell {fan}.")
    told = "".join(f"<p>{html.escape(line)}</p>" for line in [*lines, NEEDS])
    return text.replace(NOSCRIPT, f'<noscript><div class="panel"><h2>{html.escape(name)}</h2>{told}</div></noscript>')


def head(page, text, site, n, since, said=False):
    """The page's HTML with its name, sentence and icon in the head. `said`: there are words to search."""
    name, about = ABOUT[page]
    archive = site.get("title") or "Archive"
    title = html.escape(f"{name} \N{EM DASH} {archive}" if name else archive)
    about = about.format(n=f"{n:,}", since=f" since {since}" if since else "")
    text = without_script(page, text, site, about, said, since)
    if page == "index.html" and site.get("streamer"):           # a link to the site says whose it is
        about = f"Every stream of {site['streamer']}{f' since {since}' if since else ''}{', and what was said in them' if said else ''}."
        about += " Unofficial, made by a fan." if site.get("made_by") else ""
    about = html.escape(about)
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
    text, n = CALLED_RE.subn(lambda m: f"{m[1]}{html.escape(archive)}{m[2]}", text)          # before any script, and without one (D-277)
    if n != 1:
        raise RuntimeError(f"{page}: no place for the site's name at its top")
    return text.replace(old, "\n".join(tags)).replace(ICON, '<link rel="icon" href="icon.svg">')


def accent_of(site):
    colors = site.get("colors", {})
    return colors.get("accent") or colors.get("dark", {}).get("accent") or ACCENT


def icon(site):
    """A play mark in the site's accent colour (theme.py has checked that it is one)."""
    accent = accent_of(site)
    return ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32">'
            f'<rect width="32" height="32" rx="7" fill="{accent}"/><path d="M11 8l14 8-14 8z" fill="#fff"/></svg>\n')


def png(site, size, corner=7):
    """The same mark as a picture of `size` pixels, for who asks for no SVG. Each row is measured at four heights."""
    ink = accent_of(site)[1:]
    ink = bytes.fromhex(ink if len(ink) == 6 else "".join(c * 2 for c in ink))
    one, rows = 32 / size, bytearray()

    def cover(spans):
        """How much of each pixel of a row lies in `spans`, one (from, to) for each height, in pixels."""
        return [sum(max(0, min(b, x + 1) - max(a, x)) for a, b in spans) / 4 for x in range(size)]
    for y in range(size):
        at = [(y + (n + .5) / 4) * one for n in range(4)]
        cut = [corner - (corner ** 2 - max(0, corner - min(h, 32 - h)) ** 2) ** .5 for h in at]
        back, mark = cover([(c / one, size - c / one) for c in cut]), cover([(11 / one, (11 + max(0, 14 - 1.75 * abs(h - 16))) / one) for h in at])
        rows += b"\0" + b"".join(bytes([*(round(c + (255 - c) * m) for c in ink), round(255 * b)]) for b, m in zip(back, mark))
    part = lambda kind, data: struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))  # noqa: E731
    return b"\x89PNG\r\n\x1a\n" + part(b"IHDR", struct.pack(">IIBBBBB", size, size, 8, 6, 0, 0, 0)) + part(b"IDAT", zlib.compress(bytes(rows), 9)) + part(b"IEND", b"")


def icons(site):
    """{name: bytes} of what browsers and link previews ask for by themselves, whatever the page says."""
    small = png(site, 32)
    return {"favicon.ico": struct.pack("<HHHBBBBHHII", 0, 1, 1, 32, 32, 0, 0, 1, 32, len(small), 22) + small,
            "apple-touch-icon.png": png(site, 180, corner=0)}            # a phone rounds it by itself
