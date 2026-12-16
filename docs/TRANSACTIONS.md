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

## Season recap (league page, "Season recap" button)

`clients/src/league/recap.ts` turns optional section data into award cards (`buildAwards`),
and `Recap.tsx` shows them, with copy-as-text only (no public link). Teams are display names.
Each input is optional and an award with no data is skipped:

- `transactions`: the existing `TransactionCard` (best/worst trade, best pickup, market, busiest).
- `bench`: `{team, pointsLeft, winsCost}[]` (most points left on the bench).
- `luck`: `{team, wins, expectedWins}[]` (luckiest and unluckiest).
- `draft`: `{team, player, round, surplus}[]` (steal and bust; surplus = points vs slot expectation).
- `teamName(n)`: display name for a transaction card team number.
- `Transactions` takes an optional `teamNames` (team number to display name) and passes it as `teamName`; the page wires real names in once the server sends them (PR 291). Best and worst trade are the highest and lowest single-side gain across all trades.
