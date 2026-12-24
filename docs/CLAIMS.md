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

## Marketing wording (owner's decision, 24 Dec 2026)

Marketing may say what the app is *for* and show our past results as results, never as a
promise. Allowed, each only with its small print:

* "Built to help you win your league" (also "...your fantasy league", "...your fantasy
  football league") and the question "Will it win me my league?". A purpose, not a result.
* "More trips to the playoffs: 63% with Handcuff's picks, 53% with the manager's own."
  Ad small print: "Replays of 1,200 real Sleeper drafts from 2025 and 2026 (first 13 weeks),
  one team in each, scored on real results, against real Sleeper managers of any skill.
  Same draft spot, no trades or waiver claims for either side." Source:
  [SCOREBOARD.md](SCOREBOARD.md) head to head (63.2% v 51.9% in 2025, 63.2% v 53.9% in 2026,
  600 drafts each).
* "Our picks outscored the manager's own in nearly two out of three drafts", same kind of
  small print, 3,000 drafts, against real Sleeper managers of any skill. Source:
  SCOREBOARD.md advice edge (67% and 62%, 1,500 each).
* "About 0.9 more points a week from your lineup". Small print: "On past Sleeper leagues,
  checking before every kickoff, against managers who check often. About half that with
  ESPN's lineup spots." Lineups row above; source [LINEUP.md](LINEUP.md#how-sure-the-page-says-it-is).

The ad line names who the comparison was with (managers of any skill), which keeps it
true. The longer sentence, "not shown against the most active managers", lives in this
file, the guide and the Stats page, where someone looking for detail will read it.

Not to be said: any title number (a similar gap came mostly from one finish), that it
beats sharp or active managers, any waiver or trade gain, "proven to win", "guaranteed",
"beats the experts", or any other "win your league". The test allows only the two
wordings above.

## Numbers on public pages

| Number | Where | Row |
| --- | --- | --- |
| Draft points a season, with its range | Stats page headline, computed over every season in `scoreboard.json` | Draft |
| Seats better off, first place, playoff shares | Stats page tiles (titles are not a headline) | Draft |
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
contains: "guaranteed", "beats the experts", "win your league", "proven to win", except
the two wordings in Marketing wording. This file is the only place the phrases may be written.
