// Everything this site can do, in one list: "What it can do today" on the page of the ideas and the manual (help.js) are both
// made of it. A new feature gets its line here. `on(a)` says whether this archive has it, `go(a)` gives [address, words, what it
// shows] for each example; `a` comes from archiveFacts(), so no example leads to an empty page. `steps` are what a reader does.
"use strict";

const GROUPS = [["find", word("Find something")], ["look", word("Look around")], ["play", word("Play and watch")], ["keep", word("Keep and share")], ["part", word("Take part")]];

const FEATURES = [
  { id: "search", in: "find", wide: true, icon: "search", name: word("The search field"), what: word("One field for everything: a streamer, a country, a town, a trip, a year, a language, and every word that was said. As many together as you like."), on: (a) => a.newest,
    steps: [word("Type the first letters of a name and press it below the field. It stays in the field."), word("Add the next one. A country and then a year: only streams that fit both are left."), word("Two streamers show the streams in which both are there. A second country, town, trip, year or language takes the place of the first."), word("The number beside a name says how many streams would be left."), word("Now add a word and press Enter: it is looked for only in what was said in these streams."), word("Several words are looked for in this order. Put | between two words to find one or the other."), word("\"@\" lists all streamers. With letters behind it, only those that fit."), word("Not sure what there is? Press the empty field. On a phone press \"Filters\"."), word("The x at a name takes it away, and Backspace in the empty field the last one. \"Clear filters\" takes all of them."), word("With the keyboard: the down arrow goes to the names, Enter takes one, Esc closes them."), word("The address of the page keeps what you chose, so you can send it to somebody.")],
    go: (a) => a.together },
  { id: "streams", in: "find", icon: "film", name: word("Find a stream"), what: word("Type a part of a title or of a chapter, and the list gets shorter while you type."),
    steps: [word("Type into the field on the first page, for example a town or a dish."), word("A chapter that fits stands below its stream. Press it, and the video begins there."), word("Press Enter to look for the same word in everything that was said.")],
    go: () => [["index.html", word("Open the streams")]] },
  { id: "order", in: "find", icon: "list", name: word("The order of a list"), what: word("Newest, oldest, longest, or along the map from east to west."), on: (a) => a.newest,
    steps: [word("Press an order above the streams or above the lines of Words."), word("Press an order a second time to turn it round.")],
    go: (a) => [["index.html?o=long", word("the longest first")], a.lands.length && ["index.html?o=east", word("East to west")]] },
  { id: "with", in: "find", icon: "people", name: word("Who else is in a stream"), what: word("All streams with one guest, and what was said there."), on: (a) => a.people.length,
    steps: [word("Type their name into the search field, on the first page or on Words, and press it below. \"@\" lists all of them."), word("Two names together show the streams in which both are there."), word("The page of a stream says who was there. Press the name for all streams with them."), word("Somebody is missing? \"Who else is here?\" on the page of a stream tells the team.")],
    go: (a) => a.people.slice(0, 3).map((p) => [`index.html?who=${encodeURIComponent(p.name)}`, p.name, a.streams(p.on.length)]) },
  { id: "words", in: "find", icon: "speech", name: word("Find what was said"), what: word("Every word of every stream, each with its second."), on: (a) => a.said,
    steps: [word("Type one word, or some words in a row."), word("Put | between two words to find one or the other."), word("Press the time of a line, and the video opens there."), word("Order the lines by day, by place, or by the stream in which it was said most.")],
    note: word("A program wrote the captions, so a name can be wrong: try how it sounds. Minutes can be left out on purpose, so a word may have been said more often than this site knows."),
    go: (a) => a.tries.map((q) => [`words.html?q=${encodeURIComponent(q)}`, q, q.includes("|") ? word("one or the other") : /\s/.test(q) ? word("words in a row") : word("one word")]) },
  { id: "translated", in: "find", icon: "swap", name: word("Search in English, too"), what: word("Streams in another language are found by their translation."), on: (a) => a.meta.tr,
    steps: [word("Search as always. Below the lines stands \"In translations\"."), word("The page of a stream shows both lines, what was said and what it means.")], note: word("A program translated them. They help you to find a moment, they do not quote anybody."),
    go: (a) => a.tries.slice(0, 1).map((q) => [`words.html?q=${encodeURIComponent(q)}#translated`, q]) },
  { id: "wordmap", in: "find", icon: "globe", name: word("A word on the map"), what: word("Where was it said most? The countries and places glow."), on: (a) => a.onWay,
    steps: [word("Open the map and type a word under \"Words said here\"."), word("The brighter a place, the more often it was said there."), word("Press the place for the lines.")],
    go: (a) => [[`map.html?c=${encodeURIComponent(a.onWay.t.slug)}&q=${encodeURIComponent(a.onWay.word)}`, a.onWay.word, a.onWay.t.title]] },
  { id: "calendar", in: "find", icon: "calendar", name: word("The calendar"), what: word("One square is one week. The stronger its colour, the more hours live."), on: (a) => a.year,
    steps: [word("Press a square for the streams of that week."), word("\"On this day\" beside it shows what happened today in other years.")], go: () => [["index.html#heatmap", word("Open the calendar")]] },

  { id: "stream", in: "look", icon: "film", name: word("The page of a stream"), what: word("The video, its subtitles beside it, the chapters, and what is known about it."), on: (a) => a.newest,
    steps: [word("Press the title of a stream."), word("The subtitles run along. Press a line, and the video jumps there."), word("Type into the field above them to search only in this stream."), word("\"About\" has the country, the town, the trip, the moments, and the same video on other platforms.")],
    go: (a) => [[`stream.html?v=${a.newest.yt || a.newest.id}`, word("The newest stream")]] },
  { id: "map", in: "look", icon: "globe", name: word("The map of the countries"), what: word("Every country that was visited, by day or by how often, and the way between them."), on: (a) => a.lands.length,
    steps: [word("Press a country for its streams and towns."), word("\"Most visited\" colours it from cold to hot."), word("Press the play button, and the whole journey runs over the map, year by year."), word("\"Travelled by\" above the list shows every flight, and the trains, boats and bikes."), word("The gear switches to satellite pictures.")],
    go: (a) => [["map.html?v=countries", word("Open the map")], ["map.html?v=countries&by=streams", word("Most visited"), word("from cold to hot")], ["map.html?v=countries&by=marker", word("Really seen"), word("how much of each country")], ...(a.meta.travel && a.meta.travel.plane ? [["map.html?v=countries&went=plane", word("All flights"), word("from town to town")]] : [])] },
  { id: "country", in: "look", icon: "flag", name: word("A page for every country"), what: word("Its streams, towns, moments, the best of it, and what people want to see there next time."), on: (a) => a.lands.length,
    steps: [word("Press a country on the map, or its name anywhere on this site."), word("\"About\" has sights, food and a photo from a free travel guide. It stays closed until you open it.")],
    go: (a) => a.lands.slice(0, 3).map((r) => [`country.html?c=${r.code}`, r.name, a.streams(r.n)]) },
  { id: "trips", in: "look", icon: "route", name: word("Trips, day by day"), what: word("Each trip with its days, pictures, places, words and challenges."), on: (a) => a.trip && a.meta.recap,
    steps: [word("Choose a trip."), word("Press a day for its streams, or \"show this day on the map\"."), word("On the map press the play button, and the trip runs along its road.")],
    go: (a) => [[`trip.html?c=${encodeURIComponent(a.trip.slug)}`, a.trip.title, word("the newest trip")], a.drawn && [`map.html?c=${encodeURIComponent(a.drawn.slug)}`, a.drawn.title, word("its way on the map")]] },
  { id: "years", in: "look", icon: "calendar", name: word("Years"), what: word("A whole year on one page: days live, countries, the best moments, the words of the year."), on: (a) => a.year,
    steps: [word("Choose a year."), word("\"Show it\" plays the year like a film."), word("\"Save as a picture\" makes one picture to post."), word("The countries with their flags can be copied as text.")],
    go: (a) => [[`year.html?y=${a.year}`, a.year], [`year.html?y=${a.year}&show=1`, word("Show it")]] },
  { id: "numbers", in: "look", icon: "chart", name: word("Numbers"), what: word("Hours, words, days without a pause, goals, counters and challenges."),
    steps: [word("Press a number of a counter to see where it was."), word("\"Suggest a challenge\" writes down one that is missing.")], go: (a) => [[a.meta.years ? "year.html#years-numbers" : "stats.html", word("Numbers of all years")]] },

  { id: "moments", in: "play", icon: "star", name: word("Chosen moments"), what: word("The good parts, chosen by hand. A press on the picture plays it."), on: (a) => a.meta.moments,
    steps: [word("Press a picture."), word("The buttons above choose a kind or a trip.")], go: () => [["moments.html", word("All moments")]] },
  { id: "random", in: "play", icon: "again", name: word("Random moment"), what: word("The dice at the top of every page. It takes a second from any stream."), on: () => features.random !== false && features.player !== false,
    steps: [word("Press \"Random moment\"."), word("\"Another one\" for the next, \"The whole stream\" when you want to stay.")], go: () => [] },
  { id: "row", in: "play", icon: "play", name: word("One word, again and again"), what: word("All times that something was said, played one after another."), on: (a) => a.said && features.player !== false,
    steps: [word("Search for a word."), word("Press \"Play them one after another\"."), word("Tick the good ones and press \"Keep these\" to make a list of them.")], go: (a) => a.tries.slice(0, 1).map((q) => [`words.html?q=${encodeURIComponent(q)}`, q]) },
  { id: "game", in: "play", icon: "globe", name: word("Which country is this?"), what: word("Ten pictures a day, the same for everybody. Tap the globe."), on: (a) => a.meta.guess && features.guess !== false,
    steps: [word("Look at the picture and tap where it is. First the country counts, then the kilometres."), word("Press \"This is my answer\"."), word("Copy the result at the end and compare with others.")], go: () => [["guess.html", word("Play it"), word("a new one every day")]] },
  { id: "doors", in: "play", icon: "play", name: word("More to play"), what: "", on: (a) => (a.meta.doors || []).length, steps: [], go: (a) => a.meta.doors.map((d) => [d.href, d.title, d.text]) },

  { id: "list", in: "keep", icon: "mark", name: word("A list of your own"), what: word("Keep moments, put them in order, play them in a row, send them to somebody."), on: () => features.my_list !== false,
    steps: [word("Press \"Keep\" at a moment or a line."), word("On Moments, under \"My list\": move them up and down, and say how many seconds each one plays."), word("\"Copy the link\" gives the whole list to somebody else."), word("\"Save as a file\" is for whoever cuts a video of it.")],
    note: word("The list lies only in this browser."), go: (a) => [keptList().items.length ? ["moments.html", word("My list")] : a.meta.moments && ["moments.html", word("Open Moments")]] },
  { id: "second", in: "keep", icon: "copy", name: word("A link to the second"), what: word("Send somebody exactly the moment that you mean."), steps: [word("Press \"Copy\" beside a moment or a line."), word("Paste it into a chat. It opens the video at that second.")], go: () => [] },
  { id: "feed", in: "keep", icon: "feed", name: word("New streams as a feed"), what: word("A feed reader tells you when there is a new one."), on: (a) => a.meta.feed, steps: [word("Give this address to your feed reader.")], go: () => [["feed.xml", word("The feed")]] },

  { id: "idea", in: "part", icon: "bulb", name: word("An idea for a country"), what: word("What should be seen there next time? Others can press \"I want to see this\"."), on: (a) => features.send === true && a.lands.length,
    steps: [word("Open the country and press \"I have an idea\"."), word("Log in with Discord."), word("Write a name, one sentence and a link."), word("It is on the page as soon as a moderator says yes.")], go: () => [["country.html?idea", word("Send an idea")]] },
  { id: "change", in: "part", icon: "info", name: word("Correct something"), what: word("A wrong country, a wrong subtitle, a moment or a challenge that is missing."), on: () => features.suggest_changes === true,
    get steps() { return [word("Press the pencil beside a line, or \"Where was it?\", \"Suggest this moment\", \"Suggest a challenge\"."), ...(features.send === true ? [word("Write how it should be, and press \"Send it\". You log in with Discord for it."), word("\"Collect it, send later\" is for many at once: they lie under \"My suggestions\" on Words, with one button for all.")]
      : [word("Write how it should be. You can collect many."), word("Save them as a file under \"My suggestions\" on Words, and send that to the team.")])]; },
    note: word("Nothing changes before the team has said yes."), go: () => [["words.html#suggestions", word("My suggestions")]] },
  { id: "feedback", in: "part", icon: "speech", name: word("Feedback"), what: word("A few lines to the team, without a login."), on: () => features.feedback === true,
    steps: [word("Press \"Feedback\" at the top of any page."), word("What the team answers stands on \"What's new\".")], go: (a) => (a.meta.news ? [["news.html", word("What became of it")]] : []) },
  { id: "language", in: "part", icon: "swap", name: word("Language and light"), what: word("The site in English or Korean, light or dark."), steps: [word("Two buttons at the top right. This browser remembers both.")], go: () => [] },
];

