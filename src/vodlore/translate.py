"""`vodlore translate` - caption tracks into other languages, by a local model (D-074, D-093).

A translated track is DERIVED text: `data/translated/<youtube id>.<lang>.srt`, never in
`data/subs/`, never in the word index. The `translations` table records what this command
wrote, so a file edited (or put there) by hand is recognized and left alone.

The model gets numbered lines and must return exactly the same numbers; a batch that does
not is asked again in halves, down to one line. More than 2% of the lines lost: no file.
"""

import datetime, hashlib, json, os, re, time, urllib.error, urllib.request
from pathlib import Path

from . import archive, tokens
from .subs import track_lang, write_srt
from .ui import console, escape, progress, trunc

DIR = "data/translated"
MAX_LOST = 0.02
BATCH = 30
PAUSE = 1.2          # a line ends at a pause, at a full stop, or when it is long
MAX_WORDS = {"en": 24}   # English is cut into whole sentences: other word orders need them
OTHER_WORDS = 12
MAX_CHARS = 160
TAG_ONLY = re.compile(r"^(\s*\[[^\]]*\]\s*)+$")
SENTENCE_END = re.compile(r"[.?!\u3002\uff1f\uff01]$")
NAMES = {"ar": "Arabic", "de": "German", "en": "English", "es": "Spanish", "fr": "French",
         "hi": "Hindi", "id": "Indonesian", "it": "Italian", "ja": "Japanese", "ko": "Korean",
         "pl": "Polish", "pt": "Portuguese", "ru": "Russian", "th": "Thai", "tr": "Turkish",
         "uk": "Ukrainian", "vi": "Vietnamese", "zh": "Chinese"}
SYSTEM = (
    "You translate captions of a live stream from {src} to {dst}. The captions were "
    "produced by speech recognition and contain errors: translate what was most "
    "plausibly said, in the casual tone of a streamer talking to chat. Words already "
    "in {dst} stay as they are. Input lines are numbered. Answer with exactly one line "
    "per input line, in the form NUMBER<TAB>translation, same numbers, same order, "
    "nothing else. Never merge, skip or explain a line.")

REPEATS = "token repeat limit reached"                  # ollama's words, sent as an HTTP 500


class ModelError(Exception):
    """The model server failed; the text says how. Never a translation."""


def lines(words, lang):
    """[(start, end, text)] to translate: the stream cut at pauses, sentence ends and a
    length. Lines of sound tags alone ("[Music]") are left out."""
    limit = MAX_WORDS.get(lang, OTHER_WORDS)
    groups, cur = [], []
    for t, raw in words:
        for w in raw.split():
            if cur and (t - cur[-1][0] > PAUSE or len(cur) >= limit
                        or sum(len(x) + 1 for _, x in cur) >= MAX_CHARS
                        or (len(cur) >= 3 and SENTENCE_END.search(cur[-1][1]))):
                groups.append(cur)
                cur = []
            cur.append((t, w))
    if cur:
        groups.append(cur)
    out = []
    for i, g in enumerate(groups):
        text = " ".join(w for _, w in g)
        nxt = groups[i + 1][0][0] if i + 1 < len(groups) else g[-1][0] + 2.0
        if not TAG_ONLY.match(text):
            out.append((g[0][0], max(g[0][0] + 0.3, min(nxt, g[-1][0] + 4.0)), text))
    return out


def parse_reply(text, n):
    """{index: translation} when the reply has exactly the numbers 1..n, once each and in
    order; else None. A lone dot or "None" for a line is not a translation: left out."""
    got, order = {}, []
    for ln in text.strip().splitlines():
        if not ln.strip():
            continue
        num, sep, out = ln.strip().partition("\t")
        if not sep or not num.strip().isdecimal() or "\t" in out:
            return None
        order.append(int(num))
        out = " ".join(out.split())
        if out != "None" and any(c.isalnum() for c in out):
            got[int(num) - 1] = out
    return got if order == list(range(1, n + 1)) else None


