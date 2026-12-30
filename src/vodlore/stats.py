"""The numbers of the stats page, counted by the export (T-040, DESIGN section 17).

Everything counts videos that are on the site: a hidden or taken-out one is in no number.
Trips and countries are not counted here; the page reads their own files."""

import datetime
import re
from collections import defaultdict

from . import elsewhere

RECORDS = 5
LIFE = 90                    # days from the first stream to the last, before "how much of all time" is worth a word
DAY = 86400                  # seconds
DATE = "COALESCE(date_override, stream_date)"
NAME = "data/stats.json"
# "[ Part 3 ]", "(2/4)", "Teil 2": one stream that YouTube holds as several videos
PART = re.compile(r"[\[(]?\s*\b(?:part|pt|teil|parte|partie)\b\.?\s*(\d+)(?:\s*/\s*\d+)?\s*[\])]?"
                  r"|[\[(]\s*(\d+)\s*/\s*\d+\s*[\])]", re.I)


def build(conn, different):
    """The object of stats.json. `different`: how many words the site has. A year says how many
    of its hours have words, so that a year without captions does not look like a silent one."""
    months, days, parts, said = {}, defaultdict(float), defaultdict(list), defaultdict(int)
    videos, seconds, silent, absent, first, last = 0, 0.0, 0, 0, None, None
    words, heard = defaultdict(int), defaultdict(float)
    for vid, title, date, dur, own, n in conn.execute(
            f"SELECT v.id, COALESCE(title_override, title, ''), {DATE}, COALESCE(duration, 0), "
            f"v.youtube_id {elsewhere.OWN}, n_tokens FROM videos v LEFT JOIN tokens t ON t.video_id=v.id "
            "WHERE off_site=0 ORDER BY v.id"):
        videos += 1
        seconds += dur
        silent += n is None and not own
        absent += own
        key, part = stream_of(vid, title, date)
        parts[key].append((part, vid, dur))
        said[key] += n or 0
        year = date[:4] if date else "undated"
        words[year] += n or 0
        heard[year] += dur if n is not None else 0
        row = months.setdefault(year, [[0.0, 0] for _ in range(12 if date else 1)])
        cell = row[int(date[5:7]) - 1 if date else 0]
        cell[0] += dur
        cell[1] += 1
        if date:
            days[date] += dur
            first, last = min(first or date, date), max(last or date, date)
    years = [[y, _hours(sum(m[0] for m in months[y])), sum(m[1] for m in months[y]), words[y],
              _hours(heard[y])] for y in sorted(months)]
    longest = sorted((-sum(d for _, _, d in p), min(p)[1], len(p)) for p in parts.values())
    out = {
        "videos": videos, "streams": len(parts), "hours": _hours(seconds), "first": first, "last": last,
        "words": sum(words.values()), "different": different, "silent": silent, "years": years,
        "months": {y: [_hours(s) for s, _ in row] for y, row in months.items() if y != "undated"},
        "longest": [[vid, round(-dur), n] for dur, vid, n in longest[:RECORDS] if dur],
        "weeks": [[w, _hours(s)] for w, s in
                  sorted(weeks_of(days).items(), key=lambda x: (-x[1], x[0]))[:RECORDS] if s]}
    if absent:
        out["absent"] = absent            # YouTube does not have them; they count in `videos` and in the hours (D-227)
    if told := life_of(days):
        if top := max(said, key=lambda k: (said[k], -min(parts[k])[1]), default=None):
            told["talk"] = [min(parts[top])[1], said[top]] if said[top] else None
        out["life"] = told
    return out


def stream_of(vid, title, date):
    """(what the parts of one stream share, the part's number): the day and the title without
    its part. A video whose title names no part is a stream of its own."""
    m = PART.search(title)
    if not m or not date:
        return vid, 0
    return (date, " ".join(PART.sub(" ", title).split()).lower()), int(m[1] or m[2])


def spread(days):
    """{day: seconds live on it} from {day: seconds of the streams that began on it}. A day has 24 hours, so what is
    over lies on the days after it: a stream of five days fills five."""
    out, rest, day = {}, 0.0, None
    for text in [*sorted(days), None]:
        began = text and datetime.date.fromisoformat(text)
        while rest > 0 and day != began:
            out[day.isoformat()] = min(rest, DAY)
            rest, day = rest - DAY, day + datetime.timedelta(1)
        if text:
            rest, day = max(rest, 0.0) + days[text], began
    return out


def weeks_of(days):
    """{week: seconds}, and no week has more than its 168 hours (`weekHours` in site/wordlib.js). A week in which
    no stream began is left out: it would open an empty list."""
    out = defaultdict(float)
    for day, seconds in spread(days).items():
        out[week_of(day)] += seconds
    return {w: s for w, s in out.items() if w in {week_of(d) for d in days}}


def life_of(days):
    """How much of all time was live, from the day of the first stream to that of the last (D-220), or None for a
    short while: {days of them all, how many of them live, the longest row of live days and the longest pause, each
    as [days, its first, its last], and per month [month, hours live, hours that it has]}."""
    live = spread(days)
    if not live:
        return None
    first, last = (datetime.date.fromisoformat(f(live)) for f in (min, max))
    span = (last - first).days + 1
    if span < LIFE:
        return None
    row, pause, months = [0, "", ""], [0, "", ""], {}
    since, was = first, None                              # when what is now began: a row of live days, or a pause
    for i in range(span + 1):
        day = first + datetime.timedelta(i)
        on = live.get(day.isoformat(), 0) > 0 if i < span else not was
        if was is not None and on != was:
            best, n = row if was else pause, (day - since).days
            if n > best[0]:
                best[:] = [n, since.isoformat(), (day - datetime.timedelta(1)).isoformat()]
            since = day
        was = on
        if i < span:
            month = months.setdefault(day.isoformat()[:7], [0.0, 0])
            month[0] += live.get(day.isoformat(), 0)
            month[1] += 24
    return {"of": span, "days": sum(s > 0 for s in live.values()), "row": row, "pause": pause if pause[0] else None,
            "months": [[m, _hours(s), h] for m, (s, h) in months.items()]}


def week_of(date):
    """'2024-03-05' -> '2024-9': the week columns of the calendar, counted from January 1st
    (`weekOf` in site/wordlib.js)."""
    d = datetime.date.fromisoformat(date)
    return f"{d.year}-{(d.timetuple().tm_yday - 1) // 7}"


def _hours(seconds):
    return round(seconds / 3600, 1)
