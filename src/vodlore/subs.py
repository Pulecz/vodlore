"""Subtitle parsing + tokenization primitives, copied verbatim from wayword.

Semantics here are PINNED by tests (see CLAUDE.md footguns): json3 rolling-dup dedupe,
vtt hold-cue/carryover rules, censor-token normalization BEFORE unescape/split, ASR
repeat-collapse, srt > json3 > vtt precedence. Do not "clean up" without re-reading
the footgun list - page/CLI count parity and slug determinism depend on this file.
"""

import functools, html, json, os, re, stat, sys
from pathlib import Path

from . import db

WORD_RE = re.compile(r"[0-9a-z']+")
# YouTube auto-caption profanity bleep "[ __ ]" - brackets around underscores; the
# fill is often literal &nbsp; entities (pre-html.unescape) or U+00A0. Normalized to a
# single token so it's searchable instead of shredding into stray "[ __ ]" in context.
# [^\S\n] = whitespace but not newline (matches \xa0); never matches [Music]/[Applause].
CENSOR_RE = re.compile(r"\[(?:&nbsp;|[^\S\n])*_+(?:&nbsp;|[^\S\n])*\]")
CENSOR_TOKEN = "[censored]"  # default; config censor_token overrides
# Language tag before the extension: .en / .en-orig / .de-DE-orig / .yue; group 1 = tag
SUB_SUFFIX = re.compile(r"\.([A-Za-z]{2,3}(?:-[A-Za-z0-9]+)*)$")
VTT_TS = re.compile(r"<(\d{2}):(\d{2}):(\d{2})\.(\d{3})>")  # inline word-timing tag
VTT_TAG = re.compile(r"</?c[^<>]*>")  # <c>, <c.colorE5E5E5>, </c>
SRT_TS = re.compile(r"(\d{2}):(\d{2}):(\d{2})[,.](\d{3})\s*-->"
                    r"(?:\s*(\d{2}):(\d{2}):(\d{2})[,.](\d{3}))?")  # SRT cue timing line
YT_ID = re.compile(r"\[([A-Za-z0-9_-]{11})\](?=\.[^.]+(?:\.[^.]+)?$|$)")  # ...[id].en.vtt


MAX_BYTES = 64 * 1024 * 1024         # of one caption file; a stream of a whole day has 10 MB
LATEST = 10 ** 6                     # seconds; no stream is so long


class BadSubs(ValueError):
    """A caption file that nobody can read, and why."""


def readable(read):
    """For a function whose first argument is the path of a caption file: whatever is wrong with the
    file is a BadSubs, so that one file ends no run over all of them. A missing one stays an OSError."""
    @functools.wraps(read)
    def safe(path, *args, **more):
        st = os.stat(path)
        if not stat.S_ISREG(st.st_mode):
            raise BadSubs("is no file")
        if st.st_size > MAX_BYTES:
            raise BadSubs(f"is larger than {MAX_BYTES >> 20} MB")
        try:
            return read(path, *args, **more)
        except BadSubs:
            raise
        except (ValueError, TypeError, AttributeError, LookupError, ArithmeticError, RecursionError) as e:
            raise BadSubs(f"is broken ({type(e).__name__})") from e
    return safe


def parse_json3(path, censor=CENSOR_TOKEN):
    """[(start_seconds, raw_token), ...] from a YouTube json3 track.
    Auto-captions emit each word as a seg (tOffsetMs inside a rolling event), which
    repeats words across consecutive events; dedupe on (rounded start, text)."""
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    words, seen = [], set()
    for ev in data.get("events", []):
        segs = ev.get("segs")
        if not segs:
            continue
        t0 = ev.get("tStartMs", 0)
        for seg in segs:
            txt = CENSOR_RE.sub(censor, seg.get("utf8", ""))  # bleep -> single token
            if not txt.strip():
                continue
            start = (t0 + seg.get("tOffsetMs", 0)) / 1000.0
            key = (round(start, 2), txt)
            if key in seen:
                continue
            seen.add(key)
            words.append((start, txt))
    words.sort(key=lambda w: w[0])
    return words


