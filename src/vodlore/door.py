"""A page that writes, for one person on this computer: what `vodlore setup` and `vodlore admin`
have in common (D-111, D-124).

A page that can change files is a door, so: it listens on 127.0.0.1 alone and keeps the same port
of ::1, where a browser may ask first, from everybody else (D-171); its address holds a
key made for this one run, a request with another `Host` or `Origin` or without the key gets
nothing, and it ends when it is closed or when nobody pressed anything for a while.
"""

import contextlib
import errno
import hmac
import http.server
import json
import os
import re
import secrets
import shlex
import socket
import sys
import tempfile
import threading
import time
import urllib.parse
import webbrowser
from pathlib import Path

IDLE = 30 * 60            # seconds without a request until it ends by itself
MAX_BODY = 64 * 1024
PIECE = 256 * 1024
RANGE = re.compile(r"bytes=(\d+)-(\d*)")


class Refused(Exception):
    """An answer that is not written. `field`: where the page shows it; `ask`: the words of a
    button that sends the same answer again with `sure`."""

    def __init__(self, status, message, field=None, ask=False):
        super().__init__(message)
        self.status, self.field, self.ask = status, field, ask


def policy(**more):
    """The Content-Security-Policy of a page that loads everything from its own door."""
    rules = {"default-src": "'none'", "script-src": "'self'", "style-src": "'self'", "connect-src": "'self'",
             "img-src": "data:", "base-uri": "'none'", "form-action": "'none'", "frame-ancestors": "'none'"}
    rules |= {k.replace("_", "-"): v for k, v in more.items()}
    return "; ".join(f"{k} {v}" for k, v in rules.items())


def _split(address):
    try:
        return urllib.parse.urlsplit(address)
    except ValueError:
        return urllib.parse.urlsplit("")


def _held(port):
    """The same port of ::1, taken and never answered, so a browser goes on to 127.0.0.1 at once and
    another user of this computer can not stand there. None: this computer has no such address."""
    s = None
    try:
        s = socket.socket(socket.AF_INET6, socket.SOCK_STREAM)
        s.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY, 1)
        s.bind(("::1", port))
        return s
    except OSError as e:
        if s:
            s.close()
        if e.errno in (errno.EADDRNOTAVAIL, errno.EAFNOSUPPORT, errno.EPROTONOSUPPORT):
            return None
        raise


class Server(http.server.ThreadingHTTPServer):
    daemon_threads = True
    name = "127.0.0.1"                  # what this computer is called in the address
    twin = None

    def __init__(self, handler, port=0):
        for left in reversed(range(20)):
            super().__init__(("127.0.0.1", port), handler)
            try:
                self.twin = _held(self.server_port)
                break
            except OSError:                      # somebody has it, and could be asked for the key
                super().server_close()
                if port or not left:
                    raise
        self.key = secrets.token_urlsafe(24)
        self.came = threading.Event()     # a browser is there, with the key
        self.one = threading.Lock()       # one answer at a time: two tabs never write together
        self.closed = threading.Event()
        self.last = time.monotonic()

    def server_close(self):
        super().server_close()
        if self.twin:
            self.twin.close()

    def handle_error(self, request, client_address):
        if not isinstance(sys.exception(), ConnectionError):      # a tab closed in the middle is no error
            super().handle_error(request, client_address)

    @property
    def address(self):
        return f"http://{self.name}:{self.server_port}/{self.key}/"

    def open(self):
        """Answer from now on, beside whatever this thread does."""
        threading.Thread(target=self.serve_forever, args=(0.1,), daemon=True).start()   # closes at once, not after 0.5 s
        return self


