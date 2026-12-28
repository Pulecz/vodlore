"""Subtitle parsing + tokenization: parse_json3/parse_vtt dedupe, collapse_repeats,
occurrences, context."""

import argparse
from pathlib import Path

from vodlore.search import context, occurrences
from vodlore.subs import (WORD_RE, _vtt_secs, base_lang, cmd_subs, collapse_repeats,
                          collect_subs, parse_json3, parse_srt, parse_vtt, pick_sub,
                          sub_stem, track_tag)



def _toks(words):
    return [tok.lower().strip().strip(".,") for _, tok in words]


# ---- parse_vtt --------------------------------------------------------------
def test_parse_vtt_reads_inline_word_timing(fixtures):
    words = parse_vtt(fixtures / "rolling.en.vtt")
    # each inline <ts><c>word</c> -> a (start, token); the lead word inherits cue start
    d = dict((round(t, 3), tok) for t, tok in words)
    assert d[3.5] == "through"
    assert d[4.0] == "a"
    assert d[8.5] == "morning"


def test_parse_vtt_skips_hold_cues_and_lead_carryover(fixtures):
    # 'sea' is shown again in a 10ms hold cue + as carryover -> must appear once
    words = parse_vtt(fixtures / "rolling.en.vtt")
    assert _toks(words).count("sea") == 1
    assert _toks(words).count("morning") == 1


def test_parse_vtt_keeps_asr_stutter_raw(fixtures):
    # 'bear<ts>bear.' is two emissions in one line -> raw parse keeps both
    words = parse_vtt(fixtures / "rolling.en.vtt")
    assert _toks(words).count("bear") == 2


def test_vtt_secs():
    import re
    m = re.match(r"<(\d{2}):(\d{2}):(\d{2})\.(\d{3})>", "<01:02:03.500>")
    assert _vtt_secs(m) == 3723.5


# ---- collapse_repeats -------------------------------------------------------
def test_collapse_merges_adjacent_stutter(fixtures):
    words = parse_vtt(fixtures / "rolling.en.vtt")
    collapsed = collapse_repeats(words, 0.5)
    assert _toks(collapsed).count("bear") == 1  # the 0.26s stutter pair -> one


def test_collapse_gap_zero_disables():
    stream = [(0.0, "bear"), (0.2, "bear."), (3.0, "bear")]
    assert len(collapse_repeats(stream, 0)) == 3


def test_collapse_keeps_genuine_repeat():
    # same word > gap apart = genuine, kept
    stream = [(0.0, "go"), (1.0, "go"), (2.0, "go")]
    assert len(collapse_repeats(stream, 0.5)) == 3


def test_collapse_run_within_gap_collapses_to_first():
    stream = [(0.0, "bear"), (0.2, "bear"), (0.4, "bear"), (10.0, "bear")]
    out = collapse_repeats(stream, 0.5)
    assert [t for t, _ in out] == [0.0, 10.0]


def test_collapse_only_direct_neighbours():
    """T-057: with another word between, both were said; the second one used to be lost."""
    said = "the end of the road thank you thank you going to go to"
    stream = [(round(0.1 * i, 1), w) for i, w in enumerate(said.split())]
    assert collapse_repeats(stream, 0.5) == stream
    stutter = [(0.0, "the"), (0.1, "bear"), (0.2, "bear."), (0.3, "the")]
    assert _toks(collapse_repeats(stutter, 0.5)) == ["the", "bear", "the"]


def test_collapse_sees_through_a_sign_but_not_through_a_line():
    assert _toks(collapse_repeats([(0.0, "bear"), (0.1, ">>"), (0.2, "bear")], 0.5)) == ["bear", ">>"]
    lines = [(0.0, "bear"), (0.1, "a bear"), (0.2, "bear")]
    assert collapse_repeats(lines, 0.5) == lines


