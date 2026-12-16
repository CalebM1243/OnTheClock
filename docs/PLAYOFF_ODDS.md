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

**Swing weeks**: the three biggest one-week moves in playoff odds, one per team. They are ringed on the chart and listed under it.

**Platforms**
- Sleeper: `GET /api/v1/sleeper/leagues/{id}/playoff-odds?user=<username>` (the username is optional and marks your team). It reads the league, rosters (for divisions) and each regular week's matchups (about 17 calls), and the result is kept 10 minutes. During the regular season, the week in progress is left out.
- ESPN: not yet. The extension's league history has no schedule. It needs `mMatchup` (home/away per matchup period) plus the playoff settings, sent with the history.

**Accessibility**: your team's line is thick with round markers, and a team picked from the legend buttons is dashed with square markers. Every line is labelled at its end, the SVG has a text summary, and "Show as a table" gives every number. On phones the chart scrolls sideways instead of shrinking.
