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
  discounted (no trade data to measure a discount on).

Rebuild: `ontheclock dynasty trade-fit --adp <dynasty adp tables> --stats <stats folder>
--games 2026=13 --out backend/src/ontheclock/dynasty/trade_chart.json`.

## Checks (all on seasons the fit never saw)

| | 1QB | Superflex |
|---|---|---|
| Player error, held out 2023 (chart vs one flat value) | 84 vs 108 | 101 vs 130 |
| Player error, held out 2024 | 101 vs 128 | 112 vs 146 |
| Made-up trades (1-2 players for 1-3) where the chart and a straight-line chart disagree: chart's side really scored more | 58% (2023), 57% (2024) | 56%, 54% |
| Favored side really scored more, lead 10%+ / 25%+ / 50%+ | 77% / 80% / 85% | 78% / 81% / 86% |
| Lead under 10% | 53% (coin-like: shown as "about even") | 52% |

Rookie picks, one class left out at a time (mean value per round, predicted vs real):
round 1 ranged from 59 to 155 real across classes against 78-106 predicted (1QB): rookie
classes vary a lot, and the page says to read pick values as rough.

Tried and not kept: per-position multipliers on the player curve (1-3% lower held-out
error, unstable by season: RBs +84% one year); a power-law curve (worse than the
exponential on held-out seasons).

## What is not validated

* **Real trades.** The crawl holds drafts, not trades, so the chart has not been checked
  against what real dynasty managers accept. Sleeper league transactions could give that
  (a PC crawl job); not built.
* Seasons past the third count nothing (for young players and picks alike).
* League size: curves are for 12 teams; picks in other sizes are read by overall rookie
  place. Half/standard scoring uses the PPR curves.
