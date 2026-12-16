# Transaction report card

Grades every trade, waiver claim and free-agent add in a league by who really benefited. Shown on the League page, tab "Trades and pickups".

**Method** (`backend/src/ontheclock/transactions/grade.py`). Raw point totals mislead (three bad players for one star is a win for the star's side). For each side of a move, from the first week the move shows in the team's real roster, compare the best legal starting lineup of the real roster with the same roster as if the move never happened, using the real weekly points. Both lineups may start a replacement-level player in any open slot, so a spot freed by a many-for-one trade is filled at waiver level. A side's gain is the sum of the weekly differences. A trade's winner is the side with the larger gain (within 1 point: even).

**Replacement level**: the lower quartile of points of rostered players who played and sat on a bench that week at that position (free agents are not listed in a league's matchups).

**Limits**: each move is graded alone against "everything else as it was", so chained moves are each credited for the weeks their players were on the roster. Roster limits are not enforced in the counterfactual. Playoff-odds impact is not included. A live season is graded to date.

**Platforms**
- Sleeper: `GET /api/v1/sleeper/leagues/{id}/transactions`, read by the server (about 2 calls per week, kept 10 minutes).
- ESPN: `POST /api/v1/espn/leagues/{id}/transactions` takes a league history (who was on each team each week, points, completed moves; see `transactions/espn.py`), and `GET` returns the kept card. The extension (`espn-league.ts`, `core/espn-history.ts`) reads the history on any ESPN league page, at most every 6 hours: per finished week `?view=mRoster&scoringPeriodId=N` (rosters, slots, actual points) and `?view=mTransactions2&scoringPeriodId=N` (the default view lists only the last two periods). Waivers and free-agent adds come from `WAIVER`/`FREEAGENT` transactions with status `EXECUTED`; a trade shows as `TRADE_ACCEPT` with no items, so trades are found from who moved between teams in a period that has an accepted trade (players picked up on waivers are excluded). Shapes checked on a real league, 16 Dec 2026.

**Where to open it**: the League page, `/app/league/` on the server (linked from the dashboard's footer), tab "Trades and pickups".

A player who left every roster counts with 0 points after he left (free agents are not in a league's matchups). Grading is capped at 800 moves per ESPN history and runs one at a time.

Two trades between the same pair of teams in one week are shown as one trade (ESPN's trade records carry no players, so trades are found from who moved). Past 800 moves the oldest-listed pickups come first and later trades are cut.

**Lineup regret** (`transactions/regret.py`, League page tab "Lineup regret"). Each week and team, the best legal lineup from the players the team held (real points, the league's own slots, no replacement fill) against the lineup it started; the gap is the week's regret, summed per team. A **lost win** is a week the team lost but the best lineup would have beaten the opponent's real score (strictly more). Only regular-season weeks count (the schedule's `regular_weeks`; playoffs leave out the teams that missed them), and lost wins need the schedule (ESPN: the extension's `games`; absent: leaderboard without lost wins). It is a hindsight bound: it ignores game locks at kickoff and that nobody knows who will score. Rides on the same card as the trade grades (`regret` in `TransactionCard`).
