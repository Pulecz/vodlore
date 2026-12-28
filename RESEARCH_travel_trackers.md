# RESEARCH: travel trackers (places and achievements)

Status: LIVING inventory (findings only; verdicts live in DESIGN.md "Parity verdicts" and
the decisions ledger).
Last verified: 2026-11-10. Changelog: 2026-11-10 written.
Source: public web pages and app store listings, read through web search summaries on
2026-11-10; one page read in full (tripprof.com, section 2). No code read, nothing cloned.
Licence: behaviour and ideas only; no data is copied from any app or club list.
Identity: apps and clubs with which a traveller marks the countries, regions, cities and
parks visited and counts them against a list.

**vodlore uses none of them.** No tracker app is called, at build time or from the site:
they keep their users' data behind accounts, and the site makes no third-party request
(D-004). vodlore takes their ideas. A GPX file a tracker exports enters like any other
route through `geo import` (DESIGN section 8, M5); which of these apps export GPX is
UNVERIFIED.

## Epistemic tags
Every non-obvious claim carries one: **[Documented]** (official pages, app store
listing), **[Community]** (reviews, forums, press), **[Anecdotal]** (one user),
**[Speculation]**.

## Verdict legend
Per finding: `vodlore: HAVE / PARTIAL / MISSING / DIFFERENT (evidence)`;
`PROPOSED: ADD <milestone> | REJECT <why> | DEFER <until> | KEEP`. The owner rules
PROPOSED lines in DESIGN; this file is never edited to record a ruling.

---

## 1. The list a count is made against

- NomadMania keeps several lists: "UN" = the 193 full UN members; a 196-country list
  (UN plus Palestine, Taiwan, Kosovo); a master list of 1381 regions; it also carries the
  Most Traveled People (MTP) list. A June 2026 post replaces its "UN+" list with a new
  one, ATLAS. [Documented]
- Travelers' Century Club (TCC): 330 countries and territories as of January 2022, in 12
  regions; 100 to join. The list grows (324 in 2014, 329 in 2019). It includes places that
  are not UN members (Taiwan, Tibet, Palestine) and splits off places such as Alaska.
  [Documented] The provisional threshold is 75 on the club's page and 50 in press.
  [Community]
- Been: when its US list grew from 50 states to 74 entries (territories added), a user's
  "90%" became "54%" and the review complained. [Anecdotal] Lesson: a count is only
  stable against a pinned list.
- vodlore: PARTIAL (DESIGN section 19 shows "34/195" and names no list).
  PROPOSED: ADD M7: one pinned country list as a data file; the count names its list.

## 2. What counts as a visit

- TCC: even the shortest stop counts once the traveller leaves the aircraft; airport
  transfers count; the club discourages "touch and go" collecting. [Community, quoting
  the club]
- MTP: airport transfers do not count. [Documented]
- People collecting all 50 US states use tiers: generous (any time on the ground,
  drive-through), standard (step out, even for fuel), strict (sleep there or a real
  visit). Clubs differ: the All Fifty Club lets members set their own rule; the 50
  States Marathon Club needs a race that starts or ends in the state. A 2025 poll: 27%
  of Americans count driving through, 2% count changing planes. [Community]
- vodlore: MISSING. For a streamer the natural evidence is a stream from the place.
  PROPOSED: ADD M7: a stream from the place counts; a layover stream is a transit visit,
  shown apart from the main count.

## 3. Map, globe and percentages

- Been: world map and list, a percentage of the world and of each continent, US
  states; premium adds regions in 25+ countries, cities, airports and a chronological
  map. [Documented] Users ask for provinces outside the US, a "want to visit" list and
  "cities visited out of the total in a country". [Anecdotal]
- Fog of World: the share of the map explored, per country and for the world, with
  levels and achievements. [Anecdotal]
- vodlore: PARTIAL (section 17 `map.html` globe; section 19 choropleth of visited
  countries). PROPOSED: ADD M7: per-continent ratios, admin-1 completion (states,
  provinces, prefectures), "cities over N inhabitants in one country". DEFER
  share-of-area explored until GPS routes exist for more than a few trips: it needs
  continuous tracks, which titles cannot give.

## 4. Trip timeline and recap

- Polarsteps tracks the route in the background and draws it on a map; a trip has a
  timeline, notes and photos, and a summary: distance, days, steps, photos, furthest
  point from home, countries. Trip Reels turn a trip into a video; Travel Books print
  it. [Documented: app store; Community: reviews]
- vodlore: PARTIAL (section 19 trip recap, `recap.json`, recap videos authored offline).
  PROPOSED: KEEP; DEFER "furthest point from home" until a home place is configured.

## 5. Stamps, badges and tiers

- Swarm replaced badges with stickers unlocked at venues or by count (one example: a
  first check-in, and fifty check-ins), described as the digital passport stamp; it
  brought back "mayorships" for visiting a place more than anyone else. [Community,
  2014 to 2015 press; may be outdated]
- NomadMania: achievement badges by category, refreshed every two or three months;
  "Series" are named sets of places; UNESCO World Heritage Sites are counted and checked
  by staff for top travellers. [Documented]
- Steam: tiers inside a category (higher tier, harder) help players tell progress
  apart; an unlock percentage measures rarity, not difficulty. [Community]
- vodlore: PARTIAL (section 19 milestones, challenge badges). PROPOSED: ADD M7: tiered
  country-count achievements, named-set completion (continents, regions, the UN
  members), each unlock bound to the moment it happened. REJECT unlock percentages
  (one streamer, no population of players). REJECT mayorships as such (no viewer
  check-ins: no accounts, D-004); KEEP the idea as a statistic, the most-streamed place.

## 6. Place lists as data

