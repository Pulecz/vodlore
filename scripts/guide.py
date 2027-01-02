"""Make the two packaged lists out of the free travel guide (D-184, D-259), both in src/vodlore/:
guide.tsv.gz, the sights, and guide-about.tsv.gz, what it says about each town and country.

Usage: uv run python scripts/guide.py enwikivoyage-DATE-pages-articles.xml.bz2 [OUT]

Input: https://dumps.wikimedia.org/enwikivoyage/, Wikivoyage in English, CC BY-SA 4.0. The dump of a
month is kept for some months only, so there is no checksum to pin: its date and the number of sights
stand in the first line. The list is a shortened copy, so it has the same licence, and each line names
its article, which is the credit.

One line for each sight, sorted by country, article and weight: country, latitude, longitude, weight,
name, what it is (one sentence), article. Kept is what has a place on the map and a sentence, and of
that what Wikipedia knows, or the first FEW of an article that has nothing better.

The second list has a line for each town, not for the districts of one: country, latitude, longitude, article, picture, what it is, what
people eat there. A country has no place, and further: what is polite, its language, hello, thank you, capital,
money, languages. The picture is a name at Wikimedia Commons (photos.py). The capital, the money, the
languages and the picture come from Wikidata, which is CC0, with four questions of this script; no page of
the site asks anybody.
"""

import bz2
import collections
import csv
import gzip
import html
import io
import re
import sys
import urllib.parse
import urllib.request
from pathlib import Path

from vodlore import places

OUT = Path(__file__).resolve().parent.parent / "src" / "vodlore" / "guide.tsv.gz"
TOLD = "guide-about.tsv.gz"      # beside it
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
    text = re.sub(r"\[\[\s*(?:file|image):(?:[^\[\]]|\[\[[^\[\]]*\]\])*\]\]", "", text, flags=re.IGNORECASE)      # a picture, its words may hold links
    text = re.sub(r"\[\[(?:[^\[\]|]*\|)?([^\[\]|]*)\]\]", r"\1", text)
    text = re.sub(r"\[https?://\S+ ?([^\]]*)\]", r"\1", text)
    text = re.sub(r"<[^<>]*>|'{2,}|[\[\]{}<>|]", " ", text)
    text = re.sub(r"__[A-Z]+__|\b[a-z]+:Help:\S+|\(\s*see [^()]*#[^()]*\)|\(?\s*https?://\S+|(?<=\w)#[A-Z]\w*", " ", text)     # what only a wiki understands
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


# --- what the guide says about a town and a country (D-259) ---------------------------------

# A guide for travellers speaks of these; a site for the viewers of a streamer leaves the sentence out.
ADULT = re.compile(r"\b(sex\w*|prostitut\w*|brothels?|escorts?|strip ?clubs?|strippers?|red[- ]light|naughty|nud\w+|drugs?|cocaine|cannabis|marijuana|heroin|meth|hookers?|go-go|massage parlou?rs?)\b", re.IGNORECASE)
ITSELF = re.compile(r"\b(listings?|listed|this (article|guide|section|page)|(see|shown|described|given) (below|above)|below are)\b|#", re.IGNORECASE)      # it speaks of the guide
ENDS = re.compile(r"(?<=[.!?])\s+(?=[A-Z\"'(\d\u00c0-\u024f])")
SHORT = re.compile(r"(?:\b(?:St|Mt|Dr|Mr|Mrs|No|vs|approx|c|ca|e\.g|i\.e|a\.k\.a|incl|pop)|\b[A-Z])\.$")
GEO = re.compile(r"\{\{\s*geo\s*\|\s*(-?\d{1,3}(?:\.\d+)?)\s*\|\s*(-?\d{1,3}(?:\.\d+)?)", re.IGNORECASE)
SHOT = re.compile(r"\[\[(?:File|Image):\s*([^|\]\n]+\.jpe?g)\s*\|", re.IGNORECASE)
NO_SHOT = re.compile(r"map|locat|plan\b|logo|flag|sign|menu|ticket|poster|chart|diagram|airport|station|metro|subway|bus\b|train", re.IGNORECASE)
TEXTS = {"what": 420, "eat": 300, "polite": 300}       # letters at most
OTHER_NAMES = {                                         # the article of a country that is called something else on the map
    "BA": "Bosnia and Herzegovina", "CD": "Democratic Republic of the Congo", "CF": "Central African Republic", "CG": "Republic of the Congo", "CV": "Cape Verde",
    "CZ": "Czech Republic", "DO": "Dominican Republic", "FO": "Faroe Islands", "GE": "Georgia (country)", "GQ": "Equatorial Guinea", "KN": "Saint Kitts and Nevis",
    "KY": "Cayman Islands", "MH": "Marshall Islands", "MO": "Macau", "PF": "French Polynesia", "PS": "Palestinian territories", "SB": "Solomon Islands", "SS": "South Sudan",
    "ST": "S\u00e3o Tom\u00e9 and Pr\u00edncipe", "SZ": "Eswatini", "TC": "Turks and Caicos Islands", "US": "United States", "VA": "Vatican City", "VI": "United States Virgin Islands",
    "AG": "Antigua and Barbuda", "CK": "Cook Islands", "FK": "Falkland Islands", "EH": "Western Sahara", "VG": "British Virgin Islands", "MP": "Northern Mariana Islands"}


