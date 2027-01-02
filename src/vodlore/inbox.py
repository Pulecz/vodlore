"""The files of the helpers on the admin's desk (T-075, D-131): each change with what stands there
now beside what is suggested, accepted or refused by one press.

An opened file is kept in `data/suggestions/`, as it came. What was answered stands in the
desk's log like every other change, so "Undo" takes an answer back and the change is asked
again. Nothing is accepted that the site would hide: a minute that is held back or taken out, a
place inside a hidden zone.
"""

import difflib, hashlib, json
from pathlib import Path

from . import checks, counters, edits, fixes, found as trips_found, geo, guestlist, moments, nights, people, places, recap, stays, suggestions, takeout, team, towns
from .door import Refused
from .report import EFF_DATE, EFF_TITLE

HIDDEN_PLACE = "This place lies where something is hidden, so it can not go on the site. Better not tell {} why: the reason gives it away."
HIDDEN_MINUTE = "This minute is kept off the site, so the change can not go on it. Better not tell {} why: the reason gives it away."
TAGS = {"subtitle": "Subtitle", "moment": "Moment", "place": "Place", "count": "Count", "challenge": "Challenge", "where": "Where", "with": "With", "trip": "Trip"}

AT_ONCE = {"where": 20, "subtitle": 100, "trip": 50}      # corrections that one look at the server takes without the owner
NEAR = 60                    # seconds: two helpers who count the same thing do not press at the same one


SENT = "sent-"               # how a file begins that came from the server, after a yes of the team (sending.py)


class No(Exception):
    """Why a change can only be refused."""


