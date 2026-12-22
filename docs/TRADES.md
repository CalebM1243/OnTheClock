# Trade analyzer

The League page's **Trade analyzer** tab (`/app/league/`) tests a proposed trade before
anyone sends it: pick the players each of two teams would give, and see for both teams
one number over the rest of the regular season (the playoffs, once it is over), the trade's **value** to that team:

**value = change in best starting-lineup points + 0.25 x players' points added up**
(gets minus gives),

with both parts shown under it, and any players a side would have to drop to fit its
roster. The blend is shown because it is the forecast measured best on real trades
(below). Playoff and title odds were built too but never measured, so they stay off
the page (end of this file). The page says the number is an estimate and not advice on
whether to accept.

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

**Trade deadline.** `trade-league` also answers `deadlineAt` (ESPN,
`settings.tradeSettings.deadlineDate`, sent by the extension as `tradeDeadline`) or
`deadlineWeek` (Sleeper, `settings.trade_deadline`; 0, 99 or nothing is no deadline).
Sleeper keeps trades open through the last game of that week
([its help page](https://support.sleeper.com/en/articles/2435411-when-is-my-trade-deadline)),
so it has passed once the league is in a later week. The page says when trades close in
the last seven days (ESPN: the day, in the reader's time zone; Sleeper: in the deadline
week), and afterwards that the deadline has passed. The analyzer stays usable and its
numbers don't change. An older extension sends no deadline: the page says nothing.

At most 10 players a side; analyses are worked out two at a time, off the event loop,
and give up after 30 seconds (503). An analysis answers, per side, the players given and
got (each with expected points), `dropped`, `pointsGiven`, `pointsGot`, `pointsDelta`,
`lineupBefore`, `lineupAfter`, `lineupDelta` and `value` (with `sumWeight`, 0.25).

## How the numbers are made

**Players' points** (`trades/points.py`). For each week from now to the end of the
regular season (the playoff weeks when it is over), each player's expected points that
week: the waiver helper's numbers (this week's projection with the injury status, then
points per game with a chance to play; 0 in the team's bye week, from the season's
schedule). For Sleeper the later weeks
come from this season's games (docs/WAIVERS.md, "The form estimate on a live league"); for
ESPN, per game is ESPN's average over the games still to play (docs/WAIVERS.md, "ESPN
leagues"). Added up over the players a side gets, minus those it gives.

Byes come from the schedule (issue #505). Before, the analyzer counted two players
as equal when one still had his bye to come and the other didn't, which in weeks 7 to
11 was 31% to 51% of pairs of NFL teams. When the schedule can't be read, only next
week's bye is known (Sleeper) or none (ESPN). What knowing byes is worth to the waiver
helper (points a week against knowing all of them):

| Byes known | Points a week |
|---|---|
| Next week only (live Sleeper before) | -0.51 [-0.70, -0.31] |
| None after this week (live ESPN before) | -0.37 [-0.60, -0.13] |

On the 2025 league trades, form for later weeks named the winner more often than the
preseason projection (by 0.6 points on the tune part [-2.8, +4.0] and 1.4 on test
[-1.7, +5.0]) and correlated better with the result (0.37 against 0.32, and 0.30 against
0.25): the direction favours form in both parts, but a gain in picking winners is not
proven.

**Lineup points** (`trades/lineup.py`). Each of those weeks, the best legal lineup the
roster can field (flex and superflex slots included), from the same numbers, with two
more things:

* **Missed games.** Each week is played 16 times with each player in or out at random,
  as often as his expected points say, and the best lineups are averaged. So a bench
  player is worth the starts he really gets, not zero. The random draws are fixed per
  player, so two rosters differ only by who is on them.
* **The wire.** Any slot the roster can't fill better is filled at replacement level:
  the average of the 10 best free agents at that position that week. Losing a starter
  costs what he is worth above that.

A side with more players than its roster allows drops, one at a time, the player its
lineup misses least. In leagues that start defensive players, those we can't value
(docs/WAIVERS.md, "Who is never dropped") are never dropped and keep their spots; when
nobody else is left, the side stays over the limit. Position limits are not applied to
trades.

**Value** (`trades/analysis.py`): lineup change + `SUM_WEIGHT` (0.25) x points added up.

## How far to trust it: the real-trade check

`ontheclock backtest trades` replays every completed two-team trade in crawled Sleeper
league seasons (`sleeper seasons`). For each side, from the week the trade first shows
in the rosters, it compares three forecasts over the regular-season weeks left, each with
only what was known that week (`waivers/knowledge.py`: preseason projection and games
so far): the lineup change, the players' points added up, and the blend the page shows,
* what the trade really did: the report card's grade (`transactions/grade.py`, best
  lineup by real points with the trade against the same roster without it).

against

* what the trade really did: the report card's grade (`transactions/grade.py`, best
  lineup by real points with the trade against the same roster without it).

