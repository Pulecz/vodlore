"""live.py - the program on the server that asks whether a channel is live now (T-177, T-211, D-218, D-246, DESIGN section 30).
Python alone: it goes into one file, `live.pyz`, and nothing is installed there.

    python3 live.pyz live.toml              asks every two minutes and writes live.json
    python3 live.pyz live.toml --once       asks one time and prints what it read

Nobody can ask this program: it opens no port. It reads the public page of the channel at Twitch, Kick and YouTube, as
everybody can without a login, and writes for each of them when it could read it, and since when the channel is live:

    {"twitch": {"at": 1798711200, "since": 1798704000}, "kick": {"at": 1798711200, "since": null}}

Never the title of the stream: it can name a hotel. An error changes nothing in the file, so what is in it grows old, and
the pages show nothing that is older than five minutes. What a page says is read like the text of a stranger, and it can
send this program to no other address."""

import http.client
import json
import os
import re
import sys
import time
import tomllib
import urllib.error
import urllib.request
import zlib
from datetime import datetime
from pathlib import Path

EVERY, LONGEST = 120, 900              # seconds between two questions; after errors it is twice as long each time, up to this
ANSWER, WAIT = 4 * 1024 * 1024, 20     # bytes and seconds of one page; the largest is YouTube's with 1.4 MB, 0.3 on the way
AHEAD, BACK = 120, 7 * 86400           # a stream that began later than now, or a week ago, is an answer nobody can use
NAME = re.compile(r"[a-z0-9_-][a-z0-9._-]{0,39}")


class Silent(Exception):
    """No answer that can be used; the text says why. `wait`: the seconds that they asked for."""

    def __init__(self, why, wait=0):
        super().__init__(why)
        self.wait = wait


class Straight(urllib.request.HTTPRedirectHandler):
    """It reads the page that it asked for, and follows nobody to another one."""

    def redirect_request(self, *_):
        return None


def told(address):
    """The text at this address, or Silent."""
    ask, end = urllib.request.Request(address, headers={"User-Agent": "live-now", "Accept-Encoding": "gzip", "Accept-Language": "en"}), time.monotonic() + WAIT
    try:
        with urllib.request.build_opener(Straight).open(ask, timeout=WAIT) as r:
            small, parts, size = zlib.decompressobj(31) if r.headers.get("Content-Encoding") == "gzip" else None, [], 0
            while part := r.read1(65536):
                parts.append(small.decompress(part, ANSWER) if small else part)
                size += len(parts[-1])
                if size > ANSWER or small and small.unconsumed_tail or time.monotonic() > end:
                    raise Silent("an answer that does not end")
    except urllib.error.HTTPError as e:
        wait = e.headers.get("Retry-After", "")
        e.close()
        raise Silent(f"it answered {e.code}", int(wait) if re.fullmatch(r"\d{1,6}", wait) else 0) from None
    except (OSError, ValueError, zlib.error, http.client.HTTPException) as e:
        raise Silent(f"no answer ({type(getattr(e, 'reason', None) or e).__name__})") from None
    return b"".join(parts).decode("utf-8", "replace")


def _object(text):
    try:
        said = json.loads(text)
    except (ValueError, RecursionError):
        said = None
    if not isinstance(said, dict):
        raise Silent("an answer of another kind")
    return said


def _in(thing, *way):
    """What lies at the end of the way through these names, None when the way ends before."""
    for name in way:
        thing = thing.get(name) if isinstance(thing, dict) else None
    return thing


def began(text, now):
    """The second in which a stream began, or Silent."""
    try:
        at = datetime.fromisoformat(text)
        if at.tzinfo is None or not now - BACK < (second := at.timestamp()) < now + AHEAD:
            raise ValueError
    except (TypeError, ValueError, OverflowError):
        raise Silent("a time that can not be right") from None
    return int(second)


class Twitch:
    """The page says in one object for search engines what is on it; while the channel is live, a broadcast is in there."""
    key, address = "twitch", "https://www.twitch.tv/{}"

    def __init__(self, name):
        self.name, self.failed, self.next, self.said = name, 0, 0, None

    def since(self, now):
        """The second since which the channel is live, None when it is not; Silent when nobody knows."""
        return self.read(told(self.address.format(self.name)), now)

    def read(self, page, now):
        found = re.search(r'<script type="application/ld\+json">(.*?)</script>', page, re.S)
        if not found or f'<link rel="canonical" href="https://www.twitch.tv/{self.name}"' not in page:
            raise Silent("no page of such a channel")
        things = _object(found[1]).get("@graph")
        for x in things if isinstance(things, list) else ():
            if _in(x, "publication", "isLiveBroadcast") is True and f"?channel={self.name}&" in str(x.get("embedUrl")):
                return began(_in(x, "publication", "startDate"), now)
        return None


