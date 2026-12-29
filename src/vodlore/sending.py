"""The computer of the owner and the program on the server (T-118, D-161, D-166, D-167, DESIGN section 27).

`vodlore receive setup` makes a key and the files for the server. `vodlore receive sync`, and each `update`, tells
the server who is on the team and which ideas the archive has, and takes what the team said yes to:

    an idea      into data/diary/ideas.toml, with an Undo on the desk
    changes      into data/suggestions/, where the desk asks about each of them like about a file of a helper

This side asks and the server answers, never the other way round. The server can be taken over, so what it says
is read like the file of a stranger."""

import hashlib
import json
import os
import re
import secrets
import time
import tomllib
import urllib.error
import urllib.request
import zipfile
from pathlib import Path

from . import edits, goal, ideas, places, suggestions, takeout, ui
from .diary import Broken
from .receive import ID
from .team import DIR, STATE, state, team

KEYS = DIR / "key.toml"
FILES = "for-the-server"                 # below DIR
PARTS = ("__init__.py", "diary.py", "suggestions.py", "receive.py")          # what goes to the server, and nothing else
MOST, ANSWER, WAIT = 500, 8 * 1024 * 1024, 20       # things of one kind in a sync; bytes and seconds of an answer
SITE_RE = re.compile(r"https://[A-Za-z0-9.-]+(:\d+)?/([A-Za-z0-9._-]+/)*")


def ready(root):
    return (Path(root) / KEYS).exists()


# --- the files for the server ------------------------------------------------------------------

def program(path):
    """One file that Python runs, with the reader of suggestions and nothing of the archive."""
    here = Path(__file__).parent
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        for name, text in [("__main__.py", "from vodlore.receive import main\n\nmain()\n"), *((f"vodlore/{n}", (here / n).read_text(encoding="utf-8")) for n in PARTS)]:
            z.writestr(zipfile.ZipInfo(name, (2026, 1, 1, 0, 0, 0)), text)          # the same bytes each time


def setup(root, site):
    """Writes the key once and the files for the server each time. Returns their folder."""
    root = Path(root)
    if not SITE_RE.fullmatch(site):
        raise SystemExit("receive: --site is the address of the site; it begins with https:// and ends with /")
    key = _keys(root)["key"] if ready(root) else secrets.token_urlsafe(32)
    out = root / DIR / FILES
    out.mkdir(parents=True, exist_ok=True)
    (root / KEYS).write_text(f"# What this archive says to the program on the server. Keep it to yourself.\nsite = {json.dumps(site)}\nkey = {json.dumps(key)}\n", encoding="utf-8")
    program(out / "receive.pyz")
    settings = out / "receive.toml"
    old = tomllib.loads(settings.read_text(encoding="utf-8")) if settings.exists() else {}
    settings.write_text(SETTINGS.format(site=json.dumps(site), key=hashlib.sha256(key.encode()).hexdigest(), client=json.dumps(old.get("client", "")), server=json.dumps(old.get("server", ""))), encoding="utf-8")
    (out / "receive.service").write_text(SERVICE, encoding="utf-8")
    (out / "nginx.conf").write_text(NGINX.format(path=re.sub(r"https://[^/]+", "", site)), encoding="utf-8")
    return out


