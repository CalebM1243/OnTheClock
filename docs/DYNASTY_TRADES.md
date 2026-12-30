# Dynasty trade value chart

Page: `/app/dynasty/` (link in the dashboard footer). Routes:
`GET /api/v1/dynasty/trade-values?format=1qb|sf` and `POST /api/v1/dynasty/trade-check`
(`api/dynasty.py`). Code: `dynasty/trade_value.py` (chart, trade check),
`dynasty/trade_fit.py` + `dynasty/trade_cli.py` (fitting and checks), curves in
`dynasty/trade_chart.json`.

## The currency

A value is the full-PPR points a player is expected to score **above a starter's
replacement level** (the 12th QB, or 24th in superflex; 30th RB; 36th WR; 12th TE that
season) over the next **three seasons**, summed. A season below the bar counts 0, so
depth is worth about nothing and a three-for-one isn't won by piling up bench players.

## Where the numbers come from

* **Order: the market.** Players are placed by Sleeper's current dynasty draft list
  (`adp_dynasty_ppr` for 1QB, `adp_dynasty_2qb` for superflex), which comes with the
  season projections the server already reads. Earlier work (docs/BACKTEST.md, "Dynasty
  drafts") found nothing that beats the market's order for dynasty value (age curves
  double-count youth), so the chart doesn't try.
* **Spacing: measured.** For the crawl's startup ADP tables of 2021-2024 (about 40,000
  startups), the players at each place were followed through three seasons and
  `scale x exp(-place / decay)` was fitted to what they really scored above the bar
  (2026 stretched from 13 weeks to 17).
* **Rookie picks.** The same three seasons for the rookies taken at each place of the
  2021-2024 rookie-draft ADP tables (about 50,000 rookie drafts), fitted with a sum of two
  decays. An unknown slot is the round's average. Picks a year or two away are not
  discounted (see "Real trades" below).

Rebuild: `ontheclock dynasty trade-fit --adp <dynasty adp tables> --stats <stats folder>
--games 2026=13 --out backend/src/ontheclock/dynasty/trade_chart.json`.

## Checks (seasons the fit never saw)

A check of season T fits only on drafts whose three seasons were all played before T
(`trade_fit.fair_training`: draft season + 3 <= T), so no season it scores is in the
fit. With startups from 2021, that leaves **2024** as the only season that can be checked
(fit on the 2021 startups); 2023 can't be checked fairly yet. The shipped lead rows come
from this check.

| 2024, fit on 2021 startups | 1QB | Superflex |
|---|---|---|
| Player error (chart vs one flat value) | 100.4 vs 128.2 | 111.0 vs 145.5 |
| Made-up trades (1-2 players for 1-3) where the chart and a straight-line chart disagree: chart's side really scored more | 57.0% of 1,425 | 54.6% of 1,273 |
| Favored side really scored more, lead 10%+ / 25%+ / 50%+ | 75.7% / 78.3% / 83.0% | 78.1% / 80.5% / 85.9% |
| Lead under 10% | 54% (coin-like: shown as "about even") | 52% |

(An earlier version also trained on drafts whose seasons overlapped the test, which let
2023 be "checked"; the 2024 numbers barely moved when that was removed.)

Rookie picks, one class left out at a time (mean value per round, predicted vs real):
round 1 ranged from 59 to 155 real across classes against 78-106 predicted (1QB): rookie
classes vary a lot, and the page says to read pick values as rough.

**The 1.01.** Each pick place holds one rookie per class, four in all, so the very top of
the pick curve rests on a handful of players (real 3-season values at the 1.01 / 1.02,
superflex: 2021 264 / 240, 2022 199 / 93, 2023 480 / 0, 2024 288 / 14). Left free, the
superflex fit drops so steeply that the 1.01 is worth twice the 1.02; with one class left
out at a time that steeper curve's error on the top six picks is 136 against 142 for one
that must spread its drop over at least two picks, a gap far inside the noise of four
classes. So the fast decay has a floor of 2 picks (`FAST_DECAYS`): superflex 1.01 231,
1.02 200, 1.03 174; 1QB (unaffected) 254, 192, 147.

Tried and not kept: per-position multipliers on the player curve (1-3% lower held-out
error, unstable by season: RBs +84% one year); a power-law curve (worse than the
exponential on held-out seasons).

## Real trades

Checked on 25 December 2026 on completed dynasty trades from May to August: 13,097 of 2025 and
4,178 of 2026 on Sleeper, and 5,134 of 2019-2020 from the public SafeLeagues set. The measure and
the pass rule were written down first. Players were placed by that month's startup drafts (by the
season's for 2019-2020). The lead is how far one side is ahead on the chart, as a share of the
bigger side, with its 95% range; 0 means the chart prices that kind of trade as managers do.

| Kind of trade | 2025 | 2026 | 2019-2020 |
|---|---|---|---|
| One player for two or more pieces, 1QB | +2% [-2, +6] | -7% [-11, -2] | 0% [-5, +4] |
| The same, superflex | -1% [-3, 0] | -7% [-10, -4] | -6% [-9, -3] |
| Later seasons' picks for players, superflex | +17% [+14, +19] | +17% [+12, +23] | +19% [+11, +26] |
| The same, 1QB | +5% [-2, +12] | +2% [-6, +11] | -3% [-13, +6] |
| This season's picks for players, superflex | -21% [-25, -18] | +8% [+2, +13] | -20% [-28, -11] |
| The same, 1QB | -26% [-33, -19] | -14% [-23, -4] | -20% [-34, -7] |

* **Superflex managers pay about a sixth less for later seasons' picks than the chart says.** The
  trade check says so when a superflex trade holds one. The values stay: in the 2019-2020 trades
  the picks went on to score 85 points above replacement against 65 for the players (+20
  [+3, +35]). That rests on two rookie classes and mostly on 2019.
* **This season's picks follow the strength of the rookie class**, which a fixed curve can't. A
  correction fitted on 2025 failed on 2026 and was dropped.
* Only 18% to 26% of the 2025 and 2026 trades are "about even" on the chart, so a lead doesn't
  mean the other manager would refuse.

## What is not validated

* Seasons past the third count nothing (for young players and picks alike).
* League size: curves are for 12 teams; picks in other sizes are read by overall rookie
  place. Half/standard scoring uses the PPR curves.

## Where a dynasty league meets it

**More, Your dynasty roster** on the League page reads
`GET /api/v1/sleeper/leagues/{id}/dynasty-roster?user=` (`api/dynasty_roster.py`,
`dynasty/roster_value.py`): the user's players with these same values, for superflex when the
league has a superflex or two quarterback spots; their total, and its place among the league's
teams. The total adds the values up as the pages write them, in whole points. A player who is
not on the dynasty list has no value (null, never 0), and draft picks aren't counted. Ages come
from Sleeper's player list, when it is held. Nobody else's players or totals are sent. Sleeper
only. The Board and the cheat sheet say that their tiers rate one season and link to the values
here (issue #1567).

## A trade brought from this season's check (#3200)

On a Sleeper dynasty league, "Check it with dynasty values" puts both sides in the address
(`/app/dynasty/?give=1.2&get=3#trade`): Sleeper ids, digits only, at most 12 a side. The page
fills the sides and checks once; a player with no dynasty value is named, left out, and the
check waits. Names go by the tab's session storage, never the address. ESPN leagues keep the
plain link, since their players have other numbers.

