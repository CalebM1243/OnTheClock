# A short season

`npm run test:season` plays one made-up league at nine moments of a year as a Sleeper league and
at five of them as an ESPN league, on a phone, in a real browser against the real server with a
moved clock. It takes about a minute.
CI runs it when the League pages or the server code behind them change (`season, short`).

Once, from the repository's root:

    (cd backend && uv sync)
    (cd clients && npm ci && npx playwright-core install chromium && npm run build:dashboard)

It uses ports 8610 and 8611 (`SEASON_PORT` moves both). Nothing leaves the computer: the
server's other requests go to a closed port, and the browser's are blocked.

It fails on a page error, a 4xx or 5xx answer (a 409 is planned), `NaN`, `undefined` or
`[object` on a page, sideways scroll, a missing tab, or a This week page that doesn't say
which part of the year it is. A picture and the text of every page are in
`test-results/season/` (CI keeps them for 7 days when it fails).

| File         | What                                                                       |
| ------------ | -------------------------------------------------------------------------- |
| `nfl.ts`     | the made-up football, from a fixed seed: invented players, no real results |
| `league.ts`  | the league: draft, lineups, claims, trades, standings, playoffs            |
| `sleeper.ts` | answers as Sleeper (and Google, to sign in)                                |
| `espn.ts`    | the same league as the extension would send it after reading ESPN          |
| `server.py`  | the real server with its clock moved by `time-machine`                     |
| `season.ts`  | the moments and the run                                                    |
| `checks.ts`  | what makes a page wrong, and the faults already filed                      |

## Add a moment

Add a line to `MOMENTS` in `season.ts`: a name, the Chicago time (later than the one above
it, as the server's clock only goes forward), the tabs to open and what This week must say.
`follow: true` starts the lineup the page suggests.

## The ESPN league

It has the same teams, players and scores. At each of its moments the run sends what the
extension sends (waivers, history, rivalries) to the same routes, then opens This week, Lineup,
Waivers, Trades and the pages under More, on three phones at once. "ESPN Sunday, games on" is
read 20 minutes before the pages are opened. Each upload is also checked against the server's
own model of it (`/_model` in `server.py`): the server ignores fields it doesn't know, so a
renamed one would otherwise only leave something out. After the final, both leagues'
standings, points and champion must read the same.

## Known faults

`KNOWN` in `checks.ts` lists filed faults the run would otherwise trip on, each with its issue.
When one is fixed the run fails until you remove its line. Then add a line to `FIXED`, a moment,
or an `expect`, that fails if it comes back.

## Not covered

The extension's own reading of ESPN, the ESPN league before its draft, live drafts, several
people, and alerts to a real phone.
