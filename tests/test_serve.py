"""Who `vodlore serve` answers: this computer, and with --lan the network."""

import http.server
import subprocess
import sys

import pytest

from tests.helpers import seed_archive
from vodlore import cli, serve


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
