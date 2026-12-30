# Trade analyzer

The League page's **Trade analyzer** tab (`/app/league/`) tests a proposed trade before
anyone sends it: pick the players each of two teams would give, and see for both teams
one number over the rest of the regular season (the playoffs, once it is over), the trade's **value** to that team:

**value = change in best starting-lineup points**

and nothing else, with any players a side would have to drop to fit its roster. Until
23 Dec 2026 the number also added 0.25 x the players' points (gets minus gives); that
part was dropped because it charged a side giving more players for the points any free
agent would replace (below, "Honest points in uneven trades"). Playoff and title odds were built too but never measured, so they stay off
the page (end of this file). The page says the number is an estimate and not advice on
whether to accept.

It is read-only: nothing is ever proposed, sent or changed on Sleeper or ESPN. Every
number is an estimate from this week's projections, and the page says so.

Trade ideas have their own section below.

Code: `backend/src/ontheclock/trades/`, routes in `api/trades.py`, page in
`clients/src/league/TradeAnalyzer.tsx` and `trade-load.ts`.

## Teams

A third view beside "Check a trade" and "Find a trade" (issue #2950): a row for each team,
yours first, the rest by record (a tie counts as half; points for aren't in this answer), and a
column for each position, holding the team's place from `GET .../strengths` (one read). "Strong
at" sorts by a position. A tap opens the team's players beside yours, with "Check a trade with
them" (nothing else filled in) and "Find a trade", narrowed to the sorted position (`wants`).

It describes and advises nothing: a test on past seasons found no gain in aiming trades at
another team's needs (`trades/strengths.py`), so it never ranks partners or says who needs
what. Offered where the ideas are, and in leagues that keep their players until the deadline;
not in best ball or guillotine leagues, nor on Yahoo. Code: `clients/src/league/TradeTeams.tsx`.

## Closer to even

Under a checked trade that costs one side more than 2 points a week by the shown number, and
the other side nothing, `POST .../trade-even` (issue #2951) names at most three players the side
ahead could add: "Closer to even" (yours) or "Ask for more" (theirs). One is named when you are
then at 0 or better and the other side's loss is at most 2 points a week, or (when you add the
player) at most half what it was. Never a player on your "Keep these" list, never one who makes
the side receiving him drop a starter (in its best lineup half the weeks or more), and nothing
after the deadline. Smallest cost to you first. A tap puts him in the trade and checks it; the
row's numbers are the check's. At most 20 of the side's quarterbacks, running backs, receivers
and tight ends are valued, those whose expected points are nearest the gap: that shortlist is a
guess, not measured. **Closer is not accepted**: we have no data on refusals, so nothing calls a
trade fair or says anyone will take it. Code: `trades/even.py`, `api/trade_even.py`,
`clients/src/league/TradeEven.tsx`.

## A half-made trade is kept (#2975)

The page keeps the two teams, the picked players, the view and whether the
trade was checked in the tab's session storage, one entry per league (the
newest 10). Coming back to the tab or reloading puts them back, and a checked
trade is asked again, so the answer is never an old one. A link that names a
team or a player wins over what was kept. A player who has since changed team
is taken out, with a line that says so. "Start over" clears the trade and can
be undone, and signing out forgets it.

## Three teams (#2982, Sleeper only)

"Add a third team" under the two sides opens a third roster; its code is
fetched then. Each picked player goes to the next team round, and one tap moves
him to the other one. Every team has to give a player and get one, and what is
missing is said in words. The answer has a line a team (gives, gets, who it must
drop, the change in its best lineup), the person's own first, then who gains
most and who loses. There is no "how often trades like this go that way" line:
that was measured between two teams only. Sleeper's help says a trade may take
more than two teams (support.sleeper.com, "How to Trade", read 29 Dec 2026).

`POST /api/v1/sleeper/leagues/{league_id}/trade-three`, with each team and the
players it gives, each with the team he goes to. Each side is worked out by the
same function as a side of a two-team trade.

## The answer by itself (#3092)

There is no "Analyze trade" button. Once every side has a player and nothing has
changed for 700 ms the trade is checked; an idea or a player added with a tap is
checked at once. While the new answer is worked out the old one stays, dimmed
and out of reach, with "Checking…". The last ten answers of a visit to the tab
are kept by their players, so going back to a trade asks nothing. A late answer
to an earlier question is never shown. After a failure (also "too many tries")
the page says so and waits for "Check again". An answer that came while picking
never scrolls the page; a screen reader hears it once, as one sentence. A phone
folds the finished side's players when the other side is opened.

## Routes

| Route | What |
|---|---|
| `GET /api/v1/sleeper/leagues/{id}/trade-league?user=` | Every team (name, record, `mine`) and its players with expected points over the weeks counted. The server reads Sleeper. |
| `POST /api/v1/sleeper/leagues/{id}/trade-analysis` | Body `{teamA, teamB, aGives, bGives}`: the analysis of that trade. |
| `GET /api/v1/espn/leagues/{id}/trade-league` | The same for the ESPN league the extension last sent (404 until it has). |
| `POST /api/v1/espn/leagues/{id}/trade-analysis` | The same, from that kept league. |
| `GET`/`PUT /api/v1/{sleeper\|espn}/leagues/{id}/trade-offers`, `DELETE .../trade-offers/{id}` | What the person marked as offered or turned down (see "Remembering offers"). |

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
numbers don't change. With `disable_trades` 1 on Sleeper the answer says `tradesOff` in place
of a deadline: the page says "Your league has trades switched off.", offers no ideas and no way
to send a trade, and no phone message names a deadline. An older extension sends no deadline: the page says nothing.

At most 10 players a side; analyses are worked out two at a time, off the event loop,
and give up after 30 seconds (503). An analysis answers, per side, the players given and
got (each with expected points), `dropped`, `pointsGiven`, `pointsGot`, `pointsDelta`,
`lineupBefore`, `lineupAfter`, `lineupDelta` and `value` (equal to `lineupDelta`; `pointsDelta` stays in the answer, the page doesn't show it), then `starts` and `weekly` ([below](#who-starts-more-or-less-781-23-dec-2026)) and, for the whole answer, `byesKnown`. Sleeper and ESPN use the same code; ESPN has no accuracy measurement of its own.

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

**Value** (`trades/analysis.py`): the lineup change, `SideResult.value`. The trade finder (below) still chooses by the old blend, `SideResult.finder_value` = lineup change + `SUM_WEIGHT` (0.25) x points added up.

## Honest points in uneven trades (#758, 23 Dec 2026)

**Old yardstick, new yardstick.** Every table in the next section ("How far to trust it")
and the 0.71 section judge by the report card (`transactions/grade.py`): lineups set in
hindsight, rosters of different sizes compared. Those tables are kept as the old
yardstick. On uneven trades the report card is about 2.2 points a week too hard on the
side giving more players, and managers' really started lineups captured about none of the
hindsight points (-2% and 5%, 4,051 uneven trades). So trades are now judged by `payoff`
(`trades/payoff.py`): each week both rosters start the lineup the estimate known before
that week would set, real points, open seats filled from the wire. `ontheclock backtest
trades` reports it as `real` and keeps the report card's figure as `card`.

**The change.** The number is the lineup change alone. The 0.25 x players' points part
charged every extra player given his whole points, including what any free agent would
replace (the freed roster spot and forced drops were checked: neither is the cause).
Held out (2025 test part and 2022-2024 test leagues, opened once, trades up to 3 a side,
no picks, kickers or defenses):

| | Before | Lineup change only |
|---|---|---|
| Points a week too low for the side giving more | 1.95 [1.15, 2.71] | 0.62 [-0.14, 1.35] |
| Winner named, all 8,689 trades | 58.0% | 59.1%, +1.2 [-0.8, +3.2] |
| Clear winner named (5+ points, 8,116 trades) | 58.8% | 60.0% |
| Confidence log loss, formula unchanged | 0.6714 | 0.6587 |
| Squared error, even trades | | 2.9% lower |

This makes the shown points honest. It is not an edge, and the gain in winners is not
proven. `CONFIDENCE_SLOPE` and `SHOWN_SCALE` stay (both were checked with the new number).
By the report card the new number looks worse (winners -2.0 points [-4.0, -0.1]); that is
the old yardstick's flaw above. Rows and rules: `swarm-1222/trade-honest/`.

**The finder keeps choosing as before.** Choosing by the lineup change gains you 1.3 a
week more but costs the other team 1.2 more, so ranking, the quick value and both cost
limits still use the old blend (`SideResult.finder_value`, `Idea.finder_mine_per_week`).
The points the page shows (`Idea.mine_per_week`, `theirs_per_week`) use the new number,
and an idea whose shown number for you is 0 or less is skipped for the next one that
passes (36 of 928 first ideas in the test; they really lost 1.9 a week).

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
the page's number** (63% on held-out trades, by the report card; the page's number is now the lineup change alone, see "Honest points in uneven trades"). All three are weak forecasts: real results
depend on injuries and on the managers' later moves.

## Shown points are scaled (issue #601)

The winner is as good as it gets for now, but the raw points are too big: a frozen roster
overstates every trade, since teams later fill holes from waivers. So every change in points
the page shows (lineup part, players' part, total, the confidence line's gap and the ideas'
weekly numbers) is **0.71 x** the raw one (`SHOWN_SCALE`, `trades/analysis.py`). Who is
ahead, the confidence rate, drops, lineups and the order and choice of ideas are all worked
out from the raw numbers, so none of them changed. The raw best-lineup and players' totals
are still in the route's answer; the page no longer shows them.

Share of the shown lineup gap that came true, on 8,701 redraft trades of the 2025 tune part
with the current estimate (ranges resample leagues):

| Part of the season | Trades | Raw | Lineup part as shown | Total as shown |
|---|---|---|---|---|
| all | 8,701 | 0.71 [0.66, 0.75] | 0.99 | 0.74 |
| weeks 1-2 | 1,814 | 0.67 [0.53, 0.80] | 0.95 | 0.65 |
| weeks 3-4 | 1,986 | 0.68 [0.59, 0.79] | 0.96 | 0.70 |
| weeks 5-8 | 2,852 | 0.70 [0.61, 0.79] | 0.99 | 0.72 |
| week 9 on | 2,049 | 0.74 [0.64, 0.86] | 1.05 | 0.86 |

**The total ran high** (until 23 Dec 2026, when the page's number became the lineup change
alone). It added a quarter of the players' points, which stand for no real points, so only
about three quarters of the shown total came true (last column). Both parts were scaled
alike, as the issue asked, and the page's note said this.

With the estimate as it was before its byes refit the same trades gave 0.65 [0.51, 0.77] (ranges over players), the
figure in issue #601; with it the late-season share would have been 1.14. The constant is
fitted and checked on the same tune trades; the test part was not opened. It was measured on
Sleeper only and is applied to ESPN too, where no accuracy figure has been checked. Rows and
scripts: `trade-analyzer/scale-1222/` in the project files.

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

The next check is the 2026 leagues, once: [IN_SEASON_TEST_2026.md](IN_SEASON_TEST_2026.md).

Run it:

```
ontheclock backtest trades --seasons <sleeper seasons dir> --season 2025 \
  --weekly-stats <dir of 2025-wNN.json> --projections <2025 season projections> --part test
```

## A trade as a picture (#2046)

"Share this trade", under a checked trade's verdict, draws "Would you make this trade?" with
what each side gets (`clients/src/share/trade-card.ts`). The sides read "I get" and "They get"
when one is mine, else "Side A" and "Side B": no team's, manager's or league's name. A rival
may see it, so our numbers are on it only when "Show what Handcuff says" is switched on (off
each time the sheet opens): each side's change in points a week. A trade that isn't judged has
no switch.

## Trade ideas ("Trades worth offering")

On Sleeper and ESPN redraft leagues the tab also lists up to three trades worth offering
for your own team (ESPN: [below](#trade-ideas-on-espn-leagues)). One tap on an idea fills in both sides and checks
them. The analyzer shows points a week, with the total over the weeks left under it, the same
unit as an idea. Under the answer to a trade your own team gives in is how to send it
([below](#sending-the-offer-3177)). Nothing is ever sent.

### Sending the offer (#3177)

"Send it to {team}" lists who you give and get, then three steps for the league's own site,
a link to it, the offer as one sentence to copy and "I offered this"; "They sent you this?"
says where an offer is answered. Once the offer is marked, or where no trade can be made
(deadline passed, trades switched off), the card is "Next" with no steps. The steps say only
what each site's help pages say (read 30 Dec 2026): support.espn.com 115003850391,
support.sleeper.com 3188802, help.yahoo.com SLN6125. No page confirms an address that opens a
trade with a given team, so the link stays the person's own team page. When an ESPN check
differs from the idea it came from (0.1 a week or more, or the player to drop), one line says
the idea mixed in our own estimate; neither number, the order of ideas nor the drop changes.

**Method** (`trades/finder.py`). Of every 1-for-1, 2-for-1 and 1-for-2 of quarterbacks,
running backs, receivers and tight ends between your team and each other team:

1. Keep those that help you and cost the other team at most 2.25 points by a quick
   one-typical-week value.
2. Keep those that look at least as much like a completed trade as the median real one.
   This is a small model (`trades/lookalike.py`, 150 decision trees in `lookalike.json`)
   fitted on 2025 tune-part trades against made-up trades of the same size in the same
   league and week; in held-out leagues it ranked the real trade higher 82% of the time.
3. Run the analyzer's value on the best 60 (stopping once 25 pass), and drop those that
   don't help you or cost the other team more than 2 points a week. Show the best, then
   the best with each of two other teams.

No idea has you drop a player you just received. A 1-for-2 that would is replaced by
the 1-for-1 without that player, if that one passes the same checks, and otherwise left
out. The measurements below predate this.

The points in this section are raw, before the page's 0.71 scale.

**Measured** (22 December 2026, pass rule written first), points a week over the
regular-season weeks left, real results, 95% ranges resampling players and leagues:

| Sample | Team-weeks | You gain | Other team | You, over a random trade that looks as real |
|---|---|---|---|---|
| 2025 held-out leagues (opened once) | 1,422 | +2.2 [+0.9, +4.2] | -1.1 [-2.7, +0.1] | +2.2 [+0.5, +4.3] |
| 2026, rosters from real drafts | 816 | +1.7 [+0.6, +2.8] | -1.0 [-2.0, +0.1] | +2.0 [+0.5, +3.7] |

Sample: one random team in one decision week (before week 4, 6, 8 or 10) of a crawled
redraft league of 8 to 14 teams, one league-week in four by a hash; the 2026 row uses
rosters as real drafts left them. The comparison in the last column is a trade picked at
random from those that look at least as real as the median completed one, with no value
rule. The other team's loss of about a point a week is the fourth column; pooled over
both rows it is -1.0 [-2.1, -0.3].

With the form estimate fitted on the other season only you gain +2.0 and +1.5, and the
2025 lead over a random trade touches zero (+1.9 [-0.1, +3.9]).

**The build**, on the 2025 tune part (ranges here resample leagues only):

| Estimate | Team-weeks | You gain | Other team |
|---|---|---|---|
| As measured (research data) | 947 | +2.06 | -1.25 |
| This command, the estimate as it was then | 852 | +1.98 [+1.49, +2.52] | -1.18 [-1.67, -0.72] |
| This command, today's estimate | 852 | +1.55 [+1.14, +2.04] | -0.84 [-1.37, -0.38] |

On the research's own inputs the build picked the same trade in 99.9% of 924 team-weeks
(research: +2.06 / -1.26), and the command is within 0.3 of those on the estimate of the
time. The estimate has been refitted since (byes), and on today's the gain is about half a
point smaller: **expect about +1.5, not +2**. Nothing was tuned to close the gap.

**Ideas 2 and 3** (same command and team-weeks as the last row; kept only if each one's gain
range is above 0, a rule written before the run):

| Idea | Team-weeks that had one | You gain | Other team |
|---|---|---|---|
| 1 | 833 | +1.55 [+1.14, +2.04] | -0.84 [-1.37, -0.38] |
| 2 | 737 | +1.32 [+0.91, +1.75] | -0.82 [-1.23, -0.42] |
| 3 | 618 | +2.00 [+1.51, +2.48] | -1.62 [-2.10, -1.15] |

**Limits**

* **Nobody knows how often an offer is accepted.** Only completed trades are in the data.
  The look-alike score is not a chance of yes, and owners were no more likely to trade
  away the players it asks for than similar ones (ratio 1.01 [0.70, 1.40]).
* **It does not help both teams.** The gain comes partly out of the other team: over 2025
  test and 2026 together it loses 1.0 [0.3, 2.1] points a week. Completed trades are
  lopsided too (the worse-off side planned at -2.2, median). A version that spares the
  other team was not shown to beat noise.
* About 1 suggestion in 4 cost its user more than 2 points a week, and real gains were
  about half of the raw planned number (under half on today's estimate; the page shows
  planned numbers scaled by 0.71, so about two thirds of what it shows).
* The second and third ideas were measured on the tune part only (below), which the method
  was chosen on: they have no held-out result.
* The numbers above are Sleeper's. ESPN leagues use other values and were only tested on
  made-up leagues ([below](#trade-ideas-on-espn-leagues)).
* Weeks 4 to 10 were measured; ideas are shown from week 4 until two regular-season weeks
  are left. Leagues of 8 to 14 teams were measured.
* Hidden for keeper, dynasty and best-ball leagues and after the trade deadline. Without
  this season's weekly stats there are no ideas.
* The page's live estimate takes this week from Sleeper's projection; the measurement
  used the form estimate for every week.
* Later waiver moves are not in the payoff: rosters stay as at the trade.

**Route.** `POST /api/v1/sleeper/leagues/{id}/trade-ideas`, body `{team, get?, give?}` (see [offers for one player](#offers-for-one-player-778-23-dec-2026)): `ideas` (each
`teamId`, `label`, `gives`, `gets`, `drops` (who you'd have to drop), `yourWeekly`, `theirWeekly`), `hidden`, and
`unavailable` (why there can be none). Worked out off the event loop, one at a time per
account, given up after 30 seconds (503), and kept until the week, a roster or a rostered
player's injury tag changes.

Run it:

```
ontheclock backtest trade-ideas --seasons <sleeper seasons> --season 2025 \
  --weekly-stats <dir of 2025-wNN.json> --projections <2025 season projections>
```

The research rows behind the first table, its scripts and `recompute.py` are in the project
files (`trade-analyzer/finder-1222/`).

The command prints team-weeks, the planned and real points a week for both teams (also for the
second and third ideas) and
95% ranges over leagues; `--out rows.jsonl` keeps each suggestion. It does not rerun the
random-trade comparison or the 2026 row: those come from the research scripts (find.py),
kept with the project's files, not in this repository. "Today's estimate" above was run
on `main` at 22 December 2026; "as it was then" is the same command with
`waivers/{knowledge,stats,form}.py` taken from commit f972a34.

It reads the first 2,400 usable leagues and replays the tune part (`--part test` reads
the 2025 held-out leagues, which are used up as a fresh test). The next fair check is
2022-2024 leagues, run once, unchanged, before the 2027 season.

## Trade ideas on ESPN leagues

The same finder (`trades/espn_finder.py`), with its values changed: for each quarterback,
running back, receiver and tight end, points a game are **half ESPN's** (the number the ESPN
page shows) **and half the form estimate**, in the league's own scoring. The look-alike
model reads only the form estimate, Sleeper's stats, preseason projections and ADP, never
ESPN's number: that is what it was fitted on.

**Measured** on 200 made-up 12-team PPR leagues, 2026, deciding before weeks 4, 6, 8 and 10
(800 team-weeks), with ESPN's rest-of-season numbers as they stood each week. Real points a
week to week 14. The table is a rerun on the current code (23 December 2026, after the kicker
and defense correction, which changes the made-up teams' waiver moves); the first run, which
the pass rule judged, gave +2.30, +2.71 and +2.85. Ranges resample players and leagues. The pass rule was written before any
result.

| Player values | You gain | Other team | You, over a random trade that looks as real |
|---|---|---|---|
| ESPN's numbers alone | +2.28 [+1.0, +3.5] | +0.06 [-1.1, +1.2] | +2.06 [+0.4, +3.7] |
| **Half ESPN, half form estimate** | **+2.83 [+1.7, +4.1]** | -0.36 [-1.5, +0.7] | +2.62 [+1.0, +4.3] |
| Form estimate alone | +2.86 [+1.7, +4.0] | -0.63 [-1.8, +0.5] | +2.65 [+1.0, +4.3] |

* **ESPN's numbers alone failed the rule.** They did no better than the same numbers
  shuffled among players of about the same level. Half and half was the second of two tries,
  and passed. On the current code it is +0.40 [-0.9, +1.6] over its numbers shuffled among 6
  neighbours and +1.03 [-0.4, +2.4] among 18. Both ranges include 0: most of the gain comes from knowing a
  player's rough level, not the fine order. The three rows can't be told apart.
* **Expect about +1.5 on real leagues, not +2.8.** Made-up leagues flatter the finder: the
  form estimate got +2.85 on them, +1.7 on 2026 rosters from real drafts and +1.55 on real
  2025 leagues. It was one season with one set of players, and no real ESPN league.
* It does not help both teams. On real Sleeper leagues the other team lost about a point a
  week; on the made-up leagues both sides gained in only 23% of ideas. About 1 idea in 5
  cost its user more than 2 points a week. Nobody knows how often an offer is accepted.
* Only the first idea was measured here, not the second and third.
* The page's numbers are not exactly the measured ones: its form estimate also mixes this
  week's Sleeper projection into later weeks, as on Sleeper leagues.
* This week's number for the averaged positions is ESPN's and Sleeper's averaged, the one the
  Trades tab shows (docs/WAIVERS.md, "This week's number"). It was measured with ESPN's own.
* **Chance to play** is as the ESPN page has it (status, and the return table for players
  who are out); without a status, the form estimate's. Kickers and defenses keep ESPN's
  number and are never traded.
* A player with **no sure match** on Sleeper counts in lineups at ESPN's number and is never
  in an idea. On the real league used in the tests that was 1 of 187 rostered players.
* The snapshot can't tell a keeper or dynasty league from a redraft one, so the page says
  ideas are for redraft leagues.
* No idea is worked out without the league's scoring rules (an older extension), without
  this season's weekly stats (never on ESPN's numbers alone), or after the trade deadline.
* The analyzer uses ESPN's numbers alone, so opening an idea can show another gain. In the
  test it agreed that you gain in all 800 ideas.

Check of the build: on the research's original rosters the finder picked the research's
saved trade in 158 of 160 team-weeks (the first 40 made-up leagues), and with the research
script and the build both on the same code, 160 of 160. The made-up rosters depend on the
waiver code, so a rerun after it changes grows other leagues. The next fair check is the 2027
season, from the weekly copies of ESPN's numbers (issue #602).

**Route.** `POST /api/v1/espn/leagues/{id}/trade-ideas`, body `{team}`: the same answer,
limits and time limit as the Sleeper route, for the league the extension last sent.

## Offers for one player (#778, 23 Dec 2026)

Next to each skill-position player in the analyzer's two lists is a button: "Find offers
for him" on another team's player, "Find a trade for him" on the person's own. It asks the
same server route, `POST .../trade-ideas`, with one more field, `get` (a player on another
team) or `give` (a player on the person's own team), never both: 422 for both, for a
player who isn't where he has to be, or for an unknown player. On ESPN leagues the player
is named by ESPN's own id and mapped to Sleeper's the way the usual ideas are; a player
that cannot be matched gets a plain message instead of offers.

**What it does.** Same shortlist, same checks and the same limits as the usual ideas (1-1,
2-1 and 1-2 trades that look like trades managers make, never worse for the person, at most
2 points a week against the other team, no player dropped that the trade receives), but only
trades that contain the named player. Up to three different offers are shown, best first for
the person, and they may all be with one team (the usual ideas show one per team). A
simpler trade that stands in for one that drops a player must still contain him. Naming
nobody changes nothing: the default first idea is the same one as before. Marks and the
list of offers already made (#780) apply here too. Asking costs no more time than the usual
ideas: only trades with him are valued.

**What was measured** (2,841 named players, past seasons, same method as the usual ideas;
the number of offers that pass is not the number of offers anyone would accept):

- A passing offer exists for 74% of named players.
- Planned: +1.9 points a week for the person, -1.5 for the other team.
- Real: +0.57 [-0.15, +1.31] for the person, -0.33 [-1.04, +0.45] for the other team.

The range for the person includes 0, so the gain is not proven, and it is smaller than for
the ideas we pick, which is why the page says "about half a point a week" and nothing
stronger. When nothing passes, the page says so: "No offer for X passes our checks: each
one hurts you, costs them more than 2 points a week, or doesn't look like trades people
make." No new data is kept, and nothing is ever sent to the league.

## A position back, and players to keep (#2316, 28 Dec 2026)

"Find a trade" has a row, **Best overall / QB / RB / WR / TE** (the positions the league
starts), with "thin" beside the person's weakest one when it is in the lower half of the
league (from `GET .../strengths`; never chosen for them), and "Keep these": up to five of
their players, remembered on the device for each league. `trade-ideas` takes `wants` and
`keep`, on every platform. `keep` players are in no idea, given or dropped. With `wants`,
every idea gets a player of that position who starts for the person, by the finder's own
lineup, in at least half of the weeks counted, and one team may have two ideas. A named
player wins over a position. The checks are the same, so with neither field the answer is
as before, and nothing that would fail today can appear. The narrowed lists were **not
measured** on past seasons, and the page says so.

## Who starts more or less (#781, 23 Dec 2026)

The analyzer's number says how much a lineup changes, not where. Under each side's number
the page now lists who starts more and who starts less, and the change in each week. It is
for judging the trade yourself and explaining it to the other manager. It changes no
number: `value`, `favoured`, the confidence and the drops are the same as before (a test
compares them with the same trade worked out without the detail).

**How.** `Lineups.detail(roster)` works the best lineup out again for each week counted
and each of the 16 availability draws (the same draws and the same lineup code as
`Lineups.points`, so nothing can differ), and keeps who started. A player's share is the
weeks he starts, averaged over the draws, out of the weeks counted: a player on his bye
has no start that week, and one who misses games in some draws starts a little less than
every week. The weekly lineup points of the roster before and after the trade differ by
the week's change, and **the weekly changes add up to `lineupDelta`** (tested on the three
lineup shapes, including the two-flex shape that fills seats one week at a time). The
finder does not ask for the detail, so it is no slower.

**Answer.** Per side, `starts`: each player whose share changes by 0.1 or more **and whose weeks started, rounded as the page shows them, differ** (with 3 weeks left a 0.1 change is a third of a week and would read "3 of 3 weeks, was 3"; a player
who leaves starts less, one who arrives starts more, and a player already on the team whose
role changes shows too), with `before` and `after` (0 to 1), biggest change first; and
`weekly`: `week`, `change` (scaled by the same 0.71, so the weeks add up to the shown
`lineupDelta` within rounding) and `bye`, the names of players in the trade whose team is
on a bye that week. `byesKnown` says whether the season's schedule was read.

**Page.** "Starts more" and "Starts less" ("7 of 9 weeks, was 2": the share times the weeks
counted, rounded) and "Change each week": a small bar per week with its number beside it,
so the bars need no other text alternative, and a week with a traded player on bye says
so. The note under the result no longer says anything about byes after next week: it says
byes are in the numbers, or, when `byesKnown` is false, that they are missing because the
schedule couldn't be read (at most next week's bye is known).

**Cost.** The detail's lineup totals are the ones the number is made of (`detail` fills
the lineup cache), so no lineup is worked out twice: a test counts the lineup passes of an
analysis with and without the detail and finds the same number, for both code paths. On a
12-team league that is about 12 ms either way (+2% measured; no clock test, since a
clock on a busy machine is not stable). A roster that had to be cut to the roster limit (a drop) costs one extra
pass, for the cut roster's weekly numbers.

## Who trades, and when (#779, 23 Dec 2026)

A trade needs a yes, and refusals are in no data we have. What completed trades do show
are patterns in who trades and when (2022 to 2025 tune leagues, about 133,000 team-weeks,
95% ranges over leagues):

| Pattern | Trades, against otherwise |
|---|---|
| Likeliest third of managers by trades and moves so far (2022-24, not used in the fit) | 1.40x the average team [1.30, 1.50] |
| Least likely third | 0.66x [0.58, 0.75] |
| Week of the trade deadline, against the week before | 1.83x [1.49, 2.27], up in 4 of 4 seasons |
| Team two or more games under .500, weeks 4-10 | 1.13x [1.06, 1.20] |
| Accepted trades: time from offer to done | 39% within an hour, 72% within a day, 95% within 3 days |

**None of this is a chance of yes, and none of it gets a better price.** Ranking our ideas
by it gave no gain, so it only says who and when to ask, and it changes neither which ideas
are shown nor their order (a test finds the same ideas, in the same order, with and without
labels).

**The label** (`trades/tendency.py`). Per team, the trades completed and the moves made or
tried (waiver claims, adds and drops; Sleeper counts a claim whatever became of it, ESPN's
history keeps only the ones that were carried out) in the weeks before this one:
score = 0.716 x ln(1 + trades) + 0.452 x ln(1 + moves), fitted on 2025. The likeliest third
of the league by score gets "More likely to trade", the least likely third "Less likely to trade",
the middle third nothing; a team tied across a third's edge goes to the middle, and nobody
is labelled before week 4 or in a league of fewer than three teams. The words say "more
likely to trade" (about what comes later), not "trades more": the score mixes trades and
moves, so a team with many moves and no trade can rank above one that traded twice, and a
test holds that league.

- **Sleeper:** the league's `transactions/{week}` for weeks 1 to this week less one, read
  side by side with the server's other week reads (the report card's kept copies, at most
  ten minutes old), and given three seconds. A week that can't be read, or a read that
  takes longer, means no labels and nothing else changes.
- **ESPN:** the trades and moves of the league history the extension sent for the League
  page (the kept copy, a week at most), kept with its season: a look at an older season
  sends that season's history too, which never replaces a newer one and never labels this
  season's teams; without one of this season, no label.
- `trade-league` answers `tendency` per team and each idea answers the other team's.

**No manager or account name** is read, sent or stored: only counts by team number, held
with the kept league and dropped with the account.

**On the page.** The label beside the team picked in each list and under the idea cards,
with a note that it says who to ask, not who will say yes. In the deadline week the notice
adds "Managers make almost twice as many trades this week as the week before." (Sleeper:
the league's week is the deadline week; ESPN: the deadline is within seven days). Under the
ideas: "Most accepted offers are accepted fast: about 7 in 10 within a day and 19 in 20
within three. After three days, try another offer."

## Remembering offers (#780, 23 Dec 2026)

The page used to show the same idea again after the person offered it or decided against
it, and nobody knows how often offers are accepted: of about 15,000 Sleeper trades read,
5 are marked failed and none refused. So the page remembers what the person **says** they
did. The app never sends or withdraws an offer; the buttons only record.

* **Statuses**: `offered`, `accepted`, `refused`, `not_interested`. Each idea has the
  buttons "I offered this" and "Not interested" (on a suggested trade and on a trade
  analyzed on the page, when the person's own team is the first side), and a short "Your
  offers" list with "They accepted", "They said no" and "Undo".
* **Routes** (both platforms): `GET /api/v1/{sleeper|espn}/leagues/{id}/trade-offers?team=`
  lists this league's marks; `PUT` the same path saves or changes one (same players on both
  sides replace the earlier mark); `DELETE .../trade-offers/{id}` undoes it. The ideas answer
  also carries `offers` (`available`, `offers`). Signed-in accounts only, on a server with a
  data key (`ONTHECLOCK_DATA_KEY`): otherwise `available` is false, the page shows no
  buttons, and `PUT`/`DELETE` answer 403.
* **Store**: `trades/offers.py`, `trade_offers.sqlite3` beside the accounts file. The idea
  (players both sides, the other team's name, week, the numbers shown) is one sealed value
  bound to its row; league and idea are keyed hashes, so the file shows no player, team or
  league. At most 200 a league and 2,000 an account, the oldest out first.
  Deleted with the account (holder `trade-offers`; the account page lists how many are
  kept); the privacy notice and `docs/DATA_MAP.md` name it.
* **Finder**: a marked idea is never shown again, and the next idea that passes takes its
  place. The same players on both sides are the same idea. A `refused` or `not_interested`
  idea may come back 28 days after it was marked; `offered` and `accepted` stay out. With
  nothing marked the finder gets no `exclude` and returns what it did before: the default
  first idea (read by the sealed 2026 test, #247) is unchanged. The ideas that were found
  are kept per set of marks, so marking one looks again at once.
* **Accepted by itself**: each time the page asks for ideas (or the marks), an `offered`
  idea whose players are now where the trade would put them (every player the person was
  to get is on their roster, every player they were to give is on the other team's) turns
  `accepted`. This reads the rosters the page already has, on Sleeper and on ESPN, not the
  league's list of moves. It can't tell an offer from a counter-offer: A for B offered, A for
  B and C agreed, reads as accepted, so the acceptance rate can look better than it is (the
  command says so).
* **When the ideas are hidden** (after the deadline, the last weeks, dynasty or keeper), "Your
  offers" still shows with its buttons: an offer still open then can be answered. The mark
  keeps each player's name and position (from the league the server holds, not from the
  request) for the day the league's data no longer lists him.
* **Command**: `ontheclock admin trade-offers NAME --db accounts.sqlite3` (on the server's
  computer, with `ONTHECLOCK_DATA_KEY` set) prints, by how much the plan cost the other
  team (gains, under 0.5 a week, 0.5 to 1, 1 to 2, over 2), the offers made, accepted,
  refused and unanswered, and the ideas passed over; accepted includes counter-offers. One person makes 10 to 30 offers a
  season, so this won't prove a rate soon; it can tell 5% from 50% within a season.

## Playoff and title odds (kept off the page)

Monte Carlo playoff and title odds from the lineup values were built and never measured
on their own (a sibling check on roster moves found odds sizes off by 1.2-1.7x on
held-out leagues, issue #316). They are commit `db7639d` on the PR 329 branch, also the
git bundle `trade-analyzer/lineup-odds-full.bundle` in the project files
(`git fetch <bundle> HEAD`). Bring them back only with a held-out check of their own.

## Checking an offer you received on a phone (#946, 23 Dec 2026)

Client only: no number changes, and the first trade idea is the same.

- **A way in.** "Got an offer? Check it" at the top of the Trades tab goes to the analyzer
  (it shows while trades are listed). Your team is already picked on the left, so a
  one-for-one check is that tap, the other team, two players (see "The answer by itself").
- **Phone (640 px wide or less).** Each team's players show at full height, one line each,
  with no list that scrolls inside the page. "Find a trade for him" / "Find offers for him"
  shows only under a ticked player. A bar stays at the bottom of the screen with what is
  picked and its number once each side has a player ("Hubbard for Walker III, +2.3 a
  week"; with neither side yours the team is named; the bar sticks only from then on). The bar is the last thing in the card, so at
  the end of a list it never covers a player's checkbox. A browser check holds all of this
  at 390 and 360 px, laptop size is as it was.
- **The result starts with you** when your team is one of the two. "Good for you: about
  +12.5 points over 6 weeks (+2.1 a week).", "Costs you about 3.0 points over 6 weeks (0.5 a
  week).", or "About even for you." (under 0.5 points; no "a week" when it rounds to 0.0).
  Then: "In past trades this lopsided, the side ahead (here Rams) came out ahead 61% of the
  time." It names the side (or "here you"): with both teams gaining, "the better side" was
  read as yours. The gap between the teams is no longer quoted, since it was read as your
  gain. Under 55% it is the coin-flip sentence, as
  before. The cards are headed "You" and the other team's name. With neither side yours,
  the wording is as before, with team names. Every note below the result is kept.

## A trade without a league

`POST /api/v1/trade-check` checks a trade from the names
alone (`trades/no_league.py`): the league's size, scoring and lineup spots, up to five
players a side, and if wanted the rest of your team. The numbers are the season's own that
Trades reads, with the same injury return chances. Nobody says who is a free agent, so it
is a guess: at each position the players with the most points still to come count as taken,
and the rest set the free level. Fantasy weeks are 1 to 17.

How many count as taken is fitted to the free level of 469 real 2025 Sleeper leagues at
week 9 (418 of one paid contest and 51 others; a second contest with nine flex spots left
out). It is fewer than real teams keep at running back and receiver, because they leave
good players free that a list by points would take. On 60 of those leagues, against the
free level of their real rosters:

| | first guess (fill every roster spot) | fitted |
|---|---|---|
| Free level off, RB / WR (points a week) | 2.8 / 2.9 | 0.4 / 0.3 |
| 1-for-1 answers with the wrong winner | 17% | 4% |
| Answer off (points a week, 1-for-1) | 1.9 | 0.5 |

Weeks 4 and 13, not used for the fit, gave 2 to 8% wrong winners and 0.6 points a week.
The leagues were among those fitted, so expect a little worse elsewhere.

Without your team each player is worth his points above that free level, week by week, so
the spot a two-for-one frees counts as a free player. With your team it is the change in
your best lineup, worked out as the Trades tab does; it equals that tab's answer when the
free players are the same. Both are scaled by `SHOWN_SCALE`. Defensive players and draft
picks are refused.

## Trade values

The page `/app/trade-chart/` (issue #3009) holds both: your two sides, the check's answer
under them and the chart to browse. `/app/trade-check/` sends visitors there while
`opens` stands in its `page.json`; delete that line and the old page draws as before.

`GET /api/v1/trade-chart` gives every quarterback, running
back, receiver and tight end one number, from the values a trade without a league is checked
with (`trades/chart.py`): his points above the free level over the weeks left, on a scale
where the best player is 100. The best 150 are listed. It is shown in weeks 1 to 16.

"Since last week" compares with the numbers first seen the week before, kept for each
scoring in leagues of 8, 10, 12 and 14 teams. Other sizes show no change.

Adding up a side misleads when one side has more players, because a roster spot is used. The
page says so and shows the trade check's answer beside the totals. A player who isn't on the
chart (any kicker or defense, or one past the best 150) is said to be left out of the total.
The chart counts 4-point passing touchdowns and no tight end bonus; the check uses the
league's rules, and the page says so when they differ.
