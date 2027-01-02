"""Archive context (M1) - root resolve (-C), vodlore.toml load, per-archive lock, init.

The cwd IS the archive (DESIGN.md "Archive layout"): no parent-directory walking,
`-C DIR` is the only escape hatch. Every error names the file and the fix.
"""

import contextlib, difflib, errno, fcntl, os, re, stat, struct, tomllib
from dataclasses import dataclass, field
from pathlib import Path, PurePath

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

# where somebody lives, also after it was taken away again, and what helpers sent
data/private.toml
data/desk.json
data/suggestions/
# the key for the server, and who is on the team
data/sending/

data/info/
data/chat/
data/clips/
data/own/
site/data/
"""

PRIVATE = ("data/private.toml", "data/desk.json", "data/suggestions/", "data/sending/")          # never in a commit (D-171)


INDEX_BYTES = 100_000_000        # of git's index, about a million files; an archive has some thousands
NAME_BYTES = 4096                # of one name in it: what Linux takes as a path


def _held(path):
    """Which of PRIVATE one of git's indexes holds. Version 4 writes only what a name does not have in common with
    the one before, so looking for a name in the bytes misses some. And so a small file can hold gigabytes of names:
    each is compared and forgotten."""
    if not path.exists():
        return set()
    try:
        data = b""
        if path.is_file() and path.stat().st_size <= INDEX_BYTES:
            data = path.read_bytes()
    except OSError:
        pass
    for size in (20, 32):                                    # bytes of a checksum: SHA-1, or SHA-256
        try:
            return {p for n in _names(data, size) for p in PRIVATE if n == p.encode() or p.endswith("/") and n.startswith(p.encode())}
        except (IndexError, ValueError, struct.error):
            continue
    ui.warn(f"{path} can not be read, so nobody knows whether git holds a private place")
    return set()


def _names(data, size):
    mark, version, count = struct.unpack(">4sLL", data[:12])
    if mark != b"DIRC" or version not in (2, 3, 4):
        raise ValueError("no index")
    at, name = 12, b""
    for _ in range(count):
        begin, (flags,) = at, struct.unpack_from(">H", data, at + 40 + size)
        at += 42 + size + (2 if flags & 0x4000 else 0)
        if version == 4:
            byte = data[at]
            cut, at = byte & 127, at + 1
            while byte & 128:
                byte = data[at]
                cut, at = (cut + 1 << 7) + (byte & 127), at + 1
                if cut > NAME_BYTES:             # or it grows with every byte that says "more"
                    break
            if cut > len(name):
                raise ValueError("no index")
        end = data.index(b"\0", at)
        name = (name[:len(name) - cut] if version == 4 else b"") + data[at:min(end, at + NAME_BYTES + 1)]
        if len(name) > NAME_BYTES:
            raise ValueError("no index")
        if flags & 0xFFF != min(len(name), 0xFFF):
            raise ValueError("no index")
        at = end + 1 if version == 4 else begin + (end - begin + 8) // 8 * 8
        if name:                                         # none: it takes the place of an entry of the shared index, where the name stands
            yield name


def git_tells(root):
    """One sentence for each way in which the operator's own git gives a private place away. Read from
    git's files: this program never runs git (D-016)."""
    git, out = Path(root) / ".git", []
    if not git.is_dir():
        return out
    found = {p for f in (git / "index", *sorted(git.glob("sharedindex.*"))) for p in _held(f)}
    if held := [p for p in PRIVATE if p in found]:
        out.append(f"git holds {', '.join(held)}: exact private places, or a key. Take it out with  git rm -r --cached {' '.join(p.rstrip('/') for p in held)}  "
                   f"and commit. The older commits keep it, so this repository must never leave this computer.")
    try:
        lines = {x.strip().strip("/") for x in plain_bytes(Path(root) / ".gitignore", MAX_SETTINGS).decode("utf-8").splitlines()}
    except (OSError, ValueError):
        lines = set()
    if "data" not in lines and (new := [p for p in PRIVATE if p.strip("/") not in lines]):
        out.append(f".gitignore does not name {', '.join(new)}: write {'it' if len(new) == 1 else 'each on a line of its own'} there, or the next "
                   f"`git add -A` takes exact private places or a key into a commit.")
    return out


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
# streamer = "Mara"       # whose streams these are; the title above is the name of the page
# streamer_page = "https://example.org/mara"   # their own page: the name on the first page leads to it
# made_by = "Sam"         # a fan-made site: "Unofficial, made by a fan. Should something go away? Tell Sam."
# preview = "https://example.org/extra/preview.jpg"   # the picture a shared link shows
# address = "https://example.org/archive/"   # of the site itself: then it has a feed of new streams
# first_page = "globe"    # who opens the site gets the globe with the countries, not the streams
# keep_removed = true     # a stream deleted on YouTube leaves the site; true keeps it
# place_delay_days = 14   # routes and places appear this many days after the stream (0 = at once)
# hide_nights = true      # the map leaves out where the nights were spent. Keep it: see MANUAL
#                         # "Nights and private places" for what false gives away
# hold_minutes = true     # what a new stream says about hotels is found only after hold_days
# hold_days = 14          # never less than place_delay_days, so countries may show at once and beds not
# hold_returns = true     # in a town you come back to, and where no town is known, it is never found
# hold_words = ["gasthof", "zimmer"]  # more words like "hotel", for another language
# never_random = ["stalker", "break in"]  # replaces the built-in words, see MANUAL "Chosen moments"
# not_said_most = ["alex"]  # words that "Said most" on the Words page leaves out, a first name for example
# try = ["ferry", "your mom", "goat|ferry"]  # your own examples on the Words page: a word, words in a row, one or the other
# [site.colors]           # replace any page colour, in both themes; or in one, under
# accent = "#4ea1ff"      # [site.colors.dark] / [site.colors.light] - see MANUAL
# [site.made_with]        # "Made with NAME" at the bottom of every page, with the sign of each place that has its code
# name = "a program"
# github = "https://github.com/example/program"      # and zabagit = "https://..."
# [[site.links]]          # a link of your own at the bottom of every page; as many as you like
# title = "My guide"
# href = "extra/guide/index.html"   # a path inside the site, or an https:// address
# picture = "extra/guide/card.jpg"  # with a picture (16:9) it is a card on the first page instead
# text = "all about the bike"       # the line below the picture

