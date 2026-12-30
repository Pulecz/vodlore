
"""The newest streams as an Atom file, for a feed reader (T-078, DESIGN section 24).

A reader keeps what it once loaded, also what the site takes away later. So an entry is a title,
a date and a link to that day on the site, nothing that was said. A new stream whose title says
where somebody sleeps waits like its minutes do (takeout.Hold).

A feed needs whole addresses, and only the operator knows the site's: without `[site] address`
there is none.
"""

import html

from . import takeout

NAME = "feed.xml"
MOST = 30


def address(site):
    """`[site] address`, with a slash at its end; checked before anything is written."""
    got = site.get("address", "")
    if got and not (isinstance(got, str) and got.startswith(("https://", "http://")) and not set(got) & set(" ?#<>\"")):
        raise SystemExit(f"vodlore.toml: site.address = {got!r}: the whole address of the site, "
                         "like \"https://example.org/archive/\"")
    return got.rstrip("/") + "/" if got else ""


def atom(site, videos, hold):
    """The file's text. `videos` as in data/videos.json."""
    base, name = address(site), site.get("title") or "Archive"
    rows = [(v["date"], vid, v) for vid, v in videos.items() if v["date"] and not v.get("rm")
            and not (int(vid) in hold.fresh and takeout.names(v["title"], hold.words))]
    rows.sort(key=lambda r: (r[0], int(r[1])), reverse=True)
    out = ["<?xml version=\"1.0\" encoding=\"utf-8\"?>", "<feed xmlns=\"http://www.w3.org/2005/Atom\">",
           f"  <title>{_text(name)}</title>", f"  <id>{_text(base)}</id>",
           f"  <updated>{rows[0][0] if rows else '1970-01-01'}T00:00:00Z</updated>",
           f"  <author><name>{_text(site.get('streamer') or name)}</name></author>",
           f'  <link href="{_text(base)}"/>', f'  <link rel="self" type="application/atom+xml" href="{_text(base + NAME)}"/>']
    for date, vid, v in rows[:MOST]:
        out += ["  <entry>", f"    <title>{_text(v['title'] or date)}</title>",
                f"    <id>https://www.youtube.com/watch?v={v['yt']}</id>" if "yt" in v else f"    <id>{_text(base)}index.html?y={date}#stream-{vid}</id>", f"    <updated>{date}T00:00:00Z</updated>",
                f'    <link href="{_text(base)}index.html?y={date}"/>', "  </entry>"]
    return "\n".join([*out, "</feed>", ""])


def _text(s):
    """For XML, which has no way at all to write a control character."""
    return html.escape("".join(c for c in s if c.isprintable()))