// What the other readers of the manual get: moderators, the streamer, whoever cuts videos, whoever runs the site. `picture` shows
// what a reader can not open, of a streamer who does not exist (scripts/manual_pictures.py).
const ROOMS = [
  { id: "moderators", name: word("For moderators"), what: word("What people send waits in one list, and you say yes or no. This is a picture of it, with made-up people."), on: () => features.send === true, parts: [
    { name: word("Get on the list"), what: word("Whoever runs the site keeps the list of the team. The server knows you by your number at Discord."), steps: [word("Open \"For the team\" at the bottom of any page."), word("Log in with Discord. You see a number."), word("Send that number to whoever runs the site."), word("Load the page again when they have put you on the list. \"Team\" stands at the top from then on.")], go: () => [["team.html", word("The page of the team")]], picture: ["manual-team.jpg", word("The list of the team: an idea with yes, no and change the text, and a correction")] },
    { name: word("Ideas"), what: word("A yes puts an idea on the page of its country at once. A no takes it away, and nobody is told."), steps: [word("Read whether it says when or where somebody will be. If so, press \"Change the text\" and take that out."), word("Press yes or no."), word("\"Undo\" takes the answer back, as long as the page is open and for a day at most.")] },
    { name: word("Corrections"), what: word("Somebody says that a word, a place or a country is wrong, or that something is missing."), steps: [word("Press the link with the time and listen."), word("Yes sends it to whoever runs the site. They see it beside what stands there now, and decide."), word("What a trusted person of the team says about countries and subtitles counts without a second look.")] },
    { name: word("Feedback"), what: word("What people wrote about a page, also without a login."), steps: [word("Read it. An address in it is no link, since anybody can write one."), word("\"Delete\" puts it away, and \"Undo\" brings it back for a day."), word("The answers on \"What's new\" are written by whoever runs the site: tell them what is worth one.")], on: () => features.feedback === true },
    { name: word("Reported"), what: word("Somebody pressed \"Report\" at an idea."), steps: [word("\"Keep it\" or \"Take it away\". Until then it stays on the page.")] },
    { name: word("Somebody only makes trouble"), what: word("Everything of them goes, and nothing more of them comes. They are not told."), steps: [word("Press \"Ignore this person\", then \"Ignore them\"."), word("They stand at the bottom of the list under \"Ignored\", where \"Listen to them again\" takes it back.")] },
    { name: word("Say where a stream was"), what: word("The most useful thing that you can do when nothing waits."), steps: [word("Open a stream and press \"Where was it?\"."), word("Write the country and the towns. On a day at a border also the time from which on it was in the other country, like 2:09:18."), word("Press \"Send it\".")] },
    { name: word("Cut and order"), what: word("Your own list of moments becomes a row of clips, in the order and the length that you want."), steps: [word("Press \"Keep\" on moments, or give lines on Words a tick."), word("Open Moments and press \"Cut and order\" above your list."), word("Pull a picture to another place. Pull the two ends of the bar, or press a word: the piece begins or ends there."), word("\"Undo\" takes back one step after the other."), word("Press \"Save as a file\", and send the file to whoever makes the video.")], on: () => features.my_list !== false, go: () => [["moments.html", word("Moments")]] },
    { name: word("What you can not break"), what: word("Nothing here changes a video, and nothing of the archive is lost."), steps: [word("Whoever runs the site can take back everything that one person said, with one press.")] }] },
  { id: "streamer", name: word("For the streamer"), what: word("Five minutes to look through, and what is worth your word."), parts: [
    { name: word("What this is"), what: word("Everything you said, with its second. The videos stay on your channel, and this site plays them with the player of YouTube."), steps: [word("Search for a word that only you say."), word("Press the time, and the video begins there.")], go: (a) => a.tries.slice(0, 2).map((q) => [`words.html?q=${encodeURIComponent(q)}`, q]) },
    { name: word("Look at this first"), what: word("A year as a film, and the whole journey on a globe."), steps: [word("Press \"Show it\" on the page of a year."), word("Press the play button on the map of the countries.")], on: (a) => a.year, go: (a) => [[`year.html?y=${a.year}&show=1`, a.year, word("the year as a film")], a.lands.length && ["map.html?v=countries", word("The whole journey")]] },
    { name: word("Before a stream"), what: word("What do people want to see in that country?"), steps: [word("Open the page of the country. The idea that most people want stands on top."), word("\"On this day\" on the first page shows where you were today in other years.")], on: (a) => a.lands.length, go: () => [["country.html?idea", word("Ideas for the countries")]] },
    { name: word("While you are live"), what: word("Every page says that you are live, with a link to each place where you are."), steps: [], on: (a) => a.meta.live },
    { name: word("After a trip"), what: word("The page of the trip fills itself with days, streams, places and what was said. Moments and challenges are chosen by people."), steps: [word("Tell somebody of the team which moment has to be there, or press \"Suggest this moment\" in the player.")], on: (a) => a.trip && a.meta.recap, go: (a) => [[`trip.html?c=${encodeURIComponent(a.trip.slug)}`, a.trip.title]] },
    { name: word("What has to go"), what: word("You decide what stands here. Nobody asks you for a reason."), steps: [word("Tell whoever runs the site: a minute, a day, a whole stream, a word, a place, or a person. It is gone with the next update."), word("Or press \"Say what should go\" at the bottom of a page, where the site has it. Only the team reads it, and it never stands on the site."), word("The video on YouTube stays as it is. Only you can change that one.")] },
    { name: word("Pick what comes next"), what: word("On \"Ideas\" stands what this site could do next. Your word decides."), steps: [word("Give whoever runs the site the number that you see on the page of the team."), word("Log in at the bottom of \"Ideas\"."), word("Press \"Yes, do it\", \"Later\" or \"No\" at a card. It counts at once, and the same press takes it back."), word("Only you still see the ones with a no.")], on: () => features.ideas === true && features.send === true, go: () => [["ideas.html#next", word("What could be next")]], picture: ["manual-pick.jpg", word("Three cards with yes, later and no; one of them is picked")] }] },
  { id: "cutters", name: word("For whoever cuts videos"), what: word("From a search to a folder of clips and a timeline. Nobody has to load whole videos."), parts: [
    { name: word("Collect"), what: word("Everything that you keep goes onto one list, in this browser."), steps: [word("Search for a word, or open Moments."), word("Press \"Keep\" at what is good."), word("For one word in all its places: \"Play them one after another\", tick the good ones, then \"Keep these\".")], on: () => features.my_list !== false, go: (a) => [a.meta.moments && ["moments.html", word("All moments")], ...a.tries.slice(0, 1).map((q) => [`words.html?q=${encodeURIComponent(q)}`, q])] },
    { name: word("Order and length"), what: word("On Moments, under \"My list\"."), steps: [word("Move them up and down. This is the order in the video."), word("Write how many seconds each one plays."), word("Play the list once from the beginning: that is your rough cut.")], on: () => features.my_list !== false },
    { name: word("Hand it over"), what: word("\"Copy the link\" shows the list to somebody. \"Save as a file\" is for the clips."), steps: [word("Give the list a name and press \"Save as a file\"."), word("Send the small file to whoever runs the site.")], on: () => features.my_list !== false },
    { name: word("What you get back"), what: word("A folder with one video for each moment, numbered in your order, and a timeline."), steps: [word("Only these seconds are loaded, so a hundred clips are no problem."), word("Import the timeline, a file that ends with .xml, into DaVinci Resolve or Premiere: the clips stand one after another, with picture and sound."), word("Each clip can be made up to five seconds longer at both ends."), word("Another editor? Take the numbered videos from the folder."), word("Keep the file and the folder together.")] },
    { name: word("Every time that a word was said"), what: word("Whoever runs the site can make that in one go, for one year or one trip, too."), steps: [word("Look with \"Words\" how often it was said."), word("Say which word, which years or trips, and how many seconds before and after.")] },
    { name: word("Before you upload it"), what: word("The videos belong to the streamer."), steps: [word("Ask them first, and link the stream. \"Copy\" beside a moment gives you the address with the second.")] }] },
  { id: "operators", name: word("For whoever runs the site"), what: word("The program has a manual of its own with every command. This is what there is."), parts: [
    { name: word("A new archive"), what: word("You name the channel. The program reads titles, chapters and captions, and writes this site as plain files for any web server."), steps: [word("Try it with the made-up archive first: it is there in ten seconds."), word("Then begin with one year. Captions of thousands of videos take days, because YouTube counts requests.")] },
    { name: word("Every day"), what: word("One command gets what is new and writes the site again. A timer can do it, also the upload."), steps: [] },
    { name: word("The desk"), what: word("A page on your own computer for everything that a person decides: countries, places, moments, corrections, guests, ideas and what people sent. Each answer has an \"Undo\"."), steps: [word("It says what comes next, and asks one thing at a time."), word("Nothing is online before you press \"Put them on the site\" and upload it.")], picture: ["manual-desk.jpg", word("The desk asks when a stream went from one country into another")] },
    { name: word("Somebody lives this life"), what: word("Whoever is searchable can be found. The manual of the program has a chapter about it: read it before the first upload."), steps: [word("Look at the page of a new trip as a visitor before you tell anybody about it.")] },
    { name: word("The team"), what: word("A small program on your server takes what people send. Discord says who they are."), steps: [word("Put a moderator on the list with the number that they send you."), word("Tick \"Trusted\" when you know their work. Tick \"Picks ideas\" for the streamer.")] },
    { name: word("Your own look"), what: word("Name, colours, logo, links and pages of your own. Each part of the site can be switched off."), steps: [] },
    { name: word("Keep it safe"), what: word("Everything that a person wrote lies in small text files beside the database. Back up the folder, and try once to bring it back."), steps: [] }] },
];

