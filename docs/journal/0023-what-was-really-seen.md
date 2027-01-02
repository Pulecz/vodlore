# 0023 - What was really seen, and trips that nobody marked

- **Date:** 2027-01-02
- **Commits:** this commit
- **Tier:** 3
- **Decisions:** D-259 to D-288
- **Done when:** each town is a dot, a second way to paint the map says how little of a
  country was seen, and a trip is on the list before anybody wrote it down.

> Plain English for someone who does not read Python or JavaScript fluently.

## What + why
This copy stood at 0.6.0.dev17. What came since then:

| part | what is new |
|---|---|
| Map | every town is a dot; "Really seen" turns the world black and white and paints only 60 km, or 1 km, around the streamer; "Travelled by" shows flights as bows, and trains, buses, cars, scooters, bikes and boats at their town |
| Trips | found by the program from titles and days, marked as found until a person looked, and corrected with one press |
| Search | one field for names of every kind and for text; it offers the other spellings of a name, and says where a word stands that no caption has |
| Streams | who else was there, where it was, what a free travel guide says about the place |
| Ideas | a page with what the site can do, what could be next, and a form |
| For the team | country and towns with one press; the program asks again when a title speaks against what was confirmed |
| Safety of the data | an older program stops before it writes over the site of a newer one |

**One town used to colour a whole country.** That is how everybody counts, so the number
of countries stays. The second way to paint says what the number hides: a large country is
at a few percent even after many visits.

**A guess may show, when it says that it is one.** Trips that wait for a person to write
them down are missing for years. So the program writes its guess into a file once, the
page marks it, and from then on the file is the truth. Two things are never guessed in
public: a private place, and a country for the first time.

**A line that nobody recorded is not drawn.** Between two towns an icon says how it went
on. A chapter tells it, or a distance that only a plane can do in the time.

## Concepts explained
- **A marker with a width.** Around each town lies a circle, and along a known way a band.
  What they cover together, cut with the outline of the country, is its percentage. Circles
  that lie on each other count once.
- **Reading a chapter for a ride** needs more words that say no than words that say yes.
  "Boat tour", "train museum" and "flying a drone" are no journeys. The list of both is in
  `src/vodlore/ways.py`, and the tests hold examples for each.

## Assumptions + risks  (the postmortem ledger)
- **Assumed:** titles say where a stream was. **Would break if:** somebody names streams
  after games or jokes; then the desk asks more, and finds fewer trips.
  **DESIGN bet:** D-283.
- **Assumed:** 60 km is a generous width everywhere. **Would break if:** it is read as a
  fact; it is one number for all countries, chosen by looking. **DESIGN bet:** D-286.

## How to verify
`make test`, `make test-browser`, and `make demo` for a site with made-up streams.
