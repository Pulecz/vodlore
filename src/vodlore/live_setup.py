"""The files for the program on the server that asks whether the channel is live now (T-177, D-218, D-246): `vodlore live setup`.

It writes live.pyz (live.py alone, one file), its settings, the unit for systemd and the line for nginx into
data/sending/for-the-server/. Nothing in them is secret."""

import json
import os
import re
import zipfile
from pathlib import Path

from .sending import DIR, FILES, HARD, SITE_RE

SERVICE = """\
[Unit]
Description=Whether the channel is live now
After=network-online.target
Wants=network-online.target

[Service]
ExecStart=/usr/bin/python3 -I /etc/vodlore-live/live.pyz /etc/vodlore-live/live.toml
DynamicUser=yes
RuntimeDirectory=vodlore-live
RuntimeDirectoryMode=0755
Restart=on-failure
RestartSec=60
MemoryMax=64M
TasksMax=16
LimitNOFILE=256
{hard}UMask=0022

[Install]
WantedBy=multi-user.target
"""
NGINX = """\
# In "server", beside the location of the site: the file that the program writes every two minutes. It is no part of the
# site, so an upload never touches it. When the program does not run it is a 404, and the pages say nothing.
location = {path}live.json {{
    alias /run/vodlore-live/live.json;
    add_header Cache-Control "no-store";
    add_header X-Content-Type-Options nosniff;
    add_header X-Robots-Tag noindex;
    access_log off;
}}
"""


def program(path):
    """One file that Python runs, and nothing of the archive in it."""
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        for name, text in (("__main__.py", "from live import main\n\nmain()\n"), ("live.py", Path(__file__).with_name("live.py").read_text(encoding="utf-8"))):
            z.writestr(zipfile.ZipInfo(name, (2026, 1, 1, 0, 0, 0)), text)          # the same bytes each time


def setup(root, live, site):
    """Writes the files each time. Returns their folder."""
    if not live:
        raise SystemExit("live: vodlore.toml names no channel yet; under [live] write  twitch = \"NAME\",  kick = \"NAME\"  or  youtube = \"NAME\", one or more")
    if not SITE_RE.fullmatch(site):
        raise SystemExit("live: --site is the address of the site; it begins with https:// and ends with /")
    out = Path(root) / DIR / FILES
    out.mkdir(parents=True, exist_ok=True)
    program(out / "live.pyz")
    (out / "live.toml").write_text("# The program that asks whether the channel is live: the names as they stand in the addresses.\n"
                                   + "".join(f"{key} = {json.dumps(name)}\n" for key, name in live.items()), encoding="utf-8")
    (out / "live.service").write_text(SERVICE.format(hard=HARD), encoding="utf-8")
    (out / "live-nginx.conf").write_text(NGINX.format(path=re.sub(r"https://[^/]+", "", site)), encoding="utf-8")
    return out


def steps(out):
    """What the owner does with the files, printed once."""
    return f"""The files for the server are in {os.path.relpath(out, Path.cwd()) if out.is_relative_to(Path.cwd()) else out}:
  live.pyz          the program, one file
  live.toml         the names of the channels
  live.service      for systemd
  live-nginx.conf   the lines for nginx
"Live now" in the manual says step by step what to do with them."""
