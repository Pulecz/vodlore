"""`[site.colors]` -> theme.css, and the site check's two gates on the stylesheet and tidy."""

import json
import zlib
import shutil
from pathlib import Path

import pytest

from tests.helpers import seed_archive
from vodlore import checksite, export, report, theme

SITE = Path(__file__).resolve().parents[1] / "site"
KNOWN = {"accent", "bg", "mark-fg"}


def test_tokens_are_read_from_both_theme_blocks_of_the_stylesheet():
    css = (SITE / "app.css").read_text(encoding="utf-8")
    names = theme.tokens(css)
    assert {"bg", "panel", "fg", "muted", "line", "field", "accent", "trip", "cal-4"} <= names
    blocks = theme.BLOCK_RE.findall(theme.strip_comments(css))
    dark, light = [set(theme.TOKEN_RE.findall(body)) for _, body in blocks]
    assert dark == light == names  # a token missing from one theme keeps the other's value


def test_theme_css_both_themes_then_one():
    css = theme.theme_css({"colors": {"accent": "#ABC", "light": {"bg": "#fffaf0"}}}, KNOWN)
    both, light = css.index("--accent: #ABC;"), css.index("--bg: #fffaf0;")
    assert both < light  # equal weight: the later rule wins
    assert css.count("{") == 2 and ':root[data-theme="light"] {\n  --bg' in css


def test_theme_css_without_colours_is_only_the_comment():
    assert theme.theme_css({"title": "T"}, KNOWN) == theme.HEADER


@pytest.mark.parametrize("colors, says", [
    ({"acent": "#4ea1ff"}, "did you mean 'accent'"),
    ({"accent": "blue"}, "not a hex colour"),
    ({"accent": "#4ea1f"}, "not a hex colour"),
    ({"accent": "#4ea1ff; } body { display: none"}, "not a hex colour"),
    ({"accent": 5}, "not a hex colour"),
    ({"dark": "#000000"}, "must be a table"),
    ({"dark": {"bgg": "#000000"}}, "site.colors.dark.bgg"),
    ("#4ea1ff", "must be a table"),
])
def test_a_bad_colour_stops(colors, says):
    with pytest.raises(SystemExit, match=says):
        theme.theme_css({"colors": colors}, KNOWN)


def test_export_writes_theme_css_and_a_bad_colour_writes_nothing(tmp_path):
    root, cfg, conn = seed_archive(tmp_path / "arch")
    cfg.site = {"title": "T", "colors": {"nope": "#000000"}}
    with pytest.raises(SystemExit, match="nope"):
        export.export(conn, cfg, root)
    assert not (root / "site" / "index.html").exists()
    cfg.site["colors"] = {"accent": "#112233"}
    export.export(conn, cfg, root)
    assert "--accent: #112233;" in (root / "site" / "theme.css").read_text(encoding="utf-8")
    ico, touch = (root / "site/favicon.ico").read_bytes(), (root / "site/apple-touch-icon.png").read_bytes()
    assert ico[:4] == b"\0\0\1\0" and ico[22:30] == touch[:8] == b"\x89PNG\r\n\x1a\n" and int.from_bytes(ico[14:18], "little") == len(ico) - 22
    pixels = zlib.decompress(touch[touch.index(b"IDAT") + 4:-16])
    assert len(pixels) == 180 * (1 + 180 * 4) and pixels[1:5] == b"\x11\x22\x33\xff" and pixels[90 * 721 + 1 + 90 * 4:][:4] == b"\xff" * 4, "the colour to the corner, and white in the middle"
    meta = json.loads((root / "site" / "data" / "meta.json").read_text(encoding="utf-8"))
    assert meta["site"] == {"title": "T"}
    assert export.export(conn, cfg, root, dry=True) == []
    cfg.site["colors"] = {}
    assert sorted(export.export(conn, cfg, root, dry=True)) == [("write", name) for name in ("apple-touch-icon.png", "favicon.ico", "icon.svg", "theme.css")]
    conn.close()


def test_check_reports_a_bad_colour(tmp_path, capsys):
    root, cfg, conn = seed_archive(tmp_path / "arch")
    conn.close()
    toml = root / "vodlore.toml"
    assert report.check(root) == 0
    toml.write_text(toml.read_text(encoding="utf-8") + '\n[site.colors]\nacent = "#112233"\n',
                    encoding="utf-8")
    assert report.check(root) == 1
    assert "did you mean 'accent'" in capsys.readouterr().out


# --- make check-site -----------------------------------------------------------

def test_stray_colours_finds_typed_colours_only():
    assert checksite.stray_colours(":root { --bg: #000; }\n/* #fff */ .a { color: var(--bg); }") == []
    css = """:root { --bg: #000; }
      #facade { color: var(--red); margin: 0 }
      .a { color: #fff; border: 1px solid rgba(0, 0, 0, .5) }
      @media (min-width: 9px) { .b { background: white } }"""
    assert checksite.stray_colours(css) == [
        "color: #fff", "border: 1px solid rgba(0, 0, 0, .5)", "background: white"]


def test_check_site_passes_the_shell_and_fails_on_a_typed_colour(tmp_path, capsys):
    site = tmp_path / "site"
    shutil.copytree(SITE, site)
    assert checksite.check_site(site) == 0
    assert "aria-current" not in capsys.readouterr().out     # defect D7
    with open(site / "app.css", "a", encoding="utf-8") as f:
        f.write(".x { color: #123456; }\n")
    assert checksite.check_site(site) == 1
    assert "color: #123456" in capsys.readouterr().out


def test_check_site_fails_on_any_other_tidy_warning(tmp_path, capsys):
    site = tmp_path / "site"
    shutil.copytree(SITE, site)
    page = site / "index.html"
    page.write_text(page.read_text(encoding="utf-8").replace(
        '<div class="page"', '<div class="page" sideways="1"'), encoding="utf-8")
    assert checksite.check_site(site) == 1
    assert "sideways" in capsys.readouterr().out


def test_a_page_whose_name_begins_with_a_dash_is_a_page(tmp_path, monkeypatch):
    from vodlore import checksite
    (tmp_path / "-x.html").write_text("<p>")
    ran = []
    monkeypatch.setattr(checksite.subprocess, "run", lambda argv, **k: ran.append(argv) or type("R", (), {"stderr": "", "stdout": "", "returncode": 0}))
    monkeypatch.setattr(checksite.shutil, "which", lambda t: t)
    monkeypatch.chdir(tmp_path)
    checksite.check_site(".")
    assert [a[-1] for a in ran if a[0] == "tidy"] == [str(tmp_path / "-x.html")]
