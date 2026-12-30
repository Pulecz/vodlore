#!/usr/bin/env python3
"""Static preview server for site/ with HTTP Range support.

Python's http.server ignores Range, so it ships the whole file on every request -
fatal for PMTiles, which fetches small byte ranges out of a multi-hundred-MB
basemap. This adds 206 Partial Content so `make serve` behaves like nginx.

    python serve.py [--port 8000] [--dir site]
"""

import argparse, contextlib, errno, gzip, http.server, io, os, sys, threading, urllib.parse
from collections import OrderedDict
from functools import partial

# Compressible text types - gzipped when the client accepts it (tokens.json is ~15 MB
# raw / ~4.5 MB gz). Range requests (pmtiles) skip this and stream bytes uncompressed.
GZIP_EXTS = {".json", ".geojson", ".js", ".css", ".html", ".svg"}
LOCAL = {"127.0.0.1", "localhost", "::1"}
KEEP = 64 * 1024 * 1024     # bytes of packed files that stay in memory, and of one file that is packed


class Packed:
    """Files as they go over the wire, so that each is packed once and not for every request."""

    def __init__(self, most=KEEP):
        self.most, self.size, self.files, self.lock = most, 0, OrderedDict(), threading.Lock()

    def of(self, path):
        st = os.stat(path)
        key = (path, st.st_mtime_ns, st.st_size)
        with self.lock:                        # one at a time: ten requests for one file pack it once
            if (body := self.files.get(key)) is None:
                with open(path, "rb") as f:
                    if st.st_size > KEEP or len(raw := f.read(KEEP + 1)) > KEEP:
                        raise OSError(errno.EFBIG, "too large to be packed in memory")      # it goes out as it is, piece by piece
                body = self.files[key] = gzip.compress(raw)
                self.size += len(body)
                while self.size > self.most and len(self.files) > 1:
                    self.size -= len(self.files.popitem(last=False)[1])
            self.files.move_to_end(key)
        return body


packed = Packed()