class Inbox:
    def __init__(self, desk):
        self.desk = desk
        self.folder = Path(desk.root) / suggestions.DIR
        self.maps = {}                       # slug -> (what it was read from, what _map says)

    # --- files ---------------------------------------------------------------------------

    def open(self, asked):
        """Take a file that the operator chose. A file that is not as it should be is not kept."""
        name, text = asked.get("name"), asked.get("text")
        if not isinstance(name, str) or not isinstance(text, str):
            raise Refused(400, "no file")
        name = "".join(c for c in name if c.isprintable())[:80] or "a file without a name"
        try:
            found = suggestions.parse(text)
        except suggestions.Broken as e:
            raise Refused(422, f"{name} was not opened: {e}. Nothing was changed.")
        path = self.folder / f"{hashlib.sha1(text.encode()).hexdigest()[:16]}.json"
        edits._put({path: json.dumps({"name": name, "text": text}, ensure_ascii=False) + "\n"})
        answered = self.desk.edits.answered()
        left = sum(suggestions.key(c) not in answered for c in found["changes"])
        return self.list() | {"said": "" if left else f"Every change in {name} was answered before."}

    def _files(self):
        """[(file name, what is in it)] of the files that were opened, the newest first."""
        out = []
        paths = sorted(self.folder.glob("*.json"), key=lambda p: (-p.stat().st_mtime_ns, p.name)) if self.folder.is_dir() else ()
        for p in paths:
            try:
                box = json.loads(p.read_text(encoding="utf-8"))
                out.append((box["name"], suggestions.parse(box["text"]) | {"id": p.stem, "team": str(box.get("team") or "")}))
            except (OSError, ValueError, KeyError, TypeError, suggestions.Broken):
                continue                            # somebody wrote into it; it was checked when it came
        return out

    def list(self):
        """{"files": [{from, name, of, done, changes}]} of every file with something to answer."""
        answered, out, asked, answers, told = self.desk.edits.answered(), [], set(), [], self.desk.edits.left()
        people = {p["number"]: p for p in self._team()}
        for name, found in self._files():
            voice = people.get(found["team"]) if found["id"].startswith(SENT) else None
            keys = {suggestions.key(c): c for c in found["changes"]}
            left = {k: c for k, c in keys.items() if k not in answered and k not in asked}
            asked |= left.keys()                    # the same change in two files is one question
            who = found["from"] or "somebody"
            if left:
                out.append({"from": who, "name": name, "of": len(keys), "done": len(keys) - len(left),
                            "changes": [self._shown(k, c, who) for k, c in list(left.items())[:20]], "voice": voice and {k: voice[k] for k in ("name", "trusted")}})
            elif f"told:{found['id']}" not in told and not (found["id"].startswith(SENT) and (voice and voice["trusted"] or all(c["kind"] == "where" for c in keys.values()))) and (text := self._answer(found["from"], keys)):
                answers.append({"id": found["id"], "from": who, "name": name, "text": text})
        return {"files": out, "answers": answers}

    def _answer(self, who, keys):
        """What the operator can send back when every change of a file has its answer (T-089). It
        names what was taken. What was not is a number and nothing else: also "not this one"
        would tell where somebody slept (D-131)."""
        log = {k: i for i in self.desk.edits.log() if i.get("answer") and not i["undone"] for k in i["answer"].split("\n")}
        if not keys.keys() <= log.keys():
            return None                                     # answered so long ago that the log forgot it
        taken = [c for k, c in keys.items() if log[k]["files"]]
        lines = [f"Hello{' ' * bool(who)}{who}, thank you for your {'suggestion' if len(keys) == 1 else f'{len(keys)} suggestions'}."]
        if taken:
            lines += ["Taken, and on the site with the next update:", *(f"- {self._told(c)}" for c in taken)]
        if left := len(keys) - len(taken):
            lines.append(f"Not taken: {left}. That is no judgement of your work, and there is not always a reason we can give.")
        return "\n".join(lines)

    def take(self):
        """What a trusted person of the team said about countries, towns and subtitles counts at once, each as a change with
        its Undo, unless something here says something else: then the first page asks (D-235, D-240). It asks about what a
        new one said, too, and about what was taken back once. A file that somebody opened here had no yes. How many."""
        done, never = dict.fromkeys(AT_ONCE, 0), self.desk.edits.answered() | self.desk.edits.undone()
        trusted = {p["number"] for p in self._team() if p["trusted"]}
        for _, found in self._files():
            for c in found["changes"] if found["id"].startswith(SENT) and found["team"] in trusted else ():
                kind, key = c["kind"], suggestions.key(c)
                if kind not in AT_ONCE or key in never or done[kind] == AT_ONCE[kind]:
                    continue
                try:
                    row = getattr(self, f"_{kind}")(c | {"from": found["from"]})
                    if not row["doubt"]:
                        row["write"](self._how(found, key))
                        never.add(key)
                        done[kind] += 1
                except (No, Refused):                    # the desk shows it, with the reason
                    continue
        if done["trip"]:
            self.desk.reread()
        elif done["where"]:
            self.desk.reread_ticks()
        return sum(done.values())

    def _team(self):
        try:
            return team.team(self.desk.root)
        except team.Broken:                              # the page of the team says it; until then nobody is trusted
            return []

    def _how(self, found, key):
        """What the log keeps of who said a change: the sender by name, and whose yes of the team it has, by number."""
        voice = next((p["name"] for p in self._team() if p["number"] == found["team"]), None)
        return {"by": f", from {found['from'] or 'somebody'}", "answer": key} | ({"group": f"{edits.TEAM}{found['team']}", "voice": voice} if voice else {})

    def _change(self, asked):
        want = asked.get("key")
        for _, found in self._files():
            for c in found["changes"]:
                if suggestions.key(c) == want:
                    return c, found
        raise Refused(404, "no such suggestion")

    # --- one change ------------------------------------------------------------------------

    def _shown(self, key, c, who):
        row = {"key": key, "tag": TAGS[c["kind"]], "where": "", "video": c.get("video"), "t": c.get("t"), "note": c["note"], "why": None}
        try:
            row |= getattr(self, f"_{c['kind']}")(c | {"from": who})
        except No as e:
            row |= {"before": e.args[1], "after": e.args[2], "where": e.args[3], "why": e.args[0].format(who)}
        row.pop("write", None)
        return row

    def accept(self, asked):
        c, found = self._change(asked)
        key, who = suggestions.key(c), found["from"] or "somebody"
        if key in self.desk.edits.answered():
            raise Refused(409, "This change was answered already.")
        try:
            write = getattr(self, f"_{c['kind']}")(c | {"from": who})["write"]
        except No as e:
            raise Refused(409, e.args[0].format(who))
        write(self._how(found, key))
        if c["kind"] == "where":
            self.desk.reread_ticks()
        elif c["kind"] == "trip":
            self.desk.reread()
        return self.list()

    def refuse(self, asked):
        c, found = self._change(asked)
        what = _spot(c["parts"], c["towns"] or ()) if c["kind"] == "where" else c.get("now") or c.get("title") or c.get("name") or c.get("trip") or (self._name_of(c) if "counter" in c else f"nobody said \"{c['was']}\"")
        self.desk.edits.make(f"Refused: {TAGS[c['kind']].lower()} \"{_short(what)}\", from {found['from'] or 'somebody'}", [], answer=suggestions.key(c))
        return self.list()

    # Each of these gives {before, after, where, write}, or raises No(why, before, after, where).

    def _subtitle(self, c):
        plain = [[c["was"], False]], [[c["now"], False]]
        where = self._stream(c, *plain)
        yid = c["video"]
        try:
            _, words, text, _ = self.desk._stream(yid)
            have = fixes.entries(text)
        except (Refused, fixes.Broken) as e:
            raise No(f"{e}", *plain, where)
        pieces = fixes.split(words)
        found = fixes.shown(pieces, sorted(have), c["t"], c["was"])
        if not found:
            raise No("These words do not stand there any more: the captions or their corrections changed since.", *plain, where)
        a, b, lead, tail = found
        spans, _ = fixes.find(pieces, sorted(have))
        drop = [have[f] for f, (i, j) in spans.items() if i < b and a < j]
        new = fixes.of_line(pieces, a, b, " ".join([*lead, c["now"], *tail]))

        def write(how):
            self.desk.write_fixes(yid, drop, new, **how)
        return {"before": _marked(c["was"], c["now"]), "after": _marked(c["now"], c["was"]) if c["now"] else [["nobody said this", True]],
                "where": where, "write": write, "doubt": self._yours(yid, drop)}

    def _yours(self, yid, drop):
        """Why a line waits that has a correction already which nobody of the team made: that one is the owner's own."""
        if not drop:
            return None
        theirs = self.desk.edits.team_fixes().get(yid, ())
        mine = [e for e in drop if fixes.one(e) not in theirs]
        return f"you corrected this line yourself, \"{_short(mine[0]['was'])}\" is \"{_short(mine[0]['now'])}\" now." if mine else None

    def _moment(self, c):
        old = None
        try:
            for b in edits.KINDS["moment"].entries(edits._text(self.desk.root / moments.FILE) or ""):
                if b.get("video") == c["video"] and moments.seconds(b.get("t")) == c["t"]:
                    old = b
        except (*edits.BROKEN, Refused) as e:
            raise No(f"{moments.FILE} can not be read: {e}. Correct it by hand first.", [["", False]], [[c["title"], True]], "")

        def told(title, seconds, tags):
            return [[title, True], [", ".join(["", *([f"{seconds} seconds"] if seconds else []),
                                               *([f"tag{'s' * (len(tags) > 1)}: {', '.join(tags)}"] if tags else [])]), False]]
        after = told(c["title"], c["seconds"], c["tags"])
        before = [["nothing here", False]] if old is None else [[s, False] for s, _ in told(old["title"], old.get("clip"), old.get("tags", []))]
        where = self._stream(c, before, after)
        new = {"video": c["video"], "t": fixes.clock(c["t"]), "title": c["title"]} | ({"tags": c["tags"]} if c["tags"] else {})
        if old and old.get("start"):
            new["start"] = True
        if self.desk.cfg().clips_on_page:          # without own clips on the site nobody asked for one
            new["clip"] = c["seconds"]
        elif old and "clip" in old:
            new["clip"] = old["clip"]

        def write(how):
            by = how.pop("by")
            self.desk.edits.make(f"Moment: \"{_short(c['title'])}\"{by}", [("moment", str(moments.FILE), [old] if old else [], [new])], index=True, **how)
        return {"before": before, "after": after, "where": where, "write": write}

    def _place(self, c):
        far = nights.gap_km(c["at"][::-1], (c["lng"], c["lat"]))
        moved = f"moved {_far(far)} {_compass(c['at'], (c['lat'], c['lng']))}" if far >= 0.005 else ""
        before = [[c["of"], False]]
        after = [[c["name"], c["name"] != c["of"]], *([[f", {moved}", False]] if moved else [])]
        if not (found := self._map(c["trip"])):
            raise No("There is no such trip any more.", before, after, "")
        title, zones, places = found
        ref = places.get((c["of"], *c["at"]))
        there = ref is not None
        spot = (c["lng"], c["lat"])
        # what the site shows already gives nothing away where it stands; everything else must
        # lie outside every zone, and no name may say that somebody slept there
        if zones.holds(spot) and (moved or not there) or nights.is_bed(c["name"], near=zones.holds(spot)):
            raise No(HIDDEN_PLACE, before, after, title)
        if not there:
            raise No("This place is not on the site any more.", before, after, title)

        def write(how):
            self.desk.place({"trip": c["trip"], "ref": ref, "do": "save", "name": c["name"], "lat": c["lat"], "lng": c["lng"]}, **how)
        return {"before": before, "after": after, "where": title, "write": write}

    def _counter(self, c, found):
        """The counter that a helper's file means: by its id on the site, or as files from before D-170 say it."""
        with self.desk.db() as conn:
            return next((x for x in found if c["counter"] in (counters.site_id(conn, x["id"]), x["id"])), None)

    def _name_of(self, c):
        """The name of that counter as the site shows it, for this goes into the answer to the helper; not of one that the
        site does not show."""
        try:
            one = self._counter(c, counters.parse(edits._text(self.desk.root / counters.FILE) or "")[0])
        except counters.Broken:
            one = None
        with self.desk.db() as conn:
            return one and one["show"] and takeout.clean(one["name"], takeout.blocked_of(conn)) or "a counter"

    def _told(self, c):
        if c["kind"] == "subtitle":
            return f"\"{c['was']}\" is now \"{c['now']}\"" if c["now"] else f"\"{c['was']}\" is gone, nobody said it"
        if c["kind"] == "count":
            return f"one more for \"{self._name_of(c)}\""
        if c["kind"] == "where":
            return f"where it was: {_spot(c['parts'], c['towns'] or ())}"
        if c["kind"] == "with":
            return f"{c['name']} is in a stream"
        if c["kind"] == "trip":
            return f"the trip {c['title'] or c['trip']}, {c['first']} to {c['last']}" if c["is"] else f"{c['trip']} is no trip"
        return f"the {c['kind']} \"{c['name' if c['kind'] == 'place' else 'title']}\""

    def _count(self, c):
        plain = [["", False]], [["counts once more", True]]
        where = self._stream(c, *plain)
        try:
            found, counts = counters.parse(edits._text(self.desk.root / counters.FILE) or "")
        except counters.Broken as e:
            raise No(f"{counters.FILE} can not be read: {e}. Correct it by hand first.", *plain, where)
        one = self._counter(c, found)
        if one is None or one["every"]:
            raise No("There is no such counter any more.", *plain, where)
        n = sum(yes for (cid, *_), yes in counts.items() if cid == one["id"])
        sides = [[f"{one['name']}: {n:,}", False]], [[f"{one['name']}: {n + 1:,}", True]]
        if any(yes and cid == one["id"] and yid == c["video"] and abs(t - c["t"]) < NEAR for (cid, yid, t), yes in counts.items()):
            raise No("This was counted already, within a minute of it.", *sides, where)
        try:
            self.desk.counting._may_count(one, c["video"], c["t"])
        except Refused as e:
            raise No(str(e), *sides, where)

        def write(how):
            self.desk.counting.count({"id": one["id"], "video": c["video"], "t": c["t"], "yes": True}, **how)
        return {"before": sides[0], "after": sides[1], "where": where, "write": write}

    def _challenge(self, c):
        bar = f", {c['have']:g} of {c['of']:g} {c['unit']}".rstrip() if c["of"] else ""
        after = [[c["title"], True], [f", {'not finished' if c['status'] == 'open' else c['status']}{bar}", False]]
        before = [["nothing here", False]]
        with self.desk.db() as conn:
            row = ("no trip, for everything",) if c["trip"] == recap.NO_TRIP else conn.execute("SELECT COALESCE(title, slug) FROM collections WHERE slug=?", (c["trip"],)).fetchone()
        if not row:
            raise No("There is no such trip any more.", before, after, "")
        where = self._stream(c, before, after) if c["video"] else row[0]
        try:
            have = recap.parse(edits._text(self.desk.root / recap.FILE) or "")[0]
        except recap.Broken as e:
            raise No(f"{recap.FILE} can not be read: {e}. Correct it by hand first.", before, after, where)
        if any(h[0] == c["trip"] and h[1] == c["title"] for h in have):
            raise No("There is a challenge of this name already. Change it on the page Counters.", [[c["title"], False]], after, where)
        asked = {k: c[k] for k in ("title", "status", "have", "of", "unit")} | {"trip": "" if c["trip"] == recap.NO_TRIP else c["trip"]}
        if not c["of"]:
            asked["unit"] = ""                    # a site from before let "km" stand without its numbers
        if c["video"]:
            asked["link"] = f"https://youtu.be/{c['video']}?t={c['t']}"
        try:
            self.desk.counting.checked(asked)
        except Refused as e:
            raise No(str(e), before, after, where)

        def write(how):
            self.desk.counting.challenge(asked, **how)
        return {"before": before, "after": after, "where": where, "write": write}

    def _with(self, c):
        """Somebody else is in a stream (D-267). A name that is not on the list yet comes with the address of their channel."""
        before, after = [["nobody said so", False]], [[c["name"], True]]
        where = self._stream({**c, "t": -1}, before, after)
        try:
            found = people.parse(text := edits._text(self.desk.root / people.FILE) or "")
        except people.Broken as e:
            raise No(f"{people.FILE} can not be read: {e}. Correct it by hand first.", before, after, where)
        guest = next((g for g in found if c["name"].lower() in {n.lower() for n in (g["name"], *g["titles"])}), None)
        with self.desk.db() as conn:
            rows = [r for r in people.streams(conn) if r[1] == c["video"]]
            blocked = takeout.clean(c["name"], takeout.blocked_of(conn)) != c["name"]
        if blocked or not people.SHORT <= len(c["name"]):
            raise No("This name can not go on the site.", before, after, where)
        if guest and people.where(guest, rows):
            raise No(f"The site says already that {guest['name']} is there.", before, after, where)
        if not guest and not c["link"]:
            raise No("Nobody of this name is on the list of guests, and {} gave no address of their channel.", before, after, where)
        if guest:
            old = next(b for b in edits.KINDS["guest"].entries(text) if b["name"].strip() == guest["name"])
            new, after = guestlist.with_said(old, [c["video"]], True), [[guest["name"], True]]
        else:
            old, new = None, {"name": c["name"], "link": c["link"], "here": [c["video"]]}
            after = [[c["name"], True], [f", new on the list of guests, with the channel {c['link']}", False]]

        def write(how):
            by = how.pop("by")
            self.desk.edits.make(f"{new['name']}: in a stream{by}", [("guest", str(people.FILE), [old] if old else [], [new])], **how)
        return {"before": before, "after": after, "where": where, "write": write}

    def _trip(self, c):
        """Whether a trip that the program found is one, and how it is called (D-283). `doubt`: somebody said it already, or the
        new days belong to another one."""
        def told(b):
            return f"{trips_found.title_of(b)}, {b['from']} to {b['to']}"
        try:
            have = trips_found.read(self.desk.root)
        except trips_found.Broken as e:
            raise No(f"{trips_found.FILE} can not be read: {e}. Correct it by hand first.", [["", False]], [[c["title"] or c["trip"], True]], "")
        old = next((b for b in have if b["slug"] == c["trip"]), None)
        new = trips_found.judged(old, c) if old else None
        after = [[(told(new) + (f", {new['ko']}" if new.get("ko") != old.get("ko") else "") if c["is"] else "no trip") if old else c["title"] or c["trip"], True]]
        if not old or old.get("no"):
            raise No("There is no such trip any more.", [[c["trip"], False]], after, "")
        before, where = [[told(old), False]], trips_found.title_of(old)
        with self.desk.db() as conn:
            if takeout.clean(c["title"], takeout.blocked_of(conn)) != c["title"]:
                raise No("This name can not go on the site.", before, after, where)
            if c["is"] and not trips_found.members(conn, new):
                raise No("There is no stream on these days.", before, after, where)
        others = [trips_found.title_of(b) for b in have if b is not old and not b.get("no") and b["from"] <= new["to"] and new["from"] <= b["to"]] if c["is"] else []
        doubt = ["somebody said already that it is right as it stands."] if old.get("checked") else []
        doubt += [f"some of these days belong to {', '.join(others)}, too."] if others else []
        doubt += ["the name can tell where somebody slept."] if nights.is_bed(c["title"]) else []

        def write(how):
            by = how.pop("by")
            self.desk.edits.make((f"Trip: {told(new)}" if c["is"] else f"No trip: {where}") + by, [("trip", str(trips_found.FILE), [old], [new])], **how)
        return {"before": before, "after": after, "where": where, "write": write, "doubt": " ".join(doubt) or None}

    def _where(self, c):
        """In which country a stream was from when on, and in which towns. `doubt`: what here says something else."""
        yid, new, world = c["video"], [(t, code) for t, code in c["parts"]], places.world()
        after = [[_spot(new, c["towns"] or ()), True]]
        with self.desk.db() as conn:
            vid, length = conn.execute("SELECT id, duration FROM videos WHERE youtube_id=?", (yid,)).fetchone() or (None, None)
            kinds = {"stream": [], "transit": []}
            for code, kind in conn.execute("SELECT country, kind FROM visits WHERE video_id=? ORDER BY country", (vid,)):
                kinds[kind].append(code)
            lies = [(code, name) for code, name in conn.execute("SELECT country, name FROM towns WHERE video_id=? ORDER BY country, name", (vid,))]
            old = places.parts(conn).get(vid) or [(None if i else 0, code) for i, code in enumerate(kinds["stream"])]
            before = [[_spot(old, lies) if old else "nobody has said it yet", False]]
            where = self._stream({**c, "t": -1}, before, after)
            if lost := next((code for _, code in new if code not in world), None):
                raise No(f"There is no country with the code {lost} in the list.", before, after, where)
            if any(t and length and t >= length for t, _ in new):
                raise No("The stream is not that long.", before, after, where)
            named, unknown = [], []
            for code, name in c["towns"] or ():
                meant = towns.named(code, name)
                named += [{"code": code, "name": meant[0].name, "at": [meant[0].lat, meant[0].lon], "videos": [yid]}] if meant else []
                unknown += [] if meant else [f"{name}, {world[code][0]}"]
            doubt = self._against(conn, vid, new, old, None if c["towns"] is None else {(t["code"], t["name"]) for t in named}, lies)
        doubt += [f"Not in the list of towns, and left out: {'; '.join(unknown)}."] if unknown else []

        def write(how):
            asked = {"videos": [yid], "parts": [[t, code] for t, code in new], "codes": [[code, True] for code in kinds["transit"] if code not in {x for _, x in new}], "who": (c["from"] or "somebody")[:40]}
            if self.desk.questions.write(asked | ({} if c["towns"] is None else {"towns": named}), **how) is None:
                self.desk.edits.make(f"It was so already: {_short(_spot(new, ()))}{how['by']}", [], answer=how["answer"])
        return {"before": before, "after": after, "where": where, "write": write, "doubt": " ".join(doubt) or None}

    @staticmethod
    def _against(conn, vid, new, old, named, lies):
        """The sentences of what says something else than `new`: somebody's check, a chapter, the local model."""
        codes, name, out = {code for _, code in new}, lambda x: places.world()[x][0], []
        ticks = {point: checks.holding(conn, point).get(vid) for point in ("countries", "towns", "border")}
        if ticks["countries"] and {code for _, code in old} != codes:
            day, by = ticks["countries"]
            out.append(f"{by} checked it on {day}: {_spot(old, ()) if old else 'in no country'}.")
        elif ticks["border"] and [*old] != new:
            out.append(f"{ticks['border'][1]} looked at the border on {ticks['border'][0]}: {_spot(old, ())}.")
        if named is not None and ticks["towns"] and (gone := [town for code, town in lies if code in codes and (code, town) not in named]):
            out.append(f"{ticks['towns'][1]} said {', '.join(gone)} on {ticks['towns'][0]}.")
        for t, title in conn.execute("SELECT t, title FROM chapters WHERE video_id=? ORDER BY t", (vid,)):
            other = stays.named_in(title or "")
            if other and not other & codes and not stays.NEXT_RE.search(stays.fold(title)):
                out.append(f"A chapter names {name(min(other))}: \"{_short(title)}\", {takeout.clock(int(t))}.")
                break
        row = conn.execute("SELECT country FROM read_where WHERE video_id=? AND certainty='sure' AND country<>''", (vid,)).fetchone()
        return out + ([f"The model on this computer read {name(row[0])}, and is sure."] if row and row[0] not in codes and row[0] in places.world() else [])

    def _map(self, slug):
        """(title, the hidden zones, {(name, lat, lng): how the desk names it}) of the places that
        the site shows of a trip; None without such a trip. A big trip takes a second to read, so
        it is kept until the database or a file behind it changes."""
        root, on = self.desk.root, nights.on(self.desk.cfg())
        behind = ["archive.db", "archive.db-wal", nights.FILE, f"{geo.DIR}/{slug}/{geo.HAND_PLACES}"]
        stamp = on, [p.stat().st_mtime_ns if (p := root / name).exists() else 0 for name in behind]
        if self.maps.get(slug, (None,))[0] == stamp:
            return self.maps[slug][1]
        with self.desk.db() as conn:
            row = conn.execute("SELECT id, COALESCE(title, slug) FROM collections WHERE slug=? AND kind='trip'", (slug,)).fetchone()
            if not row:
                return None
            zones = nights.Zones(conn, nights=on)
            seen = geo.build(conn, None, on, only=row[0]).get(row[0], {"markers": []})["markers"]
        refs = {(p["name"], p["lat"], p["lng"]): p["ref"] for p in self.desk.trip(slug)["places"]}
        places = {k: refs[k] for m in seen if (k := (m["name"], m["lat"], m["lng"])) in refs}
        self.maps[slug] = stamp, (row[1], zones, places)
        return self.maps[slug][1]

    def _stream(self, c, before, after):
        """Where a change belongs, as people say it; No for a minute that no visitor sees."""
        with self.desk.db() as conn:
            row = conn.execute(f"SELECT id, {EFF_TITLE}, {EFF_DATE}, duration, off_site, cuts, held FROM videos WHERE youtube_id=?", (c["video"],)).fetchone()
            if not row:
                raise No("This stream is not in the archive.", before, after, "")
            vid, title, date, length, off, cuts, held = row
            trip = conn.execute("SELECT COALESCE(c.title, c.slug), m.day FROM video_collections m JOIN collections c ON c.id=m.collection_id "
                                "WHERE m.video_id=? AND c.kind='trip' ORDER BY c.id", (vid,)).fetchone()
        where = f"{trip[0]}, day {trip[1]}" if trip and trip[1] is not None else trip[0] if trip else title or date or c["video"]
        spans = [*json.loads(cuts or "[]"), *(json.loads(held)["spans"] if held else [])]
        if off or any(a <= c["t"] < b for a, b in spans):
            raise No(HIDDEN_MINUTE, before, after, where)
        if length and c["t"] > length:
            raise No("The stream is not that long.", before, after, where)
        return where


