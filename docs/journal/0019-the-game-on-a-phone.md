# 0019 - The game on a phone

- **Date:** 2026-12-30
- **Commits:** this commit
- **Tier:** 3
- **Decisions:** D-237
- **Done when:** on a phone with large text every button is in sight and the
  globe has 60 % of the height; the exact place opens only after the ten countries.

> Plain English for someone who does not read Python or JavaScript fluently.

## What + why
Played on a phone, everything was huge. A picture of the phone's screen showed
three causes on top of each other. The page itself was zoomed, so the button for the answer
was outside. The phone has its text at 130 %, which no test had ever used. And the question
and the answer took so much room that the globe had 40 % of the screen.

The second wish was simpler: no way from the easy game straight into the hard one.

## Concepts explained
- **Large text is a setting of the phone.** The browser multiplies every letter by it, but
  not the distances in pixels. The line with the credit was placed at the lower edge and the
  button 26 pixels above it. With larger letters the credit needed two lines and lay on the
  button, and a press on its middle did nothing.
- **One column instead of distances.** The parts now stand below each other in one column,
  and each one takes the room it needs. The button can not be covered, whatever the text
  does.
- **`touch-action`** tells the browser what fingers may do. `pan-x pan-y` allows moving and
  not zooming. The globe reads the fingers itself, so there two of them still zoom. A page
  that is zoomed already gets the permission back, or nobody could make it small again.
- **What does not fit, goes.** The points and "3 of 10" stand in a box that is one line high
  and cuts off a second one. Where the text is too large, "3 of 10" falls into that second
  line and is gone. Nothing has to be measured.
- **The globe is placed for the small pictures at once.** The large ones lie over it. At the
  first touch they shrink, and the globe stays under the finger.
- **Easy before hard.** The page counts how many of the ten countries have an answer in this
  browser. As long as one is missing, `guess.html?exact` opens the countries.
- **Large text in a test.** `text-size-adjust` in the style of the page makes the browser of
  the tests enlarge the letters as a phone does.

## Assumptions + risks  (the postmortem ledger)
- **How the page got zoomed is not known.** Two fingers of which one is on a picture is the
  likely way; it could not be repeated in the browser of the tests.
- **No iPhone was tested.** The Safari engine for tests does not start on this computer.
- **Other pages were not looked at with large text.** Only their top bar changed: it fits
  into one line at 360 px now.

## How to verify
`make test-browser T=tests/test_guess.py`. On a phone with large text: play one question,
then put one finger on a picture and one on the globe and pull them apart.
