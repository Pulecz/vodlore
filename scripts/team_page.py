"""Write the page for the people around a streamer (T-088): what the site is, what it never does,
how the nights are protected, and what is not good about it.

Usage: uv run python -I scripts/team_page.py ARCHIVE [--name NAME] [--contact TEXT]

Reads the finished site of ARCHIVE and takes pictures of its pages with the system's Chromium,
from this computer only. Writes ARCHIVE/site/extra/team/: one page in English and Korean and
its pictures. `site/extra/` is the operator's own folder, so an export leaves it alone, but for
these pictures: one that shows another state of the site is removed, since what was taken out
stays readable in it. So this script runs the export first, and notes what the pictures show. The
page goes to the server with the site. It names a real person, so it is never in this repo.
"""

import argparse
import functools
import html
import http.server
import json
import re
import sys
import threading
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
from vodlore import cli, db, nights, serve, shots, takeout, trust  # noqa: E402
from vodlore.archive import load_config  # noqa: E402
from vodlore.fetch import DAYS_GONE  # noqa: E402
from vodlore.geo import PLACE_DELAY_DAYS, hold_days  # noqa: E402

LANGS = {"en": "English", "ko": "\ud55c\uad6d\uc5b4"}
SHOTS = [("home", "index.html"), ("words", "words.html?q={word}"), ("trip", "trip.html?c={trip}"), ("country", "country.html?c={country}"), ("map", "map.html")]

STYLE = """
main.team { max-width: 860px; margin: 0 auto; padding: 24px 16px 64px; font-size: 16px; line-height: 1.6; }
.team h1 { font-size: 28px; line-height: 1.25; margin: 0 0 12px; } .team h2 { font-size: 20px; margin: 40px 0 8px; }
.team p, .team li { max-width: 68ch; } .team li { margin: 6px 0; } .team figure { margin: 20px 0; }
.team img { display: block; width: 100%; height: auto; border: 1px solid var(--line); border-radius: 8px; }
.team figcaption { margin-top: 6px; font-size: 14px; color: var(--muted); }
.team .first { padding: 14px 16px; border: 1px solid var(--line); border-radius: 8px; background: var(--panel); }
.team nav { display: flex; gap: 8px; margin-bottom: 24px; } html[lang=en] .ko, html[lang=ko] .en { display: none; }
.team nav button[aria-pressed=true] { border-color: var(--accent); }
"""


