"""Archive context (M1) - root resolve (-C), vodlore.toml load, per-archive lock, init.

The cwd IS the archive (DESIGN.md "Archive layout"): no parent-directory walking,
`-C DIR` is the only escape hatch. Every error names the file and the fix.
"""

import difflib, os, re, tomllib
from dataclasses import dataclass, field
from pathlib import Path

from . import ui

CONFIG_NAME = "vodlore.toml"
LOCK_NAME = ".vodlore.lock"
DATA_DIRS = ("data/info", "data/subs", "data/clips")

# Everything vodlore itself creates or re-derives; hand-curated files stay tracked.
GITIGNORE = """\
# vodlore-generated (see DESIGN.md backup matrix) - written by `vodlore init`,
# never touched again; vodlore itself never runs git.
archive.db*
.vodlore*.lock
vodlore.toml.before-setup
cookies.txt

data/info/
data/chat/
data/clips/
data/own/
site/data/
"""

CONFIG_TEMPLATE = """\
# vodlore archive config. Unknown keys warn (with a did-you-mean) and are ignored.

[channel]
urls = []               # discover inputs, e.g. ["https://www.youtube.com/@streamer/streams"]
sub_lang = ".*-orig"    # caption track (yt-dlp --sub-langs expression): the ORIGINAL
                        # spoken language. A fixed "en" would fetch machine translations
                        # for non-English streams - throttled by YouTube, and not what was said
title_date = true       # a date at the start/end of a title ("2017 05 14 - ...", "... - May 3
                        # 2026") is the recording date, above the upload time. false = ignore titles

[parse]                 # part of parse_fp - changing these re-indexes everything
collapse_gap = 0.5      # a word right after itself within N seconds counts once (0 = keep all)
censor_token = "[censored]"
# stopwords = "path/to/custom.txt"   # default: packaged stopwords.txt

[export]
gzip = false            # opt-in .gz siblings for nginx gzip_static
ctx_pad = 1.5           # seconds of words `vodlore search` prints around a hit

[clips]                 # supercut clip-range fetch (cache: data/clips/, deletable)
max_height = 1080       # cap fetched clip resolution; 0 = source resolution
# on_page = true        # show own clips of chosen moments on the site - see MANUAL "Own clips"

# [translate]             # `vodlore translate`: a local model through ollama
# model = "gemma4-vk"
# [[translate.into]]      # one block per target language
# lang = "en"             # every stream not spoken in it; or only some trips:
# collections = ["my-trip"]

[site]                  # white-label: ALL branding comes from here
title = ""
# footer = ""
# made_by = "Sam"         # a fan-made site: "Unofficial, made by a fan. Should something go? Tell Sam."
# preview = "https://example.org/extra/preview.jpg"   # the picture a shared link shows
# address = "https://example.org/archive/"   # of the site itself: then it has a feed of new streams
# keep_removed = true     # a stream deleted on YouTube leaves the site; true keeps it
# place_delay_days = 14   # routes and places appear this many days after the stream (0 = at once)
# hide_nights = true      # the map leaves out where the nights were spent. Keep it: see MANUAL
#                         # "Nights and private places" for what false gives away
# hold_minutes = true     # what a new stream says about hotels is found only after place_delay_days
# hold_words = ["gasthof", "zimmer"]  # more words like "hotel", for another language
# never_random = ["stalker", "break in"]  # replaces the built-in words, see MANUAL "Chosen moments"
# not_said_most = ["alex"]  # words that "Said most" on the Words page leaves out, a first name for example
# [site.colors]           # replace any page colour, in both themes; or in one, under
# accent = "#4ea1ff"      # [site.colors.dark] / [site.colors.light] - see MANUAL
# [[site.links]]          # a link of your own behind the tabs of every page; as many as you like
# title = "My guide"
# href = "extra/guide/index.html"   # a path inside the site, or an https:// address

[features]              # page gates -> meta.json (default-on; set false to hide)
# count_failed = false  # a trip's page then shows no number of failed challenges

[ytdlp]
extra_args = []         # PO-token / rate workarounds, passed through verbatim
# cookies = "cookies.txt"  # Netscape-format export (throwaway account, private-window
#                          # export, chmod 600, NEVER commit - see MANUAL "Rate limits")
sleep_min = 0.5         # random inter-call sleep window (use 0.2/0.8 with cookies)
sleep_max = 2.0
halt_after_consecutive_rate_limits = 3
retry_none_days = 14    # 'none' rows younger than this auto-retry (caption lag)
error_attempts = 5      # consecutive failures before 'unavailable'

[listen]                # words for streams without captions
# keep_sound_gb = 5     # the sound stays until its words are checked on the desk, at most so much of it;
#                       # 0 deletes it at once
"""

