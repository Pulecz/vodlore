"""Subtitles corrected by hand (D-124, DESIGN section 24): `data/fixes/<youtube id>.toml`.

    [[fix]]
    at = "1:12:43.2"       # when the first wrong word is said
    was = "cove lens"      # what the captions have there
    now = "Koblenz"        # what was said; "" for words that nobody said

The caption file keeps every byte it has (D-001). The indexer reads it, then puts these over
it, before anything is taken out or held back: a corrected "hotel" is a hotel. When the
captions change so that `was` does not stand near `at` any more, that fix is not applied; it
is named by `index`, `status` and the admin's desk, and stays in its file.
"""

import difflib, hashlib, json, re
from collections import Counter, namedtuple
from pathlib import Path

from . import diary
from .diary import Broken
from .tokenizer import keys, tokenize

DIR = "data/fixes"
KNOWN = {"fix": {"at", "was", "now"}}
AT = re.compile(r"(?:(\d+):)?(\d{1,2}):(\d\d(?:\.\d{1,3})?)")
NEAR_S = 2.0                     # `was` is looked for this near to `at`
MAX_TEXT = 400                   # letters of one correction
GAP_S, LINE_WORDS, LINE_LETTERS = 1.2, 10, 84        # where a line ends, as in subs.group_cues
EVERYWHERE = 200                 # streams that one press may correct

Fix = namedtuple("Fix", "at was now")
Word = namedtuple("Word", "entry t text")            # `entry`: its place in the caption stream


def path_of(root, yid):
    if not diary.YID_RE.fullmatch(yid):
        raise Broken(f"{yid!r} is not a youtube id")
    return Path(root) / DIR / f"{yid}.toml"


def clock(t):
    """4363.2 -> '1:12:43.2'"""
    ms = round(t * 1000)
    text = f"{ms // 3600000}:{ms // 60000 % 60:02d}:{ms // 1000 % 60:02d}.{ms % 1000:03d}"
    return text.rstrip("0").rstrip(".") if ms % 1000 else text[:-4]


def parse(text):
    """[Fix] of a file's text, in the order of the stream; raises Broken."""
    return sorted(entries(text))


def entries(text):
    """{Fix: its block as the file has it}; the same place twice: the later one counts."""
    out = {}
    for _, i, b in diary.sections(text, KNOWN):
        f = one(b, i)
        out[f.at, f.was] = f, b
    return dict(out.values())


def one(b, i=1):
    m = AT.fullmatch(b["at"]) if isinstance(b.get("at"), str) else None
    if not m:
        raise Broken(f'fix {i}: at looks like "1:12:43", got {b.get("at")!r}')
    for k in ("was", "now"):
        if not isinstance(b.get(k), str) or len(b[k]) > MAX_TEXT:
            raise Broken(f"fix {i}: {k} must be text in quotes, at most {MAX_TEXT} letters")
    if not b["was"].split():
        raise Broken(f"fix {i}: was is empty; it holds the words that stand there")
    at = round(int(m[1] or 0) * 3600 + int(m[2]) * 60 + float(m[3]), 3)
    return Fix(at, " ".join(b["was"].split()), " ".join(b["now"].split()))


def read(root, yid):
    """[Fix] of one stream, [] without a file; raises Broken."""
    try:
        return parse(path_of(root, yid).read_text(encoding="utf-8"))
    except FileNotFoundError:
        return []
    except UnicodeDecodeError as e:
        raise Broken(f"not a text file - {e}")


def entry(f):
    return {"at": clock(f.at), "was": f.was, "now": f.now}


# --- putting them over the captions --------------------------------------------------------

def split(words):
    """[(seconds, raw)] -> [Word], one for each word; raw may be a whole line of an SRT."""
    return [Word(i, t, w) for i, (t, raw) in enumerate(words) for w in raw.split()]


def find(pieces, fixes):
    """({Fix: (first, last + 1) among `pieces`}, [the fixes that do not fit]). Two fixes never
    share a word; the first one keeps it."""
    where, lost, taken = {}, [], set()
    texts = [p.text for p in pieces]
    for f in fixes:
        want = f.was.split()
        spots = [(abs(pieces[i].t - f.at), i) for i in _starts(texts, want[0])
                 if abs(pieces[i].t - f.at) <= NEAR_S and texts[i:i + len(want)] == want
                 and taken.isdisjoint(range(i, i + len(want)))]
        if not spots:
            lost.append(f)
            continue
        i = min(spots)[1]
        where[f] = (i, i + len(want))
        taken.update(range(*where[f]))
    return where, lost