[features]              # page gates -> meta.json (default-on; set false to hide)
# count_failed = false  # a trip's page then shows no number of failed challenges
# guide = false         # no "About" for towns and countries out of the travel guide, and no photo of them is fetched
# send = true           # visitors send ideas and changes; first see "The team and what people send" in the manual
# feedback = true       # a button "Feedback" on every page, for everybody; first see "Feedback" in the manual
# ideas = true          # the page "Ideas": what the site can do, what could be next, and what the streamer picks of it

[ytdlp]
extra_args = []         # PO-token / rate workarounds, passed through verbatim
# cookies = "cookies.txt"  # Netscape-format export (throwaway account, private-window
#                          # export, chmod 600, NEVER commit - see MANUAL "Rate limits")
sleep_min = 0.5         # random inter-call sleep window (use 0.2/0.8 with cookies)
sleep_max = 2.0
halt_after_consecutive_rate_limits = 3
retry_none_days = 14    # 'none' rows younger than this auto-retry (caption lag)
error_attempts = 5      # consecutive failures before 'unavailable'

# [recordings]          # `fetch` also asks the public lists of these for streams that YouTube does not have yet
# twitch = "mara"       # the name of the channel as it stands in its address
# kick = "mara"

# [live]                # the pages say when the channel is live now; first see "Live now" in the manual
# twitch = "mara"       # the name of the channel as it stands in its address
# kick = "mara"
# youtube = "mara"      # the name behind the @, of the channel that is live