# ---- censored-marker normalization ------------------------------------------
def test_parse_vtt_normalizes_censor(tmp_path):
    p = tmp_path / "c.en.vtt"
    p.write_text("WEBVTT\n\n00:00:01.000 --> 00:00:02.000\nI think [&nbsp;__&nbsp;] bear\n")
    toks = [tok for _, tok in parse_vtt(p)]
    assert "[censored]" in toks  # the bleep became one token
    # WORD_RE runs on lowercased text (as index/search do) -> 'censored' is searchable
    assert WORD_RE.findall(" ".join(toks).lower()) == ["i", "think", "censored", "bear"]


def test_parse_vtt_censor_token_configurable(tmp_path):
    p = tmp_path / "c.en.vtt"
    p.write_text("WEBVTT\n\n00:00:01.000 --> 00:00:02.000\na [&nbsp;__&nbsp;] b\n")
    toks = [tok for _, tok in parse_vtt(p, censor="_")]
    assert "_" in toks and "[censored]" not in toks  # custom token honored (display-only)


def test_parse_json3_normalizes_censor(tmp_path):
    import json
    p = tmp_path / "c.en.json3"
    p.write_text(json.dumps({"events": [
        {"tStartMs": 1000, "segs": [{"utf8": "bear"}, {"utf8": " [ __ ]"}]}
    ]}))
    toks = [tok.strip() for _, tok in parse_json3(p)]
    assert "[censored]" in toks  # \xa0-filled bracket normalized too


# ---- subs export (clean SRT) + parse_srt + collect_subs precedence ----------
def test_cmd_subs_exports_clean_srt(fixtures, tmp_path):
    out = tmp_path / "work"
    cmd_subs(argparse.Namespace(
        input=str(fixtures / "rolling.en.vtt"), out=str(out),
        format="srt", gap=1.2, collapse_gap=0.5, censor="[censored]"))
    srt = (out / "rolling.srt").read_text()
    assert "<" not in srt  # no inline <ts>/<c> tags survive
    assert "&nbsp;" not in srt and "align:start" not in srt  # no YouTube vtt cruft
    assert "00:00:" in srt and "," in srt.split("-->")[0]  # SRT comma-millisecond timing
    assert srt.lower().count("bear") == 1  # the bear<ts>bear stutter collapsed to one


def test_parse_srt_roundtrip(tmp_path):
    p = tmp_path / "x.srt"
    p.write_text("1\n00:00:01,500 --> 00:00:03,000\nhello there\n\n"
                 "2\n00:00:05,000 --> 00:00:06,000\n[ __ ] world\n")
    ws = parse_srt(p)
    assert ws[0] == (1.5, "hello there")
    assert ws[1][0] == 5.0 and "[censored]" in ws[1][1]  # censor normalized


def test_collect_subs_srt_beats_vtt(tmp_path):
    (tmp_path / "vid.en.vtt").write_text("WEBVTT\n\n00:00:01.000 --> 00:00:02.000\nfoo\n")
    (tmp_path / "vid.srt").write_text("1\n00:00:01,000 --> 00:00:02,000\nbar\n")
    assert collect_subs(tmp_path)["vid"].suffix == ".srt"  # hand-edited srt wins


DUBBED = ["de-DE-orig", "en-orig", "fr-FR-orig", "hi-orig", "id-orig", "it-orig",
          "pt-BR-orig"]  # one auto-dubbed stream in practice/ carries these 7 tracks


def test_pick_sub_original_language_beats_dubbed_tracks(tmp_path):
    paths = [tmp_path / f"vid.{t}.json3" for t in DUBBED]
    assert pick_sub(paths, "en-US").name == "vid.en-orig.json3"     # info.json language
    assert pick_sub(paths[::-1], "hi").name == "vid.hi-orig.json3"  # input order is moot


def test_pick_sub_orig_track_beats_a_stale_plain_tag(tmp_path):
    stale, orig = tmp_path / "vid.en.json3", tmp_path / "vid.ko-orig.json3"
    assert pick_sub([stale, orig]) == orig            # defect D2: no longer shadowed
    assert pick_sub([stale, orig], "ko") == orig
    # an English stream fetched before D-033 has a plain `en` file: the only track wins
    assert pick_sub([stale]) == stale
    assert pick_sub([stale, tmp_path / "vid.en-orig.json3"], "en").name == "vid.en-orig.json3"


