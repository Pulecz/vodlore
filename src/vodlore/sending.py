"""The computer of the owner and the program on the server (T-118, D-161, D-166, D-167, DESIGN section 27).

`vodlore receive setup` makes a key and the files for the server. `vodlore receive sync`, and each `update`, tells
the server who is on the team and which ideas the archive has, and takes what the team said yes to:

    an idea      into data/diary/ideas.toml, with an Undo on the desk. What the team takes away goes the same way: a few
                 at a time, and only what came from the server. For the others the desk asks
    a pick       of the streamer (D-266) into the same file, with an Undo
    changes      into data/suggestions/, where the desk asks about each of them like about a file of a helper; countries and
                 towns count at once when nothing says something else (inbox.take)

This side asks and the server answers, never the other way round. The server can be taken over, so what it says
is read like the file of a stranger."""

import hashlib
import http.client
import json
import os
import re
import secrets
import threading
import time
import tomllib
import urllib.error
import urllib.request
import zipfile
from datetime import datetime
from pathlib import Path

from . import archive, edits, goal, ideas, places, suggestions, takeout, ui
from .diary import Broken
from .door import Refused
from .feedback import PAGE as PAGE_LONG, SHOWN, TEXT, tidy_text
from .receive import BESIDE, ID, NONE, NUMBER, one_line
from .team import DIR, STATE, mark, state, team

KEYS = DIR / "key.toml"
FILES = "for-the-server"                 # below DIR
PARTS = ("__init__.py", "diary.py", "suggestions.py", "feedback.py", "receive.py")          # what goes to the server, and nothing else
MOST, ANSWER, WAIT = 500, 8 * 1024 * 1024, 20       # things of one kind in a sync; bytes and seconds of an answer
ROUNDS, AT_MOST = 10, 90                 # answers of one sync, and seconds for all of them
PICKED = {"yes": "yes, do it", "later": "later", "no": "no", "": "nothing any more"}
AWAY = 5                                 # ideas that a sync takes away without the owner
KNOWN_IDS = 20_000                       # of ideas that came from the server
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
# The program that takes what people send. With client and server empty it takes feedback alone, and nobody logs in.
# The secret of the Discord application does not stand here: it lies
# beside this file, in "discord-secret", readable for root alone.
site = {site}
key = "{key}"      # what the key of the archive adds up to; the key itself is not on the server
client = {client}      # "Application ID" at discord.com/developers
server = {server}      # number of the Discord server: only its members can send
port = 8437
"""
HARD = """\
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
"""
SERVICE = f"""\
[Unit]
Description=What people send to the site
After=network-online.target
Wants=network-online.target

[Service]
ExecStart=/usr/bin/python3 -I /etc/vodlore-receive/receive.pyz /etc/vodlore-receive/receive.toml
LoadCredential=discord-secret:/etc/vodlore-receive/discord-secret
SetCredential=discord-secret:{NONE}
DynamicUser=yes
StateDirectory=vodlore-receive
StateDirectoryMode=0700
Restart=on-failure
RestartSec=5
MemoryMax=128M
Environment=MALLOC_ARENA_MAX=2
TasksMax=200
LimitNOFILE=1024
{HARD}UMask=0077

[Install]
WantedBy=multi-user.target
"""
NGINX = """\
# In "http": who asks how often. One line for each address.
limit_req_zone $binary_remote_addr zone=receive:1m rate=5r/s;
limit_req_zone $binary_remote_addr zone=feedback:1m rate=6r/m;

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

# Feedback needs no login, so one address sends less of it.
location = {path}send/feedback {{
    limit_req zone=feedback burst=5 nodelay;
    limit_req_status 429;
    client_max_body_size 16k;
    proxy_pass http://127.0.0.1:8437/feedback;
    proxy_set_header Host $host;
    proxy_set_header Authorization "";
    proxy_read_timeout 30s;
    access_log off;
}}