def _vtt_secs(m):
    return int(m[1]) * 3600 + int(m[2]) * 60 + int(m[3]) + int(m[4]) / 1000.0


def parse_vtt(path, censor=CENSOR_TOKEN):
    """[(start_seconds, raw_token), ...] from a YouTube auto-generated .vtt track.
    Same word-level timing as json3, different container: rolling cues carry the
    previous line as context plus a new line whose words bear inline <hh:mm:ss.mmm>
    onsets. We read only the last payload line of each cue (the fresh one), time
    its lead word at the cue start and each later word at its inline tag, and skip
    'hold' cues that just re-show the prior line. Dedupe like parse_json3."""
    words, seen = [], set()
    prev_plain = None
    # Split on truly-blank lines only. NOT \n\s*\n: \s eats the single-space carryover
    # lines yt-dlp puts inside a cue, which would split one cue into pieces.
    text = Path(path).read_text(encoding="utf-8").replace("\r\n", "\n")
    text = CENSOR_RE.sub(censor, text)  # bleep -> single token, before html.unescape/.split shreds it
    for block in re.split(r"\n\n+", text):
        lines = [ln for ln in block.splitlines() if ln.strip()]
        ts = next((ln for ln in lines if "-->" in ln), None)
        m0 = re.match(r"(\d{2}):(\d{2}):(\d{2})\.(\d{3})", ts) if ts else None
        if not m0:
            continue
        cue_start = _vtt_secs(m0)
        payload = [ln for ln in lines if "-->" not in ln and not ln.strip().isdigit()]
        if not payload:
            continue
        active = payload[-1]  # the freshly-revealed line; earlier lines are carryover
        plain = html.unescape(VTT_TAG.sub("", VTT_TS.sub("", active))).strip()
        if not plain or plain == prev_plain:  # blank or a hold cue re-showing prior line
            prev_plain = plain or prev_plain
            continue
        prev_plain = plain
        # Split the active line on inline timing tags: lead chunk @ cue_start, then each
        # tagged chunk @ its onset.
        pos, t = 0, cue_start
        for m in VTT_TS.finditer(active):
            chunk = active[pos : m.start()]
            for w in chunk.split():
                w = html.unescape(VTT_TAG.sub("", w))
                if w.strip():
                    words.append((t, w))
            t = _vtt_secs(m)
            pos = m.end()
        for w in active[pos:].split():  # trailing chunk after the last tag
            w = html.unescape(VTT_TAG.sub("", w))
            if w.strip():
                words.append((t, w))
    out = []
    for start, txt in words:
        key = (round(start, 2), txt)
        if key in seen:
            continue
        seen.add(key)
        out.append((start, txt))
    out.sort(key=lambda w: w[0])
    return out


def parse_srt(path, censor=CENSOR_TOKEN):
    """[(cue_start_seconds, text), ...] from an SRT (e.g. a hand-edited `subs` export).
    One entry per cue; WORD_RE tokenizes the joined text downstream just like a
    clean vtt cue. Censor markers normalized for consistency with the other parsers."""
    return [(start, text) for start, _, text in srt_cues(path, censor)]


@readable
def srt_cues(path, censor=CENSOR_TOKEN):
    """[(start, end, text), ...] of an SRT in order; a cue without an end gets its start."""
    words = []
    text = Path(path).read_text(encoding="utf-8").replace("\r\n", "\n")
    for block in re.split(r"\n\n+", text):
        lines = [ln for ln in block.splitlines() if ln.strip()]
        ts = next((ln for ln in lines if "-->" in ln), None)
        m = SRT_TS.match(ts) if ts else None
        if not m:
            continue
        start, end = (int(m[i]) * 3600 + int(m[i + 1]) * 60 + int(m[i + 2]) + int(m[i + 3]) / 1000.0
                      if m[i] else None for i in (1, 5))
        payload = " ".join(lines[lines.index(ts) + 1:]).strip()  # text after the timing line
        if payload:
            words.append((start, start if end is None else end, CENSOR_RE.sub(censor, payload)))
    words.sort(key=lambda w: w[0])
    return words