def texts(n, delay, hold, name, contact, stays=True):
    """[(tag, English, Korean)]; `fig:` tags are pictures with a line below. `stays`: what is said about a hotel
    in a town that the streamer came back to is hidden for good (D-196)."""
    whose = (f"{name}'s streams", f"{name} \ubc29\uc1a1") if name else ("the streams", "\ubc29\uc1a1")
    write = contact or "whoever sent you this link"
    write_ko = contact or "\uc774 \ub9c1\ud06c\ub97c \ubcf4\ub0b8 \uc0ac\ub78c"
    return [
        ("h1", f"Every word of {whose[0]}, searchable", f"{whose[1]}\uc5d0\uc11c \ud55c \ubaa8\ub4e0 \ub9d0\uc744 \ucc3e\uc544\ubcf4\uae30"),
        ("first", f"Everybody who has the link can read this site; when it asks for a password, only who knows that, too. It was made without being asked, "
                  f"so the decision is yours: if you do not want it, write to {write} and it goes away.",
         f"\ub9c1\ud06c\uac00 \uc788\uc73c\uba74 \ub204\uad6c\ub098 \uc774 \uc0ac\uc774\ud2b8\ub97c \ubcfc \uc218 \uc788\uc5b4\uc694. \ube44\ubc00\ubc88\ud638\ub97c \ubb3b\ub294\ub2e4\uba74 \ube44\ubc00\ubc88\ud638\ub3c4 \uc544\ub294 \uc0ac\ub78c\ub9cc \ubcfc \uc218 \uc788\uc5b4\uc694. \ubd80\ud0c1\ubc1b\uc9c0 \uc54a\uace0 \ub9cc\ub4e0 \uac83\uc774\ub77c \uacb0\uc815\uc740 \uc5ec\ub7ec\ubd84\uc758 \ubaab\uc774\uc5d0\uc694. \uc6d0\ud558\uc9c0 \uc54a\uc73c\uc2dc\uba74 \uc5f0\ub77d \uc8fc\uc138\uc694 ({write_ko}). \ubc14\ub85c \ub0b4\ub9b4\uac8c\uc694."),
        ("p", "The Korean on this site and on this page was written by a program. Nobody who speaks Korean has read it yet.",
         "\uc774 \uc0ac\uc774\ud2b8\uc640 \uc774 \ud398\uc774\uc9c0\uc758 \ud55c\uad6d\uc5b4\ub294 \ud504\ub85c\uadf8\ub7a8\uc774 \uc37c\uc5b4\uc694. \uc544\uc9c1 \ud55c\uad6d\uc5b4\ub97c \ud558\ub294 \uc0ac\ub78c\uc774 \uc77d\uc5b4 \ubcf4\uc9c0 \uc54a\uc558\uc5b4\uc694."),
        ("h2", "What it does", "\ud560 \uc218 \uc788\ub294 \uac83"),
        ("p", f"It covers {n['streams']:,} streams since {n['since']}, {n['hours']:,} hours. Type a word and you get every second at which it was said. "
              "A press opens YouTube at that second.",
         f"{n['since']}\ub144\ubd80\ud130 \ubc29\uc1a1 {n['streams']:,}\uac1c, {n['hours']:,}\uc2dc\uac04\uc774 \ub4e4\uc5b4 \uc788\uc5b4\uc694. \ub2e8\uc5b4\ub97c \uc4f0\uba74 \uadf8 \ub9d0\uc744 \ud55c \uc21c\uac04\uc774 \ubaa8\ub450 \ub098\uc624\uace0, \ub204\ub974\uba74 \uc720\ud29c\ube0c\uac00 \uadf8 \uc21c\uac04\ubd80\ud130 \uc5f4\ub824\uc694."),
        ("fig:home", "The first page: search, the countries, the year and the newest trip.", "\uccab \ud398\uc774\uc9c0: \uac80\uc0c9, \ub2e4\ub140\uc628 \ub098\ub77c, \uc62c\ud574\uc640 \ucd5c\uadfc \uc5ec\ud589."),
        ("fig:words", "Every place where one word was said.", "\ud55c \ub2e8\uc5b4\ub97c \ub9d0\ud55c \ubaa8\ub4e0 \uacf3."),
        ("fig:trip", "Each trip has a page: its days, its route, its challenges and what was said on it.",
         "\uc5ec\ud589\ub9c8\ub2e4 \ud398\uc774\uc9c0\uac00 \uc788\uc5b4\uc694: \ub0a0\uc9dc, \uacbd\ub85c, \ub3c4\uc804, \uadf8\ub9ac\uace0 \uadf8\ub54c \ud55c \ub9d0."),
        ("fig:country", "Each country has a page: its towns, the days there, and pictures from the streams.",
         "\ub098\ub77c\ub9c8\ub2e4 \ud398\uc774\uc9c0\uac00 \uc788\uc5b4\uc694: \ub3c4\uc2dc, \uadf8\uacf3\uc5d0\uc11c \ubcf4\ub0b8 \ub0a0, \ubc29\uc1a1 \ud654\uba74."),
        ("fig:map", "The countries and the routes on a globe.", "\uc9c0\uad6c\ubcf8 \uc704\uc758 \ub098\ub77c\uc640 \uacbd\ub85c."),
        ("p", "Viewers can collect moments in a list and send the list as a link. Editors get the same list as one video.",
         "\uc2dc\uccad\uc790\ub294 \uc21c\uac04\uc744 \ubaa9\ub85d\uc5d0 \ub2f4\uc544 \ub9c1\ud06c\ub85c \ubcf4\ub0bc \uc218 \uc788\uc5b4\uc694. \ud3b8\uc9d1\uc790\ub294 \uac19\uc740 \ubaa9\ub85d\uc744 \uc601\uc0c1 \ud558\ub098\ub85c \ub9cc\ub4e4 \uc218 \uc788\uc5b4\uc694."),
        ("h2", "What it never does", "\uc808\ub300 \ud558\uc9c0 \uc54a\ub294 \uac83"),
        ("li", "It never touches a live stream. It knows only videos that are already on YouTube.",
         "\uc0dd\ubc29\uc1a1\uc740 \uac74\ub4dc\ub9ac\uc9c0 \uc54a\uc544\uc694. \uc774\ubbf8 \uc720\ud29c\ube0c\uc5d0 \uc62c\ub77c\uc628 \uc601\uc0c1\ub9cc \uc54c\uace0 \uc788\uc5b4\uc694."),
        ("li", "It holds no copies of the videos. They play from YouTube, from your channel.",
         "\uc601\uc0c1\uc744 \ubcf5\uc0ac\ud574 \ub450\uc9c0 \uc54a\uc544\uc694. \uc720\ud29c\ube0c \ucc44\ub110\uc5d0\uc11c \ubc14\ub85c \uc7ac\uc0dd\ub3fc\uc694."),
        ("li", "Its small pictures are the previews that YouTube makes of every video.", "\uc791\uc740 \uc0ac\uc9c4\uc740 \uc720\ud29c\ube0c\uac00 \uc601\uc0c1\ub9c8\ub2e4 \ub9cc\ub4dc\ub294 \ubbf8\ub9ac\ubcf4\uae30\uc608\uc694."),
        ("li", "It shows no advertising, takes no money and asks nobody for an account. No page counts or follows its visitors.",
         "\uad11\uace0\ub3c4, \ub3c8\ub3c4, \uacc4\uc815\ub3c4 \uc5c6\uc5b4\uc694. \uc5b4\ub5a4 \ud398\uc774\uc9c0\ub3c4 \ubc29\ubb38\uc790\ub97c \uc138\uac70\ub098 \ucd94\uc801\ud558\uc9c0 \uc54a\uc544\uc694."),
        ("h2", "Where the nights were spent", "\ubb35\uc740 \uacf3\uc740 \ub098\uc624\uc9c0 \uc54a\uc544\uc694"),
        ("p", "A map of a trip can tell a stranger where somebody sleeps. So these are built in:",
         "\uc5ec\ud589 \uc9c0\ub3c4\ub294 \ub0af\uc120 \uc0ac\ub78c\uc5d0\uac8c \uc219\uc18c\ub97c \uc54c\ub824 \uc904 \uc218 \uc788\uc5b4\uc694. \uadf8\ub798\uc11c \uc774\ub807\uac8c \ub9cc\ub4e4\uc5c8\uc5b4\uc694:"),
        ("li", f"Routes and places appear {delay} days after the stream, never earlier." if delay else
         f"Routes and places appear with the stream. Only what names a hotel or a room waits, {hold} days.",
         f"\uacbd\ub85c\uc640 \uc7a5\uc18c\ub294 \ubc29\uc1a1 {delay}\uc77c \ub4a4\uc5d0\uc57c \ub098\uc640\uc694." if delay else
         f"\uacbd\ub85c\uc640 \uc7a5\uc18c\ub294 \ubc29\uc1a1\uacfc \ud568\uaed8 \ub098\uc640\uc694. \ud638\ud154\uc774\ub098 \ubc29 \uc774\uc57c\uae30\uac00 \uc788\ub294 \uac83\ub9cc {hold}\uc77c \ub4a4\uc5d0 \ub098\uc640\uc694."),
        ("li", "The line stops up to 2 km before each place where a night was spent. Hotels, camps and rooms are left out, also later.",
         "\uacbd\ub85c\ub294 \ubb35\uc740 \uacf3\uc5d0\uc11c \ucd5c\ub300 2km \uc804\uc5d0 \ub04a\uaca8\uc694. \ud638\ud154, \ucea0\ud551\uc7a5, \ubc29\uc740 \ub098\uc911\uc5d0\ub3c4 \ub098\uc624\uc9c0 \uc54a\uc544\uc694."),
        ("li", f"Minutes in which a hotel or a room is mentioned can not be searched for the first {hold} days.",
         f"\ud638\ud154\uc774\ub098 \ubc29 \uc774\uc57c\uae30\uac00 \ub098\uc624\ub294 \ubd80\ubd84\uc740 \ucc98\uc74c {hold}\uc77c \ub3d9\uc548 \uac80\uc0c9\ub418\uc9c0 \uc54a\uc544\uc694."),
        *([("li", "In a town you came back to they stay hidden for good, and so they do where nobody wrote down the town.",
            "\ub2e4\uc2dc \ucc3e\uc544\uac04 \ub3c4\uc2dc\uc5d0\uc11c\ub294 \uacc4\uc18d \uc228\uaca8\uc838 \uc788\uc5b4\uc694. \ub3c4\uc2dc\uac00 \uc801\ud600 \uc788\uc9c0 \uc54a\uc740 \ubc29\uc1a1\ub3c4 \ub9c8\ucc2c\uac00\uc9c0\uc608\uc694.")] if stays else []),
        ("li", f"A minute, a word, a place or a whole stream can be taken out at any time. A video that you delete on YouTube leaves this site too, once it was missing on {DAYS_GONE} days.",
         f"\uba87 \ubd84, \ub2e8\uc5b4, \uc7a5\uc18c, \ubc29\uc1a1 \uc804\uccb4\ub97c \uc5b8\uc81c\ub4e0 \ube84 \uc218 \uc788\uc5b4\uc694. \uc720\ud29c\ube0c\uc5d0\uc11c \uc0ad\uc81c\ud55c \uc601\uc0c1\uc740 {DAYS_GONE}\uc77c \ub3d9\uc548 \ubcf4\uc774\uc9c0 \uc54a\uc73c\uba74 \uc5ec\uae30\uc5d0\uc11c\ub3c4 \uc0ac\ub77c\uc838\uc694."),
        ("p", "What it can not do: hide what a video on YouTube shows by itself. Whoever watches the video sees what is in it.",
         "\ud560 \uc218 \uc5c6\ub294 \uac83: \uc720\ud29c\ube0c \uc601\uc0c1\uc5d0 \ub098\uc624\ub294 \uac83\uc740 \uac00\ub9b4 \uc218 \uc5c6\uc5b4\uc694. \uc601\uc0c1\uc744 \ubcf4\ub294 \uc0ac\ub78c\uc740 \uadf8 \ub0b4\uc6a9\uc744 \ub2e4 \ubd10\uc694."),
        ("h2", "What is not good yet", "\uc544\uc9c1 \ubd80\uc871\ud55c \uac83"),
        ("li", "The words come from YouTube's automatic captions. They mishear, names above all.",
         "\ub2e8\uc5b4\ub294 \uc720\ud29c\ube0c \uc790\ub3d9 \uc790\ub9c9\uc5d0\uc11c \uc654\uc5b4\uc694. \ud2b9\ud788 \uc774\ub984\uc744 \uc790\uc8fc \uc798\ubabb \ubc1b\uc544\uc368\uc694."),
        *([("li", f"{n['silent']:,} of {n['videos']:,} videos have no captions on YouTube. " +
         (f"A program at home wrote down {n['heard']} of them so far; the others can not be searched." if n["heard"] else "They can not be searched."),
         f"\uc601\uc0c1 {n['videos']:,}\uac1c \uc911 {n['silent']:,}\uac1c\ub294 \uc720\ud29c\ube0c\uc5d0 \uc790\ub9c9\uc774 \uc5c6\uc5b4\uc694. " +
         (f"\uadf8\uc911 {n['heard']}\uac1c\ub294 \uc9d1\uc5d0 \uc788\ub294 \ud504\ub85c\uadf8\ub7a8\uc774 \ubc1b\uc544\uc37c\uace0, \ub098\uba38\uc9c0\ub294 \uac80\uc0c9\ud560 \uc218 \uc5c6\uc5b4\uc694." if n["heard"] else "\uc774 \uc601\uc0c1\ub4e4\uc740 \uac80\uc0c9\ud560 \uc218 \uc5c6\uc5b4\uc694."))] if n['silent'] else []),
        ("li", f"{n['routes']} of {n['trips']} trips have a route so far, and {n['moments']} moments are chosen. That is work by hand, and you know better which ones matter.",
         f"\uc9c0\uae08\uc740 \uc5ec\ud589 {n['trips']}\uac1c \uc911 {n['routes']}\uac1c\uc5d0 \uacbd\ub85c\uac00 \uc788\uace0, \uace0\ub978 \uc21c\uac04\uc740 {n['moments']}\uac1c\uc608\uc694. \uc190\uc73c\ub85c \ud558\ub294 \uc77c\uc774\uace0, \ubb34\uc5c7\uc774 \uc911\uc694\ud55c\uc9c0\ub294 \uc5ec\ub7ec\ubd84\uc774 \ub354 \uc798 \uc54c\uc544\uc694."),
        ("h2", "If you want it", "\uc6d0\ud558\uc2e0\ub2e4\uba74"),
        ("p", f"The program costs nothing. It is free and open: anybody may read it, change it and use it. The website it makes is yours without any condition. "
              f"It is a folder of files, {n['size']} GB here, that any web server can show.",
         f"\ud504\ub85c\uadf8\ub7a8\uc740 \ubb34\ub8cc\uc774\uace0 \uacf5\uac1c\ub418\uc5b4 \uc788\uc5b4\uc11c \ub204\uad6c\ub098 \uc77d\uace0, \uace0\uce58\uace0, \uc4f8 \uc218 \uc788\uc5b4\uc694. \ub9cc\ub4e4\uc5b4\uc9c4 \uc6f9\uc0ac\uc774\ud2b8\ub294 \uc544\ubb34 \uc870\uac74 \uc5c6\uc774 \uc5ec\ub7ec\ubd84 \uac83\uc774\uc5d0\uc694. \ud30c\uc77c \ud3f4\ub354 \ud558\ub098\uc774\uace0 \uc9c0\uae08 \ud06c\uae30\ub294 {n['size']}GB\uc608\uc694. \uc5b4\ub290 \uc6f9 \uc11c\ubc84\uc5d0\ub098 \uc62c\ub9b4 \uc218 \uc788\uc5b4\uc694."),
        ("p", "Whoever looks after it needs a computer with Linux: new streams come in with one command, and a page on that computer "
              "puts them into trips, corrects names and takes things out. Viewers you trust can send corrections as a small file.",
         "\uad00\ub9ac\ud558\ub294 \uc0ac\ub78c\uc5d0\uac8c\ub294 \ub9ac\ub205\uc2a4 \ucef4\ud4e8\ud130\uac00 \ud544\uc694\ud574\uc694. \uc0c8 \ubc29\uc1a1\uc740 \uba85\ub839 \ud558\ub098\ub85c \ub4e4\uc5b4\uc624\uace0, \uadf8 \ucef4\ud4e8\ud130\uc758 \ud398\uc774\uc9c0\uc5d0\uc11c \uc5ec\ud589\uc5d0 \ub123\uace0, \uc774\ub984\uc744 \uace0\uce58\uace0, \ube84 \uac83\uc744 \ube7c\uc694. \ubbff\uc744 \uc218 \uc788\ub294 \uc2dc\uccad\uc790\ub294 \uc218\uc815 \uc81c\uc548\uc744 \uc791\uc740 \ud30c\uc77c\ub85c \ubcf4\ub0bc \uc218 \uc788\uc5b4\uc694."),
        ("p", f"Three things to tell {write}: whether it may exist at all, whether it stays private or becomes public, and what has to go.",
         "\uc54c\ub824 \uc8fc\uc138\uc694: \uc774 \uc0ac\uc774\ud2b8\uac00 \uc788\uc5b4\ub3c4 \ub418\ub294\uc9c0, \ube44\uacf5\uac1c\ub85c \ub458\uc9c0 \uacf5\uac1c\ud560\uc9c0, \uadf8\ub9ac\uace0 \ubb34\uc5c7\uc744 \ube7c\uc57c \ud558\ub294\uc9c0."),
        ("p", "If a home or a family's place must never show on the map, tell us a rough area around it, not the address.",
         "\uc9d1\uc774\ub098 \uac00\uc871\uc774 \uc0ac\ub294 \uacf3\ucc98\ub7fc \uc9c0\ub3c4\uc5d0 \uc808\ub300 \ub098\uc624\uba74 \uc548 \ub418\ub294 \uacf3\uc774 \uc788\ub2e4\uba74, \uc8fc\uc18c\uac00 \uc544\ub2c8\ub77c \uadf8 \uc8fc\ubcc0\uc758 \ub300\ub7b5\uc801\uc778 \uad6c\uc5ed\ub9cc \uc54c\ub824 \uc8fc\uc138\uc694."),
    ]


