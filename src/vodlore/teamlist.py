"""The part of the desk's page "Ideas" that knows the server (T-118): who is on the team, how much waits for them, and
"Refresh", which begins with what `vodlore receive sync` does. Without `vodlore receive setup` it is not there. And the
page "Feedback" (T-185), which asks the server each time and keeps nothing here."""

import sqlite3

from . import archive, diary, edits, ideas, places, sending, team
from .door import Refused


class TeamList:
    def __init__(self, desk):
        self.desk = desk

    def _file(self):
        try:
            return edits._text(self.desk.root / team.TEAM) or "", team.team(self.desk.root)
        except team.Broken as e:
            raise Refused(409, f"{team.TEAM} can not be read: {e}. Correct it by hand first.")

    def list(self, query=None):
        if not sending.ready(self.desk.root):
            return {"ready": False}
        said, people, count, gone = team.state(self.desk.root), self._file()[1], {}, {}
        for i in self.desk.edits.log():
            if (group := str(i.get("group"))).startswith(edits.TEAM) and i["files"] and not i["undone"]:
                number = group.removeprefix(edits.TEAM)
                count[number], gone[number] = count.get(number, 0) + 1, i.get("voice") or "somebody"
        listed = [p | {"changes": count.get(p["number"], 0)} for p in people]
        gone = [{"number": n, "name": name, "changes": count[n]} for n, name in gone.items() if all(p["number"] != n for p in people)]
        return {"ready": True, "team": listed, "gone": gone, "told": said["team"] == team.mark(people), "waiting": said["waiting"], "at": said["at"], "ideas": self.desk.cfg().features.get("ideas") is True, "site": sending.site(self.desk.root), "asks": self._asks(said)}

    def feedback(self, asked=None):
        """What people wrote, now. `asked`: one of the presses of the page."""
        if not sending.ready(self.desk.root) or self.desk.cfg().features.get("feedback") is not True:
            return {"ready": False}
        try:
            return {"ready": True, "site": sending.site(self.desk.root)} | sending.heard(self.desk.root, asked or {})
        except sending.Silent as e:
            raise Refused(409, f"The server: {e}.")

    def _asks(self, said):
        """[{id, name, land}] that the team wants to take away and a sync may not."""
        if not said["asks"]:
            return []
        try:
            with self.desk.db() as conn:
                return [{"id": i["id"], "name": i["name"], "land": "this site" if i["country"] == ideas.SITE else places.world()[i["country"]][0]} for i in ideas.known(conn, self.desk.root) if i["id"] in said["asks"]]
        except ideas.Broken as e:
            raise Refused(409, f"{ideas.FILE} can not be read: {e}. Correct it by hand first.")

    def away(self, asked):
        """Yes or no of the owner to one of them."""
        i, yes = asked.get("id"), asked.get("yes")
        if i not in team.state(self.desk.root)["asks"] or not isinstance(yes, bool):
            raise Refused(409, "This was answered already.", ask="reload")
        try:
            with archive.Lock(self.desk.root), self.desk.db() as conn:
                saved = sending.take_away(conn, self.desk.root, self.desk.edits, i) if yes else None
                sending.settle(self.desk.root, i)
        except SystemExit as e:                       # another command works on the archive
            raise Refused(409, str(e))
        return self.list() | {"saved": saved}

    def changes(self, number):
        """What one person changed and what still holds of it, on any day, the newest first (D-240)."""
        return {"changes": [{"id": i["id"], "what": i["what"], "at": i["at"]} for i in self.desk.edits.of(f"{edits.TEAM}{number}")]}

    def back(self, asked):
        """Take back all of one person, or `ids` of it. What something newer stands on stays, and is named."""
        number, ids = asked.get("number"), asked.get("ids")
        if not isinstance(number, str) or not team.NUMBER.fullmatch(number) or not (ids is None or isinstance(ids, list) and all(type(i) is int for i in ids)):
            raise Refused(400, "no such change")
        went, stayed = self.desk.edits.take_back(f"{edits.TEAM}{number}", ids)
        why = self.desk.reread() if went else None
        return self.list() | {"went": len(went), "stayed": [i["what"] for i in stayed], "why": why}

    def person(self, asked):
        """Put somebody on the list, take them off it (`away`: their number), or say whether they are trusted (`trust`:
        their number, `yes`) and whether they pick (`picks`, `yes`). Who is on the list and who picks counts with the next sync, trust at once."""
        text, people = self._file()
        for ask, key, yes, no in (("trust", "trusted", "Trusted", "Not trusted any more"), ("picks", "picks", "Picks ideas", "Does not pick ideas any more")):
            if (one := asked.get(ask)) is None:
                continue
            old = [p for p in edits.KINDS["person"].entries(text) if p.get("number") == one]
            if not old or not isinstance(asked.get("yes"), bool):
                raise Refused(409, "The file changed meanwhile.", ask="reload")
            new = {k: v for k, v in old[0].items() if k != key} | ({key: True} if asked["yes"] else {})
            return self._wrote(f"{yes if asked['yes'] else no}: {old[0]['name']}", old, [new])
        if (away := asked.get("away")) is not None:
            old = [p for p in edits.KINDS["person"].entries(text) if p.get("number") == away]
            if not old:
                raise Refused(409, "The file changed meanwhile.", ask="reload")
            return self._wrote(f"Off the team: {old[0]['name']}", old, [])
        name, number = (asked.get(k).strip() if isinstance(asked.get(k), str) else "" for k in ("name", "number"))
        if not 0 < len(name) <= 60 or diary.visible(name) != name:
            raise Refused(422, "Write a name.", "team-name")
        if not team.NUMBER.fullmatch(number):
            raise Refused(422, "That is the number of a Discord account: 15 to 20 digits. The person reads it on the page team.html of the site after they logged in.", "team-number")
        if any(p["number"] == number for p in people):
            raise Refused(409, "This number is on the list already.")
        return self._wrote(f"On the team: {name}", [], [{"name": name, "number": number}])

    def _wrote(self, what, old, new):
        saved = self.desk.edits.make(what, [("person", str(team.TEAM), old, new)])["id"]
        return self.list() | {"saved": saved}

    def ask(self, asked):
        """What the server has, now; and the team as it stands here goes there."""
        self._file()
        try:
            with archive.Lock(self.desk.root), self.desk.db() as conn:
                done = sending.sync(conn, self.desk.root, self.desk.edits)
        except SystemExit as e:                       # another command works on the archive
            raise Refused(409, str(e))
        except (sending.Silent, team.Broken, OSError) as e:
            raise Refused(409, f"The server: {e}." if isinstance(e, sending.Silent) else f"{e}.")
        except sqlite3.Error as e:
            raise Refused(409, f"The archive's database can not be used now: {e}")
        return {"done": done | {"counted": self.desk.inbox.take()}} | self.list()