def test_pick_sub_hand_edited_srt_and_formats(tmp_path):
    srt, j3, vtt = (tmp_path / "vid.en.srt", tmp_path / "vid.en-orig.json3",
                    tmp_path / "vid.en-orig.vtt")
    assert pick_sub([vtt, j3, srt], "ko") == srt      # a hand edit wins over any language
    assert pick_sub([vtt, j3]) == j3                  # json3 before vtt
    assert pick_sub([tmp_path / "vid.info.json"]) is None


def test_pick_sub_warns_only_when_the_original_is_a_guess(tmp_path):
    said = []
    paths = [tmp_path / f"vid.{t}.json3" for t in ("hi-orig", "en-orig")]
    assert pick_sub(paths, None, said.append).name == "vid.en-orig.json3"
    assert len(said) == 1 and "en, hi" in said[0]
    pick_sub(paths, "en-US", said.append)                       # known: no warning
    pick_sub([paths[0], tmp_path / "vid.en.json3"], None, said.append)  # one -orig track
    assert len(said) == 1


def test_track_tags_and_stems():
    assert track_tag(Path("vid.de-DE-orig.json3")) == "de-DE-orig"
    assert track_tag(Path("vid.srt")) is None
    assert base_lang("de-DE-orig") == "de" and base_lang("en-US") == "en"
    assert sub_stem(Path("vid.de-DE-orig.json3")) == "vid"
    assert sub_stem(Path("Day 5 [abcdefghijk].yue.vtt")) == "Day 5 [abcdefghijk]"


def test_collect_subs_picks_by_the_shared_rule(tmp_path):
    for t in ("en", "ko-orig"):
        (tmp_path / f"vid.{t}.vtt").write_text("WEBVTT\n")
    assert collect_subs(tmp_path)["vid"].name == "vid.ko-orig.vtt"


def test_collect_subs_empty_exits_unless_allowed(tmp_path):
    import pytest
    with pytest.raises(SystemExit):  # search/super: no subs is a user error
        collect_subs(tmp_path)
    assert collect_subs(tmp_path, allow_empty=True) == {}  # index: map-only instance still builds


# ---- parse_json3 ------------------------------------------------------------
def test_parse_json3_dedupes_rolling(fixtures):
    words = parse_json3(fixtures / "day01.en.json3")
    # day01 has a deliberate rolling-dup 'morning'; dedupe keeps the distinct ones
    toks = _toks(words)
    assert toks.count("morning") == 1
    assert "castle" in toks


# ---- occurrences ------------------------------------------------------------
def test_occurrences_single_and_phrase(fixtures):
    words = parse_vtt(fixtures / "rolling.en.vtt")
    assert len(list(occurrences(words, "bear"))) == 2
    phrase = list(occurrences(words, "good morning"))
    assert len(phrase) == 1
    assert phrase[0][0] == 8.01  # 'good' onset


def test_occurrences_empty_query(fixtures):
    words = parse_vtt(fixtures / "rolling.en.vtt")
    assert list(occurrences(words, "   ")) == []


def test_occurrences_alternation_union_longest_wins():
    words = [(0.0, "shut up"), (1.0, "then"), (2.0, "shut your"), (3.0, "wonder"), (4.0, "shut")]
    n = lambda q: len(list(occurrences(words, q)))  # noqa: E731
    got = list(occurrences(words, "shut up|shut your|wonder"))
    assert [round(s, 2) for s, _ in got] == [0.0, 2.0, 3.0]      # union, in stream order
    assert n("shut up|shut your|wonder") == n("shut up") + n("shut your") + n("wonder")  # 1+1+1
    # longest alt wins: the 'shut' inside 'shut up' isn't also counted -> 3, not 4
    assert n("shut up|shut") == 3
    assert n("shut") == 3 and n("shut up") == 1  # single-query behavior unchanged


# ---- context ----------------------------------------------------------------
def test_context_windows_around_span(fixtures):
    words = parse_vtt(fixtures / "rolling.en.vtt")
    ctx = context(words, 8.01, 8.9)
    assert "good" in ctx and "morning" in ctx