[listen]                # words for streams without captions
# keep_sound_gb = 5     # the sound stays until its words are checked on the desk, at most so much of it;
#                       # 0 deletes it at once
"""

# [site]/[features] are open-ended (branding / page gates) - not key-checked.
# [site]: what the pages read, and what only the programs do. A key that is on neither list is not published: it
# may be one of the second list, written wrong.
SITE_SHOWN = {"title", "footer", "made_by", "made_with", "streamer", "streamer_page"}
SITE_PRIVATE = {"address", "colors", "first_page", "found_trips", "hide_nights", "hold_days", "hold_minutes", "hold_returns", "hold_words", "keep_removed", "links", "never_random", "not_said_most", "place_delay_days", "preview", "try"}
CHANNEL = re.compile(r"[a-z0-9_-][a-z0-9._-]{0,39}")
KNOWN_KEYS = {
    "site": SITE_SHOWN | SITE_PRIVATE,
    "channel": {"urls", "sub_lang", "title_date"},
    "parse": {"collapse_gap", "censor_token", "stopwords"},
    "export": {"gzip", "ctx_pad"},
    "clips": {"max_height", "on_page"},
    "translate": {"model", "url", "into"},
    "listen": {"keep_sound_gb"},
    "live": {"twitch", "kick", "youtube"},
    "recordings": {"twitch", "kick"},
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
    live: dict = field(default_factory=dict)  # {"twitch": name, "kick": name, "youtube": name}, in the order of the file (D-218)
    recordings: dict = field(default_factory=dict)  # the same: whose lists of recordings `fetch` asks for (D-229)
    site: dict = field(default_factory=dict)
    features: dict = field(default_factory=dict)
    extra_args: list = field(default_factory=list)
    cookies: Path | None = None  # [ytdlp]; resolved against the archive root
    sleep_min: float = 0.5
    sleep_max: float = 2.0
    halt_after_consecutive_rate_limits: int = 3
    retry_none_days: int = 14
    error_attempts: int = 5


MAX_SETTINGS = 1 << 20                # bytes of a file with settings
MAX_OWN = 256 << 20                   # bytes of a file that the database names; the captions of a long stream have about 15 MB


def plain_bytes(path, most):
    """What stands in a file that anybody may have made: no device, no pipe, nothing endless, or a ValueError."""
    if not stat.S_ISREG(os.stat(path).st_mode):         # before it is opened: a pipe waits for somebody who writes
        raise ValueError("it is no file")
    with open(path, "rb") as f:
        raw = f.read(most + 1)                          # what /proc shows says that it has no length
    if len(raw) > most:
        raise ValueError(f"it is larger than {most >> 20} MB")
    return raw


def read_settings(path):
    """The settings in a TOML file, or an OSError or a ValueError. Some are read before anybody said whose archive it is (D-199)."""
    try:
        return tomllib.loads(plain_bytes(path, MAX_SETTINGS).decode("utf-8"))
    except RecursionError as e:
        raise ValueError("it is nested without an end") from e
def _channels(path, section, said):
    """The channels in `[live]` or `[recordings]`: names as they stand in their addresses."""
    for key in KNOWN_KEYS[section] & set(said):
        if not isinstance(said[key], str) or not CHANNEL.fullmatch(said[key].lower().removeprefix("@")):
            raise SystemExit(f"{path}: {section}.{key} = {said[key]!r}: the name of the channel as it stands in its address, without the rest of it")
    return {k: v.lower().removeprefix("@") for k, v in said.items() if k in KNOWN_KEYS[section]}


def load_config(path):
    """Parse vodlore.toml into a Config. Unknown keys/sections warn, never fail."""
    path = Path(path)
    try:
        raw = read_settings(path)
    except FileNotFoundError:
        raise SystemExit(f"{path}: not found - not an archive? run `vodlore init .` "
                         f"(or point at one with -C DIR)")
    except tomllib.TOMLDecodeError as e:
        raise SystemExit(f"{path}: invalid TOML - {e}")
    except (OSError, ValueError) as e:
        raise SystemExit(f"{path}: can not be read - {e}")

    for section, keys in raw.items():
        if section not in KNOWN_KEYS and section != "features":
            hint = difflib.get_close_matches(section, [*KNOWN_KEYS, "features"], 1)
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
    cfg.live, cfg.recordings = (_channels(path, s, raw.get(s, {})) for s in ("live", "recordings"))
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


# --- who may read what is written (D-171) ---

_usual = []                      # the umask this program was started with, while `private` holds


@contextlib.contextmanager
def private():
    """Every file and folder made from now on is for this user alone: the database, the helpers' files
    and the log of the desk hold the places that the site must not show."""
    before = os.umask(0o077)
    _usual.append(before)
    try:
        yield
    finally:
        _usual.pop()
        os.umask(before)


@contextlib.contextmanager
def public():
    """For the site, and for a file that the operator asked for by its name: as other programs make them."""
    if not _usual:
        yield
        return
    os.umask(_usual[-1])
    try:
        yield
    finally:
        os.umask(0o077)


def usual_umask():
    """For a program that is started from here; -1: as it is."""
    return _usual[-1] if _usual else -1


def show(path):
    """A file that was made in private goes on the site: the same rights as one made there."""
    if _usual:
        os.chmod(path, 0o666 & ~_usual[-1])


class Lock:
    """Per-archive lock for the commands that write. The system holds it (`flock`) and lets go when the program
    ends, however it ends; the file stays and is empty while nobody has it. The pid in it is for the message, and
    for a program from before, which had the file alone and no `flock`: ours has a plus sign, which that one reads
    as the same number."""

    def __init__(self, root, name=LOCK_NAME):
        self.path = Path(root) / name
        self.fd = None

    def __enter__(self):
        while True:
            fd = os.open(self.path, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                if not self._is_there(fd):       # somebody removed the file meanwhile, and the next one makes a new one
                    os.close(fd)
                    continue
                said = os.pread(fd, 40, 0).decode("ascii", "replace").strip()
                if said.isdecimal() and int(said) != os.getpid() and _pid_alive(int(said)):
                    raise BlockingIOError
            except BlockingIOError:
                pid = self.holder()
                os.close(fd)
                raise SystemExit(f"{self.path}: held by {f'running pid {pid}' if pid else 'another program'} (another vodlore command, e.g. a cron `update`?) - wait for it") from None
            os.ftruncate(fd, 0)
            os.pwrite(fd, f"+{os.getpid()}".encode(), 0)
            self.fd = fd
            return self

    def __exit__(self, *exc):
        if self.fd is not None:
            os.ftruncate(self.fd, 0)
            os.close(self.fd)
            self.fd = None

    def _is_there(self, fd):
        try:
            return os.path.samestat(os.fstat(fd), os.stat(self.path, follow_symlinks=False))
        except FileNotFoundError:
            return False

    def holder(self):
        """The pid that the file names, None when it names none."""
        try:
            return int(self.path.read_text().strip())
        except (OSError, ValueError):
            return None

    def busy(self):
        """Whether somebody has it now. Asks and lets go again."""
        try:
            with self:
                return False
        except SystemExit:
            return True


def _pid_alive(pid):
    try:
        os.kill(pid, 0)
    except (ProcessLookupError, OverflowError):
        return False
    except PermissionError:
        return True  # exists, owned by someone else
    return True


def own_file(root, name):
    """The path of a file that the database names, an OSError when the name itself leads out of the archive. A link in
    `data/` may: that is for an operator with a second disk, and the question about somebody else's archive names it (D-199)."""
    path = PurePath(name)
    if path.is_absolute() or ".." in path.parts or "\0" in str(path):
        raise PermissionError(errno.EPERM, "it lies outside of the archive")
    path = Path(root) / path
    with contextlib.suppress(FileNotFoundError):         # whoever opens it says that
        st = os.stat(path)
        if not stat.S_ISREG(st.st_mode) or st.st_size > MAX_OWN:
            raise OSError(errno.EINVAL, "it is no file" if not stat.S_ISREG(st.st_mode) else f"it is larger than {MAX_OWN >> 20} MB")
    return path