# The computer of the owner has a key instead of the password of the site.
location = {path}send/sync {{
    auth_basic off;
    limit_req zone=receive burst=20 nodelay;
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


def _ask(keys, said, seconds, fits=None):
    """The answer to one question, or Silent. A thread asks, since the timeout of a connection begins anew with each
    byte: a server that sends one now and then would hold the archive for ever."""
    got = []
    asker = threading.Thread(target=lambda: got.append(_answer(keys, said, time.monotonic() + seconds, fits or _is_sync)), daemon=True)
    asker.start()
    asker.join(seconds)
    if not got:
        raise Silent(f"no answer in {seconds:.0f} seconds")
    if isinstance(got[0], Silent):
        raise got[0]
    return got[0]


def _is_sync(found):
    return all(isinstance(found.get(k), t) for k, t in (("ideas", list), ("changes", list), ("wants", dict), ("gone", list), ("waiting", int), ("more", bool)))


def _answer(keys, said, end, fits):
    ask = urllib.request.Request(f"{keys['site']}send/sync", json.dumps(said).encode(), {"X-Key": keys['key'], "Content-Type": "application/json", "User-Agent": "receive-sync"})
    try:
        with urllib.request.build_opener(_Straight).open(ask, timeout=WAIT) as r:
            parts, size = [], 0
            while part := r.read1(65536):
                parts.append(part)
                size += len(part)
                if size > ANSWER or time.monotonic() > end:
                    raise ValueError("it does not end")
        found = json.loads(b"".join(parts))
        if not isinstance(found, dict) or not fits(found):
            raise ValueError
        return found
    except urllib.error.HTTPError as e:
        e.close()
        return Silent({401: "it does not know the key of this archive", 404: "there is no such program at this address", 502: "the program does not run"}.get(e.code, f"it answered {e.code}"))
    except (OSError, ValueError, RecursionError, http.client.HTTPException) as e:
        return Silent(f"no answer ({getattr(e, 'reason', None) or type(e).__name__})")


def site(root):
    return _keys(root)["site"]


def heard(root, asked):
    """What people wrote with the button "Feedback" (T-185), from the server and nowhere kept here. `asked`: {} for the
    list, or one of the presses of feedback.put_away and receive.ignore first. {"rows", "left", "without", "now"}; raises Silent."""
    said = _ask(_keys(root), {"heard": asked}, WAIT, lambda x: isinstance(x.get("rows"), list) and all(isinstance(x.get(k), (int, float)) for k in ("left", "without", "now")))
    rows = [r for x in said["rows"][:SHOWN] if (r := _heard(x))]
    return {"rows": rows, "left": max(0, int(said["left"])) + len(said["rows"]) - len(rows), "without": max(0, int(said["without"])), "now": said["now"]}


def _heard(x):
    """One of them as the desk shows it, or None for one that no server of ours would send."""
    try:
        text, page, at = x["text"][:TEXT], x["page"], datetime.fromtimestamp(x["at"])
        if not ID.fullmatch(x["id"]) or not tidy_text(text):
            return None
        who = {"person": x["person"], "name": one_line(x["name"]), "new": x["is"] == "new"} if x.get("person") else {}
        if who and not re.fullmatch(r"[0-9a-f]{32}", who["person"]):
            return None
        return {"id": x["id"], "day": at.date().isoformat(), "text": tidy_text(text), "page": page if len(page) <= PAGE_LONG and BESIDE.fullmatch(page) else ""} | who
    except (KeyError, TypeError, ValueError, OverflowError, OSError):
        return None


def sync(conn, root, book=None):
    """Tell the server, take what the team said yes to. {"ideas", "changes", "picks", "gone", "waiting", "asks", "left"}: how many.
    Raises Silent when nothing was taken, and Broken for a file of the archive that can not be read: then nothing was
    asked. What does not fit into one answer is asked for at once, up to ROUNDS times."""
    root, end = Path(root), time.monotonic() + AT_MOST
    done = {"ideas": 0, "changes": 0, "picks": 0, "gone": 0, "waiting": 0, "asks": 0, "left": 0}
    for n in range(ROUNDS):
        try:
            more = _round(conn, root, book or edits.Edits(root), done, min(WAIT, max(1, end - time.monotonic())))
        except Silent:
            if n == 0:
                raise
            break                      # what came before is taken; the rest comes the next time
        if not more or time.monotonic() > end:
            break
    return done


def _round(conn, root, book, done, seconds):
    """One question and what its answer brings; True when there is more to come. Each file is written before the state
    says so. Cut off between the two, the next sync finds the idea in the archive, or without the one that was taken away."""
    keys, was = _keys(root), state(root)
    people, found, never, blocked = team(root), ideas.known(conn, root), set(goal.never(root)), takeout.blocked_of(conn)
    came, there = {*was["came"]}, {i["id"] for i in found}
    hidden = {i["id"] for i in found if ideas.hidden(i, blocked)}
    on = archive.read_settings(root / archive.CONFIG_NAME).get("features", {})
    takes = (places.world().keys() - never) | ({suggestions.SITE} if on.get("ideas") is True else set())
    # Of what the site hides, only that is named which the server had first: the id of another one is nothing it knows.
    said = _ask(keys, {"team": [[p["number"], p["name"]] for p in people], "ideas": [[i["id"], i["country"], i["name"]] for i in found if i["id"] not in hidden],
                       "countries": sorted(takes), "feedback": on.get("feedback") is True,
                       "pickers": [p["number"] for p in people if p["picks"]], "picked": [[i["id"], i.get("pick", "")] for i in found if i["country"] == suggestions.SITE and i["id"] not in hidden], "took": was["took"], "got": sorted({*was["pending"]} - there | hidden & came), "back": [i for i in was["handled"] if i in there],
                       "refused": was["refused"]}, seconds)
    files, pending, refused, new, left = {}, [], [], 0, 0
    for x in said["ideas"][:MOST - done["ideas"]]:
        idea = _idea(x)
        if not idea and (i := _id(x)):
            refused.append(i)
        if idea and idea["id"] not in there and idea["country"] in takes:
            try:
                book.make(f"Sent: {idea['name']}", [("idea", str(ideas.FILE), [], [idea])], group="sent")
            except Refused as e:
                ui.warn(f"receive: the idea \"{idea['name']}\" could not be written and stays on the server: {e}")
                idea = None
            else:
                there.add(idea["id"])
                came.add(idea["id"])                # only what is new here: a server could name the id of an idea of the owner
                new += 1
        if idea:
            pending.append(idea["id"])                # also one that is not wanted: the server lets go of it
        else:
            left += 1
    for x in said["changes"][:MOST]:
        if box := _changes(x):
            pending.append(x["id"])
            files[root / suggestions.DIR / f"sent-{x['id']}.json"] = json.dumps(box, ensure_ascii=False) + "\n"
        else:
            refused += [i] if (i := _id(x)) else []
            left += 1
    took, stood = [[i, pick] for i, pick, name in _picks(said) if _picked(conn, root, book, i, pick, name)], {i["id"]: i.get("pick", "") for i in found}
    done["picks"] += sum(stood.get(i, pick) != pick for i, pick in took)
    handled, asks = {*was["handled"]}, []
    for i in dict.fromkeys(i for i in said["gone"] if isinstance(i, str) and i not in handled and (i in there or i in came)):
        if i not in there:                           # taken away before the last sync was cut off
            handled.add(i)
        elif i in came and done["gone"] < AWAY and _taken_away(conn, root, book, i):
            handled.add(i)
            there.discard(i)
            done["gone"] += 1
        else:
            asks.append(i)
    wants = {i: n for i, n in said["wants"].items() if ID.fullmatch(i) and isinstance(n, int) and not isinstance(n, bool) and 0 < n < 10 ** 9}
    now = {"wants": wants, "waiting": max(0, said["waiting"]), "feedback": max(0, n) if type(n := said.get("feedback", 0)) is int else 0, "at": int(time.time()), "team": mark(people), "came": sorted(came)[:KNOWN_IDS], "pending": pending,
           "handled": sorted(handled & (there | {i for i in said["gone"] if isinstance(i, str)})), "asks": asks, "refused": sorted({*refused} - {*pending}),
           "took": took, "kinds": [k for k in suggestions.KIND if isinstance(said.get("kinds"), list) and k in said["kinds"]]}
    edits._put({**files, root / STATE: json.dumps(now, indent=0) + "\n"})
    done.update(ideas=done["ideas"] + new, changes=done["changes"] + len(files), waiting=now["waiting"], asks=len(asks), left=max(done["left"], left))
    return said["more"] and done["ideas"] < MOST and bool({*pending, *now["refused"]} - {*was["pending"], *was["refused"]})


def _picks(said):
    """[(id, pick, name)] of what the streamer said, as a server of ours sends it; one from before sends none."""
    for x in said["picks"][:MOST] if isinstance(said.get("picks"), list) else ():
        if isinstance(x, list) and len(x) == 3 and all(isinstance(v, str) for v in x) and ID.fullmatch(x[0]) and x[1] in (*suggestions.PICKS, ""):
            yield x[0], x[1], one_line(x[2])


def _picked(conn, root, book, i, pick, name):
    """Write one answer of the streamer into the file, as a change with its Undo; True when it stands there, or nothing is left to
    write it to."""
    text = edits._text(Path(root) / ideas.FILE) or ""
    block = next((b for b, x in zip(edits.KINDS["idea"].entries(text), ideas.known(conn, root)) if x["id"] == i and x["country"] == suggestions.SITE), None)
    if block is None or block.get("pick", "") == pick:
        return True
    try:
        book.make(f"{name} says {PICKED[pick]}: {block['name']}", [("idea", str(ideas.FILE), [block], [ideas.with_pick(block, i, pick)])], group="sent")
    except Refused as e:
        ui.warn(f"receive: what {name} said to \"{block['name']}\" could not be written and stays on the server: {e}")
        return False
    return True


def _taken_away(conn, root, book, i):
    """take_away() in a sync: what can not be written becomes a question to the owner, and the sync goes on."""
    try:
        return take_away(conn, root, book, i)
    except Refused as e:
        ui.warn(f"receive: an idea that the team took away could not be taken out: {e}. The desk asks you about it")
        return None


def take_away(conn, root, book, i):
    """One idea out of the file, as a change with its Undo; the number of that change, None without such an idea."""
    text = edits._text(Path(root) / ideas.FILE) or ""
    block = next((b for b, x in zip(edits.KINDS["idea"].entries(text), ideas.known(conn, root)) if x["id"] == i), None)
    return block and book.make(f"Taken away by the team: {block['name']}", [("idea", str(ideas.FILE), [block], [])], group="sent-away")["id"]


def settle(root, i):
    """The owner answered an idea of "asks": it is gone, or it stays and the server is told with the next sync."""
    now = state(root)
    now["asks"] = [x for x in now["asks"] if x != i]
    now["handled"] = sorted({*now["handled"], i})
    edits._put({Path(root) / STATE: json.dumps(now, indent=0) + "\n"})


def _id(x):
    """The id of something that can not be read, for the server to know which; None without one."""
    i = x.get("id") if isinstance(x, dict) else None
    return i if isinstance(i, str) and ID.fullmatch(i) else None


def _idea(x):
    """A block for ideas.toml, or None for one that no server of ours would send."""
    try:
        idea, by = suggestions.idea(x["idea"]), suggestions._line(x["by"], 60, "by", empty=True)
        if x.keys() - {"id", "by", "idea"} or not ID.fullmatch(x["id"]):
            return None
    except (Broken, AttributeError, KeyError, TypeError):
        return None
    return {"id": x["id"], **{k: v for k, v in idea.items() if v}} | ({"by": by} if by else {})


def _changes(x):
    """What the desk keeps for a file of a helper, or None."""
    try:
        if not ID.fullmatch(x["id"]):
            return None
        text = suggestions.filed(x["from"], x["day"], x["changes"])
        found = suggestions.parse(text)
    except (Broken, KeyError, TypeError):
        return None
    team = x.get("team")                                      # the number of who said yes; a server from before sends none
    return {"name": f"sent by {found['from']} on {found['made']}", "text": text, "team": team if isinstance(team, str) and NUMBER.fullmatch(team) else ""}


def tell(conn, root):
    """sync() with its result as one line; False when there was none."""
    try:
        done = sync(conn, root)
    except (Silent, Broken, Refused, OSError) as e:          # `update` goes on without it, whatever it was
        ui.warn(f"receive: {str(e).rstrip('.')}. What people sent stays on the server until the next time")
        return False
    from .admin import Desk                                  # it needs this file, so not above
    taken = Desk(root).inbox.take() if done["changes"] else 0
    print(f"receive: {done['ideas']} idea(s) and {done['changes']} file(s) of changes taken, {done['gone']} taken away; {done['waiting']} wait for the team")
    if taken:
        print(f"receive: {taken} correction(s) of the team count now; the desk lists them on the page \"The team\", each with its Undo")
    if n := state(root)["feedback"]:
        print(f"receive: {n} text(s) of feedback to read; the desk shows them on the page \"Feedback\"")
    if done["asks"]:
        print(f"receive: the team wants {done['asks']} more taken away; the desk asks you about them on the page \"Ideas\"")
    if done["left"]:
        ui.warn(f"receive: {done['left']} thing(s) could not be taken and stay on the server; what can not be read here, the team sees on its list with the next update")
    return True


def steps(root, out):
    """What the owner does with the files, printed once."""
    return f"""The files for the server are in {os.path.relpath(out, Path.cwd()) if out.is_relative_to(Path.cwd()) else out}:
  receive.pyz       the program, one file
  receive.toml      its settings; client and server are empty until you fill them in
  receive.service   for systemd
  nginx.conf        the lines for nginx
"The team and what people send" in the manual says step by step what to do with them."""