def _spot(parts, lies):
    """"France, from 2:09:18 on Italy (Sanremo)" for [(second or None, code)] and [(code, town)]"""
    out, world = "", places.world()
    for i, (t, code) in enumerate(parts):
        here = [town for c, town in lies if c == code]
        out += ("" if not i else ", then " if t is None else f", from {takeout.clock(t)} on ") + (world[code][0] if code in world else code) + (f" ({', '.join(here)})" if here else "")
    return out


def _marked(text, other):
    """[[words, whether they are not in the other text]]"""
    a, b = text.split(), other.split()
    out = []
    for op, i, i2, _, _ in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        if i < i2:
            out.append([" ".join(a[i:i2]), op != "equal"])
    return out


def _far(km):
    return f"{round(km * 1000, -1) or 10:.0f} m" if km < 1 else f"{km:.1f} km" if km < 100 else f"{km:,.0f} km"


def _compass(a, b):
    """'to the south' for two (lat, lng) that are near each other."""
    x, y = b[1] - a[1], b[0] - a[0]
    side = ("north" if y > 0 else "south") if abs(y) >= abs(x) else ("east" if x > 0 else "west")
    return f"to the {side}"


def _short(text, most=60):
    return text if len(text) <= most else text[:most - 3].rstrip() + "..."

