# Playoff odds over time

The League page tab "Playoff odds" (`/app/league/`) charts each team's chance of making the playoffs, and of winning the title, after every week of the season. It shows when a season was won or lost.

**Time-safe.** The odds after week N use only the points scored in weeks 1 to N and the league's published schedule. Later results are never read: `odds_after(games, N)` looks only at the first N columns, and a unit test changes every later week and checks that the week-N odds don't move.

**Method** (`backend/src/ontheclock/playoffodds/weekly.py`). Each remaining week is drawn 300 times (400 for calibration). A team's true level is its own average so far, pulled toward the league average by 8 weeks of pseudo-evidence (`PRIOR_WEEKS`). Each simulated season first draws every team's level from the uncertainty of that average (`MEAN_SPREAD`), so a lucky or unlucky start carries through the season instead of averaging out week by week. Then it draws weekly scores around that level, with the league's pooled week-to-week spread (blended with a prior of 25% of the league average and widened by `SPREAD_SCALE` 1.15). Each draw is played out with the league's own rules, reusing the draft report's season code (`backtest/season.py`): wins, then points, division winners first, the median game, two-week rounds, re-seeding and the bracket. Weeks whose pairings the platform hasn't given get a random round-robin.

No rest-of-season projections are used, on purpose. Only points are known time-safely for past seasons, so the same model can be checked on real ones. Projections could sharpen the early weeks later (see issue #250).

**Calibration** (`playoffodds/calibrate.py`) uses 40 real 2025 Sleeper seasons from the waiver crawl (hashed ids). `PRIOR_WEEKS` and `SPREAD_SCALE` were picked on 20 of them, and the numbers below are from the other 20. The outcome is a team finishing in the playoff places by the league's seeding rules on its final regular-season record.

| | Brier | Log loss |
|---|---|---|
| Weekly odds (level uncertainty, 12-16) | 0.147 | 0.438 |
| First version (level taken as known) | 0.148 | 0.442 |
| Naive (every team gets the playoff share) | 0.241 | |

Skill over naive rises from 0.08 after week 1 to 0.48 after week 8 and 0.78 after week 12. Reliability on held-out team-weeks (predicted vs actual): 0.02 vs 0.04, 0.20 vs 0.20, 0.40 vs 0.39, 0.60 vs 0.60, 0.79 vs 0.79, 0.98 vs 0.98. The first version was overconfident at the edges (0.03 vs 0.05 and 0.98 vs 0.96), and level uncertainty fixed most of that. Simply blending odds toward the base rate was also tried and not kept: it fixed the edges no better, and it gives a team that is out a small non-zero chance.

**Other code**: `play_out(scored, opponent, fmt)` in `weekly.py` plays out a batch of simulated seasons (sims × teams × weeks of points) by the league's rules. (Odds for a single roster move, issue #316, were tried on it and not shipped: their per-move changes were not stable on held-out leagues.)

**Swing weeks**: the three biggest one-week moves in playoff odds, one per team. They are ringed on the chart and listed under it.

**Platforms**
- Sleeper: `GET /api/v1/sleeper/leagues/{id}/playoff-odds?user=<username>` (the username is optional and marks your team). It reads the league, rosters (for divisions) and each regular week's matchups (about 17 calls), and the result is kept 10 minutes. During the regular season, the week in progress is left out.
- ESPN: `GET /api/v1/espn/leagues/{id}/playoff-odds?team=<ESPN team id>` (the team id is optional). The odds are worked out when the extension sends the league history (`POST .../transactions`) and kept in memory for a week, like the trades card. With a data key the upload is also kept sealed on disk, so the odds come back after a restart. They need the history's `games`, `regularWeeks` and `playoffTeams` (ESPN `mMatchupScore` plus `scheduleSettings`, read by the what-if standings change, PR 300). Before that, or with an older extension, the route answers 404. Only weeks the history lists as finished are used, so the running week is never read. The extension also sends who plays whom in the regular-season weeks not finished yet (`pairings`: week, home, away, no scores), so the odds use the league's real remaining schedule, as for Sleeper. A week whose pairings are missing, partial, repeated or name an unknown team gets a random round-robin, and so does every remaining week with an older extension (rebuild and reload it to get the real schedule). ESPN divisions and two-week playoff rounds aren't read yet, and the playoff field defaults to 4 when not sent. The team names come from the history read. With a waivers read of the same league the server marks your team (`mine`); without one, ESPN doesn't say which team is yours: tap your team on the chart and the page remembers it for that league.

**Accessibility**: your team's line is thick with round markers, and a team picked from the legend buttons is dashed with square markers. Every line is labelled at its end, the SVG has a text summary, and "Show as a table" gives every number. On phones the chart scrolls sideways instead of shrinking.

## ESPN team names and your own team (issue #812)

The ESPN odds carry ESPN's team names from the history read (`teamNames`), and `mine`
defaults to the person's team from their kept waivers read of the same league
(`?team=` still wins); with no waivers read nothing is marked. Both come from that
account's own reads only, also after a restart.

## Your title chance once the playoffs have started (issue #949)

Until the playoffs start the page's curve shows the odds after each regular-season week. From then on it states your chance to win the title from where the bracket stands, round by round, in `bracket` on the answer. Method and numbers: issue #949 (2022-25 leagues, a tuning part and 2025 looked at once; not a held-out test).

- **Bracket.** Sleeper: the league's own `winners_bracket`, following only the games that lead to the title (a team that first appears after round 1 had a bye; a reseeding league plays the best seed against the worst each round). If the answer cannot be read or makes no sense (rounds that are not whole numbers, a team that is not in the league, a team twice), the bracket is rebuilt from the seeds and the weeks played (a tie goes to the higher seed) and the page says so. A round that is over while Sleeper still shows it undecided keeps Sleeper's own pairings and is settled from the points. ESPN: rebuilt from the seeds, and the page says ESPN brackets are untested.
- **A game.** `P(a beats b) = Phi((mean_a - mean_b) / sqrt(var_a + var_b))`; a variance is the weeks still to play times `(0.22 x the league's average team score)^2` (about 28 points a week). A two-week round adds its two weeks. Paths are counted exactly; a reseeding bracket over 8 teams is drawn 4000 times with a fixed seed.
- **Expected points, Sleeper (basis `lineup`).** This round's week in play: the lineup as set, counted as the Lineup tab counts it (`set_lineup_points`). Weeks after it: the best lineup from today's roster. Games already played count as the Lineup tab counts them (points scored plus what is left, and the variance shrinks to the share still to play; a starter who scored and then left hurt is no gap); if their scores or the schedule cannot be read the page says the chances are from before kickoff. Later weeks use the site's number for this week for anyone who can play (a healthy man the site puts at 0 stays 0); a man ruled out now counts for 33% / 20% / 12% of a healthy number 1 / 2 / 3 or more weeks later (144 cases, not fully and not zero); a man on reserve counts for his own chance to play (`LivePlayer.return_chance`); a bye is 0; a Questionable man counts in full later. A week already played counts its real points and no variance. A failed or slow read of the rosters (25 s), or rosters read for a different week, give basis `points` (each team's average so far, pulled toward the league's) and a note.
- **Gaps.** A team's empty or ruled-out spots are listed, and so are this round's opponent's (they move your chance too), with the title chance if every gap in every lineup still in were filled from the bench.
- **Honest to a few points.** At the quarterfinals to the final, the chances said 7 / 10 / 13 / 21 / 32% in each fifth and the teams won 6 / 10 / 13 / 20 / 33% (points basis, 600 leagues of 2025). Numbers are from before kickoff, so earlier in the week they are less sharp.
- **Not done.** The rain rule is not applied; the lineups are read once and kept for two minutes while the playoffs run. ESPN leagues use the points basis. Nothing here is an edge: it only describes the odds.