# Where Wikidata names what was, what is only on an island, or every language with a law of its own.
MONEY = {"AR": "Argentine peso", "FR": "euro", "NL": "euro", "TW": "New Taiwan dollar", "CN": "yuan (renminbi)"}
SPEAKS = {"AE": ["Arabic"], "CN": ["Mandarin"], "HK": ["Cantonese", "English"], "MA": ["Arabic", "Berber"], "MV": ["Dhivehi"], "MX": ["Spanish"], "NO": ["Norwegian"],
          "PH": ["Filipino", "English"], "SA": ["Arabic"], "SG": ["English", "Malay", "Mandarin", "Tamil"], "SI": ["Slovenian"], "TW": ["Mandarin (Taiwan)", "Taiwanese"], "UY": ["Spanish"]}
# By hand: the books have none, or one for the telephone or for a general.
SAID = {"Arabic": ("\u0645\u0631\u062d\u0628\u0627 (marhaban)", "\u0634\u0643\u0631\u0627 (shukran)"), "Cantonese": ("\u4f60\u597d (neih hou)", "\u591a\u8b1d (do jeh)"),
        "Dhivehi": ("Assalaamu alaikum", "Shukuriyyaa"), "Filipino": ("Kumusta (koo-moos-TAH)", "Salamat (sah-LAH-mat)"), "Greek": ("\u0393\u03b5\u03b9\u03b1 \u03c3\u03b1\u03c2 (YAH sahss)", "\u0395\u03c5\u03c7\u03b1\u03c1\u03b9\u03c3\u03c4\u03ce (ef-ha-ri-STOH)"),
        "Hindi": ("\u0928\u092e\u0938\u094d\u0924\u0947 (namaste)", "\u0927\u0928\u094d\u092f\u0935\u093e\u0926 (dhanyavaad)"), "Japanese": ("\u3053\u3093\u306b\u3061\u306f (konnichiwa)", "\u3042\u308a\u304c\u3068\u3046 (arigatou)"),
        "Kazakh": ("\u0421\u04d9\u043b\u0435\u043c\u0435\u0442\u0441\u0456\u0437 \u0431\u0435? (salemetsiz be)", "\u0420\u0430\u049b\u043c\u0435\u0442 (rakhmet)"), "Korean": ("\uc548\ub155\ud558\uc138\uc694 (annyeonghaseyo)", "\uac10\uc0ac\ud569\ub2c8\ub2e4 (gamsahamnida)"),
        "Malay": ("Helo (HEH-loh)", "Terima kasih (TREE-muh KAH-seh)"), "Mandarin": ("\u4f60\u597d (ni hao)", "\u8c22\u8c22 (xiexie)"), "Mandarin (Taiwan)": ("\u4f60\u597d (ni hao)", "\u8b1d\u8b1d (xiexie)"),
        "Mongolian": ("\u0421\u0430\u0439\u043d \u0431\u0430\u0439\u043d\u0430 \u0443\u0443 (saing bain oo)", "\u0411\u0430\u044f\u0440\u043b\u0430\u043b\u0430\u0430 (bayarlalaa)"), "Montenegrin": ("Zdravo (ZDRAH-voh)", "Hvala (HVAH-lah)"),
        "Nepali": ("\u0928\u092e\u0938\u094d\u0924\u0947 (namaste)", "\u0927\u0928\u094d\u092f\u0935\u093e\u0926 (dhanyabaad)"), "Norwegian": ("Hei (hay)", "Takk (tahk)"), "Portuguese": ("Ol\u00e1 (oh-LAH)", "Obrigado, a woman says obrigada (oh-bree-GAH-doo)"),
        "Romanian": ("Salut (sah-LOOT)", "Mul\u021bumesc (mool-tzoo-MESK)"), "Serbian": ("\u0417\u0434\u0440\u0430\u0432\u043e (ZDRAH-voh)", "\u0425\u0432\u0430\u043b\u0430 (HVAH-lah)"), "Slovenian": ("\u017divjo (ZHEEV-yoh)", "Hvala (HVAH-lah)"),
        "Thai": ("\u0e2a\u0e27\u0e31\u0e2a\u0e14\u0e35 (sa-wat-dee)", "\u0e02\u0e2d\u0e1a\u0e04\u0e38\u0e13 (khop khun)")}


