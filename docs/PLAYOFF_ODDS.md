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

**Other code**: `play_out(scored, opponent, fmt)` in `weekly.py` plays out a batch of simulated seasons (sims × teams × weeks of points) by the league's rules. The roster-move odds (issue #316) use it too.

**Swing weeks**: the three biggest one-week moves in playoff odds, one per team. They are ringed on the chart and listed under it.

**Platforms**
- Sleeper: `GET /api/v1/sleeper/leagues/{id}/playoff-odds?user=<username>` (the username is optional and marks your team). It reads the league, rosters (for divisions) and each regular week's matchups (about 17 calls), and the result is kept 10 minutes. During the regular season, the week in progress is left out.
- ESPN: `GET /api/v1/espn/leagues/{id}/playoff-odds?team=<ESPN team id>` (the team id is optional). The odds are worked out when the extension sends the league history (`POST .../transactions`) and kept in memory for a week, like the trades card, until the next restart. They need the history's `games`, `regularWeeks` and `playoffTeams` (ESPN `mMatchupScore` plus `scheduleSettings`, read by the what-if standings change, PR 300). Before that, or with an older extension, the route answers 404. Only weeks the history lists as finished are used, so the running week is never read. Future pairings aren't sent, so remaining weeks get a random round-robin. ESPN divisions and two-week playoff rounds aren't read yet, and the playoff field defaults to 4 when not sent. ESPN doesn't say which team is yours: tap your team on the chart and the page remembers it for that league.

**Accessibility**: your team's line is thick with round markers, and a team picked from the legend buttons is dashed with square markers. Every line is labelled at its end, the SVG has a text summary, and "Show as a table" gives every number. On phones the chart scrolls sideways instead of shrinking.

## Odds for a roster move (issue #316)

`backend/src/ontheclock/playoffodds/moves.py` plays the rest of the season from each team's **roster**, so a waiver add/drop, a trade or a lineup changes the odds ("adding X: playoffs 41% to 46%, title 7% to 8%").

- `simulate_from_week(state)`: from a `LeagueState` (played weeks' real points, the schedule, each team's players with points per game and chance to play each week left, the starting slots, the wire's points per game per position). 2,000 seasons. Each season draws every player's true rate (his position's preseason outcome spread × `TALENT_SCALE`), whether he plays each week, and his weekly points (gamma with his position's week-to-week swing), then fields each team's best lineup that week; slots the roster can't fill better are filled from the wire. Weeks already played keep their real points; the rest is played out by `play_out` above.
- `odds_delta(state, move, base=run)`: every team's odds before and after a `Move` (roster changes for one team, two teams for a trade, or a set lineup for next week). Only the teams the move touches are played again: about 0.1 s for a 12-team league once the base run is kept (a unit test holds it under 1 s).
- **Common random numbers**: each draw is tied to what it is for (a player's draws to his id, a wire fill to its team and slot, an unknown week's pairings to the week), so two runs that differ by one move share every other draw. The 90% interval of a change comes from the paired difference over 20 batches of seasons; a marginal swap's interval is about a point wide.
- **Check** (`moves_backtest.py`, `ontheclock backtest waivers --odds`): calibration after weeks 4, 8 and 12, and whether real moves' deltas point the right way. Results: docs/SCOREBOARD.md, "In-season odds". On 1,979 held-out 2025 leagues: calibrated (slopes 0.97-1.05), title odds a little sharper than points-only; real moves the odds said helped beat their odds by 3.9 points more than moves said to hurt (slope 0.71: right direction, somewhat too big). A shrink fitted on the tune half did not hold on the test half (slopes 1.23 playoffs, 1.69 title), so move deltas are not shown to users yet; `odds_delta` stays for the check and the trade analyzer's follow-up, which faces the same bar.
- `TALENT_SCALE` = 1.0, picked on the tune half (0.6, 1.0, 1.5, 2.0 tried: summed playoff + title Brier 0.1991, 0.1982, 0.1992, 0.1999). Wire = the third-best free player per position likely to play.
- Left out: future NFL byes in live leagues (only next week's is known from Sleeper's projections), injuries beyond the current news (a healthy player's weekly chance to play is the platform's or 0.92 in the check), the order of good and bad weeks.