class Kick(Twitch):
    """What its own page asks for when somebody opens it: everything about the channel, as one object."""
    key, address = "kick", "https://kick.com/api/v2/channels/{}"

    def read(self, page, now):
        said = _object(page)
        runs = said.get("livestream", 0)
        if str(said.get("slug")).lower() != self.name or runs is not None and not isinstance(_in(runs, "is_live"), bool):
            raise Silent("an answer about something else")
        return began(f"{runs.get('start_time')}+00:00", now) if runs and runs["is_live"] else None


class YouTube(Twitch):
    """With /live the address of a channel is the page of the stream that runs or is announced, and without one the page of
    the channel. What people write stands in it with a sign before each quote, so no title can look like these words."""
    key, address = "youtube", "https://www.youtube.com/@{}/live?ucbcb=1"

    def read(self, page, now):
        runs = re.search(r'"liveBroadcastDetails":(\{[^{}]{0,500}\})', page)
        whose = re.search(r'"%s":"https?://www\.youtube\.com/@([^"/]{1,100})"' % ("ownerProfileUrl" if runs else "vanityChannelUrl"), page)
        if not whose or whose[1].lower() != self.name:
            raise Silent("an answer about something else")
        said = _object(runs[1]) if runs else {}
        return began(said.get("startTimestamp"), now) if said.get("isLiveNow") is True else None


PLACES = {p.key: p for p in (Twitch, Kick, YouTube)}


def settings(path):
    """[a place to ask]; SystemExit says what is wrong with the file."""
    try:
        raw = tomllib.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        raise SystemExit(f"live: {path}: {e}")
    if not raw or raw.keys() - PLACES.keys():
        raise SystemExit(f"live: {path}: it has a line for {', '.join(PLACES)}, one of them or more" + (f", and not {', '.join(map(ascii, raw.keys() - PLACES.keys()))}" if raw else ""))
    for key, name in raw.items():
        if not isinstance(name, str) or not NAME.fullmatch(name):
            raise SystemExit(f"live: {path}: {key} is the name of the channel as it stands in its address, in small letters")
    return [place(raw[key]) for key, place in PLACES.items() if key in raw]


def ask(place, now):
    """(what the file says about this place, why there is nothing new). It notes when the next question may come."""
    try:
        since = place.since(now)
    except Silent as e:
        place.failed += 1
        place.next = now + min(LONGEST, max(EVERY * 2 ** min(place.failed - 1, 9), e.wait))
        return None, str(e)
    place.failed, place.next = 0, now + EVERY
    return {"at": int(now), "since": since}, None


def write(path, known):
    """The file as a whole or not at all: a page can ask for it at any moment."""
    new = path.with_name(path.name + ".new")
    new.write_text(json.dumps(known) + "\n", encoding="utf-8")
    os.replace(new, path)


def rounds(places, path, known, now):
    """One question to each place whose turn it is."""
    news = False
    for p in places:
        if p.next > now:
            continue
        said, why = ask(p, now)
        if said:
            known[p.key], news = said, True
        if why and p.failed in (1, 10) or said and (p.said is None or bool(p.said["since"]) != bool(said["since"])):
            print(f"live: {p.key}: {why or ('live' if said['since'] else 'not live')}", flush=True)
        p.said = said or p.said
    if news:
        write(path, known)


def once(places):
    """What each of them says now, for a person; the number of those that gave no answer."""
    silent = 0
    for p in places:
        said, why = ask(p, time.time())
        silent += bool(why)
        print(f"{p.key}: " + (why or (f"live since {datetime.fromtimestamp(said['since']).astimezone():%d %B %Y, %H:%M}" if said["since"] else "not live")))
    return silent


def main():
    words = [w for w in sys.argv[1:] if w != "--once"]
    if len(words) != 1 or words[0].startswith("-"):
        raise SystemExit("live: python3 live.pyz live.toml [--once]")
    places = settings(words[0])
    if "--once" in sys.argv:
        raise SystemExit(min(1, once(places)))
    path, known = Path(os.environ.get("RUNTIME_DIRECTORY") or Path(words[0]).parent) / "live.json", {}
    print(f"live: asks {', '.join(p.key for p in places)} every {EVERY} seconds, writes {path}", flush=True)
    while True:
        rounds(places, path, known, time.time())
        time.sleep(max(1, min(p.next for p in places) - time.time()))