class Model:
    """One chat call to ollama; the checks are the fleet's checklist (DESIGN section 20)."""

    def __init__(self, url, name):
        self.url, self.name = url.rstrip("/") + "/api/chat", name

    def ask(self, src, dst, texts):
        """The raw answer, or None when the cap cut it or ollama stopped it because it
        repeated itself. ModelError when the server failed."""
        names = [NAMES.get(x, f"the language with the code {x}") for x in (src, dst)]
        return self.chat(SYSTEM.format(src=names[0], dst=names[1]),
                         "\n".join(f"{i}\t{t}" for i, t in enumerate(texts, 1)), 4096)

    def chat(self, system, text, most, form=None):
        """One question. `most` tokens at most come back; `form`, a JSON schema, forces the
        answer into it. None and ModelError as above."""
        body = json.dumps({
            "model": self.name, "stream": False, "think": False,
            "options": {"temperature": 0, "num_predict": most}, **({"format": form} if form else {}),
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": text}]}).encode("utf-8")
        req = urllib.request.Request(self.url, body, {"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=300) as resp:
                reply = json.loads(resp.read())
        except urllib.error.HTTPError as e:
            says = e.read().decode("utf-8", "replace")[:300]
            if REPEATS in says:
                return None
            raise ModelError(f"{self.url}: HTTP {e.code}: {says}") from e
        except (OSError, ValueError) as e:
            raise ModelError(f"{self.url}: {e} - is ollama running, and is {self.name!r} "
                             f"installed?") from e
        if reply.get("done_reason") == "length":
            return None
        if not reply.get("done") or not reply.get("eval_count"):
            raise ModelError(f"{self.url}: the model stopped in the middle of an answer")
        return reply["message"]["content"]


def translate_lines(model, src, dst, texts, tick=lambda n: None):
    """One translation per text, None where the model lost it even when asked alone."""
    out = [None] * len(texts)

    def run(idx):
        answer = model.ask(src, dst, [texts[i] for i in idx])
        got = parse_reply(answer, len(idx)) if answer is not None else None
        if got is None and len(idx) > 1:
            half = len(idx) // 2
            run(idx[:half])
            run(idx[half:])
            return
        missing = []
        for k, i in enumerate(idx):
            out[i] = (got or {}).get(k)
            if out[i] is None:
                missing.append(i)
        if missing and len(idx) > 1:
            for i in missing:
                run([i])
    for b in range(0, len(texts), BATCH):
        run(list(range(b, min(b + BATCH, len(texts)))))
        tick(min(BATCH, len(texts) - b))
    return out


def path_of(root, yid, lang):
    return Path(root) / DIR / f"{yid}.{lang}.srt"


def _sha1(path):
    return hashlib.sha1(archive.plain_bytes(path, archive.MAX_OWN)).hexdigest()


def state(conn, root, vid, yid, lang, subs_sha1):
    """'none' | 'made' | 'stale' (its original changed) | 'hand' (a person wrote or edited it)."""
    p = path_of(root, yid, lang)
    if not p.exists():
        return "none"
    row = conn.execute("SELECT file_sha1, source_sha1 FROM translations "
                       "WHERE video_id=? AND lang=?", (vid, lang)).fetchone()
    try:
        if row is None or row[0] != _sha1(p):
            return "hand"
    except (OSError, ValueError):                # `status` asks in an archive that nobody said yes to; this program wrote no such file
        return "hand"
    return "made" if row[1] == subs_sha1 else "stale"


def wanted(conn, cfg, to=None, collection=None, ids=()):
    """[(target language, [video rows])], newest stream first, from the `[translate]` list.
    A row is (id, youtube_id, date, title, subs_sha1, source language)."""
    into = [e for e in cfg.translate_into if to in (None, e["lang"])]
    if to and not into:
        if not ids and not collection:
            raise SystemExit(f"translate: {to!r} is not in the [translate] list of "
                             f"{archive.CONFIG_NAME}; add it, or name videos or a --collection")
        into = [{"lang": to}]
    if not into:
        raise SystemExit(f"translate: no language configured; add this to {archive.CONFIG_NAME}:\n"
                         '  [translate]\n  [[translate.into]]\n  lang = "en"')
    out = []
    for e in into:
        slugs = [collection] if collection else e.get("collections")
        where, args = "", []
        if slugs and not ids:
            for s in slugs:
                if not conn.execute("SELECT 1 FROM collections WHERE slug=?", (s,)).fetchone():
                    raise SystemExit(f"translate: no collection {s!r}")
            where = ("AND id IN (SELECT video_id FROM video_collections WHERE collection_id IN "
                     f"(SELECT id FROM collections WHERE slug IN ({','.join('?' * len(slugs))})))")
            args = list(slugs)
        if ids:
            where, args = f"AND youtube_id IN ({','.join('?' * len(ids))})", list(ids)
        rows = []
        for vid, yid, date, title, sha, path in conn.execute(
                "SELECT id, youtube_id, COALESCE(date_override, stream_date) d, "
                "COALESCE(title_override, title), subs_sha1, subs_path FROM videos "
                f"WHERE indexed_at IS NOT NULL {where} ORDER BY d DESC, id DESC", args):
            lang = track_lang(path)
            if lang and lang != e["lang"]:
                rows.append((vid, yid, date, title, sha, lang))
        out.append((e["lang"], rows))
    return out


def translate(conn, cfg, root, to=None, collection=None, ids=(), limit=None, redo=False,
              model=None):
    """Work the list. Returns the number of videos that failed (over MAX_LOST)."""
    root = Path(root)
    model = model or Model(cfg.translate_url, cfg.translate_model)
    done = failed = 0
    for lang, rows in wanted(conn, cfg, to, collection, ids):
        todo, count = [], {"made": 0, "stale": 0, "hand": 0}
        for r in rows:
            st = state(conn, root, r[0], r[1], lang, r[4])
            if st == "none" or (st == "stale" and redo):
                todo.append(r)
            else:
                count[st] += 1
        console.print(f"translate to {lang}: {len(todo)} to do, {count['made']} done, "
                      f"{count['stale']} with a changed original (--redo makes them again), "
                      f"{count['hand']} edited by hand (never touched)", soft_wrap=True)
        for vid, yid, date, title, sha, src in todo:
            if limit is not None and done + failed >= limit:
                return failed
            t0 = time.monotonic()
            (blob,) = conn.execute("SELECT blob FROM tokens WHERE video_id=?", (vid,)).fetchone()
            cues = lines(tokens.decode(blob), src)
            with progress() as prog:
                task = prog.add_task(f"{yid} {trunc(title, 40)}", total=len(cues))
                got = translate_lines(model, src, lang, [c[2] for c in cues],
                                      lambda n: prog.advance(task, n))
            lost = sum(g is None for g in got)
            took = time.monotonic() - t0
            if lost > MAX_LOST * len(cues):
                failed += 1
                console.print(f"  {yid} {date}: [red]{lost} of {len(cues)} lines lost, no file[/] "
                              f"({took:.0f} s)", soft_wrap=True)
                continue
            _save(conn, root, vid, yid, lang, src, sha, model.name,
                  [(a, b, g) for (a, b, _), g in zip(cues, got) if g], lost)
            done += 1
            console.print(f"  {yid} {date}: {len(cues) - lost} lines, {lost} lost, {took:.0f} s  "
                          f"{escape(trunc(title, 50))}", soft_wrap=True)
    return failed


def _save(conn, root, vid, yid, lang, src, source_sha1, maker, cues, lost):
    """The row and the file together: the file appears just before the row is committed, so
    a crash between leaves a file that counts as made by hand, never a row without a file."""
    p = path_of(root, yid, lang)
    p.parent.mkdir(parents=True, exist_ok=True)
    data = write_srt(cues).encode("utf-8")
    tmp = p.with_suffix(".part")
    tmp.write_bytes(data)
    with conn:
        conn.execute("INSERT OR REPLACE INTO translations (video_id, lang, source_lang, file_sha1, "
                     "source_sha1, maker, made_at, lines, lost) VALUES (?,?,?,?,?,?,?,?,?)",
                     (vid, lang, src, hashlib.sha1(data).hexdigest(), source_sha1, maker,
                      datetime.date.today().isoformat(), len(cues), lost))
        os.replace(tmp, p)


def counts(conn, root):
    """{state: n} over every translated file, for `vodlore status`."""
    out = {}
    d = Path(root) / DIR
    if d.is_dir():
        ids = {y: (i, s) for i, y, s in conn.execute(
            "SELECT id, youtube_id, subs_sha1 FROM videos WHERE indexed_at IS NOT NULL")}
        for p in sorted(d.glob("*.srt")):
            yid, _, lang = p.stem.partition(".")
            vid, sha = ids.get(yid, (None, None))
            st = state(conn, root, vid, yid, lang, sha) if vid else "unknown"
            out[st] = out.get(st, 0) + 1
    return out
