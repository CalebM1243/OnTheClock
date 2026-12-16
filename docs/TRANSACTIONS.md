# Transaction report card

Grades every trade, waiver claim and free-agent add in a league by who really benefited. Shown on the League page, tab "Trades and pickups".

**Method** (`backend/src/ontheclock/transactions/grade.py`). Raw point totals mislead (three bad players for one star is a win for the star's side). For each side of a move, from the first week the move shows in the team's real roster, compare the best legal starting lineup of the real roster with the same roster as if the move never happened, using the real weekly points. Both lineups may start a replacement-level player in any open slot, so a spot freed by a many-for-one trade is filled at waiver level. A side's gain is the sum of the weekly differences. A trade's winner is the side with the larger gain (within 1 point: even).

**Replacement level**: the lower quartile of points of rostered players who played and sat on a bench that week at that position (free agents are not listed in a league's matchups).

**Limits**: each move is graded alone against "everything else as it was", so chained moves are each credited for the weeks their players were on the roster. Roster limits are not enforced in the counterfactual. Playoff-odds impact is not included. A live season is graded to date.

**Platforms**
- Sleeper: `GET /api/v1/sleeper/leagues/{id}/transactions`, read by the server (about 2 calls per week, kept 10 minutes).
- ESPN: `POST /api/v1/espn/leagues/{id}/transactions` takes a league history (who was on each team each week, points, completed moves; see `transactions/espn.py`), and `GET` returns the kept card. The extension (`espn-league.ts`, `core/espn-history.ts`) reads the history on any ESPN league page, at most every 6 hours: per finished week `?view=mRoster&scoringPeriodId=N` (rosters, slots, actual points) and `?view=mTransactions2&scoringPeriodId=N` (the default view lists only the last two periods). Waivers and free-agent adds come from `WAIVER`/`FREEAGENT` transactions with status `EXECUTED`; a trade shows as `TRADE_ACCEPT` with no items but points (`relatedTransactionId`) at its `TRADE_PROPOSAL`, which lists the exact players. ESPN keeps only some of these (8 of 25 completed trades in the league checked, 16 Dec 2026), so a trade with a kept proposal is taken from it; the rest are found from who moved between teams in a period that has an accepted trade (players picked up on waivers are excluded) and a swap where one team got nothing back is left out, as it is a piece of a bigger one. Team names come from `mTeam` (`name`, else location + nickname) and are sent with the history (never manager names). Shapes checked on a real league, 16 Dec 2026.

**Where to open it**: the League page, `/app/league/` on the server (linked from the dashboard's footer), tab "Trades and pickups".

A player who left every roster counts with 0 points after he left (free agents are not in a league's matchups). Grading is capped at 800 moves per ESPN history and runs one at a time.

Two inferred trades between the same pair of teams in one week are shown as one trade. Past 800 moves the oldest-listed pickups come first and later trades are cut.

## What-if standings

On the same tab, "What if the trades never happened?" replays the league's head-to-head schedule (`backend/src/ontheclock/transactions/whatif.py`, `clients/src/league/WhatIf.tsx`). Each week's score is the team's real score plus a per-trade effect: its best lineup from the roster with the trade undone minus its best lineup from the real roster, the same lineup method as the grades. With every trade on that is exactly the real score, so the real record falls out as a check; "No trades" takes every trade back; any trade can be switched off on its own. Each trade lists who it changed wins for and whether it moved anyone into or out of the playoffs (the top `playoffTeams` by wins, then points scored).

For a team-week touched by trades the server sends a table of effects for every combination of undone trades (exact, since two trades can compete for one lineup slot). Every trade a team made up to a week stays in play for that week, since undoing it still changes the roster; when that is more than 5, the 5 that move the week's lineup most get the exact table and each other one's own effect is added when it is switched off, so every trade can be switched but such combinations are approximate (the page says so), so toggling is arithmetic in the page with no new request. Undoing a trade assumes the players a team gave would have stayed on its roster, even if the other team later traded or dropped them. Regular season only (weeks up to `regularWeeks`); ties in the standings are broken by points scored, which may differ from the league's own tiebreaker.

Schedule sources: Sleeper from the matchups already read (teams sharing a `matchup_id`, `playoff_week_start`, `playoff_teams`); ESPN from one extra extension read, `?view=mMatchupScore` (`schedule[]` with each side's `totalPoints`), plus `scheduleSettings.matchupPeriodCount` and `playoffTeamCount` from the settings already read, sent as `games`, `regularWeeks` and `playoffTeams` on the history. An older extension sends none of these and the section is left out.

## Season recap (league page, "Season recap" button)

`clients/src/league/recap.ts` turns optional section data into award cards (`buildAwards`),
and `Recap.tsx` shows them, with copy-as-text only (no public link). Teams are display names.
Each input is optional and an award with no data is skipped:

- `transactions`: the existing `TransactionCard` (best/worst trade, best pickup, market, busiest).
- `bench`: `{team, pointsLeft, winsCost}[]` (most points left on the bench).
- `luck`: `{team, wins, expectedWins}[]` (luckiest and unluckiest).
- `draft`: `{team, player, round, surplus}[]` (steal and bust; surplus = points vs slot expectation).
- `teamName(n)`: display name for a transaction card team number.
- The recap names teams with the card's own `teamNames` (PR 291), falling back to "Team N". Best and worst trade are the highest and lowest single-side gain across all trades.
