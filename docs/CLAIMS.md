# What public text may claim

One table of what OnTheClock may say about itself in public: the Stats page, the
Strategies page, the guide, the store listing, the README and the front page. It
exists so a stranger can trust the words and so nobody promises what our own tests did
not show.

**The rule.** Public text uses the *May be said* column only. A number on a public page
needs a row here, with the doc that holds its test. If a test changes a row (the January
test of the 2026 leagues, or a new measurement), change this table first, then the
pages.

| Part | May be said | May not be said | Where it is tested |
| --- | --- | --- | --- |
| Lineups | "On past Sleeper leagues, checking before every kickoff gained about 0.9 points a week over managers who check often; about half that with ESPN's lineup spots" | that it wins leagues; that the gain holds without checking before each kickoff | [LINEUP.md](LINEUP.md#how-sure-the-page-says-it-is), [ALERTS.md](ALERTS.md#the-reminder) |
| Draft | "Compared with real managers on past Sleeper drafts", all seasons together, with the range for any season | that it beats sharp drafters; any single season as the headline | [SCOREBOARD.md](SCOREBOARD.md), [BACKTEST.md](BACKTEST.md) |
| Who lasts | how often its percentages came true | any claim about winning | [SCOREBOARD.md](SCOREBOARD.md#pick-prediction-who-the-other-managers-take) |
| Waivers, trades | "Suggestions. Not shown to beat active managers" | any gain | [WAIVERS.md](WAIVERS.md), [TRADES.md](TRADES.md) |

## Numbers on public pages

| Number | Where | Row |
| --- | --- | --- |
| Draft points a season, with its range | Stats page headline, computed over every season in `scoreboard.json` | Draft |
| Seats better off, first place, title shares | Stats page tiles | Draft |
| Pick-prediction hit rates | Stats page | Who lasts |
| About 0.9 points a week, about half under ESPN's lineup spots | guide section 8, How sure line | Lineups |
| Trade analyzer named the winner 60% of the time | guide section 9 | Waivers, trades (no gain claimed) |

## Stats page headline

The first line is the joint result over **all** seasons in
`backend/src/ontheclock/showcase/scoreboard.json`: the seat-weighted mean of the
seasons, with the range for any season printed as large as the number. A single good
season is never the headline; each season shows below it as a smaller tile.
`clients/src/stats/pooled.ts` does the arithmetic.

## Words that never appear

`clients/tests/public-claims.test.ts` fails when public text (guide, privacy, terms and
the other pages, the store listing, the README, the scoreboard and strategies data)
contains: "guaranteed", "beats the experts", "win your league", "proven to win".
This file is the only place those phrases may be written.