def numbers(root):
    data = root / "site/data"
    read = {n: json.loads((data / f"{n}.json").read_text(encoding="utf-8")) for n in ("stats", "meta", "collections", "videos")}
    s, trips = read["stats"], [c for c in read["collections"].values() if c["kind"] == "trip"]
    heard = sum(1 for v in read["videos"].values() if v.get("heard"))
    return {"streams": s["streams"], "videos": s["videos"], "hours": round(s["hours"]), "since": s["first"][:4], "silent": s["silent"] + heard,
            "heard": heard, "moments": read["meta"].get("moments", 0),
            "size": round(sum(f.stat().st_size for f in (root / "site").rglob("*") if f.is_file()) / 1e9, 1),
            "trips": len(trips), "routes": sum(1 for t in trips if t.get("has_geo"))}


# a file of its own: the server of a private link lets no script inside a page run
SCRIPT = """"use strict";
const buttons = document.querySelectorAll("[data-lang]");
function speak(lang) {
  document.documentElement.lang = lang;
  for (const b of buttons) b.setAttribute("aria-pressed", String(b.dataset.lang === lang));
}
for (const b of buttons) b.addEventListener("click", () => speak(b.dataset.lang));
for (const i of document.querySelectorAll("figure img")) {
  const gone = () => i.closest("figure").remove();     // an export took the picture away: the page is whole without it
  if (i.complete && !i.naturalWidth) gone(); else i.addEventListener("error", gone);
}
speak(navigator.languages.some((l) => l.startsWith("ko")) ? "ko" : "en");
"""


