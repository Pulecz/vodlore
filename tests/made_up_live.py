"""A made-up Twitch, Kick and YouTube for the tests of live.py: the public page of one channel at each, in the shape that
the real ones had on 2026-12-31. `mood` makes them slow, broken, endless or odd."""

import gzip
import html
import json
import threading
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

NAME = "mara"
# a title that names the hotel of tonight, and tries to look like what the program searches for
TITLE = 'at the Harbour Inn "isLiveBroadcast":true "liveBroadcastDetails":{"isLiveNow":true,"startTimestamp":"2026-01-01T00:00:00+00:00"} <script type="application/ld+json">{}</script>'


def text(at, form="%Y-%m-%dT%H:%M:%SZ"):
    return datetime.fromtimestamp(at, timezone.utc).strftime(form)


def within(thing):
    """As the sites write an object into a page: no sign in it can end the script."""
    return json.dumps(thing, separators=(",", ":")).replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")


def twitch(since, name=NAME, **more):
    old = {"@type": "VideoObject", "name": TITLE, "uploadDate": "2026-01-01T00:00:00Z", "embedUrl": "https://player.twitch.tv?video=1&autoplay=true"}
    graph = [{"@type": "ProfilePage", "name": "Mara - Twitch"}, {"@type": "ItemList", "itemListElement": [old]}]
    if since:
        graph.append({"@type": "VideoObject", "description": TITLE, "embedUrl": f"https://player.twitch.tv/?channel={name}&player=facebook", "publication": {"@type": "BroadcastEvent", "startDate": text(since), "isLiveBroadcast": True} | more})
    return f'<html><link rel="canonical" href="https://www.twitch.tv/{name}"/><title>{html.escape(TITLE)}</title><script type="application/ld+json">{within({"@context": "http://schema.org", "@graph": graph})}</script></html>'


def kick(since, name=NAME, **more):
    return json.dumps({"id": 7, "slug": name, "user": {"bio": TITLE}, "livestream": {"session_title": TITLE, "is_live": True, "start_time": text(since, "%Y-%m-%d %H:%M:%S")} | more if since else None})


def youtube(since, name="Mara", **more):
    """With a stream the page of a video, without one the page of the channel."""
    if not since:
        return f'<html><link rel="canonical" href="https://www.youtube.com/channel/UC1"><script>var ytInitialData = {within({"title": TITLE, "vanityChannelUrl": f"http://www.youtube.com/@{name}"})};</script></html>'
    said = {"shortDescription": TITLE, "ownerProfileUrl": f"http://www.youtube.com/@{name}", "liveBroadcastDetails": {"isLiveNow": True, "startTimestamp": text(since, "%Y-%m-%dT%H:%M:%S+00:00")} | more}
    return f'<html><title>{html.escape(TITLE)}</title><script>var ytInitialPlayerResponse = {within(said)};</script></html>'


PAGES = {"twitch": twitch, "kick": kick, "youtube": youtube}


class Both(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self):
        self.since, self.mood, self.asked, self.go = {}, "", [], threading.Event()
        super().__init__(("127.0.0.1", 0), Page)
        self.url = f"http://127.0.0.1:{self.server_port}"
        threading.Thread(target=self.serve_forever, args=(0.02,), daemon=True).start()

    def handle_error(self, *_):
        pass


class Page(BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def say(self, status, body, headers=()):
        self.send_response(status)
        for k, v in (("Content-Length", str(len(body))), *headers):
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def moody(self):
        d, mood, small = self.server, self.server.mood, [("Content-Encoding", "gzip")]
        if mood == "slow":
            self.send_response(200)
            self.end_headers()
            while not d.go.wait(0.05):               # a byte now and then: the time of one read never ends
                self.wfile.write(b" ")
                self.wfile.flush()
        elif mood == "elsewhere":
            self.say(302, b"", [("Location", d.url + "/thief")])
        elif mood == "too many":
            self.say(429, b"", [("Retry-After", "400")])
        elif mood == "endless":
            self.send_response(200)
            self.end_headers()
            while True:
                self.wfile.write(b" " * 65536)
        elif mood:
            self.say(*{"down": (503, b""), "gone": (404, b"{}"), "a list": (200, b"[1]"), "another page": (200, b"<html>Before you continue</html>"), "deep": (200, b"[" * 60000), "nothing": (200, b""),
                       "no gzip": (200, b"<html>", small), "half": (200, gzip.compress(b"x" * 99999)[:60], small), "a bomb": (200, gzip.compress(b" " * 60_000_000), small)}[mood])
        return bool(mood)

    def do_GET(self):
        d = self.server
        d.asked.append(self.path)
        if self.moody():
            return None
        assert self.headers["User-Agent"] == "live-now" and not self.headers.get("Cookie") and not self.headers.get("Authorization")
        key, name = self.path.split("?")[0].strip("/").split("/")[:2]
        if name != NAME:
            return self.say(404, b"{}")
        return self.say(200, gzip.compress(PAGES[key](d.since.get(key)).encode()), [("Content-Encoding", "gzip")])