def sections(text):
    """{title: text} of an article, "" for what stands before the first; those inside another belong to it."""
    out, name = {"": []}, ""
    for line in text.split("\n"):
        if m := re.fullmatch(r"\s*==([^=].*?)==\s*", line):
            name = m[1].strip().lower()
            out.setdefault(name, [])
        else:
            out[name].append(line)
    return {k: "\n".join(v) for k, v in out.items()}


def prose(text):
    """The paragraphs before the first part inside: no list, no picture, no template of its own line."""
    text = re.sub(r"\{\{(?:[^{}]|\{\{[^{}]*\}\})*\}\}", lambda m: m[0] if "\n" not in m[0] else "", re.split(r"^\s*===", text, maxsplit=1, flags=re.MULTILINE)[0])
    for line in text.split("\n"):
        if re.match(r"\s*([*#:;|!]|\{\||\[\[(file|image|category):|\{\{)", line, re.IGNORECASE) and not re.match(r"\s*'''", line):
            continue
        line = re.sub(r"\(\s*[;,:]\s*", "(", plain(line))
        line = re.sub(r"\s*\(\s*\)", "", line)
        if len(line) > 40 and not line.endswith(":"):
            yield line


def said(paragraphs, most):
    """Whole sentences from the beginning, as many as fit; one about what is only for adults is left out."""
    out = ""
    for line in paragraphs:
        parts = []
        for s in ENDS.split(line):
            if parts and SHORT.search(parts[-1]):
                parts[-1] += " " + s
            else:
                parts.append(s)
        for s in parts:
            if ADULT.search(s) or ITSELF.search(s):
                continue
            if len(out) + len(s) + 1 > most:
                return out or (s[:most - 3].rsplit(" ", 1)[0].rstrip(" ,;:(-") + "...")
            out = f"{out} {s}".strip()
        if len(out) > most // 3:
            break
    return out


def picture(text):
    """The first photo of an article that is no map and no sign; its page at Wikimedia Commons knows whose it is."""
    return next((" ".join(m[1].replace("_", " ").split()) for m in SHOT.finditer(text) if not NO_SHOT.search(m[1])), "")


def about(text):
    """{what, eat, polite, picture} of one article."""
    part = sections(text)
    first = said(prose(part[""]), TEXTS["what"])
    if len(first) < 140:
        first = said([first, *prose(part.get("understand", ""))] if first else prose(part.get("understand", "")), TEXTS["what"])
    return {"what": first, "eat": said(prose(part.get("eat", "")), TEXTS["eat"]), "polite": said(prose(part.get("respect", "")), TEXTS["polite"]), "picture": picture(text)}


def phrase(text, *words):
    """How somebody says one of the words, and how that sounds: "Czesc (tcheshch)"; "" when the book has no such line."""
    for w in words:
        if m := re.search(rf"^[;:*]?\s*'*{w}\b[^\n:]{{0,24}}?'*\s*(?::|\n:)\s*([^\n]{{2,160}})", text, re.MULTILINE | re.IGNORECASE):
            line = re.sub(r"^\W*(?:in)?formal\W+|^\W*polite\W+", "", plain(m[1]), flags=re.IGNORECASE)
            line = re.split(r"\s[/;]\s|\s(?:or|In|Note|Common)\b|(?<=\))", line)[0]
            word, _, sound = line.partition("(")
            word, sound = word.strip(" .,!-/"), " ".join(sound.strip(" .)").split())
            if 1 < len(word) <= 40 and len(sound) <= 40:
                return f"{word} ({sound})" if sound else word
    return ""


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


QUESTION = """SELECT ?code ?name WHERE {{ ?land wdt:P297 ?code ; p:{0} ?s . ?s ps:{0} ?x ; a wikibase:BestRank .
  FILTER NOT EXISTS {{ ?s pq:P582 ?end }} ?x rdfs:label ?name . FILTER(LANG(?name) = "en") }}"""
FACTS = {"capital": "P36", "money": "P38", "languages": "P37"}


LANDS = {OTHER_NAMES.get(code, name): code for code, (name, _) in places.world().items()}      # {article: code}
CHOSEN = """SELECT ?name ?picture WHERE { ?page schema:isPartOf <https://en.wikivoyage.org/> ; schema:name ?name ; schema:about ?it .
  ?it wdt:P18 ?picture }"""


def chosen():
    """{article: the picture that Wikidata names for the place}. The first one of an article can be anything, a grave or a
    tank; this one was picked to show the place."""
    out = {}
    ask = urllib.request.Request("https://query.wikidata.org/sparql?" + urllib.parse.urlencode({"query": CHOSEN}), headers={"Accept": "text/csv", "User-Agent": "guide-list/1.0"})
    with urllib.request.urlopen(ask, timeout=90) as r:
        for row in csv.DictReader(io.StringIO(r.read().decode("utf-8"))):
            name = " ".join(urllib.parse.unquote(row["picture"].rsplit("/", 1)[1]).replace("_", " ").split())
            if name.lower().endswith((".jpg", ".jpeg")) and not NO_SHOT.search(name):
                out.setdefault(row["name"], name)
    return out


