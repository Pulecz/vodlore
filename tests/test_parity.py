"""M2 parity gate (DESIGN.md rev 8, two-part):

(a) DB pipeline == flat same-tokenizer computation, byte-identical counts+slugs
    (the store loses nothing);
(b) new rule == old ASCII WORD_RE on ASCII-only files (strict extension).

On the committed fixtures here; over a whole trip in test_forerunner.py, which is not published.
"""

import json
import re
import shutil
from collections import Counter

from vodlore import archive, db, indexer
from vodlore.search import slugify
from vodlore.subs import parse_sub
from vodlore.tokenizer import tokenize

OLD_WORD_RE = re.compile(r"[0-9a-z']+")  # the pre-M2 ASCII rule, pinned here


def db_counts(tmp_path, files):
    """Run files through init -> rows -> index; return {word: [count, slug]}."""
    root = archive.init_archive(tmp_path / "parity-arch", fts=db.fts_supported())
    conn = db.connect(root / "archive.db")
    for i, f in enumerate(files):
        yid = f"{i:011d}"[:11]
        dst = root / "data" / "subs" / (yid + "".join(f.suffixes[-2:]))
        shutil.copy2(f, dst)
        conn.execute("INSERT INTO videos (youtube_id, subs_path, subs_status) "
                     "VALUES (?,?,'fetched')", (yid, str(dst.relative_to(root))))
    conn.commit()
    cfg = archive.Config()
    cfg.site["hold_minutes"] = False             # undated here, so all of it would count as new (D-123)
    indexer.index(conn, cfg, root)
    out = {w: [n, s] for w, n, s in conn.execute(
        "SELECT word, total, slug FROM words WHERE total > 0")}
    conn.close()
    return out


def assert_gate(tmp_path, files):
    via_db = db_counts(tmp_path, files)
    # one parse per file feeds (a) and (b): parsing the full wayword corpus costs
    # about 3 s a pass, and this test was most of the suite's 20 s budget. Files are
    # parsed one at a time so the corpus is never held whole (memory budget).
    flat, new_ascii, old_ascii, n_ascii = Counter(), Counter(), Counter(), 0
    for f in files:
        raws = [raw for _, raw in parse_sub(f, 0.5)]
        mine = Counter(t for raw in raws for t in tokenize(raw))
        flat += mine
        if f.read_text(encoding="utf-8").isascii():
            n_ascii += 1
            new_ascii += mine
            old_ascii.update(t for raw in raws for t in OLD_WORD_RE.findall(raw.lower()))
    # (a) store loses nothing: byte-identical counts+slugs, full corpus
    expected = {w: [n, slugify(w)] for w, n in flat.items()}
    assert json.dumps(via_db, sort_keys=True) == json.dumps(expected, sort_keys=True)
    # (b) strict extension: old rule identical on ASCII-only files
    assert new_ascii == old_ascii
    return len(files), n_ascii


def test_parity_fixtures(tmp_path, fixtures):
    files = [fixtures / "day01.en.json3", fixtures / "rolling.en.vtt"]
    n, n_ascii = assert_gate(tmp_path, files)
    assert n_ascii == n  # committed fixtures are pure ASCII - (b) covers them all
