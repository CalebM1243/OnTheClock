# A short season

`npm run test:season` plays one made-up league through a year as a Sleeper league and as an
ESPN league, on a phone, in a real browser against the real server with a moved clock. At each
moment from the first week on it opens the four tabs, every page under More and the pages elsewhere that say what week
it is, on four phones at once. It takes two to three minutes.
CI splits it between two jobs (`SEASON_HALF=1` and `2`), each looking at every other page.
CI runs it when the League pages or the server code behind them change (`season, short`).

Once, from the repository's root:

    (cd backend && uv sync)
    (cd clients && npm ci && npx playwright-core install chromium && npm run build:dashboard)

It uses ports 8610 and 8611 (`SEASON_PORT` moves both). Nothing leaves the computer: the
server's other requests go to a closed port, and the browser's are blocked.

It fails on a page error, a 4xx or 5xx answer (a 409 is planned), `NaN`, `undefined` or
`[object` on a page, sideways scroll, a missing tab or More row, a week the NFL hasn't got,
words that don't fit the time of year ("this week" after the season, "the season is over"
before it), or a This week page that doesn't say which part of the year it is. The text of
every page is in `test-results/season/`, with a picture of each page that was wrong (CI keeps
them for 7 days when it fails).

| File         | What                                                                          |
| ------------ | ----------------------------------------------------------------------------- |
| `nfl.ts`     | the made-up football, from a fixed seed: invented players, no real results    |
| `league.ts`  | the league: draft, lineups, claims, trades, standings, playoffs               |
| `sleeper.ts` | answers as Sleeper (and Google, to sign in)                                   |
| `espn.ts`    | the same league as the extension would send it after reading ESPN             |
| `before.ts`  | the ESPN league from June to week 1                                           |
| `server.py`  | the real server with its clock moved by `time-machine`                        |
| `season.ts`  | the moments and the run                                                       |
| `pages.ts`   | every page besides the tabs, and when More has no row for it (or is it a tab) |
| `checks.ts`  | what makes a page wrong, and the faults already filed                         |

## Add a page

A page added under More is found by itself (its file in `league/pages/`) and must have a row
under More; where it may not, say why in `pages.ts`. A page elsewhere that says what week it is goes in `ELSEWHERE` there.

## Add a moment

Add a line to `MOMENTS` in `season.ts`: a name, the Chicago time (later than the one above
it, as the server's clock only goes forward), the tabs to open, what This week must say and,
outside the season, `when`.
`follow: true` starts the lineup the page suggests.

## The ESPN league

It has the same teams, players and scores. At each of its moments the run sends what the
extension sends (waivers, history, rivalries) to the same routes, then opens the same pages.
"ESPN Sunday, games on" is read 20 minutes before the pages are opened. Each upload is also
checked against the server's own model of it (`/_model` in `server.py`): the server ignores fields it doesn't know, so a
renamed one would otherwise only leave something out. After the final, both leagues'
standings, points and champion must read the same.

## Before week 1

Five moments take the ESPN league from June to its first week: renewed with no date, a date, a
draft order, drafted with no week yet, then week 1. What is sent is made from a made-up ESPN
answer by the extension's own reader (`before.ts`). No page may show an error card, offer the
extension, or leave out the league's name.

## Known faults

`KNOWN` in `checks.ts` lists filed faults the run would otherwise trip on, each with its issue.
When one is fixed the run fails until you remove its line. Then add a line to `FIXED`, a moment,
or an `expect`, that fails if it comes back.

## Not covered

A live ESPN answer before the season (#244), live drafts, several
people, and alerts to a real phone.