def video_file(root, name):
    """Where the file of a video lies: a `local_path` counts from the archive, unless it is absolute (D-040). The
    question about somebody else's archive and whoever cuts a clip ask here, so they mean the same file."""
    return Path(root) / name


def init_archive(directory=".", force=False, fts=True):
    """Create a new archive: vodlore.toml + archive.db + data dirs + .gitignore.

    Refuses a non-empty directory without force; NEVER overwrites an existing
    archive (vodlore.toml / archive.db present = hard stop even with force).
    Never runs git - the .gitignore is a convenience for the admin's own repo.
    """
    from . import db, trust  # local import: db pulls sqlite3, keep archive.py light

    root = Path(directory).resolve()
    with public():                       # a web server on this computer goes through it to site/
        root.mkdir(parents=True, exist_ok=True)
    for name in (CONFIG_NAME, "archive.db"):
        if os.path.lexists(root / name):         # a link that leads to nothing is there, too: what is written would lie where it points
            raise SystemExit(f"{root} is already an archive ({name} exists) - "
                             f"init never overwrites; use a fresh directory")
    empty = not any(root.iterdir())
    if not empty and not force:
        raise SystemExit(f"{root} is not empty - pick an empty directory or "
                         f"re-run with --force to init here anyway")

    with open(root / CONFIG_NAME, "x", encoding="utf-8") as f:         # "x": never through a link, never over a file
        f.write(CONFIG_TEMPLATE)
    for d in DATA_DIRS:
        (root / d).mkdir(parents=True, exist_ok=True)
    gi = root / ".gitignore"
    if not os.path.lexists(gi):  # never clobber the admin's own ignore rules
        with open(gi, "x", encoding="utf-8") as f:
            f.write(GITIGNORE)

    open(root / "archive.db", "xb").close()                            # an empty file is a new database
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
    if empty:                            # with --force there are files here, and maybe not ones of this person
        trust.remember(root)

    print(f"initialized archive in {root}")
    print("  vodlore.toml   your settings. `vodlore setup` asks for them on a page in the browser;")
    print("                 or edit [channel] urls by hand, then run: vodlore discover")
    print(f"  archive.db     schema v{db.SCHEMA_VERSION}, FTS "
          + ("enabled" if fts_on else "disabled"))
    if not empty:
        print("There were files here before, so the first command that writes asks whose archive this is.")
    return root