def page(rows, title):
    out, items = [], False
    for tag, *both in rows:
        if (tag == "li") != items:
            items = tag == "li"
            out.append("<ul>" if items else "</ul>")
        for lang, text in zip(LANGS, both):
            text = html.escape(text)
            if tag.startswith("fig:"):
                name = tag[4:]
                out.append(f'<figure class="{lang}" lang="{lang}"><a href="{name}-{lang}.png"><img src="{name}-{lang}.png" alt="{text}" width="1280" height="800" '
                           f'loading="lazy"></a><figcaption>{text}</figcaption></figure>')
            elif tag == "first":
                out.append(f'<p class="first {lang}" lang="{lang}">{text}</p>')
            else:
                out.append(f'<{tag} class="{lang}" lang="{lang}">{text}</{tag}>')
    if items:
        out.append("</ul>")
    buttons = "".join(f'<button type="button" data-lang="{c}" lang="{c}">{name}</button>' for c, name in LANGS.items())
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="referrer" content="no-referrer">
<meta name="robots" content="noindex">
<title>{html.escape(title)}</title>
<link rel="icon" href="../../icon.svg">
<link rel="stylesheet" href="../../app.css">
<link rel="stylesheet" href="../../theme.css">
<style>{STYLE}</style>
</head>
<body>
<main class="team">
<nav aria-label="language">{buttons}<a class="en" href="../../index.html">Open the site</a><a class="ko" href="../../index.html" lang="ko">\uc0ac\uc774\ud2b8 \uc5f4\uae30</a></nav>
{chr(10).join(out)}
</main>
<script src="team.js"></script>
</body>
</html>
"""


class Quiet(serve.RangeHandler):
    def log_message(self, *_):
        pass


def shown(trips, ways=None):
    """The newest trip whose route somebody drew, as on the first page; else one with places on the map; else
    the newest. `ways` = `trips` of trips.json: a day in `guess` has only a line between its places."""
    drawn = {k for k, w in (ways or {}).items() if set(w.get("days") or ()) - {str(d) for d in w.get("guess") or ()}}
    return max(trips, key=lambda c: (c[0] in drawn, bool(c[1].get("has_geo")), int(c[0])))[1]["slug"] if trips else ""


def last_time(out):
    """(name, contact) of the page that is there, so a new one needs no words of the old command."""
    try:
        page = (out / "index.html").read_text(encoding="utf-8")
    except OSError:
        return "", ""
    name = re.search(r">Every word of (.*)'s streams, searchable<", html.unescape(page))
    contact = re.search(r"if you do not want it, write to (.*) and it goes away\.<", html.unescape(page))
    return name[1] if name else "", contact[1] if contact and contact[1] != "whoever sent you this link" else ""


def richest(root):
    """The country with the most towns, so that its picture shows what such a page can hold."""
    towns = {p.stem: len(json.loads(p.read_text(encoding="utf-8")).get("towns", ())) for p in (root / "site/data/country").glob("*.json")}
    return max(sorted(towns), key=towns.get, default="")


def pictures(root, out, word):
    """One picture of each page in both languages, 1280 x 800, from a server on this computer."""
    from playwright.sync_api import sync_playwright
    all_of_them = json.loads((root / "site/data/collections.json").read_text(encoding="utf-8"))
    ways = root / "site/data/trips.json"
    trip = shown([(k, c) for k, c in all_of_them.items() if c["kind"] == "trip"], json.loads(ways.read_text(encoding="utf-8"))["trips"] if ways.exists() else None)
    country = richest(root)
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Quiet, directory=str(root / "site")))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(executable_path="/usr/lib/chromium/chromium", chromium_sandbox=True, args=["--use-gl=angle", "--use-angle=swiftshader"])
            for lang in LANGS:
                tab = browser.new_page(viewport={"width": 1280, "height": 800}, color_scheme="dark")
                tab.add_init_script(f"localStorage.setItem('language', '{lang}')")
                for name, path in SHOTS:
                    tab.goto(f"http://127.0.0.1:{server.server_address[1]}/" + path.format(word=word, trip=trip, country=country))
                    tab.wait_for_load_state("networkidle")
                    if name == "map":
                        tab.wait_for_function("(() => { const m = document.getElementById('map').map; return m && m.loaded() && !m.isMoving(); })()", timeout=60000)
                    tab.screenshot(path=out / f"{name}-{lang}.png")
            browser.close()
    finally:
        server.shutdown()


def exported(root):
    """The site as today's settings want it, before anybody takes a picture of it. A new stream is read
    first: the export refuses to go on without that."""
    cli.main(["-C", str(root), "index"])
    cli.main(["-C", str(root), "export"])


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("archive", type=Path)
    ap.add_argument("--name", help="how the streamer is called on the page (default: as on the page that is there)")
    ap.add_argument("--contact", help='who decides with them, for example "Sam on Discord" (default: as before)')
    ap.add_argument("--word", default="soup", help="the word of the search picture")
    ap.add_argument("--no-pictures", action="store_true", help="only the text, the pictures stay as they are")
    args = ap.parse_args(argv)
    trust.ask(args.archive)
    cfg = load_config(args.archive / "vodlore.toml")
    if not nights.on(cfg) or not cfg.site.get("hold_minutes", True) or cfg.site.get("keep_removed"):
        raise SystemExit("team_page: this archive has a protection switched off that the page promises")
    delay = cfg.site.get("place_delay_days", PLACE_DELAY_DAYS)
    hold = hold_days(cfg)
    assert "hotel" in takeout.HOLD
    out = args.archive / "site/extra/team"
    out.mkdir(parents=True, exist_ok=True)
    if not args.no_pictures:
        exported(args.archive)
        conn = db.connect(args.archive / "archive.db")
        shots.noted(conn, args.archive)
        conn.close()
        pictures(args.archive, out, args.word)
        (out / "made-from.txt").unlink(missing_ok=True)     # an older version of this script wrote it
    name, contact = (new if new is not None else old for new, old in zip((args.name, args.contact), last_time(out)))
    rows = texts(numbers(args.archive), delay, hold, name, contact, cfg.site.get("hold_returns", True))
    (out / "team.js").write_text(SCRIPT, encoding="utf-8")
    (out / "index.html").write_text(page(rows, rows[0][1]), encoding="utf-8")
    shots.without_gone(out)
    print(f"{out / 'index.html'}\nserved with the site as extra/team/index.html")


if __name__ == "__main__":
    main()