def _starts(texts, word):
    i = -1
    while True:
        try:
            i = texts.index(word, i + 1)
        except ValueError:
            return
        yield i


def apply(words, fixes):
    """(words as they were said, [fixes that do not fit]); `words` = [(seconds, raw)]."""
    if not fixes:
        return words, []
    pieces = split(words)
    where, lost = find(pieces, fixes)
    if not where:
        return words, lost
    count = Counter(p.entry for p in pieces)
    whole = {i for i, n in count.items() if n > 1}        # a line of an SRT: one time for all of it
    out, at = [], 0
    for (a, b), f in sorted((span, f) for f, span in where.items()):
        out += pieces[at:a]
        out += _said(pieces[a:b], f.now.split(), pieces[b].t if b < len(pieces) else None, whole)
        at = b
    out += pieces[at:]
    left = []                                    # words of one entry stand together again
    for n, p in enumerate(out):
        if n and out[n - 1][:2] == p[:2]:
            left[-1][1].append(p.text)
        else:
            left.append((p.t, [p.text]))
    return [(t, " ".join(texts)) for t, texts in left], lost


def _said(old, new, after, whole):
    """The new words at the times of the old ones; several for one old word share its time out."""
    groups = {}
    for j, w in enumerate(new):
        groups.setdefault(j * len(old) // len(new), []).append(w)
    out = []
    for k, group in groups.items():
        p = old[k]
        then = old[k + 1].t if k + 1 < len(old) else after
        step = min(0.4, max(0.0, (p.t + 0.4 if then is None else then) - p.t) / len(group))
        out += [Word(p.entry, p.t if p.entry in whole else round(p.t + n * step, 3), w) for n, w in enumerate(group)]
    return out


# --- lines, for a person to read and correct ------------------------------------------------

def lines(words, fixes):
    """[{"t", "from", "to", "was", "now"}]: the stream in lines as somebody reads them, `from`
    and `to` counting its words. `now` stands only where a fix changed the line. A fix is never
    split between two lines."""
    pieces = split(words)
    where, _ = find(pieces, fixes)
    inside = {i for a, b in where.values() for i in range(a + 1, b)}
    cuts, count, letters = [0], 0, 0
    for i, p in enumerate(pieces):
        if i and i not in inside and (p.t - pieces[i - 1].t > GAP_S or count >= LINE_WORDS or letters >= LINE_LETTERS):
            cuts.append(i)
            count = letters = 0
        count, letters = count + 1, letters + len(p.text) + 1
    begins = {a: (b, f) for f, (a, b) in where.items()}
    out = []
    for a, b in zip(cuts, [*cuts[1:], len(pieces)]):
        if a == b:
            continue
        line = {"t": round(pieces[a].t, 3), "from": a, "to": b, "was": " ".join(p.text for p in pieces[a:b])}
        now, i = [], a
        while i < b:
            if i in begins:
                i, f = begins[i]
                now += f.now.split()
            else:
                now.append(pieces[i].text)
                i += 1
        if (now := " ".join(now)) != line["was"]:
            line["now"] = now
        out.append(line)
    return out


def shown(pieces, fixes, t, text):
    """(first, last + 1, [words before], [words after]) for `text` as the site shows it around `t`,
    or None. The range counts `pieces` and never ends inside a fix: the words that the fix has
    outside of `text` are the ones before and after."""
    where, _ = find(pieces, fixes)
    begins, now, i = {a: (b, f) for f, (a, b) in where.items()}, [], 0
    while i < len(pieces):
        b, words = (begins[i][0], begins[i][1].now.split()) if i in begins else (i + 1, [pieces[i].text])
        now += [(w, pieces[i].t, i, b) for w in words]
        i = b
    want, texts, best = text.split(), [n[0] for n in now], None
    for k in _starts(texts, want[0]):
        if texts[k:k + len(want)] == want:
            first, last = now[k][1], now[k + len(want) - 1][1]
            away = max(first - t, t - last, 0)
            if away <= NEAR_S and (best is None or away < best[0]):
                best = away, k, k + len(want)
    if best is None:
        return None
    _, k, m = best
    lead = [n[0] for n in now[:k] if n[2] == now[k][2]]
    tail = [n[0] for n in now[m:] if n[2] == now[m - 1][2]]
    return now[k][2], now[m - 1][3], lead, tail


def of_line(pieces, a, b, text):
    """The fixes that turn the words a..b into `text`, each as short as it can be. A word that
    is only added goes with the word before it, because `was` can not be empty."""
    old, new = [p.text for p in pieces[a:b]], text.split()
    spans = []
    for op, i, i2, j, j2 in difflib.SequenceMatcher(None, old, new, autojunk=False).get_opcodes():
        if op == "equal":
            continue
        if i == i2:
            i, j, i2, j2 = (i - 1, j - 1, i2, j2) if i else (i, j, i2 + 1, j2 + 1)
        if spans and i <= spans[-1][1]:
            i, j = spans[-1][0], spans[-1][2]
            spans.pop()
        spans.append((i, i2, j, j2))
    return [Fix(round(pieces[a + i].t, 3), " ".join(old[i:i2]), " ".join(new[j:j2])) for i, i2, j, j2 in spans]


def everywhere(pieces, was, now, fixes):
    """The fixes that make `was` into `now` wherever it stands, however it is written there.
    A place that somebody has corrected already keeps that. Signs around the words stay."""
    want = tokenize(was)
    taken = {i for a, b in find(pieces, fixes)[0].values() for i in range(a, b)}
    flat = [(i, tok) for i, p in enumerate(pieces) for tok in keys(p.text)]
    toks, out, free = [tok for _, tok in flat], [], 0
    for k in _starts(toks, want[0]) if want else ():
        if k < free or toks[k:k + len(want)] != want:
            continue
        a, b = flat[k][0], flat[k + len(want) - 1][0] + 1
        whole = (k == 0 or flat[k - 1][0] != a) and (k + len(want) == len(flat) or flat[k + len(want)][0] != b - 1)
        if not whole or not taken.isdisjoint(range(a, b)):
            continue                                  # half of a word like "cove-lens-ish"
        free = k + len(want)
        text = " ".join(p.text for p in pieces[a:b])
        before = re.match(r"^[^\w'\[]*", pieces[a].text)[0]
        after = re.search(r"[^\w'\]]*$", pieces[b - 1].text)[0]
        new = f"{before}{now}{after}" if now else ""
        if new != text:
            out.append(Fix(round(pieces[a].t, 3), text, new))
    return out


# --- what the index carries ----------------------------------------------------------------

def sync(conn, root, warn):
    """{video id: (sha1 of its file, [Fix])} of every stream with a file, and mark those for the
    index whose file is not the one the index carries (`videos.fixes`). A broken file changes
    nothing: what the index read before stands for it."""
    folder, found = Path(root) / DIR, {}
    carried = {vid: json.loads(was) for vid, was in conn.execute("SELECT id, fixes FROM videos WHERE fixes IS NOT NULL")}
    ids = dict(conn.execute("SELECT youtube_id, id FROM videos"))
    for p in sorted(folder.glob("*.toml")) if folder.is_dir() else ():
        if p.stem not in ids:
            warn(f"{DIR}/{p.name}: no such stream in the archive; it waits until there is one")
            continue
        try:
            found[ids[p.stem]] = (hashlib.sha1(p.read_bytes()).hexdigest(), read(root, p.stem))
        except (Broken, OSError) as e:
            warn(f"{DIR}/{p.name}: {e} - file SKIPPED, what it corrected before stays")
            if was := carried.get(ids[p.stem]):
                found[ids[p.stem]] = (was["sha"], [Fix(*f) for f in was["fixes"]])
    changed = {vid for vid in {*found, *carried}
               if found.get(vid, (None,))[0] != carried.get(vid, {"sha": None})["sha"]}
    with conn:
        conn.executemany("UPDATE videos SET index_dirty=1 WHERE id=?", ((vid,) for vid in changed))
    return found


def record(sha, fixes, lost):
    """What `videos.fixes` says after the index put them over the captions."""
    return json.dumps({"sha": sha, "fixes": fixes, "lost": lost}, ensure_ascii=False, separators=(",", ":"))


def lost(conn):
    """[(youtube id, title, date, Fix)] of the fixes that did not fit when they were read."""
    return [(yid, title, date, Fix(*f)) for yid, title, date, was in conn.execute(
        "SELECT youtube_id, COALESCE(title_override, title), COALESCE(date_override, stream_date), fixes "
        "FROM videos WHERE fixes IS NOT NULL ORDER BY 3, 1") for f in json.loads(was)["lost"]]