SETTINGS = """\
# The program that takes what people send. The secret of the Discord application does not stand here: it lies
# beside this file, in "discord-secret", readable for root alone.
site = {site}
key = "{key}"      # what the key of the archive adds up to; the key itself is not on the server
client = {client}      # "Application ID" at discord.com/developers
server = {server}      # number of the Discord server: only its members can send
port = 8437
"""
SERVICE = """\
[Unit]
Description=What people send to the site
After=network-online.target
Wants=network-online.target

[Service]
ExecStart=/usr/bin/python3 -I /etc/vodlore-receive/receive.pyz /etc/vodlore-receive/receive.toml
LoadCredential=discord-secret:/etc/vodlore-receive/discord-secret
DynamicUser=yes
StateDirectory=vodlore-receive
StateDirectoryMode=0700
Restart=on-failure
RestartSec=5
MemoryMax=128M
TasksMax=200
LimitNOFILE=1024
CapabilityBoundingSet=
NoNewPrivileges=yes
ProtectSystem=strict
ProtectHome=yes
ProtectProc=invisible
ProtectClock=yes
ProtectControlGroups=yes
ProtectHostname=yes
ProtectKernelLogs=yes
ProtectKernelModules=yes
ProtectKernelTunables=yes
PrivateDevices=yes
PrivateTmp=yes
PrivateUsers=yes
LockPersonality=yes
MemoryDenyWriteExecute=yes
RestrictAddressFamilies=AF_INET AF_INET6 AF_UNIX
RestrictNamespaces=yes
RestrictRealtime=yes
RestrictSUIDSGID=yes
SystemCallArchitectures=native
SystemCallFilter=@system-service
SystemCallFilter=~@privileged @resources
UMask=0077

[Install]
WantedBy=multi-user.target
"""
NGINX = """\
# In "http": who asks how often. One line for each address.
limit_req_zone $binary_remote_addr zone=receive:1m rate=5r/s;

# In "server", beside the location of the site. The slash at the end of both addresses takes "send/" away.
# A site behind a password: this location asks for the same one, and the program does not get to see it.
location ^~ {path}send/ {{
    limit_req zone=receive burst=40 nodelay;
    limit_req_status 429;
    client_max_body_size 300k;
    proxy_pass http://127.0.0.1:8437/;
    proxy_set_header Host $host;
    proxy_set_header Authorization "";
    proxy_read_timeout 30s;
    access_log off;                      # the way back from Discord has a code in its address
}}

# The computer of the owner has a key instead of the password of the site.
location = {path}send/sync {{
    auth_basic off;
    limit_req zone=receive burst=5 nodelay;
    client_max_body_size 8m;
    proxy_pass http://127.0.0.1:8437/sync;
    proxy_set_header Host $host;
    proxy_read_timeout 30s;
    access_log off;
}}
"""


# --- the sync -----------------------------------------------------------------------------------

def _keys(root):
    path = Path(root) / KEYS
    try:
        raw = tomllib.loads(path.read_text(encoding="utf-8"))
        if isinstance(raw["site"], str) and isinstance(raw["key"], str) and len(raw["key"]) >= 32 and re.fullmatch(r"https://.+/|http://(localhost|127\.0\.0\.1):\d+/.*", raw["site"]):
            return raw
    except FileNotFoundError:
        raise SystemExit("receive: not set up yet; `vodlore receive setup --site https://...` does it")
    except (OSError, ValueError, KeyError, TypeError):
        pass
    raise SystemExit(f"receive: {path} can not be read; `vodlore receive setup` writes a new one when it is moved away, and the server needs the new key, too")


class _Straight(urllib.request.HTTPRedirectHandler):
    """The key goes to one address and follows nobody to another one."""

    def redirect_request(self, *_):
        return None


class Silent(Exception):
    """The server gave no answer that can be used; the text says why."""


def _ask(keys, said):
    ask = urllib.request.Request(f"{keys['site']}send/sync", json.dumps(said).encode(), {"X-Key": keys['key'], "Content-Type": "application/json", "User-Agent": "receive-sync"})
    try:
        with urllib.request.build_opener(_Straight).open(ask, timeout=WAIT) as r:
            got = r.read(ANSWER + 1)
        found = json.loads(got) if len(got) <= ANSWER else None
        if not isinstance(found, dict) or not all(isinstance(found.get(k), t) for k, t in (("ideas", list), ("changes", list), ("wants", dict), ("gone", list), ("waiting", int))):
            raise ValueError
        return found
    except urllib.error.HTTPError as e:
        e.close()
        raise Silent({401: "it does not know the key of this archive", 404: "there is no such program at this address", 502: "the program does not run"}.get(e.code, f"it answered {e.code}"))
    except (OSError, ValueError, RecursionError) as e:
        raise Silent(f"no answer ({getattr(e, 'reason', None) or type(e).__name__})")


def site(root):
    return _keys(root)["site"]