- Natural Earth: public domain, credit appreciated, not required. Its admin-1 layer
  (states, provinces) had three columns derived from other sources whose terms were
  unclear; its own advice (2009) was to drop those columns. [Documented]
- GeoNames `cities15000`: every city over 15,000 inhabitants plus capitals, "ca 25.000"
  in its readme (a third party says 33,000+); CC BY 4.0, credit required. [Documented]
- ISO 3166 country and subdivision names ship on this machine with the `iso-codes`
  package (`/usr/share/iso-codes/json/`); the measurement below used them. [Documented]
- Parks and heritage lists: not searched. UNVERIFIED which list and licence.
  MEASURE: search for a national-park and a UNESCO list with a clear licence when M7 is
  planned.
- vodlore: MISSING. PROPOSED: ADD M7: each list a pinned data file with its own D-row.

## 7. vodlore-only (what the trackers lack)

- Every visit and every achievement has evidence: a moment in a recorded stream, one
  click away (section 19 funnel principle). The trackers record a claim, not a moment.
- Retroactive: nine years of titles already name places; nobody has to log anything
  during a trip.
- Words meet places: "most said word per country" (section 19), supercuts of every
  arrival.
- The record survives a deleted video as text (section 19, deletion resilience).

## Measured (practice archive, 2026-11-10)

Read-only queries on `practice/archive.db`, titles only, aggregate counts, rounded here.
Flags matched as regional-indicator pairs; country names from ISO 3166-1 plus ten common
short forms (USA, Korea, Taiwan, UK, ...); subdivision names from ISO 3166-2, five letters
or more.

| Measure | Count |
|---|---|
| Titles with a flag emoji | about one in six; none in the first years |
| Titles naming a country by flag or name | more than one in three, some dozen countries |
| Titles naming only a subdivision | one in twenty (noisy: Zambia, Cameroon, Uruguay hits are false) |
| Titles naming two or more countries | one in nine |
| info.json files with a `location` field | none |

Two-country titles are often a plan, not a place ("... before I go to Lisbon") or a
route ("Norway to Finland"). The flag of the US Minor Outlying Islands appears 3 times,
probably meant as the US flag. [Speculation]

## Verdict summary

| # | finding | vodlore status | PROPOSED | DESIGN ruling (copied, read only) |
|---|---|---|---|---|
| 1 | a count names its pinned list | PARTIAL | ADD M7 | D-051 |
| 2 | a visit rule, transit apart | MISSING | ADD M7 | D-050 |
| 3 | continent ratios, admin-1, cities over N | PARTIAL | ADD M7 | none yet (O-11) |
| 3 | share of area explored | MISSING | DEFER | none |
| 4 | trip recap | PARTIAL | KEEP | none |
| 5 | tiered and named-set achievements | PARTIAL | ADD M7 | none yet (O-11) |
| 5 | unlock percentages, mayorships | MISSING | REJECT | none |
| 6 | place lists as pinned data files | MISSING | ADD M7 | D-051 (countries); O-11 |
| - | places taken from titles | MISSING | ADD M7 | D-052 |

## Searches run (web, 2026-11-10)

1. `Been app countries visited map continents US states percentage features`
2. `NomadMania regions list how countries counted UN 193 versus TCC versus MTP`
3. `Swarm Foursquare badges stickers levels check-in gamification how it works`
4. `Polarsteps travel tracker stats countries visited world map trip timeline features`
5. `Travelers' Century Club 330 countries and territories list membership rules`
6. `Wandrer.earth Fog of World explored map percentage achievements` (nothing on
   Wandrer itself)
7. `Travelers' Century Club rules what counts as a visit airport transit layover`
8. `NomadMania badges achievements series UNESCO sites travel bucket list counts`
9. `Natural Earth admin 1 states provinces public domain dataset license`
10. `Steam achievements global unlock percentage rarity design tiers progress achievements
    best practices`
11. `GeoNames cities15000 license CC BY population cities dataset download`

Fetched in full: the tripprof.com page of section 2.

## Sources

- Been: <https://apps.apple.com/us/app/680148327>,
  <https://www.pilotplans.com/blog/been-app-review>
- NomadMania: <https://nomadmania.com/lists/>, <https://nomadmania.com/un-atlas/>,
  <https://nomadmania.com/badges/>, <https://nomadmania.com/rankings/>
- TCC: <https://travelerscenturyclub.org/countries-and-territories/>,
  <https://travelerscenturyclub.org/about/history/>,
  <https://travelerscenturyclub.org/2012/11/16/clarifying-country-counts/>,
  <https://en.wikipedia.org/wiki/Travelers%27_Century_Club>
- MTP: <https://mtp.travel/blog/faq>
- Visit tiers: <https://tripprof.com/en/blog/what-counts-as-visiting-a-state/>
- Polarsteps: <https://apps.apple.com/us/app/polarsteps/id947925763>
- Swarm: <https://venturebeat.com/social/foursquares-swarm-attempts-to-bring-back-the-fun-with-stickers-and-challenges/>,
  <https://geoawesomeness.com/foursquare-brings-back-badges-and-mayorships-to-swarm-app/>
- Fog of World: <https://mwm.ai/apps/fog-of-world/505367096>
- Steam: <https://www.cloudspress.com/what-steam-achievement-rarity-percentages-mean-and-how-theyre-calculated/>,
  <https://gamedeveloper.com/design/designing-and-building-a-robust-comprehensive-achievement-system>
- Natural Earth: <https://www.naturalearthdata.com/?p=480>,
  <https://www.naturalearthdata.com/?p=3348>
- GeoNames: <https://wiki.creativecommons.org/wiki/GeoNames>,
  <https://android.googlesource.com/platform/external/geonames/+/7a853d30915d91f323de5649b130afbd00e609de/export/dump/readme.txt>