def collapse_repeats(words, gap):
    """Drop a word that directly follows itself < gap seconds later.
    Kills YouTube ASR stutter-doubles (one line emits 'bear<ts>bear.') + lead-chunk
    carryover, which the raw (rounded-start, text) dedup misses (text/case differs).
    With another word between, both were said: "the end of the road", "thank you
    thank you" (T-057). Genuine repeats spaced >= gap are kept; gap <= 0 disables.
    A multi-word entry is kept whole and stands between; one without a word does not."""
    if not gap or gap <= 0:
        return words
    from .tokenizer import keys  # late import: tokenizer is M2, this file is pinned
    out, last, at = [], None, 0.0
    for start, raw in words:
        toks = keys(raw)
        if len(toks) == 1:
            again = toks[0] == last and start - at < gap
            last, at = toks[0], start  # advance even on drop, so a 3rd within gap also drops
            if again:
                continue
        elif toks:
            last = None
        out.append((start, raw))
    return out


@readable
def parse_sub(path, collapse_gap=0.5, censor=CENSOR_TOKEN):
    """Dispatch on extension -> [(start_seconds, raw_token), ...]; collapse ASR repeats."""
    s = str(path)
    if s.endswith(".srt"):
        words = parse_srt(path, censor)
    elif s.endswith(".vtt"):
        words = parse_vtt(path, censor)
    else:
        words = parse_json3(path, censor)
    if not all(-LATEST < t < LATEST for t, _ in words):
        raise BadSubs("holds a time that no stream has")
    return collapse_repeats(words, collapse_gap)


# ---------- file discovery ---------------------------------------------------
def sub_stem(p):
    n = p.name[:-6] if p.name.endswith(".json3") else p.stem
    return SUB_SUFFIX.sub("", n)


SUB_RANK = {".srt": 0, ".json3": 1, ".vtt": 2}  # hand-edited srt is canonical


def sub_ext(p):
    """'.srt' / '.json3' / '.vtt' (lower case) or another suffix."""
    return Path(p).suffix.lower()


def track_tag(p):
    """Language tag of a caption file name: 'ko-orig' for '<id>.ko-orig.json3',
    None for '<id>.srt'."""
    name = Path(p).name
    m = SUB_SUFFIX.search(name[: name.rfind(".")])
    return m.group(1) if m else None


def base_lang(tag):
    """Base language of a caption tag or an info.json language: 'de-DE-orig' -> 'de',
    'en-US' -> 'en'; None stays None."""
    return tag.split("-", 1)[0].lower() if tag else None


def track_lang(path):
    """Language of the track a video is indexed from (D-066): the base of its file's
    tag ('ko-orig' -> 'ko'); None for an untagged file."""
    return base_lang(track_tag(path)) if path else None


def info_language(path):
    """The `language` field of a yt-dlp info.json (the original spoken language,
    e.g. 'en-US'), or None when the file or the field is missing or unreadable."""
    try:
        said = db.read_info(path).get("language")
    except (OSError, ValueError):
        return None
    return said if isinstance(said, str) else None


def pick_sub(paths, orig_lang=None, warn=None):
    """The caption file a video is indexed from (D-065), best first by:
    srt (a hand edit), the video's original language (info.json `language`), an
    `-orig` track, json3 before vtt, then the name - a total order, so every caller
    picks the same file. YouTube auto-dubbing adds an `-orig` track per dubbed audio
    language; without a known original language that tie is a guess, so `warn` gets
    the candidates (defect D2)."""
    paths = [Path(p) for p in paths if sub_ext(p) in SUB_RANK]
    if not paths:
        return None
    orig = base_lang(orig_lang)

    def rank(p):
        tag = track_tag(p) or ""
        return (sub_ext(p) != ".srt", orig is None or base_lang(tag) != orig,
                not tag.endswith("-orig"), SUB_RANK[sub_ext(p)], p.name)
    best = min(paths, key=rank)
    if warn and orig is None and sub_ext(best) != ".srt":
        langs = sorted({base_lang(track_tag(p)) for p in paths
                        if (track_tag(p) or "").endswith("-orig")} - {None})
        if len(langs) > 1:
            warn(f"several original-language tracks ({', '.join(langs)}) and no "
                 f"language in info.json - indexing {best.name}; drop the others "
                 f"from data/subs/ if that is wrong")
    return best


