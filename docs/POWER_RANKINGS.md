# Weekly power rankings

The League page (`/app/league/`, tab "Power rankings") ranks every team in a league
after each played week, with the move since last week, a one-line note, and the team's
rank week by week. Sleeper and ESPN. Read-only, no model calls, no cost.

## Strength by position

Under the table, a card shows one team's points a week at each position and its place in
the league (`backend/src/ontheclock/trades/strengths.py`, `api/strengths.py`): for each
week left, the best lineup by that week's expected points, each starter counted under his
own position (a flex starter too), then the average. It describes and advises nothing.

## Formula

Code: `backend/src/ontheclock/powerrank/rank.py`.

1. **Week score**: the share of the other teams a team would have beaten that week (its
   all-play rate; a tie counts half).
2. **Rating at week N**: the average of the team's week scores for weeks 1..N, each
   weighted `0.5 ** ((N - week) / 6)` (a week's weight halves every 6 weeks).
3. **Order**: rating, then points per game, then team number. Two teams equal on both
   rating and points per game share a rank.

Only weeks up to N are used. A week counts as played when at least two teams have a
score and not every score is zero (platforms return zeros for weeks not played yet).
A team with no game that week (a bye) is skipped for that week, not given a zero.
Before any played week there is no ranking (the route answers 409).

Shown beside each rank: all-play record, points per game, average over the last 3
weeks, and the streak of weeks above or below the league median.

## Does it predict? (issue #297)

`python -m ontheclock.powerrank.backtest SEASONS.jsonl.gz [half_life ...]` replays real
seasons (the `sleeper seasons` crawl format). For each week N with at least three
regular-season weeks left, it correlates (Spearman) a ranking made from weeks 1..N with
each team's real wins over the rest of the regular season. Each season counts once; the
interval is a bootstrap over seasons.

Result, 40 real 2025 Sleeper seasons (the a2-seasons-test crawl, 12-15):

| Ranking at week N | Spearman with rest-of-season wins |
|---|---|
| Real record (ties in wins broken by points) | 0.221 |
| Total points | 0.279 |
| Power ranking (half-life 6) | 0.274 |

- Power ranking minus record: **+0.053 [+0.009, +0.094]**: it predicts better than the
  record alone.
- Power ranking minus total points: -0.005 [-0.030, +0.022]: no measurable difference.
  All-play is kept because it reads as a strength measure ("beat 7 of 11 teams") and is
  not swayed by one blowout week; it is not claimed to beat points.
- Recency barely matters: half-life 3 gives 0.268, 4 gives 0.275, 6 to 10 give 0.274 to
  0.275, no recency 0.272. 6 sits in the flat part.

Re-run on the full `data\sleeper-seasons` crawl when it finishes; the numbers above are
small-sample.

## Notes (blurbs)

`backend/src/ontheclock/powerrank/blurb.py`: one template per situation, first match
wins: first place (kept or taken over), up or down 3+ places, a 3+ week streak above
or below the median, last place, a smaller move, holding. Each ends with recent scoring
against the league average; "despite" joins them when the two point opposite ways
("Slips 1 spot despite 8.2 points a week above average"). A randomized test checks over
many made-up seasons that no note is blank and that every direction word matches the
numbers.

## Playoff weeks (issue #814)

The ranking counts every week played, playoffs included (the Luck tab stops at the
regular season). The answer carries `includesPlayoffs` (the ranking's week is past the
league's regular season, from Sleeper's `playoff_week_start` or the ESPN history's
`regularWeeks`; false when the league doesn't say) and the tab then adds "Includes
playoff weeks."

## Routes and data

- `GET /api/v1/sleeper/leagues/{id}/power`: the server reads the league's matchups,
  users and rosters from Sleeper's public API (kept 10 minutes). Team names are the
  name a manager gave the team, else "Team N" (never the manager's username). With
  `?user=` (a Sleeper username) the answer names that person's team as `myTeam`, worked
  out for each ask and never kept in the shared answer; the page then opens on their place.
- `GET /api/v1/espn/leagues/{id}/power`: from the history the extension sends for the
  trades card (`POST .../transactions`). A team's week is the sum of its starters'
  points. Only team points per week are kept, in server memory, per account (dropped
  with the account, listed on the account page); a restart forgets them until the
  extension sends the league again. Team names come with the same upload (an older
  extension sends none: "Team N").

Nothing here logs league ids or team names.
