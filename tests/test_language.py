
"""The site's own words in other languages (T-085, D-140): site/lang/<code>.json has every text that
the pages can say, no text that they can not, and the same places for numbers and names."""

import html
import json
import re
import tomllib
from html.parser import HTMLParser
from pathlib import Path

import pytest

SITE = Path(__file__).resolve().parent.parent / "site"
FILES = sorted((SITE / "lang").glob("*.json"))
FORMS = {"zero", "one", "two", "few", "many", "other"}          # Intl.PluralRules
LITERAL = re.compile(r"\"((?:[^\"\\]|\\.)*)\"")
HOLE = re.compile(r"\{(\w+)\}")


def arguments(code, at):
    """The arguments of the call whose bracket opens at `at`, as written."""
    out, depth, start, quote, i = [], 0, at + 1, "", at
    while True:
        c = code[i]
        if quote:
            if c == "\\":
                i += 1
            elif c == quote:
                quote = ""
        elif c in "\"'`":
            quote = c
        elif c in "([{":
            depth += 1
        elif c in ")]}":
            depth -= 1
            if not depth:
                return [*out, code[start:i].strip()]
        elif c == "," and depth == 1:
            out.append(code[start:i].strip())
            start = i + 1
        i += 1


def literals(argument):
    """The texts that an argument can be: "a", or x ? "a" : "b"; never one that is compared."""
    return [json.loads(f"\"{m[1]}\"") for m in LITERAL.finditer(argument)
            if argument[:m.start()].rstrip()[-1:] in ("", "?", ":")]


def said_by_scripts():
    """{text: file} of every say(), sayParts(), word() and plural() in the pages' scripts."""
    out = {}
    for f in sorted(SITE.glob("*.js")):
        code = f.read_text(encoding="utf-8")
        for m in re.finditer(r"\b(say|sayParts|word|plural)\(", code):
            before = code[code.rfind("\n", 0, m.start()) + 1:m.start()]
            if "//" in before or before.endswith("function "):
                continue
            parts = arguments(code, m.end() - 1)
            if m[1] == "plural":
                many = literals(parts[2]) if len(parts) > 2 else [f"{one}s" for one in literals(parts[1])]
                texts = [f"{{n}} {x}" for x in many]
                assert texts, f"{f.name}: a plural of no word: {parts}"
            else:
                texts = literals(parts[0])
            out |= {t: f.name for t in texts}
    return out


class Texts(HTMLParser):
    """The texts and labels of a page as say.js finds them."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.found, self.inside = [], []

    def handle_starttag(self, tag, attrs):
        if tag not in ("meta", "link", "input", "br", "path", "circle", "line", "rect"):
            self.inside.append(tag)
        self.found += [v for k, v in attrs if k in ("aria-label", "placeholder")]

    def handle_endtag(self, tag):
        if tag in self.inside:
            del self.inside[len(self.inside) - 1 - self.inside[::-1].index(tag):]

    def handle_data(self, data):
        if "body" in self.inside and not {"noscript", "script", "style"} & set(self.inside):
            self.found.append(" ".join(data.split()))


def said_by_pages():
    out = {}
    for f in sorted(SITE.glob("*.html")):
        texts = Texts()
        texts.feed(f.read_text(encoding="utf-8"))
        out |= {html.unescape(t): f.name for t in texts.found if re.search("[A-Za-z]", t)}
    return out


def said_by_achievements():
    """The names that every archive has; an operator's own ones are shown as they are."""
    f = SITE.parent / "src/vodlore/achievements.toml"
    return {a["name"]: f.name for a in tomllib.loads(f.read_text(encoding="utf-8"))["achievement"]}


def every_text():
    return said_by_pages() | said_by_scripts() | said_by_achievements()


def test_there_is_a_second_language():
    assert [f.stem for f in FILES] == ["ko"]
    listed = re.findall(r"^  (\w\w): \{ name:", (SITE / "say.js").read_text(encoding="utf-8"), re.M)
    assert sorted(listed) == sorted(["en", *(f.stem for f in FILES)])
    assert len(every_text()) > 250


@pytest.mark.parametrize("file", FILES, ids=lambda f: f.stem)
def test_no_text_is_missing_and_none_is_left_over(file):
    has, wants = json.loads(file.read_text(encoding="utf-8")), every_text()
    assert not {t: wants[t] for t in wants.keys() - has.keys()}, "missing"
    assert not sorted(has.keys() - wants.keys()), "nobody says it any more"


@pytest.mark.parametrize("file", FILES, ids=lambda f: f.stem)
def test_every_text_has_its_places_and_is_translated(file):
    for text, there in json.loads(file.read_text(encoding="utf-8")).items():
        forms = there if isinstance(there, dict) else {"other": there}
        assert "other" in forms and forms.keys() <= FORMS, text
        for form in forms.values():
            assert form.strip() == form and form, text
            assert set(HOLE.findall(form)) == set(HOLE.findall(text)), text
            assert form != text, f"{text}: still English"

