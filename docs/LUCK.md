# Schedule luck

Shows, for each team, how much the schedule helped or hurt its record. League page (`/app/league/`), tab "Luck".

**Method** (`backend/src/ontheclock/luck/compute.py`). Each regular-season week, a team's score is compared with every other team's score that week (its *all-play* record). Its *expected wins* are the sum over weeks of (teams it beat + half the teams it tied) / (other teams). *Luck* is its real wins (a tie is half a win) minus expected wins: positive means the schedule gave it wins its scores didn't earn, negative means it lost games its scores should have won. Luck adds up to zero over a league. Also shown: points for and against, the real and all-play records, and luck built up week by week.

**Weekly median game** (Sleeper `league_average_match`): each team gets a second result every regular week, against the median of all teams' scores (above: win, equal: half, below: loss). It is added to the real record *and* to the expected wins, because it depends on the team's own score and not on the schedule: luck stays the same number, a statement about the schedule. All-play is unchanged. A week counts only when every team in the league has a score (0 is what an unplayed week lists). ESPN: not read, treated as off. Checked against Sleeper's own records, 904 median leagues of 2025 (10,228 teams; the crawl file is not in the repo): wins match for 98.9% of teams, wins and ties together for 98.2%.

**Inputs**: the same schedule as the what-if standings (`transactions/whatif.py`): real weekly scores of each head-to-head game. Sleeper: matchups read by the server. ESPN: sent by the extension with the history (`games`, `regularWeeks`). Playoff weeks and games with no score are left out. Byes are not games. If a team shows up twice in one week the table is left out (the card still works).

**Served** inside the transaction card (`luck` in `GET /sleeper/leagues/{id}/transactions` and `POST/GET /espn/leagues/{id}/transactions`), so ESPN needs no extra read.
