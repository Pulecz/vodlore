"""Make src/vodlore/guide.tsv.gz, the packaged list of sights out of the free travel guide (D-184).

Usage: uv run python scripts/guide.py enwikivoyage-DATE-pages-articles.xml.bz2 [OUT]

Input: https://dumps.wikimedia.org/enwikivoyage/, Wikivoyage in English, CC BY-SA 4.0. The dump of a
month is kept for some months only, so there is no checksum to pin: its date and the number of sights
stand in the first line. The list is a shortened copy, so it has the same licence, and each line names
its article, which is the credit.

One line for each sight, sorted by country, article and weight: country, latitude, longitude, weight,
name, what it is (one sentence), article. Kept is what has a place on the map and a sentence, and of
that what Wikipedia knows, or the first FEW of an article that has nothing better.
"""

import bz2
import collections
import gzip
import html
import re
import sys
from pathlib import Path

from vodlore import places

OUT = Path(__file__).resolve().parent.parent / "src" / "vodlore" / "guide.tsv.gz"
FEW = 4                  # sights of an article that are kept though Wikipedia does not know them
MOST = 40                # of one article
SENTENCE = 170           # letters
START = re.compile(r"\{\{\s*(see|do)\s*[|\n]", re.IGNORECASE)
NUMBER = re.compile(r"-?\d{1,3}(\.\d+)?")


def fields(text, start):
    """{name: value} of the template that begins at `start`; {} when it has no end near by."""
    depth, part, parts = 0, "", []
    for token in re.split(r"(\[\[|\]\]|\{\{|\}\}|\|)", text[start:start + 6000]):
        if not token:
            continue
        depth += {"[[": 1, "{{": 1, "]]": -1, "}}": -1}.get(token, 0)
        if not depth:
            parts.append(part)
            return {k.strip().lower(): v.strip() for k, _, v in (p.partition("=") for p in parts[1:])}
        if token == "|" and depth == 1:
            parts.append(part)
            part = ""
        else:
            part += token
    return {}


def plain(text):
    """A text without the marks of a wiki."""
    text = re.sub(r"<!--.*?-->|<ref.*?(</ref>|/>)", "", html.unescape(text), flags=re.DOTALL)
    for _ in range(3):
        text = re.sub(r"\{\{[^{}]*\}\}", "", text)
    text = re.sub(r"\[\[(?:[^\[\]|]*\|)?([^\[\]|]*)\]\]", r"\1", text)
    text = re.sub(r"\[https?://\S+ ?([^\]]*)\]", r"\1", text)
    text = re.sub(r"<[^<>]*>|'{2,}|[\[\]{}<>|]", " ", text)
    text = "".join(c if c.isprintable() else " " for c in text)
    return re.sub(r" ([,.;:!?)])", r"\1", " ".join(text.split()))


def sentence(text):
    """The first sentence of a text, or as much of it as fits."""
    text = plain(text)
    end = next((m.end() for m in re.finditer(r"[.!?](?= [A-Z\"(\d]|$)", text) if m.end() >= 30 and not re.search(r"\b(St|Mt|Dr|No|c|ca|e\.g|i\.e|[A-Z])\.$", text[:m.end()])), len(text))
    text = text[:end]
    return text if len(text) <= SENTENCE else text[:SENTENCE - 3].rsplit(" ", 1)[0].rstrip(" ,;:(-") + "..."


def sights(title, text):
    """[(weight, order, lat, lon, name, sentence)] of one article, those that are kept."""
    out = []
    for m in START.finditer(text):
        f = fields(text, m.start())
        lat, lon, name, what = f.get("lat", ""), f.get("long", ""), plain(f.get("name", "")), sentence(f.get("content", ""))
        if not (NUMBER.fullmatch(lat) and NUMBER.fullmatch(lon)) or not 3 <= len(name) <= 70 or len(what) < 20 or abs(float(lat)) > 90 or abs(float(lon)) > 180:
            continue
        wiki = bool(f.get("wikipedia"))
        known = wiki or bool(f.get("wikidata"))
        weight = 3 * known + 2 * wiki + bool(f.get("image")) + (len(f.get("content", "")) > 250) + (m[1].lower() == "see")
        out.append((-weight, len(out), known, float(lat), float(lon), name, what))
    out.sort()
    good = [s for s in out if s[2]]
    return (good + [s for s in out if not s[2]][:max(0, FEW - len(good))])[:MOST]


def articles(path):
    with bz2.open(path, "rt", encoding="utf-8", errors="replace") as f:
        title, inside, lines = "", False, []
        for line in f:
            s = line.strip()
            if s.startswith("<title>"):
                title = html.unescape(s[7:-8])
            elif s.startswith("<ns>"):
                inside = s == "<ns>0</ns>"
            elif inside and "<text" in line:
                lines = [line.split(">", 1)[-1]]
            elif lines:
                lines.append(line)
            if lines and "</text>" in line:
                yield title, html.unescape("".join(lines).split("</text>")[0])
                lines = []


def main(source, out=OUT):
    day = re.search(r"-(\d{4})(\d{2})(\d{2})-", Path(source).name)
    if not day:
        sys.exit("the name of the file must be the one it has there, with its date")
    rows, seen = [], collections.Counter()
    for title, text in articles(source):
        for weight, _, _, lat, lon, name, what in sights(title, text):
            code = places.country_at(lon, lat)
            if code:
                rows.append((code, title, weight, name, lat, lon, what))
                seen[code] += 1
    rows.sort()
    head = f"# Wikivoyage, https://en.wikivoyage.org, CC BY-SA 4.0, the dump of {'-'.join(day.groups())}, shortened, {len(rows)} sights\n"
    text = head + "".join(f"{code}\t{lat:.4f}\t{lon:.4f}\t{-weight}\t{name}\t{what}\t{title}\n" for code, title, weight, name, lat, lon, what in rows)
    with open(out, "wb") as f, gzip.GzipFile("", "wb", 9, f, mtime=0) as z:
        z.write(text.encode("utf-8"))
    print(f"{out}: {len(rows)} sights in {len(seen)} countries, {len(text.encode()) / 1e6:.1f} MB, {Path(out).stat().st_size / 1e6:.2f} MB packed")


if __name__ == "__main__":
    if len(sys.argv) not in (2, 3):
        sys.exit(__doc__)
    main(*sys.argv[1:])

