# Draft strategies, tested on real drafts

Last updated 2026-12-16. The data of the strategies page (`/app/strategies/`, served
from `backend/src/ontheclock/showcase/strategies.json`). `tests/unit/test_strategies.py`
fails when the table below and that file disagree.

The page leads with its answer: a headline counted from the data and worded as two
seasons (how many strategies "clearly" helped, and how many maybe did), then one row per
strategy under Clearly helps, Clearly hurts, Maybe (smaller gaps, or mixed), No clear
effect and Waiting on data. "Clearly" means a `helps` or `hurts` verdict with a gap of
more than 25 points in each season (`CLEAR_POINTS` in `StrategiesPage.tsx`). That line was
drawn by hand, with these results in view: two seasons are too few to be sure of smaller
gaps. The data file's verdicts are unchanged. A season that isn't whole yet is said so
under the headline (2026 has 13 weeks so far). A row opens to its rule, finding and
tables. The method text and the chart are folds, closed by default, so the page stays
short on a phone (about 2,200 px at 390 px wide; the e2e checks it is under 2,600).

## How each strategy was tested

Each strategy is a forced change to the advice. It drafted one seat of real Sleeper redraft leagues (late-August drafts) in place of the real manager, against the league's real other teams, and was scored on the players' real weekly points with waiver-wire lineups. Results are the strategy's team minus the advice's team, seat by seat, with 95% bootstrap intervals, over about 630 seats a season (the sealed final-test drafts were left out). 2026 has 13 weeks of results so far. A verdict needs the interval to clear zero: 'helps' or 'hurts' in both seasons, 'leans' in one, 'noise' in neither.

- The baseline is the advice with a light look ahead (6 options x 10 players), the
  same for every strategy, so the numbers compare strategies, not settings. A strategy
  overrides the advice only where its rule says: a banned position is skipped in the
  advice's list, a forced one is the advice's best of that position (or the best by ADP
  when the list has none).
- Seats: one per draft, chosen by the backtest's seeded draw; the tune and test parts
  are pooled; the sealed drafts (`ontheclock/sealed.py`) stay sealed.
- Seasons are played head to head over 200 random schedules per league for the
  playoff rate (`backtest/season.py`). 2026 is compressed (13 weeks: 10 + 3).
- A handcuff is identified without future knowledge: the running back on the same
  NFL team with the next-highest preseason projection below the starter's.
- Robust RB was also run against the full advice with pick odds (pick model never
  trained on the replayed season: 2024-only for 2025, 2024+2025 for 2026; 150
  simulated drafts per prediction). That is the result shown for it.

## Results

Strategy minus advice, per seat, 95% percentile bootstrap intervals (10,000 resamples of
seats, seed 20261216, made by `mkjson.py` from the replay output; nothing is edited by hand). Points are season points;
playoffs are percentage points of playoff rate. Verdicts: helps or hurts = the points
interval clears 0 in both seasons; leans = in one season only, the other holds 0; mixed = opposite directions; noise = neither; pending = not measured yet.
Rows without numbers were measured another way (see the rules below): too-small =
real but too small to change a draft.

| Strategy                            | Verdict     | 2025 points            | 2025 playoffs (pp)   | 2026 points          | 2026 playoffs (pp)  |
| ----------------------------------- | ----------- | ---------------------- | -------------------- | -------------------- | ------------------- |
| Robust RB                           | helps       | +18.7 [+8.2, +29.5]    | +4.2 [+2.0, +6.5]    | +12.2 [+3.1, +21.3]  | +2.4 [+0.1, +4.7]   |
| Avoid bye-week clashes              | too-small   |                        |                      |                      |                     |
| Late-round breakout picks           | noise       |                        |                      |                      |                     |
| Nominate to drain budgets (auction) | too-small   |                        |                      |                      |                     |
| Waiver handcuff                     | noise       | +0.0 [-0.3, +0.3]      | +0.1 [+0.0, +0.3]    |                      |                     |
| Extra bench WR                      | noise       | -0.6 [-1.9, +0.6]      | +0.2 [-0.1, +0.6]    | -0.0 [-1.0, +1.0]    | -0.3 [-0.7, +0.1]   |
| QB-WR stack                         | noise       | -0.9 [-3.2, +1.4]      | -0.4 [-1.0, +0.1]    | +0.1 [-2.7, +2.8]    | -0.2 [-0.9, +0.5]   |
| Early tight end                     | mixed       | +7.1 [+2.3, +12.0]     | +0.7 [-0.5, +1.8]    | -9.4 [-14.4, -4.4]   | -2.6 [-4.0, -1.2]   |
| Extra bench RB                      | hurts       | -5.3 [-7.4, -3.3]      | -1.2 [-1.8, -0.6]    | -1.4 [-2.8, -0.1]    | -0.3 [-0.9, +0.2]   |
| Late quarterback                    | leans-hurts | +0.6 [-5.5, +6.5]      | -0.5 [-1.8, +0.8]    | -8.4 [-13.6, -3.0]   | -3.1 [-4.6, -1.7]   |
| Hero RB                             | noise       | -10.0 [-20.0, +0.1]    | -0.6 [-2.8, +1.7]    | -1.3 [-9.2, +6.8]    | -0.4 [-2.3, +1.6]   |
| Draft handcuff                      | hurts       | -13.2 [-17.0, -9.6]    | -2.5 [-3.5, -1.5]    | -4.6 [-7.6, -1.6]    | -1.5 [-2.4, -0.6]   |
| K and DEF last                      | leans-hurts | -18.8 [-22.6, -15.2]   | -2.0 [-2.9, -1.1]    | -1.6 [-4.2, +1.1]    | -0.5 [-1.4, +0.5]   |
| Late tight end                      | leans-hurts | -26.7 [-36.6, -17.1]   | -5.8 [-7.9, -3.7]    | -2.4 [-10.6, +5.9]   | -1.6 [-3.6, +0.5]   |
| Early quarterback                   | hurts       | -62.2 [-71.9, -52.6]   | -9.5 [-11.7, -7.4]   | -40.6 [-47.6, -33.6] | -10.1 [-12.1, -8.2] |
| Zero RB                             | hurts       | -100.5 [-113.0, -88.4] | -19.6 [-22.2, -17.1] | -26.2 [-34.0, -18.6] | -6.1 [-8.0, -4.2]   |

