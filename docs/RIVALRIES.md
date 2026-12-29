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
* A row opens every meeting of the two teams (issue #2307):
  `GET /api/v1/{sleeper|espn|yahoo}/leagues/{id}/rivalries/{team}/games?with={rival}`, from
  the games already read, newest first, with the number of seasons read. The disc still opens
  the team. Beside the list from a tablet on its side, under the row on a phone.
* Playoff games are not counted (consolation brackets mix in with the real ones).

## ESPN

The extension reads the games in the person's browser (their ESPN login) on any page
of the league, next to the report card's history (`clients/src/core/espn-rivalry.ts`):

* This season from the league views the reader already has (teams, owners, settings) and
  the schedule the report card's history reads (`?view=mStandings`); up to 5 earlier
  seasons (`status.previousSeasons`), one request each:
  `?view=mStandings&view=mTeam&view=mSettings`. Games after
  `scheduleSettings.matchupPeriodCount` (playoffs) and 0-0 games are dropped.
* A past season's teams are renumbered to this season's by the team's owner
  (`primaryOwner`), matched in the page; owner ids are never sent. Games with an owner
  who has left are counted in `leftOut`.
* `myTeam` is the person's own team (by the page's SWID cookie), so the tab opens on it.
* `POST /api/v1/espn/leagues/{id}/rivalries` adds them up and keeps only the result, in
  memory, per account (7 days, 10 leagues; deleting the account forgets it);
  `GET` the same path reads it back. Read again every 6 hours; in between the last
  games are sent again, since a deploy empties the server's memory.

ESPN team names (issue #812): the rivalries snapshot carries team numbers only, so the
answer takes ESPN's team names from the same person's kept history read, else from their
waivers upload (`api/league_names.py`), and shows "Team N" when neither is there. Only
that account's own reads are used, and only ESPN's team names, never a manager's. A restart
restores the history and waivers copies on the first ask.

## League history

**League history** (under More) is made from the same games (issue #1410): champions,
everyone's all-time record, and the best season, the worst one and the longest runs.

* `GET /api/v1/{sleeper|espn}/leagues/{id}/history` uses the Rivalries read and its kept
  answer, so it asks Sleeper and ESPN for nothing more. No Yahoo route.
* Champions come from Sleeper's `metadata.latest_league_winner_roster_id` of each
  finished season and follow the manager, not the roster number. One who has left shows
  as "a former manager".
* ESPN keeps no such word, so for an ESPN league the winner of the final is written down
  (team number and that season's name) when a league history with a decided final is
  uploaded (`playoffodds/champions.py`, issue #2338). The list starts with the first season
  read that way.
* Records count regular seasons, at most 6, of managers still in the league. A season
  counts for best and worst only with at least half the games of the fullest one.
* With one season the page says it needs a second, and More leaves it out once it knows.

## Record book

`GET /api/v1/{sleeper|espn}/leagues/{id}/records` answers the record book (issue #2202) from the
same games: the top three of each single-week, single-game and season record (more when the third
is shared), the asker's own best, each team's best week, and which records fell in the newest
season. Regular season weeks only. A zero is never a "fewest", and a season that isn't finished
has no fewest total. Past Sleeper seasons with other scoring or starting spots are named.
Guillotine leagues have no matchups, so no record book. The week recap says when a record fell.

## How teams were built

`GET /api/v1/{sleeper|espn}/leagues/{id}/built` (issue #2206) adds up each team's starting points,
regular season only, by how the player last came to the team: drafted, kept, picked up, traded
for, on the team before this season (dynasty) or other (a commissioner's move), with and without
kickers and defenses. It comes from the report card's season (`transactions/built.py`).

## Code

* `backend/src/ontheclock/rivalry/compute.py`: pure adding up (records, points,
  streaks, closest and blowout lists).
* `backend/src/ontheclock/rivalry/sleeper.py`, `espn.py`, `store.py`, `service.py`, `api/rivalries.py`.
* `clients/src/league/rivalry.ts` (one team's view, nemesis/victim), `Rivalries.tsx`.
* `backend/src/ontheclock/rivalry/history.py`, `clients/src/league/LeagueHistory.tsx`.
* `backend/src/ontheclock/rivalry/records.py`, `api/records.py`, `clients/src/league/RecordBook.tsx`,
  `clients/src/share/record-card.ts`.

## Real-league check

`backend/tests/fixtures/espn/league/snapshots/rivalries.json` is what the extension sends
for the real 12-team capture (docs/REAL-LEAGUE-TEST.md). `test_espn_league_real.py` posts
it and checks 84 games (6 a week over 14 weeks), no games left out, a first-season league
(one season), and that each team's head-to-head wins and losses add up to ESPN's own
record for it.
