"""live.py - the program on the server that asks whether a channel is live now (T-177, D-218, DESIGN section 30).
Python alone: it goes into one file, `live.pyz`, and nothing is installed there.

    python3 live.pyz live.toml              asks every minute and writes live.json
    python3 live.pyz live.toml --once       asks one time and prints what it heard

Nobody can ask this program: it opens no port. It asks Twitch and Kick with a login of its own for each, and writes for
each of them when they answered, and since when the channel is live:

    {"twitch": {"at": 1798711200, "since": 1798704000}, "kick": {"at": 1798711200, "since": null}}

Never the title of the stream: it can name a hotel. An error changes nothing in the file, so what is in it grows old, and
the pages show nothing that is older than three minutes. The secrets are never printed, and no address of an answer is
followed: what they say is read like the text of a stranger."""

import http.client
import json
import os
import re
import sys
import time
import tomllib
import urllib.error
import urllib.request
from datetime import datetime
from pathlib import Path
from urllib.parse import quote, urlencode

EVERY, LONGEST = 60, 900               # seconds between two questions; after errors it is twice as long each time, up to this
ANSWER, WAIT = 64 * 1024, 10           # bytes and seconds of one answer
EARLY = 300                            # a login is made anew so many seconds before it ends
AHEAD, BACK = 120, 7 * 86400           # a stream that began later than now, or a week ago, is an answer nobody can use
NAME, CLIENT, SECRET = re.compile(r"[a-z0-9_-]{1,40}"), re.compile(r"[A-Za-z0-9_-]{8,64}"), re.compile(r"[A-Za-z0-9_-]{16,128}")


class Silent(Exception):
    """No answer that can be used; the text says why. `wait`: the seconds that they asked for."""

    def __init__(self, why, status=None, wait=None):
        super().__init__(why)
        self.status, self.wait = status, wait


class Straight(urllib.request.HTTPRedirectHandler):
    """The secret goes to one address and follows nobody to another one."""

    def redirect_request(self, *_):
        return None


def told(address, body=None, headers=()):
    """The object that this address answers with, or Silent."""
    ask, end = urllib.request.Request(address, body and urlencode(body).encode(), {"User-Agent": "live-now", **dict(headers)}), time.monotonic() + WAIT
    try:
        with urllib.request.build_opener(Straight).open(ask, timeout=WAIT) as r:
            parts, size = [], 0
            while part := r.read1(65536):
                parts.append(part)
                size += len(part)
                if size > ANSWER or time.monotonic() > end:
                    raise Silent("an answer that does not end")
        said = json.loads(b"".join(parts))
    except urllib.error.HTTPError as e:
        until = e.headers.get("Ratelimit-Reset", "") if e.code == 429 else ""
        e.close()
        raise Silent(f"it answered {e.code}", e.code, int(until) - time.time() if re.fullmatch(r"\d{1,12}", until) else None) from None
    except (OSError, ValueError, RecursionError, http.client.HTTPException) as e:
        raise Silent(f"no answer ({type(getattr(e, 'reason', None) or e).__name__})") from None
    if not isinstance(said, dict):
        raise Silent("an answer of another kind")
    return said


def began(text, now):
    """The second in which a stream began, or Silent."""
    try:
        at = datetime.fromisoformat(text)
        if at.tzinfo is None or not now - BACK < (second := at.timestamp()) < now + AHEAD:
            raise ValueError
    except (TypeError, ValueError, OverflowError):
        raise Silent("a time that can not be right") from None
    return int(second)


def _first(said):
    """The first thing in the list of an answer, None for an empty one."""
    found = said.get("data")
    if not isinstance(found, list) or found and not isinstance(found[0], dict):
        raise Silent("an answer of another kind")
    return found[0] if found else None


