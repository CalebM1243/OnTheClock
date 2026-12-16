# Trade analyzer

The League page's **Trade analyzer** tab (`/app/league/`) tests a proposed trade before
anyone sends it: pick the players each of two teams would give, and see for both teams
the players' expected points over the rest of the regular season **added up**: what
each gets minus what it gives.

That is the only number shown, because it is the only one measured to help (below):
a best-lineup view with playoff and title odds was built and measured worse, so it is
kept off the page until it beats the sum (where its code is: end of this file). The
page says the number is an estimate and not advice on whether to accept.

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
and give up after 30 seconds (503). An analysis answers, per side, the players given and
got (each with expected points), `pointsGiven`, `pointsGot` and `delta` (got minus given).

## How the numbers are made

`trades/points.py`. For each week from now to the end of the regular season (the playoff
weeks when it is over), each player's expected points that week: the waiver helper's
numbers (`waivers/live.py`: this week's projection with the injury status, next week's
schedule, then the season projection per game with a recovering chance to play). A
side's number is the sum over the players it gets minus the sum over those it gives, as
if each started every week. It does not look at who would start, the roster limit or
playoff odds.

## How far to trust it: the real-trade check

`ontheclock backtest trades` replays every completed two-team trade in crawled Sleeper
league seasons (`sleeper seasons`). For each side, from the week the trade first shows
in the rosters, it compares two numbers over the regular-season weeks left:

* the players' expected points added up (gets minus gives), with only what was known
  that week (`waivers/knowledge.py`: preseason projection and games so far),
* what the trade really did: the report card's grade (`transactions/grade.py`, best
  lineup by real points with the trade against the same roster without it).

The lineup view's two settings (16 missed-game draws; wire depth 10) were chosen on the
tune part of the split; the test part was run once per candidate. Sealed leagues are
never read. Today's command reports the sum only; the lineup rows come from the saved
lineup code (below).

2025 crawl of 40 leagues (`/mnt/project-files/waivers/backtest-1215/`), weekly stats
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
52% on test. A blend (lineup + 0.25 x sum, picked on tune) reached +0.32 but 61% on test,
so it was not adopted.

Why the lineup view loses (checked 16 Dec on tune, then test once):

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

**Verdict: the lineup view does not beat simply adding up the players' points at
foreseeing what a trade really does, so the page shows only the sum.** It names no
winner, says it is not advice on whether to accept, and quotes the 66%. The lineup
view's playoff and title odds were built on its lineup values and never measured on
their own, so they are off the page too. Even the sum is weak (real results depend on
injuries and on the managers' later moves). 76
trades is a small sample; re-run on a bigger crawl (2025 full crawl, 2026 once complete)
before claiming more.

Run it:

```
ontheclock backtest trades --seasons <sleeper seasons dir> --season 2025 \
  --weekly-stats <dir of 2025-wNN.json> --projections <2025 season projections> --part test
```

## The lineup and odds view (kept off the page)

The full version (best-lineup points with missed-game draws and a replacement-level
wire, roster-limit drops, Monte Carlo playoff and title odds, and the backtest that
compares it with the sum) is commit `db7639d` on the PR 329 branch, also saved as the git
bundle `trade-analyzer/lineup-odds-full.bundle` in the project files
(`git fetch <bundle> HEAD`). Bring it back only when a re-run of the real-trade check
shows it beating the sum on the test part, for example after better weekly projections.