# [site]/[features] are open-ended (branding / page gates) - not key-checked.
KNOWN_KEYS = {
    "channel": {"urls", "sub_lang", "title_date"},
    "parse": {"collapse_gap", "censor_token", "stopwords"},
    "export": {"gzip", "ctx_pad"},
    "clips": {"max_height", "on_page"},
    "translate": {"model", "url", "into"},
    "listen": {"keep_sound_gb"},
    "ytdlp": {"extra_args", "cookies", "sleep_min", "sleep_max",
              "halt_after_consecutive_rate_limits", "retry_none_days", "error_attempts"},
}


@dataclass
class Config:
    urls: list = field(default_factory=list)
    sub_lang: str = ".*-orig"  # yt-dlp --sub-langs expr: original spoken language
    title_date: bool = True    # recording date from the title (D-038)
    collapse_gap: float = 0.5
    censor_token: str = "[censored]"
    stopwords: str | None = None
    gzip: bool = False
    ctx_pad: float = 1.5
    max_height: int = 1080  # [clips]; 0 = source resolution
    clips_on_page: bool = False  # [clips] on_page: own clips on the Moments page (D-082)
    translate_model: str = "gemma4-vk"
    translate_url: str = "http://localhost:11434"
    translate_into: list = field(default_factory=list)  # [{"lang", "collections"?}, ...]
    keep_sound: int = 5_000_000_000  # [listen] keep_sound_gb, in bytes (D-142)
    site: dict = field(default_factory=dict)
    features: dict = field(default_factory=dict)
    extra_args: list = field(default_factory=list)
    cookies: Path | None = None  # [ytdlp]; resolved against the archive root
    sleep_min: float = 0.5
    sleep_max: float = 2.0
    halt_after_consecutive_rate_limits: int = 3
    retry_none_days: int = 14
    error_attempts: int = 5


def load_config(path):
    """Parse vodlore.toml into a Config. Unknown keys/sections warn, never fail."""
    path = Path(path)
    try:
        with open(path, "rb") as f:
            raw = tomllib.load(f)
    except FileNotFoundError:
        raise SystemExit(f"{path}: not found - not an archive? run `vodlore init .` "
                         f"(or point at one with -C DIR)")
    except tomllib.TOMLDecodeError as e:
        raise SystemExit(f"{path}: invalid TOML - {e}")

    for section, keys in raw.items():
        if section not in KNOWN_KEYS and section not in ("site", "features"):
            hint = difflib.get_close_matches(section, [*KNOWN_KEYS, "site", "features"], 1)
            ui.warn(f"{path}: unknown section [{section}]"
                    + (f" - did you mean [{hint[0]}]?" if hint else ""))
            continue
        if section in KNOWN_KEYS:
            for key in keys:
                if key not in KNOWN_KEYS[section]:
                    hint = difflib.get_close_matches(key, KNOWN_KEYS[section], 1)
                    ui.warn(f"{path}: unknown key {section}.{key}"
                            + (f" - did you mean {section}.{hint[0]}?" if hint else ""))

    cfg = Config()
    ch, pa, ex, cl, yt = (raw.get(s, {}) for s in
                          ("channel", "parse", "export", "clips", "ytdlp"))
    cfg.urls = list(ch.get("urls", cfg.urls))
    cfg.sub_lang = ch.get("sub_lang", cfg.sub_lang)
    cfg.title_date = bool(ch.get("title_date", cfg.title_date))
    cfg.collapse_gap = float(pa.get("collapse_gap", cfg.collapse_gap))
    cfg.censor_token = pa.get("censor_token", cfg.censor_token)
    cfg.stopwords = pa.get("stopwords", cfg.stopwords)
    cfg.gzip = bool(ex.get("gzip", cfg.gzip))
    cfg.ctx_pad = float(ex.get("ctx_pad", cfg.ctx_pad))
    cfg.max_height = int(cl.get("max_height", cfg.max_height))
    cfg.clips_on_page = cl.get("on_page", False)
    if not isinstance(cfg.clips_on_page, bool):
        raise SystemExit(f"{path}: [clips] on_page is true or false, got {cfg.clips_on_page!r}")
    tr = raw.get("translate", {})
    cfg.translate_model = tr.get("model", cfg.translate_model)
    cfg.translate_url = tr.get("url", cfg.translate_url)
    for e in tr.get("into", []):
        if not re.fullmatch(r"[a-z]{2,3}", str(e.get("lang", ""))):
            raise SystemExit(f"{path}: [[translate.into]] needs lang = \"en\" (two or three "
                             f"small letters), got {e.get('lang')!r}")
        for key in e.keys() - {"lang", "collections"}:
            ui.warn(f"{path}: unknown key translate.into.{key}")
        cfg.translate_into.append(e)
    gb = raw.get("listen", {}).get("keep_sound_gb", cfg.keep_sound / 1e9)
    if isinstance(gb, bool) or not isinstance(gb, (int, float)) or not 0 <= gb < 1e6:
        raise SystemExit(f"{path}: [listen] keep_sound_gb is a number of gigabytes, 0 for none, got {gb!r}")
    cfg.keep_sound = int(gb * 1e9)
    cfg.site = dict(raw.get("site", {}))
    cfg.features = dict(raw.get("features", {}))
    cfg.extra_args = list(yt.get("extra_args", cfg.extra_args))
    if yt.get("cookies"):
        cfg.cookies = (path.parent / yt["cookies"]).resolve()
    cfg.sleep_min = float(yt.get("sleep_min", cfg.sleep_min))
    cfg.sleep_max = float(yt.get("sleep_max", cfg.sleep_max))
    cfg.halt_after_consecutive_rate_limits = int(
        yt.get("halt_after_consecutive_rate_limits", cfg.halt_after_consecutive_rate_limits))
    cfg.retry_none_days = int(yt.get("retry_none_days", cfg.retry_none_days))
    cfg.error_attempts = int(yt.get("error_attempts", cfg.error_attempts))
    if cfg.sleep_min > cfg.sleep_max:
        ui.warn(f"{path}: ytdlp.sleep_min > sleep_max - swapping")
        cfg.sleep_min, cfg.sleep_max = cfg.sleep_max, cfg.sleep_min
    return cfg


