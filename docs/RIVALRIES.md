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

The extension reads the games in the person's browser (their ESPN login) on any page
of the league, next to the report card's history (`clients/src/core/espn-rivalry.ts`):

* This season and up to 5 earlier ones (`status.previousSeasons`), one request each:
  `?view=mMatchupScore&view=mTeam&view=mSettings`. Games after
  `scheduleSettings.matchupPeriodCount` (playoffs) and 0-0 games are dropped.
* A past season's teams are renumbered to this season's by the team's owner
  (`primaryOwner`), matched in the page; owner ids are never sent. Games with an owner
  who has left are counted in `leftOut`.
* `myTeam` is the person's own team (by the page's SWID cookie), so the tab opens on it.
* `POST /api/v1/espn/leagues/{id}/rivalries` adds them up and keeps only the result, in
  memory, per account (7 days, 10 leagues; deleting the account forgets it);
  `GET` the same path reads it back. Read again every 6 hours; in between the last
  games are sent again, since a deploy empties the server's memory.

## Code

* `backend/src/ontheclock/rivalry/compute.py`: pure adding up (records, points,
  streaks, closest and blowout lists).
* `backend/src/ontheclock/rivalry/sleeper.py`, `espn.py`, `store.py`, `service.py`, `api/rivalries.py`.
* `clients/src/league/rivalry.ts` (one team's view, nemesis/victim), `Rivalries.tsx`.
