# A short season

`npm run test:season` plays one made-up Sleeper league at nine moments of a year, on a phone,
in a real browser against the real server with a moved clock. It takes about half a minute.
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
| `server.py`  | the real server with its clock moved by `time-machine`                     |
| `season.ts`  | the moments and the run                                                    |
| `checks.ts`  | what makes a page wrong, and the faults already filed                      |

## Add a moment

Add a line to `MOMENTS` in `season.ts`: a name, the Chicago time (later than the one above
it, as the server's clock only goes forward), the tabs to open and what This week must say.
`follow: true` starts the lineup the page suggests.

## Known faults

`KNOWN` in `checks.ts` lists filed faults the run would otherwise trip on, each with its issue.
When one is fixed the run fails until you remove its line. Then add a line to `FIXED`, a moment,
or an `expect`, that fails if it comes back.

## Not covered

ESPN and the extension, live drafts, several people, and alerts to a real phone.