// What the examples need: the newest year and trip, the countries with the most streams, words worth a try, the guests.
async function archiveFacts(meta, videos, collections) {
  const [{ trips }, top, noted, told, people] = await Promise.all([loadTrips(collections, videos), loadData("words/top.json", null), meta.countries ? loadData("places.json", null) : null,
    meta.recap ? loadData("recap.json", null) : null, meta.people ? loadData("people.json", []) : []]);
  const naming = countryNamer(), dated = Object.values(videos).filter((v) => v.date).sort((x, y) => y.date.localeCompare(x.date));
  return { meta, videos, trips, people, said: Boolean(top && top.words), tries: ((top && top.try) || []).map((t) => t.q), newest: dated[0],
    year: meta.years ? (yearToTell(Object.values(videos).map((v) => v.date)) || {}).year : "", trip: trips.find((t) => t.facts.last), drawn: trips.find((t) => t.days),
    lands: (noted ? countryRows(noted.countries, videos).filter((r) => r.is === "visited") : []).sort((x, y) => y.n - x.n).map((r) => ({ ...r, name: naming(r.code, r.name) })),
    onWay: trips.filter((t) => t.days).flatMap((t) => ((told && told[t.cid] || {}).said || []).map(([w, n]) => ({ t, word: w, n }))).sort((x, y) => y.n - x.n)[0],
    streams: (n) => plural(n, "stream"), together: together(videos, people, noted, trips, told, naming) };
}