class Handler(http.server.BaseHTTPRequestHandler):
    """Subclasses fill `policy`, page(name), get(name, query) and post(name, asked)."""
    server_version, sys_version = "vodlore", ""
    timeout = 30                          # a connection that says nothing is let go
    policy = policy()
    max_body = MAX_BODY

    def page(self, name):
        """(path of a file to send, its type) or None."""
        return None

    def get(self, name, query):
        """(function that makes the answer, whether it must be alone) or None."""
        return None

    def post(self, name, asked):
        """The function that does what is asked and makes the answer, or None."""
        return None

    def log_message(self, *args):
        pass                              # the address holds the key

    def do_GET(self):
        name = self._name()
        if name is None:
            return
        if file := self.page(name):
            return self._file(*file)
        query = {k: v[-1] for k, v in urllib.parse.parse_qs(self.path.partition("?")[2]).items()}
        if found := self.get(name, query):
            return self._answer(*found)
        self._error(404, "nothing here")

    def do_POST(self):
        name = self._name()
        if name is None:
            return
        try:
            size = int(self.headers.get("Content-Length", ""))
        except ValueError:
            size = -1
        if self.headers.get_content_type() != "application/json" or not 0 <= size <= self.max_body:
            return self._error(400, "not a question of this page")
        try:
            asked = json.loads(self.rfile.read(size))
            if not isinstance(asked, dict):
                raise ValueError
        except (ValueError, RecursionError):
            return self._error(400, "not a question of this page")
        if name == "close":
            self._send(200, b"{}", "application/json")
            self.server.closed.set()
        elif do := self.post(name, asked):
            self._answer(do)
        else:
            self._error(404, "nothing here")

    def _name(self):
        """What is asked for, or None when the request was not this page's and is answered."""
        host = self.headers.get("Host", "")
        if _split(f"//{host}").hostname not in ("127.0.0.1", "localhost", "::1"):
            self._error(421, "not a name of this server")
            return None
        key, _, name = self.path.partition("?")[0].removeprefix("/").partition("/")
        if not hmac.compare_digest(key.encode("utf-8", "replace"), self.server.key.encode()):
            self._error(404, "nothing here")
            return None
        if self.command != "GET":
            site, origin = self.headers.get("Sec-Fetch-Site"), self.headers.get("Origin")
            if site not in (None, "same-origin") or (site is None and origin is not None
                                                      and _split(origin).netloc != host):
                self._error(403, "another site sent this")
                return None
        self.server.last = time.monotonic()
        self.server.came.set()
        return name

    def _answer(self, make, alone=True):
        try:
            with self.server.one if alone else contextlib.nullcontext():
                body = make()
        except Refused as e:
            return self._send(e.status, json.dumps({"error": str(e), "field": e.field, "ask": e.ask}).encode(), "application/json")
        except SystemExit as e:           # the settings broke while the page was open
            return self._send(409, json.dumps({"error": str(e), "field": None, "ask": False}).encode(), "application/json")
        self._send(200, json.dumps(body).encode(), "application/json")

    def _error(self, status, text):
        self._send(status, json.dumps({"error": text}).encode(), "application/json")

    def _file(self, path, kind):
        """A whole file, or the piece of it that a map asks for."""
        try:
            f = open(path, "rb")
        except OSError:
            return self._error(404, "nothing here")
        with f:
            size = os.fstat(f.fileno()).st_size
            asked = RANGE.fullmatch(self.headers.get("Range", ""))
            if not asked:
                self._head(200, size, kind, {"Accept-Ranges": "bytes"})
                return self._pieces(f, size)
            a, b = int(asked[1]), min(int(asked[2] or size - 1), size - 1)
            if a > b:
                return self._error(416, "no such piece")
            f.seek(a)
            self._head(206, b - a + 1, kind, {"Content-Range": f"bytes {a}-{b}/{size}"})
            self._pieces(f, b - a + 1)

    def _pieces(self, f, left):
        """The sound of a long stream is 260 MB, and a player asks for all of it and reads what it
        needs. One that hangs up, or reads nothing for `timeout`, ends the request without a word."""
        while left > 0 and (some := f.read(min(left, PIECE))):
            self.wfile.write(some)
            left -= len(some)

    def _send(self, status, body, kind, more=None):
        self._head(status, len(body), kind, more)
        self.wfile.write(body)

    def _head(self, status, length, kind, more=None):
        self.send_response(status)
        head = {"Content-Security-Policy": self.policy,
                # not no-referrer: the browser would then send `Origin: null` on the page's own requests
                "Referrer-Policy": "same-origin", "X-Content-Type-Options": "nosniff", "Cache-Control": "no-store",
                "Content-Type": kind, "Content-Length": str(length), **(more or {})}
        for k, v in head.items():
            self.send_header(k, v)
        self.end_headers()


def _has_screen():
    return sys.platform in ("darwin", "win32") or bool(os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY"))


def started_as(chdir):
    """How the operator calls vodlore, for the commands a page names: from a checkout it is
    `uv run vodlore`, and `vodlore` alone is not found there."""
    return (("uv run " if "UV_RUN_RECURSION_DEPTH" in os.environ else "") + "vodlore"
            + (f" -C {shlex.quote(str(chdir))}" if chdir else ""))


def _lead(address):
    """A page for this user alone that leads to `address`. What a program is started with can be read by
    every user of the computer, so the browser gets the name of this file and not the key."""
    room = os.environ.get("XDG_RUNTIME_DIR")
    fd, name = tempfile.mkstemp(prefix="vodlore-", suffix=".html", dir=room if room and os.path.isdir(room) else None)     # mode 0600
    with open(fd, "w", encoding="utf-8") as f:
        f.write(f"<!DOCTYPE html><meta charset=\"utf-8\"><meta name=\"referrer\" content=\"no-referrer\"><title>One moment</title>"
                f"<meta http-equiv=\"refresh\" content=\"0;url={address}\"><p><a href=\"{address}\">Open the page</a></p>\n")
    return Path(name)


def stay(server, what, root, browser=True, idle=IDLE, busy=lambda: False):
    """Keep the page open until it is closed, Ctrl-C, or `idle` seconds without a request.
    Returns how it ended. `busy`: work that nobody has to watch."""
    server.open()
    print(f"{what} of {root.resolve()} is open at {server.address}\nIt answers this computer only. Close it in the page, "
          f"or press Ctrl-C here.")
    remote = bool(os.environ.get("SSH_CONNECTION"))
    if remote:
        p = server.server_port
        print(f"From another computer: run  ssh -L {p}:127.0.0.1:{p} THIS_COMPUTER  there, then open the address there.")
    sys.stdout.flush()
    lead = None
    if browser and not remote and _has_screen():
        lead = _lead(server.address)
        webbrowser.open(lead.as_uri())
    said = "closed"
    try:
        while not server.closed.wait(min(5, idle / 4)):
            if lead and server.came.is_set():
                lead.unlink(missing_ok=True)
                lead = None
            if time.monotonic() - server.last > idle and not busy():
                said = "ended: nobody pressed anything for a while"
                break
    except KeyboardInterrupt:
        pass
    if lead:
        lead.unlink(missing_ok=True)
    server.shutdown()
    server.server_close()
    return said
