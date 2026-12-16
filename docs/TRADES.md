# Trade analyzer

The League page's **Trade analyzer** tab (`/app/league/`) tests a proposed trade before
anyone sends it: pick the players each of two teams would give, and see for both teams

* the change in **best starting-lineup points** over the rest of the regular season,
* the change in **playoff and title odds**,
* the players a side would have to **drop** to fit its roster,
* the players' expected points simply **added up** (shown beside the lineup number).

It is read-only: nothing is ever proposed, sent or changed on Sleeper or ESPN. Every
number is an estimate from this week's projections, and the page says so.

Code: `backend/src/ontheclock/trades/`, routes in `api/trades.py`, page in
`clients/src/league/TradeAnalyzer.tsx` and `trade-load.ts`.

## Routes

| Route | What |
|---|---|
| `GET /api/v1/sleeper/leagues/{id}/trade-league?user=` | Every team (name, record, `mine`) and its players with expected points over the weeks counted. The server reads Sleeper. |
| `POST /api/v1/sleeper/leagues/{id}/trade-analysis` | Body `{teamA, teamB, aGives, bGives}`: the analysis of that trade. |
| `GET /api/v1/espn/leagues/{id}/trade-league` | The same for the ESPN league the extension last sent (404 until it has). |
| `POST /api/v1/espn/leagues/{id}/trade-analysis` | The same, from that kept league. |

ESPN needs the person's own login, so the server never reads ESPN: it keeps (in memory
only, up to a week, deleted with the account) the league the extension's waiver
snapshot described (docs/WAIVERS.md). For the analyzer the snapshot now also carries
each team's **name as ESPN shows it** and its **record** (wins, losses, ties, points for),
and the league's regular-season length and playoff teams. Never a manager's name or
account id. Teams of an older extension that sends no names show as "Team N".

At most 10 players a side; analyses are worked out two at a time, off the event loop,
and give up after 30 seconds (503).

## How the numbers are made

**Lineup points** (`trades/engine.py`). For each week from now to the end of the regular
season, the best legal lineup the roster can field (flex and superflex slots included),
from each player's expected points that week: the waiver helper's numbers
(`waivers/live.py`: this week's projection with the injury status, next week's schedule,
then the season projection per game with a recovering chance to play). Two more things:

* **Missed games.** Each week is played 16 times with each player in or out at random,
  as often as his expected points say, and the best lineup is averaged. So a bench
  player is worth the starts he really gets, not zero. The random draws are fixed per
  player, so two rosters differ only by who is on them.
* **The wire.** Any slot the roster can't fill better is filled at replacement level:
  the average of the 10 best free agents at that position that week. Losing a starter
  costs what he is worth above that.

A side with more players than its roster allows drops, one at a time, the player its
lineup misses least.

**Odds** (`trades/odds.py`). Thousands of simulated rest-of-seasons from the teams'
current records and points: each team's weekly score is its expected lineup points,
times a season-long strength factor (7% spread), plus the week's own swing; games on a
random round-robin of the weeks left; the top teams by wins then points make the
playoffs; the bracket decides the title (`backtest/season.py`'s `champion`). Every
random draw is shared between "before" and "after", so the difference is the trade,
not luck. Not modelled: divisions, a median game, the league's real schedule.

## How far to trust it: the real-trade check

`ontheclock backtest trades` replays every completed two-team trade in crawled Sleeper
league seasons (`sleeper seasons`). For each side, from the week the trade first shows
in the rosters, it compares three numbers over the regular-season weeks left:

* the analyzer's lineup change, with only what was known that week
  (`waivers/knowledge.py`: preseason projection and games so far),
* the players' expected points added up (gets minus gives), same knowledge,
* what the trade really did: the report card's grade (`transactions/grade.py`, best
  lineup by real points with the trade against the same roster without it).

The two engine settings (16 missed-game draws; wire depth 10) were chosen on the tune
part of the split; the test part was run once. Sealed leagues are never read.

2025 crawl of 40 leagues (`/mnt/project-files/waivers/backtest-1215/`), weekly stats
2025, preseason projections 2025, 16 Dec 2026:

| Part | Trades | Forecast | Correlation with real | Names the real winner |
|---|---|---|---|---|
| tune | 64 | analyzer | +0.35 | 65.5% |
| tune | 64 | points added up | +0.38 | 63.8% |
| **test** | **76** | **analyzer** | **+0.24** | **53.7%** |
| **test** | **76** | **points added up** | **+0.29** | **65.7%** |

Before the two settings (no missed-game draws, wire depth 3) the analyzer had +0.15 and
52% on test. A blend (lineup + 0.25 x sum, picked on tune) reached +0.32 but 61% on test,
so it was not adopted.

**Verdict: the lineup view does not beat simply adding up the players' points at
foreseeing what a trade really does.** Both are weak (real results depend on injuries
and on the managers' later moves). So the page shows both numbers side by side, says
"on projected lineup points" rather than naming a winner, and quotes these rates. 76
trades is a small sample; re-run on a bigger crawl (2025 full crawl, 2026 once complete)
before claiming more.

Run it:

```
ontheclock backtest trades --seasons <sleeper seasons dir> --season 2025 \
  --weekly-stats <dir of 2025-wNN.json> --projections <2025 season projections> --part test
```
