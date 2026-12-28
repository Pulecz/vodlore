#!/usr/bin/env python3
"""Static preview server for site/ with HTTP Range support.

Python's http.server ignores Range, so it ships the whole file on every request -
fatal for PMTiles, which fetches small byte ranges out of a multi-hundred-MB
basemap. This adds 206 Partial Content so `make serve` behaves like nginx.

    python serve.py [--port 8000] [--dir site]
"""

import argparse, gzip, http.server, io, os, sys
from functools import partial

# Compressible text types - gzipped when the client accepts it (tokens.json is ~15 MB
# raw / ~4.5 MB gz). Range requests (pmtiles) skip this and stream bytes uncompressed.
GZIP_EXTS = {".json", ".geojson", ".js", ".css", ".html", ".svg"}


class RangeHandler(http.server.SimpleHTTPRequestHandler):
    def send_head(self):
        rng = self.headers.get("Range")
        path = self.translate_path(self.path)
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
            with open(path, "rb") as f:
                body = gzip.compress(f.read())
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


def run(directory, port=8000, lan=False):
    """Serve a site dir (used by `vodlore serve` and the __main__ entry): to this computer,
    or with `lan` to everybody who can reach it."""
    if not os.path.isdir(directory):
        sys.exit(f"no such directory: {directory} (run `vodlore export` first?)")
    handler = partial(RangeHandler, directory=str(directory))
    with http.server.ThreadingHTTPServer(("" if lan else "127.0.0.1", port), handler) as httpd:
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
