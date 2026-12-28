"""The numbers of the stats page, counted by the export (T-040, DESIGN section 17).

Everything counts videos that are on the site: a hidden or taken-out one is in no number.
Trips and countries are not counted here; the page reads their own files."""

import datetime
import re
from collections import defaultdict

RECORDS = 5
DATE = "COALESCE(date_override, stream_date)"
NAME = "data/stats.json"
# "[ Part 3 ]", "(2/4)", "Teil 2": one stream that YouTube holds as several videos
PART = re.compile(r"[\[(]?\s*\b(?:part|pt|teil|parte|partie)\b\.?\s*(\d+)(?:\s*/\s*\d+)?\s*[\])]?"
                  r"|[\[(]\s*(\d+)\s*/\s*\d+\s*[\])]", re.I)


def build(conn, different):
    """The object of stats.json. `different`: how many words the site has. A year says how many
    of its hours have words, so that a year without captions does not look like a silent one."""
    months, weeks, parts = {}, defaultdict(float), defaultdict(list)
    videos, seconds, silent, first, last = 0, 0.0, 0, None, None
    words, heard = defaultdict(int), defaultdict(float)
    for vid, title, date, dur, n in conn.execute(
            f"SELECT v.id, COALESCE(title_override, title, ''), {DATE}, COALESCE(duration, 0), "
            "n_tokens FROM videos v LEFT JOIN tokens t ON t.video_id=v.id "
            "WHERE off_site=0 ORDER BY v.id"):
        videos += 1
        seconds += dur
        silent += n is None
        key, part = stream_of(vid, title, date)
        parts[key].append((part, vid, dur))
        year = date[:4] if date else "undated"
        words[year] += n or 0
        heard[year] += dur if n is not None else 0
        row = months.setdefault(year, [[0.0, 0] for _ in range(12 if date else 1)])
        cell = row[int(date[5:7]) - 1 if date else 0]
        cell[0] += dur
        cell[1] += 1
        if date:
            weeks[week_of(date)] += dur
            first, last = min(first or date, date), max(last or date, date)
    years = [[y, _hours(sum(m[0] for m in months[y])), sum(m[1] for m in months[y]), words[y],
              _hours(heard[y])] for y in sorted(months)]
    longest = sorted((-sum(d for _, _, d in p), min(p)[1], len(p)) for p in parts.values())
    return {
        "videos": videos, "streams": len(parts), "hours": _hours(seconds), "first": first, "last": last,
        "words": sum(words.values()), "different": different, "silent": silent, "years": years,
        "months": {y: [_hours(s) for s, _ in row] for y, row in months.items() if y != "undated"},
        "longest": [[vid, round(-dur), n] for dur, vid, n in longest[:RECORDS] if dur],
        "weeks": [[w, _hours(s)] for w, s in
                  sorted(weeks.items(), key=lambda x: (-x[1], x[0]))[:RECORDS] if s]}


def stream_of(vid, title, date):
    """(what the parts of one stream share, the part's number): the day and the title without
    its part. A video whose title names no part is a stream of its own."""
    m = PART.search(title)
    if not m or not date:
        return vid, 0
    return (date, " ".join(PART.sub(" ", title).split()).lower()), int(m[1] or m[2])


def week_of(date):
    """'2024-03-05' -> '2024-9': the week columns of the calendar, counted from January 1st
    (`weekOf` in site/wordlib.js)."""
    d = datetime.date.fromisoformat(date)
    return f"{d.year}-{(d.timetuple().tm_yday - 1) // 7}"


def _hours(seconds):
    return round(seconds / 3600, 1)
