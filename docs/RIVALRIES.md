# Rivalries

The **Rivalries** tab on the League page (`/app/league/`) shows one team's
head-to-head record against every leaguemate, the current streak against each, a
nemesis (worst record, at least two games) and a favorite victim (best record), plus
the league's five closest games and five biggest blowouts.

## Data

* `GET /api/v1/sleeper/leagues/{league_id}/rivalries`: the server reads the league
  and follows `previous_league_id` back, up to 6 seasons in all. For each season it
  reads the regular-season weeks (before `playoff_week_start`, no later than
  `last_scored_leg`) from `/league/{id}/matchups/{week}`. A game is two teams sharing
  a `matchup_id`, both scored; 0-0 weeks (not yet played) are skipped. Kept 10 minutes.
* Teams across seasons are tied together by the manager's account, so a rivalry
  follows the person, not the roster slot. A past team whose manager has left is not
  counted (`leftOut`). Account ids are used only inside the read; the answer has team
  numbers (this season's) and scores, no names or ids.
* Playoff games are not counted (consolation brackets mix in with the real ones).

## ESPN

Not wired yet: the ESPN season's games arrive with the what-if standings work
(PR 300, `mMatchupScore` in the extension's history read). Once that merges, the
ESPN route reuses those games. Until then the tab shows "No games from ESPN yet".

## Code

* `backend/src/ontheclock/rivalry/compute.py`: pure adding up (records, points,
  streaks, closest and blowout lists).
* `backend/src/ontheclock/rivalry/sleeper.py`, `service.py`, `api/rivalries.py`.
* `clients/src/league/rivalry.ts` (one team's view, nemesis/victim), `Rivalries.tsx`.
