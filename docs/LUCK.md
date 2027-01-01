# Schedule luck

Shows, for each team, how much the schedule helped or hurt its record. League page (`/app/league/`), tab "Luck".

**Method** (`backend/src/ontheclock/luck/compute.py`). Each regular-season week, a team's score is compared with every other team's score that week (its *all-play* record). Its *expected wins* are the sum over weeks of (teams it beat + half the teams it tied) / (other teams). *Luck* is its real wins (a tie is half a win) minus expected wins: positive means the schedule gave it wins its scores didn't earn, negative means it lost games its scores should have won. Luck adds up to zero over a league. Also shown: points for and against, the real and all-play records, and luck built up week by week.

**Weekly median game** (Sleeper `league_average_match`): each team gets a second result every regular week, against the median of all teams' scores (above: win, equal: half, below: loss). It is added to the real record *and* to the expected wins, because it depends on the team's own score and not on the schedule: luck stays the same number, a statement about the schedule. All-play is unchanged. A week counts only when every team in the league has a score (0 is what an unplayed week lists). ESPN: its own version, an extra win for every team in the week's top half (`scoringEnhancementType` `WIN_BONUS_TOP_HALF`, sent by the extension as `medianGame`), is counted the same way. Checked against Sleeper's own records, 904 median leagues of 2025 (10,228 teams; the crawl file is not in the repo): wins match for 98.9% of teams, wins and ties together for 98.2%.

**Sleeper's standings win** (#647). Sleeper scores past matchups again under the league's current settings, so a league that changed its scoring mid-season has weekly scores that its standings did not come from (seen on a real league: sacks fixed after week 5, 4 of 14 records differ). When the standings count the same number of games as the table (a week still being played is dropped first), records, points and luck are the standings'. If any record differs, expected wins and all-play still come from the weekly scores (the old settings aren't published), the week-by-week chart is left out and the tab says why. Of 176 real head-to-head leagues read on 22 Dec 2026, 2 had a record that differed and 6 a points total off by more than 1.

**Inputs**: the same schedule as the what-if standings (`transactions/whatif.py`): real weekly scores of each head-to-head game. Sleeper: matchups read by the server. ESPN: sent by the extension with the history (`games`, `regularWeeks`). Playoff weeks and games with no score are left out. Byes are not games. If a team shows up twice in one week the table is left out (the card still works).

**Served** inside the transaction card (`luck` in `GET /sleeper/leagues/{id}/transactions` and `POST/GET /espn/leagues/{id}/transactions`), so ESPN needs no extra read.

**Standings if the scores hold** (#1982, `clients/src/league/live-standings.ts`, worked out in the page). This week's scores, which the lineup answer carries (`around`, docs/LINEUP.md), are added to the card's records: a win, loss or tie for each game, both sides' points, and in a median league a result against the median of all scores. It applies to the week right after the card's last, in the regular season (`regularWeeks`, 14 where the card has none, and never in a week your lineup calls a playoff week), when every team is in a game with a score, and not where the site's records differ (`standingsDiffer`).
A team on a bye keeps its record and points (the answer names it without a score), so a median league with a bye gets no such view.

# Injury luck (issue #2311)

`GET /api/v1/{sleeper|espn}/leagues/{id}/injury-luck`; League, More, Injury luck. It
describes the finished regular-season weeks. It forecasts nothing and advises nothing.

For each week and each player on a fantasy roster that week who was **out hurt** and
scored nothing, the team lost the player's average over the weeks he scored, minus what a
free player at his position gave that week, never below zero.

- Only a player who would have started counts: with the whole roster healthy, the best
  lineup by season average takes him. Best ball is counted the same way.
- A player traded or picked up while hurt counts for each team for the weeks it had him.
- Fewer than three games played is no fair average: listed, in no sum.
- A position for which the league never had enough benched players to price a free one
  is not counted.
- A game he was hurt in counts as played.

Out hurt comes from nflverse's weekly rosters and injury reports (CC BY 4.0), matched by
the Sleeper or ESPN player number in the roster file. On a roster that week (a club on
its bye has no rows) and either:

| Roster `status` / `status_description_abbr` | Injury report | Counted |
|---|---|---|
| RES with R01 (injured reserve), R04 (physically unable to perform), R05 (non-football injury), R48 (injured reserve, to return) | any | yes |
| ACT, INA or RES | Out | yes |
| INA (inactive on game day) | Doubtful or Questionable | yes |
| INA | none | no (healthy) |
| DEV, CUT, RET, EXE; other reserve codes | any | no |

A report line "Not injury related" counts for nothing. The files are read when the page is
first asked for and again after a day; only player numbers and weeks are kept, in memory.
In the 2026 files read on 28 December (weeks 1 to 16), 775 of the 778 QB, RB, WR, TE and K
on a club's roster had an ESPN number and 747 a Sleeper number; the answer counts how many
of a league's players were found.