def sync(conn, root, book=None):
    """Tell the server, take what the team said yes to. {"ideas", "changes", "gone", "waiting"}: how many.
    Raises Silent, and Broken for a file of the archive that can not be read: then nothing was asked."""
    root, keys, was = Path(root), _keys(root), state(root)
    people, found, never, blocked = team(root), ideas.read(root), set(goal.never(root)), takeout.blocked_of(conn)
    hidden = {i["id"] for i in found if ideas.hidden(i, blocked)}
    there = {i["id"] for i in found}
    said = _ask(keys, {"team": [[p["number"], p["name"]] for p in people], "ideas": [[i["id"], i["country"], i["name"]] for i in found if i["id"] not in hidden],
                       "countries": sorted(places.world().keys() - never), "got": sorted({*was["pending"]} - there | hidden), "back": [i for i in was["handled"] if i in there]})
    new, files, pending = [], {}, []
    for x in said["ideas"][:MOST]:
        idea = _idea(x)
        if not idea:
            continue
        pending.append(idea["id"])                    # also one that is not wanted: the server lets go of it
        if idea["id"] not in there and idea["country"] in places.world() and idea["country"] not in never:
            new.append(idea)
    for x in said["changes"][:MOST]:
        if box := _changes(x):
            pending.append(x["id"])
            files[root / suggestions.DIR / f"sent-{x['id']}.json"] = json.dumps(box, ensure_ascii=False) + "\n"
    gone = [i for i in said["gone"][:MOST] if isinstance(i, str) and i in there and i not in was["handled"]]
    wants = {i: n for i, n in said["wants"].items() if ID.fullmatch(i) and isinstance(n, int) and not isinstance(n, bool) and 0 < n < 10 ** 9}
    # First what was taken, then the taking: cut off between the two, the next sync brings it once more.
    now = {"wants": wants, "waiting": max(0, said["waiting"]), "at": int(time.time()), "pending": pending, "handled": sorted({*was["handled"], *gone} & (there | {*gone}))}
    (root / DIR).mkdir(parents=True, exist_ok=True)
    edits._put({**files, root / STATE: json.dumps(now, indent=0) + "\n"})
    book = book or edits.Edits(root)
    for idea in new:
        book.make(f"Sent by {idea['by']}: {idea['name']}", [("idea", str(ideas.FILE), [], [idea])], group="sent")
    for i in gone:
        text = edits._text(root / ideas.FILE) or ""
        block = next((b for b, x in zip(edits.KINDS["idea"].entries(text), ideas.parse(text)) if x["id"] == i), None)
        if block:
            book.make(f"Taken away by the team: {block['name']}", [("idea", str(ideas.FILE), [block], [])], group="sent")
    return {"ideas": len(new), "changes": len(files), "gone": len(gone), "waiting": now["waiting"]}


def _idea(x):
    """A block for ideas.toml, or None for one that no server of ours would send."""
    try:
        idea = suggestions.idea({k: v for k, v in x.items() if k not in ("id", "by")})
        by = suggestions._line(x["by"], 60, "by")
        if not ID.fullmatch(x["id"]):
            return None
    except (Broken, AttributeError, KeyError, TypeError):
        return None
    return {"id": x["id"], **{k: v for k, v in idea.items() if v}, "by": by}


def _changes(x):
    """What the desk keeps for a file of a helper, or None."""
    try:
        if not ID.fullmatch(x["id"]):
            return None
        text = json.dumps({"file": "suggestions", "version": 1, "from": x["from"], "made": x["day"], "changes": x["changes"]}, ensure_ascii=False)
        found = suggestions.parse(text)
    except (Broken, KeyError, TypeError):
        return None
    return {"name": f"sent by {found['from']} on {found['made']}", "text": text}


def tell(conn, root):
    """sync() with its result as one line; False when there was none."""
    try:
        done = sync(conn, root)
    except (Silent, Broken) as e:
        ui.warn(f"receive: {e}. What people sent stays on the server until the next time")
        return False
    print(f"receive: {done['ideas']} idea(s) and {done['changes']} file(s) of changes taken, {done['gone']} taken away; {done['waiting']} wait for the team")
    return True


def steps(root, out):
    """What the owner does with the files, printed once."""
    return f"""The files for the server are in {os.path.relpath(out, Path.cwd()) if out.is_relative_to(Path.cwd()) else out}:
  receive.pyz       the program, one file
  receive.toml      its settings; client and server are empty until you fill them in
  receive.service   for systemd
  nginx.conf        the lines for nginx
"The team and what people send" in the manual says step by step what to do with them."""