def facts():
    """{code: {capital, money, languages: [name, ...]}} out of Wikidata (CC0): one question for each, with all countries."""
    out = collections.defaultdict(lambda: {k: [] for k in FACTS})
    for kind, number in FACTS.items():
        ask = urllib.request.Request("https://query.wikidata.org/sparql?" + urllib.parse.urlencode({"query": QUESTION.format(number)}), headers={"Accept": "text/csv", "User-Agent": "guide-list/1.0"})
        with urllib.request.urlopen(ask, timeout=90) as r:
            for row in csv.DictReader(io.StringIO(r.read().decode("utf-8"))):
                if "Sign Language" not in row["name"] and row["name"] not in out[row["code"]][kind]:
                    out[row["code"]][kind].append(row["name"])
    return {code: {k: sorted(v) for k, v in f.items()} for code, f in out.items()}


def speech(books, languages):
    """[language, hello, thank you] of the first official language, English apart, that has a phrasebook."""
    for name in languages:
        if name in SAID:
            return [name, *SAID[name]]
        book = books.get(name.lower())
        if book and name != "English" and (hello := phrase(book, "Hello", "Good day")) and (thanks := phrase(book, "Thank you", "Thanks")):
            return [name, hello, thanks]
    return ["", "", ""]


def told(pages, books, known, best):
    """The lines of the second list: each town with a place, and each country under its code alone."""
    rows = []
    for title, text in pages:
        code, at, a = LANDS.get(title), GEO.search(text), about(text)
        a["picture"] = best.get(title) or a["picture"]
        if code:
            f = {"capital": [], "money": [], "languages": []} | known.get(code, {}) | ({"money": [MONEY[code]]} if code in MONEY else {}) | ({"languages": SPEAKS[code]} if code in SPEAKS else {})
            rows.append([code, "", "", title, a["picture"], a["what"], a["eat"], a["polite"], *speech(books, f["languages"]), ", ".join(f["capital"]), ", ".join(f["money"][:2]), ", ".join(f["languages"][:4])])
        elif at and "/" not in title and a["what"] and (here := places.country_at(float(at[2]), float(at[1]))):
            rows.append([here, f"{float(at[1]):.4f}", f"{float(at[2]):.4f}", title, a["picture"], a["what"], a["eat"]])
    return rows


def packed(path, head, lines):
    text = f"# {head}\n" + "".join(lines)
    with open(path, "wb") as f, gzip.GzipFile("", "wb", 9, f, mtime=0) as z:
        z.write(text.encode("utf-8"))
    return f"{len(text.encode()) / 1e6:.1f} MB, {Path(path).stat().st_size / 1e6:.2f} MB packed"


def main(source, out=OUT):
    day = re.search(r"-(\d{4})(\d{2})(\d{2})-", Path(source).name)
    if not day:
        sys.exit("the name of the file must be the one it has there, with its date")
    rows, seen, best, lands, books, towns = [], collections.Counter(), chosen(), [], {}, []
    for title, text in articles(source):
        if title.endswith(" phrasebook"):
            books[title.removesuffix(" phrasebook").lower()] = text
        elif title in LANDS:
            lands.append((title, text))
        else:
            towns += told([(title, text)], {}, {}, best)
        for weight, _, _, lat, lon, name, what in sights(title, text):
            code = places.country_at(lon, lat)
            if code:
                rows.append((code, title, weight, name, lat, lon, what))
                seen[code] += 1
    rows.sort()
    source_line = f"Wikivoyage, https://en.wikivoyage.org, CC BY-SA 4.0, the dump of {'-'.join(day.groups())}, shortened"
    size = packed(out, f"{source_line}, {len(rows)} sights", (f"{code}\t{lat:.4f}\t{lon:.4f}\t{-weight}\t{name}\t{what}\t{title}\n" for code, title, weight, name, lat, lon, what in rows))
    print(f"{out}: {len(rows)} sights in {len(seen)} countries, {size}")
    abouts, beside = sorted(towns + told(lands, books, facts(), best)), Path(out).with_name(TOLD)
    size = packed(beside, f"{source_line}, {len(abouts)} towns and countries; capital, money, languages and the picture's name: Wikidata, CC0", ("\t".join(r) + "\n" for r in abouts))
    print(f"{beside}: {len(abouts)} towns and countries, {size}")


if __name__ == "__main__":
    if len(sys.argv) not in (2, 3):
        sys.exit(__doc__)
    main(*sys.argv[1:])

