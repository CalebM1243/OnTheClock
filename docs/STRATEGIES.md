# Draft strategies, tested on real drafts

Last updated 2026-12-16. The data of the strategies page (`/app/strategies/`, served
from `backend/src/ontheclock/showcase/strategies.json`). `tests/unit/test_strategies.py`
fails when the table below and that file disagree.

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

Strategy minus advice, per seat, 95% bootstrap intervals. Points are season points;
playoffs are percentage points of playoff rate. Verdicts: helps or hurts = the points
interval clears 0 in both seasons; leans = in one season only, same direction in the
other; mixed = opposite directions; noise = neither; pending = not measured yet.
Rows without numbers were measured another way (see the rules below): too-small =
real but too small to change a draft.

| Strategy | Verdict | 2025 points | 2025 playoffs (pp) | 2026 points | 2026 playoffs (pp) |
| --- | --- | --- | --- | --- | --- |
| Robust RB | helps | +18.7 [+8.0, +29.8] | +4.2 [+2.1, +6.3] | +12.2 [+3.0, +21.0] | +2.4 [+0.3, +4.7] |
| Avoid bye-week clashes | too-small | | | | |
| Late-round breakout picks | noise | | | | |
| Nominate to drain budgets (auction) | too-small | | | | |
| Extra bench WR | noise | -0.6 [-1.9, +0.5] | +0.2 [-0.1, +0.7] | -0.0 [-1.1, +1.0] | -0.3 [-0.7, +0.1] |
| QB-WR stack | noise | -0.9 [-3.2, +1.4] | -0.4 [-1.0, +0.1] | +0.1 [-2.6, +3.0] | -0.2 [-0.9, +0.5] |
| Early tight end | mixed | +7.1 [+2.4, +12.1] | +0.7 [-0.5, +1.8] | -9.4 [-14.3, -4.5] | -2.6 [-4.0, -1.1] |
| Extra bench RB | hurts | -5.3 [-7.5, -3.3] | -1.2 [-1.8, -0.6] | -1.4 [-2.8, -0.1] | -0.3 [-0.9, +0.2] |
| Late quarterback | noise | +0.6 [-5.3, +6.6] | -0.5 [-1.9, +0.9] | -8.4 [-13.8, -2.8] | -3.1 [-4.5, -1.7] |
| Hero RB | leans-hurts | -10.0 [-19.4, -0.2] | -0.6 [-2.7, +1.5] | -1.3 [-9.5, +6.9] | -0.4 [-2.4, +1.6] |
| Draft handcuff | hurts | -13.2 [-16.8, -9.5] | -2.5 [-3.6, -1.5] | -4.6 [-7.5, -1.7] | -1.5 [-2.4, -0.6] |
| K and DEF last | leans-hurts | -18.8 [-22.7, -15.2] | -2.0 [-2.8, -1.1] | -1.6 [-4.2, +1.0] | -0.5 [-1.4, +0.5] |
| Late tight end | leans-hurts | -26.7 [-36.7, -16.9] | -5.8 [-8.0, -3.7] | -2.4 [-10.6, +6.1] | -1.6 [-3.7, +0.6] |
| Early quarterback | hurts | -62.2 [-71.7, -52.1] | -9.5 [-11.6, -7.3] | -40.6 [-47.7, -33.9] | -10.1 [-12.1, -8.2] |
| Zero RB | hurts | -100.5 [-112.1, -88.6] | -19.6 [-22.3, -17.2] | -26.2 [-34.2, -19.1] | -6.1 [-8.1, -4.1] |
| Waiver handcuff | pending | | | | |

Robust RB without pick odds (the same test as every other row):

| Strategy | 2025 points | 2025 playoffs (pp) | 2026 points | 2026 playoffs (pp) |
| --- | --- | --- | --- | --- |
| Robust RB | +19.0 [+9.5, +28.7] | +3.2 [+1.1, +5.3] | +22.3 [+13.3, +31.7] | +4.3 [+1.9, +6.8] |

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
- **Waiver handcuff** (`waiver-handcuff`): Pick up your starting running back's backup off waivers instead of the usual best pickup.

## What changes the advice

Nothing here changes the advice by itself. The advice has one value calculation and no
position rules; a strategy that helps is a sign that calculation misjudges something,
and the fix goes into the calculation, measured the usual way (tune part, then the
2026 weeks), before it ships.

Scripts: `/mnt/project-files/strategies/` (`strat.py` forced-variation drafter,
`summ.py`, `mkjson.py`).
