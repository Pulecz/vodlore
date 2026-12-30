"""What nginx is on a server: the site in one folder, and "send/" below it handed to receive.py."""

import hashlib
import http.client
import http.server
import threading
import time
from functools import partial

from tests.made_up_discord import CLIENT, SECRET, SERVER, Discord
from vodlore import receive

KEY = "k" * 43


class Front(http.server.ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, folder, data, login=True):
        super().__init__(("127.0.0.1", 0), partial(Page, directory=str(folder)))
        self.site = f"http://localhost:{self.server_port}/streams/"
        self.discord, self.data, self.receiver, self.clock, self.login = Discord(), data, None, [0.0], login
        self.up()
        threading.Thread(target=self.serve_forever, args=(0.02,), daemon=True).start()

    def up(self):
        self.receiver = receive.Receiver({"site": self.site, "key": hashlib.sha256(KEY.encode()).hexdigest(), "client": CLIENT if self.login else "", "server": SERVER if self.login else "", "secret": SECRET, "port": 0, "data": str(self.data)},
                                         discord=self.discord.url, now=lambda: time.time() + self.clock[0])
        threading.Thread(target=self.receiver.serve_forever, args=(0.02,), daemon=True).start()

    def down(self):
        """The program ends; the site stays."""
        self.receiver.shutdown(), self.receiver.server_close()
        self.receiver = None

    def close(self):
        if self.receiver:
            self.down()
        for s in (self.discord, self):
            s.shutdown(), s.server_close()


class Page(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def end_headers(self):
        if not self.path.startswith("/streams/send/"):
            self.send_header("Cache-Control", "no-cache")
        super().end_headers()

    def translate_path(self, path):
        return super().translate_path(path.removeprefix("/streams"))

    def hand_on(self):
        if not self.path.startswith("/streams/send/"):
            return False
        n = int(self.headers.get("Content-Length") or 0)
        body = self.rfile.read(n) if n else None
        if not self.server.receiver:
            self.send_error(502)
            return True
        c = http.client.HTTPConnection("127.0.0.1", self.server.receiver.server_port, timeout=30)
        c.request(self.command, self.path.removeprefix("/streams/send"), body, {k: v for k, v in self.headers.items() if k.lower() not in ("host", "connection")})
        r = c.getresponse()
        raw = r.read()
        c.close()
        self.send_response(r.status)
        for k, v in r.getheaders():
            if k.lower() not in ("connection", "server", "date"):
                self.send_header(k, v)
        self.end_headers()
        self.wfile.write(raw)
        return True

    def do_GET(self):
        if not self.hand_on():
            del self.headers["If-Modified-Since"]      # whole seconds: an export in the same second as the last one is "not modified". nginx looks at the size, too
            super().do_GET()

    def do_POST(self):
        if not self.hand_on():
            self.send_error(405)