// Examples for the search field, each of two names that have streams in common: a guest and a country, two guests, a word and a trip.
function together(videos, people, noted, trips, told, naming) {
  const both = (a, b) => a.filter((id) => b.includes(id)).length, most = (pairs) => pairs.filter((x) => x[2]).sort((x, y) => y[2] - x[2])[0];
  const land = most(people.flatMap((p) => ((noted && noted.countries) || []).map((c) => [p, c, both(p.on, c[4])]))), two = most(people.flatMap((p, i) => people.slice(i + 1).map((r) => [p, r, both(p.on, r.on)])));
  const said = trips.flatMap((t) => ((told && told[t.cid] || {}).said || []).map(([q, n]) => [t, q, n])).sort((x, y) => y[2] - x[2])[0];
  return [land && [`index.html?who=${encodeURIComponent(land[0].name)}&p=${land[1][0]}`, `${land[0].name}, ${naming(land[1][0], land[1][1])}`, plural(land[2], "stream")],
    two && [`index.html?who=${encodeURIComponent(two[0].name)}&who=${encodeURIComponent(two[1].name)}`, `${two[0].name}, ${two[1].name}`, word("both are there")],
    said && [`words.html?q=${encodeURIComponent(said[1])}&c=${encodeURIComponent(said[0].slug)}`, `${said[0].title}, ${said[1]}`, plural(said[2], "time")]];
}

const featuresOf = (a, group) => FEATURES.filter((f) => f.in === group && (!f.on || f.on(a)));

function examplesOf(f, a) {
  return (f.go ? f.go(a) : []).filter(Boolean).map(([href, text, what]) => {
    const li = elem("li"), link = pageLink(href, say(text));
    link.className = "pill";
    if (/^https:/.test(href)) Object.assign(link, { target: "_blank", rel: "noopener noreferrer" });
    li.append(link, what ? elem("span", "side-meta", say(what)) : "");
    return li;
  });
}