def find_root(cdir=None):
    """Resolve the archive root: -C DIR or cwd; must contain vodlore.toml."""
    root = Path(cdir).resolve() if cdir else Path.cwd()
    if not (root / CONFIG_NAME).is_file():
        raise SystemExit(f"{root} is not a vodlore archive ({CONFIG_NAME} missing) - "
                         f"run `vodlore init .` there first, or use -C DIR")
    return root


class Lock:
    """Per-archive lock for mutating commands. Pid-based stale-lock detection:
    a lock whose pid is gone is removed with a warning and re-acquired."""

    def __init__(self, root, name=LOCK_NAME):
        self.path = Path(root) / name
        self.fd = None

    def __enter__(self):
        for _ in range(2):  # second try after removing a stale lock
            try:
                self.fd = os.open(self.path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
                os.write(self.fd, str(os.getpid()).encode())
                return self
            except FileExistsError:
                pid = self._holder_pid()
                if pid is not None and _pid_alive(pid):
                    raise SystemExit(
                        f"{self.path}: held by running pid {pid} (another vodlore "
                        f"command, e.g. a cron `update`?) - wait for it, or remove "
                        f"the file if that pid is not vodlore")
                ui.warn(f"{self.path}: stale lock (pid {pid} gone) - removing")
                self.path.unlink(missing_ok=True)
        raise SystemExit(f"{self.path}: could not acquire lock")

    def __exit__(self, *exc):
        if self.fd is not None:
            os.close(self.fd)
            self.path.unlink(missing_ok=True)

    def _holder_pid(self):
        try:
            return int(self.path.read_text().strip())
        except (OSError, ValueError):
            return None


def _pid_alive(pid):
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True  # exists, owned by someone else
    return True


def init_archive(directory=".", force=False, fts=True):
    """Create a new archive: vodlore.toml + archive.db + data dirs + .gitignore.

    Refuses a non-empty directory without force; NEVER overwrites an existing
    archive (vodlore.toml / archive.db present = hard stop even with force).
    Never runs git - the .gitignore is a convenience for the admin's own repo.
    """
    from . import db  # local import: db pulls sqlite3, keep archive.py light

    root = Path(directory).resolve()
    root.mkdir(parents=True, exist_ok=True)
    for name in (CONFIG_NAME, "archive.db"):
        if (root / name).exists():
            raise SystemExit(f"{root} is already an archive ({name} exists) - "
                             f"init never overwrites; use a fresh directory")
    if any(root.iterdir()) and not force:
        raise SystemExit(f"{root} is not empty - pick an empty directory or "
                         f"re-run with --force to init here anyway")

    (root / CONFIG_NAME).write_text(CONFIG_TEMPLATE, encoding="utf-8")
    for d in DATA_DIRS:
        (root / d).mkdir(parents=True, exist_ok=True)
    gi = root / ".gitignore"
    if not gi.exists():  # never clobber the admin's own ignore rules
        gi.write_text(GITIGNORE, encoding="utf-8")

    conn = db.connect(root / "archive.db")
    fts_on = False
    if fts:
        if db.fts_supported():
            db.create_fts(conn)
            fts_on = True
        else:
            ui.warn("FTS5 with contentless_delete needs SQLite >= 3.43 - archive "
                    "created without the FTS accelerator (search stays identical, "
                    "just a bit slower at scale)")
    conn.close()

    print(f"initialized archive in {root}")
    print("  vodlore.toml   your settings. `vodlore setup` asks for them on a page in the browser;")
    print("                 or edit [channel] urls by hand, then run: vodlore discover")
    print(f"  archive.db     schema v{db.SCHEMA_VERSION}, FTS "
          + ("enabled" if fts_on else "disabled"))
    return root
