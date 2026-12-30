"""Who `vodlore serve` answers: this computer, and with --lan the network."""

import contextlib
import functools
import gzip
import http.client
import http.server
import subprocess
import sys
import threading

import pytest

from tests.helpers import seed_archive
from vodlore import admin, cli, serve


@pytest.fixture
def bound(tmp_path, monkeypatch):
    """The address each run binds, without serving."""
    root, _, conn = seed_archive(tmp_path)
    conn.close()
    (root / "site").mkdir(exist_ok=True)
    seen = []

    class Bound(http.server.ThreadingHTTPServer):
        def serve_forever(self, poll_interval=0.5):
            seen.append(self.server_address[0])

    monkeypatch.setattr(serve.http.server, "ThreadingHTTPServer", Bound)
    return root, seen


def test_serve_answers_this_computer_unless_told_otherwise(bound, capsys):
    root, seen = bound
    cli.main(["-C", str(root), "serve", "--port", "0"])
    assert seen == ["127.0.0.1"] and "only this computer can open it; --lan" in capsys.readouterr().err
    cli.main(["-C", str(root), "serve", "--port", "0", "--lan"])
    assert seen[1] == "0.0.0.0" and "everybody in your network can open it" in capsys.readouterr().err


def test_the_module_run_by_hand_has_the_same_words():
    r = subprocess.run([sys.executable, "-m", "vodlore.serve", "--help"], capture_output=True, text=True)
    assert r.returncode == 0 and "--lan" in r.stdout


def ask(port, name, path="/index.html", **headers):
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    c.request("GET", path, headers={"Host": name} | headers)
    r = c.getresponse()
    out = r.status, r.read()
    c.close()
    return out


@pytest.fixture
def served(tmp_path):
    (tmp_path / "index.html").write_text("not out yet " * 100)
    servers = []

    def start(handler):
        s = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(handler, directory=str(tmp_path)))
        servers.append(s)
        threading.Thread(target=s.serve_forever, args=(0.02,), daemon=True).start()
        return s.server_port
    yield tmp_path, start
    for s in servers:
        s.shutdown()
        s.server_close()


def test_without_a_yes_no_link_leads_out_of_the_site(served, tmp_path_factory):
    site, start = served
    out = tmp_path_factory.mktemp("out")
    for name in ("secret.json", "index.html"):
        (out / name).write_text("mine " * 100)
    (site / "a").mkdir()
    (site / "a/index.html").symlink_to(out / "index.html")
    (site / "b").symlink_to(out)
    (site / "c.json").symlink_to(out / "secret.json")
    (site / "inside.html").symlink_to(site / "index.html")
    (site.parent / (site.name + "-beside")).mkdir()
    (site.parent / (site.name + "-beside/x.txt")).write_text("mine")
    (site / "d.txt").symlink_to(site.parent / (site.name + "-beside/x.txt"))
    paths = ("/a/", "/b/", "/b/secret.json", "/c.json", "/d.txt")
    for strict, status in ((False, 200), (True, 404)):
        port = start(functools.partial(serve.RangeHandler, within=str(site.resolve()) if strict else None))
        for path in paths:
            assert ask(port, "localhost", path)[0] == status, path
            assert ask(port, "localhost", path, **{"Accept-Encoding": "gzip"})[0] == status, path
        for path in paths[2:]:
            assert ask(port, "localhost", path, Range="bytes=0-3")[0] == (206 if status == 200 else 404), path
        for path in ("/", "/index.html", "/inside.html"):
            assert ask(port, "localhost", path)[0] == 200, path
        assert ask(port, "localhost", "/nothing.json")[0] == 404
    assert ask(port, "localhost", "/x%00y")[0] == 404, "no name of a file"


def test_a_page_that_points_its_own_name_here_reads_nothing(served):
    _, start = served
    port = start(serve.RangeHandler)
    for name in ("evil.example", f"evil.example:{port}", "", "127.0.0.1.evil.example", "[::1", "192.168.1.5"):
        for more in ({}, {"Range": "bytes=0-9"}, {"Accept-Encoding": "gzip"}):
            status, body = ask(port, name, **more)
            assert status == 421 and b"not out yet" not in body, (name, more)
    for name in (f"localhost:{port}", "localhost", "127.0.0.1", f"[::1]:{port}", "LOCALHOST:9000"):
        assert ask(port, name)[0] == 200, name
    assert ask(start(serve.LanHandler), "nas.home")[0] == 200


def test_the_desk_and_the_command_use_it(tmp_path, monkeypatch):
    assert issubclass(admin._Quiet, serve.RangeHandler) and not admin._Quiet.anybody
    made = []
    monkeypatch.setattr(serve.http.server, "ThreadingHTTPServer", lambda at, handler: made.append(handler.func) or pytest.skip.Exception)
    for lan in (False, True):
        with pytest.raises((TypeError, AttributeError)):
            serve.run(tmp_path, 0, lan)
    assert made == [serve.RangeHandler, serve.LanHandler]


def test_a_file_is_packed_once(served, monkeypatch):
    root, start = served
    port, packed = start(serve.RangeHandler), []
    real = serve.gzip.compress
    monkeypatch.setattr(serve.gzip, "compress", lambda b: packed.append(len(b)) or real(b))
    monkeypatch.setattr(serve, "packed", serve.Packed(most=300))
    for _ in range(5):
        assert gzip.decompress(ask(port, "localhost", **{"Accept-Encoding": "gzip"})[1]).startswith(b"not out yet")
    assert len(packed) == 1
    (root / "index.html").write_text("new words")
    assert gzip.decompress(ask(port, "localhost", **{"Accept-Encoding": "gzip"})[1]) == b"new words", "a new file is packed anew"
    for n in range(20):
        (root / f"{n}.json").write_text(str(n) * 50)
        ask(port, "localhost", f"/{n}.json", **{"Accept-Encoding": "gzip"})
    assert serve.packed.size <= 300 and serve.packed.size == sum(map(len, serve.packed.files.values())) and len(serve.packed.files) < 20
    assert serve.RangeHandler.timeout == 30


def test_a_large_file_is_never_packed_in_memory(served, monkeypatch):
    root, start = served
    port = start(serve.RangeHandler)
    monkeypatch.setattr(serve, "KEEP", 300)
    for size, packs in ((300, True), (301, False)):
        (root / "all.json").write_text("7" * size)
        with pytest.raises(OSError) if not packs else contextlib.nullcontext():
            serve.packed.of(str(root / "all.json"))
        body = ask(port, "localhost", "/all.json", **{"Accept-Encoding": "gzip"})[1]
        assert (gzip.decompress(body) if packs else body) == b"7" * size