Robust RB without pick odds (the same test as every other row):

| Strategy  | 2025 points         | 2025 playoffs (pp) | 2026 points          | 2026 playoffs (pp) |
| --------- | ------------------- | ------------------ | -------------------- | ------------------ |
| Robust RB | +19.0 [+9.7, +28.6] | +3.2 [+1.2, +5.3]  | +22.3 [+13.0, +31.7] | +4.3 [+1.9, +6.8]  |

## The rules

- **Robust RB** (`robust-rb`): Take running backs with two of your first three picks.
- **Avoid bye-week clashes** (`bye-weeks`): Avoid starters at one position who share a bye week. Measured another way: Issue #306: measured on every real roster of the tune drafts.
- **Late-round breakout picks** (`breakout-picks`): In late rounds, pick the players a model rates likeliest to break out (age, depth chart, an opening on the team), not the best projection. Measured another way: Issue #314: breakout classifiers, fit on one season and tested on the other.
- **Nominate to drain budgets (auction)** (`drain-nominations`): In an auction, nominate players you do not need so that other teams spend on them. Measured another way: Issue #313: 2,719 verified auction rooms, 2024 to 2026.
- **Extra bench WR** (`bench-wr`): Spend the fourth-to-last pick on one more wide receiver.
- **QB-WR stack** (`stack`): Once you have a quarterback, prefer his own wide receivers when the advice lists one near the top.
- **Early tight end** (`early-te`): Take a tight end by round 3.
- **Extra bench RB** (`bench-rb`): Spend the fourth-to-last pick on one more running back.
- **Late quarterback** (`late-qb`): No quarterback before round 8.
- **Hero RB** (`hero-rb`): One running back by round 2, then none until round 6.
- **Draft handcuff** (`handcuff`): In the last six rounds, take the backup of your best running back: the next-highest preseason projection at running back on his NFL team.
- **K and DEF last** (`kdef-last2`): Kicker and defense only in the last two rounds.
- **Late tight end** (`late-te`): No tight end before round 8.
- **Early quarterback** (`early-qb`): Take a quarterback by round 3.
- **Zero RB** (`zero-rb`): No running back in rounds 1 to 4.
- **Waiver handcuff** (`waiver-handcuff`): Add your starting running back's backup off waivers: the waiver helper raises a backup's estimate by about a quarter of the starter's points per game when the starter may be out. Measured on the 2025 in-season crawl only (766 leagues, 3,017 seats, tune part, news as a midweek run sees it): +0.0 points over the season, so no effect. Numbers: `/mnt/project-files/waivers/full-crawl-1216/` (`sweep-form.txt`).

## What changes the advice

Nothing here changes the advice by itself. The advice has one value calculation and no
position rules; a strategy that helps is a sign that calculation misjudges something,
and the fix goes into the calculation, measured the usual way (tune part, then the
2026 weeks), before it ships.

**Guillotine leagues** (lowest score each week is out; issue #585, December 2026): no change.
27 changed drafters, among them early weeks first, byes spread out, no stashes and safe
players, gained at most 0.9 titles per 100 leagues in simulated seasons (the bar was 2),
and none of the 7 taken further clearly gained on 2020-2022 results (best: no stashes,
+0.2 [-1.7, +2.0]). A point in a late week is worth more titles than one in September.
Numbers:
`/mnt/project-files/swarm-1222/guillotine-draft/RESULTS.md`.

Scripts: `/mnt/project-files/strategies/` (`strat.py` forced-variation drafter,
`summ.py`, `mkjson.py`).