class RangeHandler(http.server.SimpleHTTPRequestHandler):
    anybody = False            # --lan: other computers call this one by names nobody knows here
    timeout = 30               # a connection that says or takes nothing is let go

    def __init__(self, *args, within=None, **kwargs):
        """`within`: the real place of the site. Nothing that lies elsewhere is handed out then, whatever link leads to it."""
        self.within = within                   # first: the request is answered before the next line is done
        super().__init__(*args, **kwargs)

    def _elsewhere(self, path):
        """Whether `path`, or the page that is sent for it when it is a folder, really lies outside of `within`."""
        if self.within is None:
            return False
        try:
            return any(os.path.commonpath([self.within, os.path.realpath(p)]) != self.within for p in (path, *(os.path.join(path, name) for name in self.index_pages)))
        except ValueError:                     # no name of a file
            return True

    def send_head(self):
        # A page elsewhere can point its own name at 127.0.0.1 and would then read a site that is not out yet.
        if not self.anybody and self._host() not in LOCAL:
            self.send_error(421, "not a name of this server", "Open it as http://localhost, or start it with --lan.")
            return None
        rng = self.headers.get("Range")
        path = self.translate_path(self.path)
        if self._elsewhere(path):
            self.send_error(404)
            return None
        if rng is None or not os.path.isfile(path):
            if rng is None and os.path.isfile(path):
                gz = self._maybe_gzip(path)
                if gz is not None:
                    return gz
            return super().send_head()  # dirs, missing files, no-Range -> default 200

        try:
            start, end = self._parse_range(rng, os.path.getsize(path))
        except ValueError:
            self.send_error(416, "Requested Range Not Satisfiable")
            return None

        size = os.path.getsize(path)
        try:
            f = open(path, "rb")
        except OSError:
            self.send_error(404)
            return None
        f.seek(start)
        self._remaining = end - start + 1
        self.send_response(206)
        self.send_header("Content-Type", self.guess_type(path))
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
        self.send_header("Content-Length", str(self._remaining))
        self.end_headers()
        return f

    def _host(self):
        try:
            return urllib.parse.urlsplit("//" + self.headers.get("Host", "")).hostname
        except ValueError:
            return None

    def end_headers(self):
        # Generated data is rebuilt often (make index/build) - force the browser to
        # revalidate so a freshly-built (or previously-404'd) data file is never served
        # stale. Without this, heuristic/negative caching serves an old miss after a rebuild.
        if self.path.startswith("/data/"):
            self.send_header("Cache-Control", "no-cache")
        super().end_headers()

    def _maybe_gzip(self, path):
        # Gzip a compressible file into a BytesIO (copyfile streams it). None -> caller
        # falls back to the default 200. Skips HTTP caching/304 - fine for a dev server.
        ext = os.path.splitext(path)[1].lower()
        if ext not in GZIP_EXTS or "gzip" not in self.headers.get("Accept-Encoding", ""):
            return None
        try:
            body = packed.of(path)
        except OSError:
            return None
        self.send_response(200)
        self.send_header("Content-Type", self.guess_type(path))
        self.send_header("Content-Encoding", "gzip")
        self.send_header("Vary", "Accept-Encoding")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        return io.BytesIO(body)

    def copyfile(self, source, outputfile):
        # Honor the byte window set in send_head for 206 responses.
        remaining = getattr(self, "_remaining", None)
        if remaining is None:
            return super().copyfile(source, outputfile)
        self._remaining = None
        while remaining > 0:
            chunk = source.read(min(64 * 1024, remaining))
            if not chunk:
                break
            outputfile.write(chunk)
            remaining -= len(chunk)

    @staticmethod
    def _parse_range(header, size):
        # Single range only: "bytes=start-end", "bytes=start-", "bytes=-suffix".
        unit, _, spec = header.partition("=")
        if unit.strip() != "bytes" or "," in spec:
            raise ValueError("unsupported range")
        s, _, e = spec.strip().partition("-")
        if s == "":  # suffix: last N bytes
            n = int(e)
            if n == 0:
                raise ValueError("empty suffix")
            start, end = max(0, size - n), size - 1
        else:
            start = int(s)
            end = int(e) if e else size - 1
        end = min(end, size - 1)
        if start > end or start >= size:
            raise ValueError("out of bounds")
        return start, end


class LanHandler(RangeHandler):
    anybody = True


def run(directory, port=8000, lan=False, strict=False):
    """Serve a site dir (used by `vodlore serve` and the __main__ entry): to this computer,
    or with `lan` to everybody who can reach it. `strict`: a link that leads out of it leads nowhere."""
    if not os.path.isdir(directory):
        sys.exit(f"no such directory: {directory} (run `vodlore export` first?)")
    handler = partial(LanHandler if lan else RangeHandler, directory=str(directory), within=os.path.realpath(directory) if strict else None)
    from .door import _held
    try:                                 # "localhost" is ::1 first, and somebody else on this computer could answer there
        twin = None if lan else _held(port)
    except OSError as e:
        sys.exit(f"serve: port {port} of ::1 is taken ({e.strerror}), and a browser asks there first; use --port with another number")
    with twin or contextlib.nullcontext(), http.server.ThreadingHTTPServer(("" if lan else "127.0.0.1", port), handler) as httpd:
        print(f"serving {directory}/ at http://localhost:{port} (Range-capable; "
              f"pages need HTTP, never file://)", file=sys.stderr)
        print("everybody in your network can open it, at this computer's address" if lan else
              "only this computer can open it; --lan opens it to your network", file=sys.stderr)
        try:
            httpd.serve_forever()
        except KeyboardInterrupt:
            pass


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8000)
    ap.add_argument("--dir", default="site", help="directory to serve (default: site)")
    ap.add_argument("--lan", action="store_true", help="answer other computers too")
    a = ap.parse_args()
    run(a.dir, a.port, a.lan)


if __name__ == "__main__":
    main()