def collect_subs(d, allow_empty=False):
    """{stem: the file pick_sub chooses among that stem's caption files}."""
    groups = {}
    for f in sorted(Path(d).iterdir()):
        if sub_ext(f) in SUB_RANK:
            groups.setdefault(sub_stem(f), []).append(f)
    out = {stem: pick_sub(files) for stem, files in groups.items()}
    if not out and not allow_empty:
        sys.exit(f"no .json3, .vtt, or .srt files in {d}")
    return out


def natkey(s):
    return [int(t) if t.isdigit() else t for t in re.split(r"(\d+)", s)]


def fmt_ts(s):
    h, rem = divmod(s, 3600)
    m, sec = divmod(rem, 60)
    return f"{int(h):02d}:{int(m):02d}:{sec:06.3f}"


def _srt_ts(s):
    h, rem = divmod(max(0.0, s), 3600)
    m, sec = divmod(rem, 60)
    return f"{int(h):02d}:{int(m):02d}:{int(sec):02d},{int(round((sec % 1) * 1000)):03d}"


# ---------- sub export (sanitized SRT/VTT for editing) -----------------------
def group_cues(words, gap=1.2, max_words=10, max_chars=84):
    """Group a clean [(start, raw), ...] stream into readable cues [(start, end, text)]:
    break on a pause > gap or the word/char cap. `end` = next cue's start, capped so a long
    trailing pause doesn't make one giant cue."""
    cues, cur = [], []  # cur: [(start, word), ...]
    for s, raw in words:
        for w in raw.split():
            if cur and (s - cur[-1][0] > gap or len(cur) >= max_words
                        or sum(len(x) + 1 for _, x in cur) >= max_chars):
                cues.append(cur)
                cur = []
            cur.append((s, w))
    if cur:
        cues.append(cur)
    out = []
    for j, c in enumerate(cues):
        start = c[0][0]
        nxt = cues[j + 1][0][0] if j + 1 < len(cues) else c[-1][0] + 1.5
        end = max(start + 0.3, min(nxt, c[-1][0] + 4.0))
        out.append((start, end, " ".join(w for _, w in c)))
    return out


def write_srt(cues):
    return "\n".join(
        f"{i}\n{_srt_ts(s)} --> {_srt_ts(e)}\n{t}\n" for i, (s, e, t) in enumerate(cues, 1)
    )


def write_vtt(cues):
    return "WEBVTT\n\n" + "\n".join(f"{fmt_ts(s)} --> {fmt_ts(e)}\n{t}\n" for s, e, t in cues)


def cmd_subs(args):
    """Export sanitized, editable subs (one cleaned file per video) into a folder, reusing
    parse_sub (dedup + tag-strip + censor). Originals are never touched."""
    src = Path(args.input)
    if src.is_dir():
        items = sorted(collect_subs(src).items())
    elif src.is_file():
        items = [(sub_stem(src), src)]
    else:
        sys.exit(f"input {src} not found")
    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    ext = "srt" if args.format == "srt" else "vtt"
    n = 0
    for stem, path in items:
        cues = group_cues(parse_sub(path, args.collapse_gap, args.censor), gap=args.gap)
        text = write_srt(cues) if ext == "srt" else write_vtt(cues)
        (out_dir / f"{stem}.{ext}").write_text(text, encoding="utf-8")
        n += 1
    print(f"{n} sub(s) -> {out_dir}/ ({ext}); edit, then feed back into the archive",
          file=sys.stderr)
