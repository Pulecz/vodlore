// "How this site works" (D-212): a short part for each page that this archive has, with examples to press. Every
// example comes from the archive, so none of them leads to an empty page. The bottom of every page leads here.
"use strict";

(async function () {
  const [meta, videos, collections] = await Promise.all(["meta", "videos", "collections"].map((n) => loadData(`${n}.json`)));
  mountPage(meta, "How this site works", collections);
  const [{ trips }, top, noted, told] = await Promise.all([loadTrips(collections, videos), loadData("words/top.json", null),
    meta.countries ? loadData("places.json", null) : null, meta.recap ? loadData("recap.json", null) : null]);
  const host = document.getElementById("parts"), at = encodeURIComponent, said = top && top.words, some = Object.values(collections);
  const year = meta.years ? yearToTell(Object.values(videos).map((v) => v.date))?.year : "", trip = trips.find((t) => t.facts.last), drawn = trips.find((t) => t.days);
  const lands = noted ? countryRows(noted.countries, videos).filter((r) => r.is === "visited").sort((a, b) => b.n - a.n) : [], naming = countryNamer();

  // `examples`: [address, text, what it shows]; one that this archive does not have is false.
  function part(title, texts, examples = []) {
    const box = elem("section", "panel help-part"), list = elem("ul", "to-press");
    box.append(elem("h3", "", title), ...texts.filter(Boolean).map((t) => elem("p", "", t)));
    for (const [href, text, what] of examples.filter(Boolean)) {
      const li = elem("li"), a = pageLink(href, text);
      a.className = "pill";
      if (/^https:/.test(href)) Object.assign(a, { target: "_blank", rel: "noopener noreferrer" });
      li.append(a, what ? elem("span", "side-meta", what) : "");
      list.append(li);
    }
    if (list.childElementCount) box.append(list);
    host.append(box);
  }

  // the idea, the same for every streamer; the parts below are what this archive has
  const idea = elem("section", "panel help-idea"), steps = elem("ol");
  // the word that was said most among the unusual ones of a trip with a route: it surely glows there
  const onWay = trips.filter((t) => t.days).flatMap((t) => ((told && told[t.cid] || {}).said || []).map(([word, n]) => ({ t, word, n }))).sort((a, b) => b.n - a.n)[0];
  for (const [title, text, link] of [
    [say("A tool reads a channel"), say("Somebody points it at a YouTube channel. It notes every video: the day, the title, the length and the chapters.")],
    [say("It gets the words"), say("It fetches the captions of each video. Where a video has none, a program listens to the sound and writes them. The videos themselves stay on YouTube.")],
    [say("Every word has its second"), say("So one search goes through years of video, and each line that it finds opens the video right there.")],
    [say("Many moments, one video"), say("What was found plays one after another, and the tool can cut it into one compilation.")],
    [say("The map"), say("Where the route of a trip is known, the map has its places and the way between them. A word glows where it was said most."),
      onWay && [`map.html?c=${at(onWay.t.slug)}&q=${at(onWay.word)}`, say("\"{word}\" on the map", { word: onWay.word })]]]) {
    const li = elem("li");
    li.append(elem("b", "", title), elem("p", "", text));
    if (link) li.append(Object.assign(pageLink(...link), { className: "pill" }));
    steps.append(li);
  }
  idea.append(elem("h3", "", say("The idea")), steps);
  host.before(idea);

  part(say("Find a stream"), [say("Type into the field on the first page. It finds titles and chapters while you type."),
    say("Year, language and the other filters make the list shorter. In the calendar one square is one week.")],
  [year && [`index.html?y=${year}`, yearName(year), say("the streams of one year")], trip && [`index.html?c=${at(trip.slug)}`, trip.title, say("the streams of one trip")]]);

  if (said) {
    const what = (q) => say(q.includes("|") ? "one or the other" : /\s/.test(q) ? "words in a row" : "one word");
    part(say("Find what was said"), [say("Every line that was found opens the video at its second. Tick some lines to keep them."),
      say("The words come from captions that a program wrote, so a name can be wrong.")], (top.try || []).map(({ q }) => [`words.html?q=${at(q)}`, q, what(q)]));
  }

  if (lands.length) {
    part(say("The countries"), [say("On the globe every visited country has a colour. Press one to see its towns, its streams and what was seen there.")],
      [["map.html?v=countries", say("Open the globe")], ["map.html?v=countries&by=streams", say("Most visited"), say("from cold to hot")], ...lands.slice(0, 2).map((r) => [`country.html?c=${r.code}`, naming(r.code, r.name), plural(r.n, "stream")])]);
  }

  if (meta.recap || drawn) {
    part(say(some.some((c) => c.kind === "trip") ? "Trips" : "Series"), [say("Each has its days one after another, with pictures, places and what happened.")],
      [trip && meta.recap && [`trip.html?c=${at(trip.slug)}`, trip.title, say("the newest trip")], drawn && [`map.html?c=${at(drawn.slug)}`, drawn.title, say("its way on the map")]]);
  }

  if (year) {
    part(say("Years"), [say("A whole year on one page: the days live, the countries and the best moments. \"Show it\" plays the year like a film.")],
      [[`year.html?y=${year}`, yearName(year)], [`year.html?y=${year}&show=1`, say("Show it")], ["year.html#years-numbers", say("Numbers of all years")]]);
  }

  if (meta.moments) {
    part(say("Moments"), [say("Somebody chose these by hand. Press a picture and it plays here."),
      features.random !== false && say("\"Random moment\", at the top of every page, takes one from any stream.")], [["moments.html", say("All moments")]]);
  }

  if (features.my_list !== false) {
    part(say("A list of your own"), [say("\"Keep\" puts a moment on your list. There you put them in order, say how many seconds each one plays, and play them one after another."),
      say("The list lies only in this browser. Its link shows it to somebody else.")], [keptList().items.length ? ["moments.html", say("My list")]
      : meta.moments && ["moments.html", say("All moments"), say("each has a \"Keep\"")]]);
  }

  const game = meta.guess && features.guess !== false, doors = meta.doors || [];
  if (game || doors.length) {
    part(say("To play"), [game && say("The country game has ten questions a day, the same for everybody, so that you can compare.")],
      [game && ["guess.html", say("Which country is this?"), say("a new one every day")], ...doors.map((d) => [d.href, d.title, d.text])]);
  }

  part(say("Something is wrong or missing?"), [features.suggest_changes === true ? say("Press the pencil or \"Suggest a change\" beside a line, a place or a moment. Nothing changes before somebody of the team has said yes.")
    : features.suggest !== false && say("\"Suggest this moment\" copies a line that you can send to the streamer."),
  features.feedback === true && say("\"Feedback\", at the top of every page, sends a few lines to the team. It needs no login."),
  say("Minutes can be left out on purpose, above all where somebody sleeps. So a word may have been said more often than this site knows.")]);
})();