class Twitch:
    key, login, address = "twitch", "https://id.twitch.tv/oauth2/token", "https://api.twitch.tv/helix/streams?user_login="

    def __init__(self, name, client, secret):
        self.name, self.client, self.secret = name, client, secret
        self.token, self.until, self.failed, self.next, self.said = None, 0, 0, 0, None

    def headers(self):
        return {"Authorization": f"Bearer {self.token}", "Client-Id": self.client}

    def enter(self):
        """A login of the application itself; no person logs in, and it may do nothing but read what everybody sees."""
        said = told(self.login, {"client_id": self.client, "client_secret": self.secret, "grant_type": "client_credentials"})
        token, lasts = said.get("access_token"), str(said.get("expires_in"))
        if not isinstance(token, str) or not re.fullmatch(r"[\x21-\x7e]{1,4096}", token) or not re.fullmatch(r"\d{1,10}", lasts):
            raise Silent("a login of another kind")
        self.token, self.until = token, time.monotonic() + int(lasts) - EARLY

    def since(self, now):
        """The second since which the channel is live, None when it is not; Silent when nobody knows."""
        fresh = not self.token or time.monotonic() > self.until
        if fresh:
            self.enter()
        try:
            return self.read(told(self.address + quote(self.name), headers=self.headers()), now)
        except Silent as e:
            if e.status in (401, 403):
                self.token = None                # they do not know it any more; one that is new and still refused waits its turn
                if not fresh:
                    return self.since(now)
            raise

    def read(self, said, now):
        s = _first(said)
        if s is None:
            return None
        if str(s.get("user_login")).lower() != self.name or s.get("type") != "live":
            raise Silent("an answer about something else")
        return began(s.get("started_at"), now)


class Kick(Twitch):
    key, login, address = "kick", "https://id.kick.com/oauth/token", "https://api.kick.com/public/v1/channels?slug="

    def headers(self):
        return {"Authorization": f"Bearer {self.token}"}

    def read(self, said, now):
        s = _first(said)
        if s is None:
            raise Silent("there is no such channel")
        stream = s.get("stream")
        if str(s.get("slug")).lower() != self.name or not isinstance(stream, dict) or not isinstance(stream.get("is_live"), bool):
            raise Silent("an answer about something else")
        return began(stream.get("start_time"), now) if stream["is_live"] else None


PLACES = {p.key: p for p in (Twitch, Kick)}


def settings(path):
    """[a place to ask]; SystemExit says what is wrong with the file, and never what stands in a secret."""
    try:
        raw = tomllib.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        raise SystemExit(f"live: {path}: {e}")
    home, out = Path(os.environ.get("CREDENTIALS_DIRECTORY") or Path(path).parent), []
    for key, place in PLACES.items():
        said = raw.pop(key, None)
        if said is None:
            continue
        if not isinstance(said, dict) or not isinstance(said.get("name"), str) or not NAME.fullmatch(said["name"]):
            raise SystemExit(f"live: {path}: name in [{key}] is the name of the channel as it stands in its address, in small letters")
        if not isinstance(said.get("client"), str) or not CLIENT.fullmatch(said["client"]):
            raise SystemExit(f"live: {path}: client in [{key}] is the Client ID of your application")
        try:
            secret = (home / f"{key}-secret").read_text(encoding="utf-8").strip()
        except (OSError, ValueError) as e:
            raise SystemExit(f"live: the secret of the application for {key} is missing: {home / f'{key}-secret'} ({getattr(e, 'strerror', None) or 'no text'})")
        if not SECRET.fullmatch(secret):
            raise SystemExit(f"live: {home / f'{key}-secret'} does not hold the secret of an application")
        out.append(place(said["name"], said["client"], secret))
    if raw or not out:
        raise SystemExit(f"live: {path}: it has the parts [twitch] and [kick], one of them or both" + (f", and not {', '.join(map(ascii, raw))}" if raw else ""))
    return out


def ask(place, now):
    """(what the file says about this place, why there is nothing new). It notes when the next question may come."""
    try:
        since = place.since(now)
    except Silent as e:
        place.failed += 1
        place.next = now + min(LONGEST, max(EVERY * 2 ** min(place.failed - 1, 9), e.wait or 0))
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
    print(f"live: asks {' and '.join(p.key for p in places)} every {EVERY} seconds, writes {path}", flush=True)
    while True:
        rounds(places, path, known, time.time())
        time.sleep(max(1, min(p.next for p in places) - time.time()))