The lineup view's two settings (16 missed-game draws; wire depth 10) and the blend
weight 0.25 were chosen on the tune part of the split; the test part was run once per
candidate. Sealed leagues are never read.

**Full 2025 crawl (16 Dec 2026)**, with the in-season "form" estimate
(`Estimate.FORM`, now the default), scripts and per-trade rows in
`/mnt/project-files/trade-analyzer/form-retest-1216/`. Winner rates bootstrapped by
league; this code reproduces those rows exactly:

| Part | Trades with a clear winner | Forecast | Correlation with real | Names the real winner |
|---|---|---|---|---|
| tune | 9,114 | lineup | +0.34 | 60.6% |
| tune | 9,114 | points added up | +0.28 | 61.0% |
| tune | 9,114 | blend (0.25) | +0.36 | 62.0% |
| **test** | **13,403** | **lineup** | **+0.30** | **62.0%** |
| **test** | **13,403** | **points added up** | **+0.22** | **61.7%** |
| **test** | **13,403** | **blend (0.25)** | **+0.30** | **63.2%** |

Blend minus sum on test: **+1.6 points [+1.0, +2.2]**. With the older "simple" estimate
the blend also beats the sum (60.6% -> 61.8%, +1.2 [+0.5, +1.9]), so the gain does not
hang on one projection method. Lineup alone vs sum: +0.3 [-0.5, +1.2], no clear gain.
Tune weights, winner rate over the sum (correlation): 0.1 +0.5 (0.354), 0.25 +1.0
(0.356), 0.5 +1.1 (0.347), 1.0 +0.9 (0.329). **0.25 was picked as the tune part's
correlation maximum** (it was also the earlier small check's pick); by winner rate 0.5
is 0.07 points higher on tune, within noise. Test was not used to choose. One gap: these use projections rebuilt from past
games, while the live page uses Sleeper's weekly projection for this week and its injury tags.

First check, 2025 crawl of 40 leagues (`/mnt/project-files/waivers/backtest-1215/`), weekly stats
2025, preseason projections 2025, 16 Dec 2026:

| Part | Trades | Forecast | Correlation with real | Names the real winner |
|---|---|---|---|---|
| tune | 64 | lineup view | +0.35 | 70.7% |
| tune | 64 | points added up | +0.38 | 63.8% |
| **test** | **76** | **lineup view** | **+0.23** | **55.2%** |
| **test** | **76** | **points added up** | **+0.29** | **65.7%** |

(Every team in the league is in the replay, so the waiver wire holds only players no
team had that week.)

Before the two settings (no missed-game draws, wire depth 3) the lineup view had +0.15 and
52% on test. The blend (lineup + 0.25 x sum) reached +0.32 but 61% on test. On 76 trades
none of this was significant; the full crawl above settled it.

What was tried on that small check (tune, then test once):

* **The method is right when the inputs are.** Given each player's real weekly points
  instead of projections, the lineup view matches the judge almost perfectly (test
  +0.87, 95.5%; tune +0.90, 98.3% with the bench level below). So the gap is the
  projections, not the lineup, bench or wire logic.
* **Replacement level.** Filling open spots with the lower quartile of rostered bench
  players instead of the wire average: tune +0.34 / 70.7%, test +0.25 / 56.7%. No gain.
* **Unknown talent.** Projections are too sure of each player; a bench player's upside
  is what a trade for depth buys. Drawing each player's true rate per draw
  (rate x (1 + outcome spread x z), spread per position from `valuation/replacement.py`):
  tune +0.53 / 74.1%, test +0.17 / 59.7%. The tune gain did not hold.
* **Injuries.** Missed-game draws (in the saved lineup code) took test from +0.15 / 52% to
  the numbers above; still short of the plain sum.

**How sure to be.** Under the two sides' numbers the page says how often real trades like
this one went the favoured side's way (`analysis.confidence`): `1 / (1 + e^-z)`, where
`z = 0.1466 x gap / (weeks left x sqrt(players in the trade))`, at most 95%. The same gap
says less with more weeks left and with more players, because a player's level is
misjudged by about as much every week. The one number, 0.1466, was fitted on the tune
part and fixed before the test part was opened once (22 Dec 2026):

| Confidence shown | Tune: came true | Test (held out): came true |
|---|---|---|
| 50 to 55% | 50% (2,409) | 52% (3,545) |
| 55 to 60% | 59% (2,145) | 58% (3,054) |
| 60 to 65% | 62% (1,661) | 64% (2,310) |
| 65 to 70% | 67% (1,152) | 70% (1,661) |
| 70 to 75% | 71% (693) | 73% (1,089) |
| 75 to 80% | 80% (418) | 76% (745) |
| 80 to 90% | 84% (427) | 83% (700) |
| 90 to 95% | 95% (202) | 93% (295) |

These rates hold for gaps made with the form estimate. A Sleeper league whose weekly stats
can't be read falls back to the preseason projection for later weeks, and there rates shown
from 65% up are 3 to 6 points too sure: held out, 70 to 75% shown came true 66% of the time,
80 to 90% shown 81% and 90 to 95% shown 90%. The rates are unchecked on ESPN leagues, whose
later weeks don't use the form estimate.

The table counts 13,399 clear test trades, the first table 13,403: the research script
behind it seats lineups with a simpler rule, which moves 12 trades across the 5-point line
for a clear winner.

It replaced five fixed bands by gap alone (50, 56, 61, 65, 75%), which were right on
average but too sure early in the season and not sure enough late: with 5 weeks or fewer
left, held-out trades in the "65%" band came true 79% of the time. Held-out log loss
0.6439 -> 0.6340, difference -0.0099 [-0.0231, -0.0016] (Brier 0.2262 -> 0.2222). It
changes how sure the page says it is, not which side it favours. A range on the points
number was not used: the real gap's spread around the forecast is about +/-115 points
(10th to 90th percentile), too wide to help.

**Verdict: the blend names the real winner more often than either part alone, so it is
the page's number** (63% on held-out trades). All three are weak forecasts: real results
depend on injuries and on the managers' later moves.

## Where the misses come from, and how high it could go (22 Dec 2026)

Scripts and per-trade rows: `swarm-1222/trades/` in the project files.

**What each missing fact is worth.** All 9,107 clear tune trades, each row
replacing part of the forecast with hindsight:

| Forecast knows | Names the real winner |
|---|---|
| nothing extra (the page's blend, form estimate) | 62% |
| who really plays each week | 71% |
| each player's true level, simulated, but not injuries or weekly luck | 72% |
| each player's real average per game | 84% |
| both | 91% |

So about 72% is the ceiling for a forecast that knew every player's true level for the
rest of the season, future role changes included. Removing 10 to 30% of the error in
levels, which would already be a much better projection, gives 63 to 65%.

**One season is fewer trades than it looks.** The same few hundred players decide all
23,984 trades. Resampling players as well as leagues, the test rate is 63.2%
[60.0, 66.8], and the gains above bootstrapped by league alone are less certain than
their ranges say: blend over sum on test is +1.6 [-0.5, +3.5], over the lineup +1.2
[-0.3, +2.6]. The blend stays, being ahead in both parts, but a change worth a point or
two can't be proven on this season.

**Tried on tune, none clearly better than the blend** (about 30 variants, same resampling;
none opened on test unless noted):

* Other weights for the points sum (0 to 2), weights per position, the number of players
  or the best player as extra terms: -1.4 to +0.6, every range spans 0.
* How often the crowd starts and rosters the player in other leagues, past weeks only:
  +0.1. It says nothing about points per game that the form estimate doesn't.
* What players fetch in other leagues' earlier trades: +0.3 [-1.0, +1.6]. The price does
  know about long injuries, but not about points per game.
* Injured-reserve status from the week before in the chance to play (fitted on
  2021-2024): a better chance to play in 2025 (log loss 0.532 -> 0.522), but only +0.2
  on tune and +0.1 [-0.5, +0.8] on test.
* The preseason projection for later weeks, as the live page still did when this was measured,
  instead of the form estimate: -0.6 [-4.0, +2.8] on tune, -1.4 [-5.0, +1.7] on test,
  and a lower correlation with the real result in both (0.32 against 0.37; 0.25 against
  0.30).

Run it:

```
ontheclock backtest trades --seasons <sleeper seasons dir> --season 2025 \
  --weekly-stats <dir of 2025-wNN.json> --projections <2025 season projections> --part test
```

## Playoff and title odds (kept off the page)

Monte Carlo playoff and title odds from the lineup values were built and never measured
on their own (a sibling check on roster moves found odds sizes off by 1.2-1.7x on
held-out leagues, issue #316). They are commit `db7639d` on the PR 329 branch, also the
git bundle `trade-analyzer/lineup-odds-full.bundle` in the project files
(`git fetch <bundle> HEAD`). Bring them back only with a held-out check of their own.
