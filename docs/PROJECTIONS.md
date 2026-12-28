# In-house projection system

Tracked in issue #412. Three parts, each built so it can be tested on its own:

1. **Stat model** (free nflverse data): team plays and pass/run split, player shares,
   efficiency, games played, scored per league. Rebuilt as of any past preseason so it can
   be backtested over 10+ seasons.
2. **News layer** (agents): depth charts, coaching and scheme, free agency, rookie draft
   capital, camp reports become usage adjustments. Agents classify events and the stat
   model prices them. It can't be fairly backtested on past seasons (models know the
   outcomes), so it is tested with a frozen 2027 preseason snapshot.
3. **Blend** with Sleeper projections, weighted by what tests best.

Nothing here changes live advice until a fair backtest shows a gain on both clean
seasons (2025 and 2026 Sleeper payloads are the only leak-free ones).

## nflverse data (`ontheclock nflverse`)

Free public tables from the [nflverse data releases](https://github.com/nflverse/nflverse-data).
`ontheclock nflverse fetch --out data/nflverse --seasons 2015-2025` downloads them into a
cache with a manifest (`manifest.json`: URL, fetch time, sha256, size, row count per file);
`ontheclock nflverse check --out data/nflverse --seasons 2015-2025` fails when a table was
not fetched, a file is missing or not the size the manifest says, a file has fewer rows
than a normal season (the in-progress season will be flagged), or the schedule lost games
(`--deep` also re-hashes every file). Reading a cached file re-checks its hash, so a
backtest can always say which copy of the data it used. Run one fetch at a time per cache
directory. A damaged download (truncated, bad gzip, not UTF-8) is retried, then reported;
one bad table never stops the rest, and the exit status is 1 if any failed. Each file has
a 20-minute total limit, 600 MB compressed and 4 GiB of text. The code is in
`backend/src/ontheclock/nflverse/`.

| Table                       | Since      | Notes (checked 2026-12-21)                                                                                                                                                      |
| --------------------------- | ---------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `player_stats`              | 1999       | weekly stat lines, release `stats_player`. The older `player_stats` release stops at 2024 (its 2025 file is 404), so only the new one has the 2025 test season                  |
| `pbp`                       | 1999       | play by play, about 50 MB gzipped a season                                                                                                                                      |
| `snap_counts`               | 2013       | offense, defense and special-teams snaps per player-game                                                                                                                        |
| `rosters`, `weekly_rosters` | 1999, 2002 | include Sleeper, ESPN and GSIS ids                                                                                                                                              |
| `depth_charts`              | 2001       | 2001-2024 weekly, week 1 on, regular season only. 2025 is a different layout: a timestamped scrape from August 2025 (about 220 snapshots), which does allow preseason as-of use |
| `injuries`                  | 2009       | weekly report, week 1 on, no preseason weeks. `date_modified` is filled 2012-2024 only                                                                                          |
| `draft_picks`               | all        | one file for every season                                                                                                                                                       |
| `schedules`                 | all        | games with dates and lines                                                                                                                                                      |

### What this means for injury work (#408)

nflverse has the actual weekly injury statuses and the depth charts back to 2009, which is
enough to fit expected games missed from a status and a body part. It does **not** carry
preseason statuses or depth charts for past seasons (reports start in week 1, which is
after the draft), so the as-of-draft status for advice has to come from dated Sleeper
snapshots (`ontheclock sleeper snapshot`), which exist for 2025 on. Nothing here needs a
paid source for the fit; the as-of status test is limited to the seasons with snapshots.

### Licences

The nflverse-data repository is under CC BY 4.0 (its `LICENSE.md`, read 2026-12-22): a
dated private copy for research, never republished, is covered, with attribution to nflverse
for anything derived and published. That check is of nflverse's own licence only; it did not
look upstream of nflverse (the trades file carries Pro Football Reference ids), so check a
table's own page before publishing anything derived from it (#222 covers the legal pass).

ffopportunity (read 2026-12-28, its README's "Terms of Use"): the R code is GPL v3, and the
models and expected-points data are CC BY-SA 4.0. So the Touchdown luck page
(`/app/touchdowns/`, #2208) credits ffopportunity and nflverse, links the licence and says
its tables are shared under the same one. Anything else built from those numbers and shown
must do the same.

## The as-of dataset (`ontheclock/projection/asof.py`)

Every projection model and backtest reads past data only through `build_asof(cache,
season)`. It returns what was knowable at the cutoff, defined once for every season as
the last Friday before ISO week 35 (2025-08-22, 2026-08-21):

- weekly stats, played games and other tables: seasons **before** the projected season;
- the projected season's own schedule: dates and teams only, no scores, results or lines;
- draft picks up to and including the projected season (the draft is in April);
- ids (GSIS, Sleeper, ESPN, birth date) from rosters up to that season; a roster's team
  is never read from there;
- a team per player under one of two rules, and the rule that gave each one.

`assert_no_future` re-checks the finished dataset on every build (history, games,
schedule, draft, the cutoff, the team rule), so a later change that lets the future in
fails a test. It also checks `provenance`, which holds the sha256 and fetch time of each
file read, against an allowlist per team rule. In `prior_team` mode a build may read only
`player_stats` for seasons before the projected one, `rosters` up to it, and the whole
files `schedules` and `draft_picks` (those two are filtered by content, so their checks
are on the rows); `week1_roster` adds `weekly_rosters` for the projected season and
nothing else. Any other table or season (play by play, injuries, snap counts, a later
roster) raises `LeakError`, so a new input has to be added to the allowlist on purpose.

### The two team rules

| Rule                   | What it knows                                                 | Leak                                    |
| ---------------------- | ------------------------------------------------------------- | --------------------------------------- |
| `prior_team` (default) | last team played for, plus this year's draft team for rookies | none, but misses free agency and trades |
| `week1_roster`         | the week-1 roster, which includes offseason moves             | final roster cuts (after the cutoff)    |

`ontheclock projection teams --data data/nflverse --seasons 2016-2025` measures the
difference on players who played the year before. Over 2016-2025 about 60% are on the
same team at week 1, about 22% have a different team (the moves the news layer has to
find) and about 16% are not on a week-1 roster at all (cut, retired, reserve lists). The
per-season table (2025: 1,996 played in 2024; 1,219 same team; 432 moved; 345 missing;
589 on a week-1 roster with no 2024 stats) is the size of what `week1_roster` knows that
`prior_team` doesn't, and a backtest must report results under both rules.

### Known residual leaks

- nflverse files are current copies, not snapshots: stat corrections made after a season
  ended are in the numbers (small; no known bias towards outcomes of the next season).
- Week-1 rosters know final cuts (above). `prior_team` has no such leak.
- Draft-day team for rookies is exact; trades of drafted players before the cutoff are
  not seen under `prior_team`.
- Player ids are matched on GSIS; a player whose id changed would look like a new player.
- Ids and birth dates come from `rosters/S`, a current copy of that season's roster, so a
  player first signed after the cutoff has an id there (no team, no outcome). "Has an id"
  never means "was on a roster at the cutoff".

## The evaluation harness (`ontheclock projection backtest`)

`run_backtest` scores projectors on rolling test seasons. For each test season `Y` it builds
the as-of dataset for `Y`, picks the population from that dataset alone, gives every
projector the same dataset and candidates, and only then reads the real season. The
population is, per position, the top K veterans by `0.6 x last season's points + 0.4 x the
season before` (QB 24, RB 60, WR 72, TE 24) plus every rookie drafted in rounds 1-3.

- **Baselines** every model must beat: `last_year` (last season's points per game times
  the usual share of games), `shrunk` (`last_year` times a fitted regression-to-the-mean
  factor, below), `three_year` (3-2-1 weighted rate) and `age_curve` (the
  three-year rate times an age factor fitted on earlier seasons). Rookies use the mean
  first-year points of earlier classes by position and round.
- **Metrics** per position: MSE, MAE, Spearman rank correlation, and the share of the
  predicted top tier (QB/TE 12, RB/WR 24) that finished in it.
- **Comparison**: paired by player-season (squared error of the model minus that of the
  baseline, negative = better), a bootstrap that resamples whole (season, team) clusters,
  and the number of test seasons won.
- **Pass rule** (written before any model): the pooled interval is entirely below 0 and
  the model is better in at least 8 of 11 test seasons (scaled for fewer seasons).
- **Placebo** (`--placebo`): each projector sees history shuffled between players of the
  same position. It must score far worse than on real history, or something leaks.
- A projector gets only the as-of dataset; a projector that skips a candidate is refused.

Results on real nflverse data, test seasons 2015-2025 (history from 2012), PPR, prior-team
rule (raw files in the project files under `projection-research/stat-model/`):

| Model      | MSE (all) | Spearman | Top-tier hit | MSE on shuffled history |
| ---------- | --------- | -------- | ------------ | ----------------------- |
| last_year  | 7,875     | 0.56     | 0.62         | 16,296                  |
| shrunk     | 6,323     | 0.57     | 0.62         | 16,187                  |
| three_year | 8,152     | 0.52     | 0.60         | 15,493                  |
| age_curve  | 7,705     | 0.55     | 0.61         | 15,581                  |

`shrunk` is `last_year` times a per-position factor fitted from earlier seasons only:
for each of the three seasons before `S`, the population is picked from history cut before
that season and the factor is real over projected points of those veterans, pooled. The
population is picked on last year's points, so plain `last_year` over-shoots veterans by
about 30%; a flat 0.8 on veterans already cuts MSE by 20% and wins in every season, so a
model could "beat" `last_year` or `age_curve` just by regressing to the mean. `shrunk`
collects that: its veteran bias is within +/-5 points. It beats `last_year` by -1,552
[-1,862, -1,234] (11 of 11 seasons) and `age_curve` beats `three_year` (-447 [-605, -291],
11 of 11) but loses to `shrunk` (+1,382 [+1,046, +1,725], 0 of 11).

**The bar for a real model is the strongest baseline**: the baseline with the lowest pooled
MSE on the first half of the test seasons (printed by the run, `strongest_baseline` in the
JSON; `shrunk` today), chosen before the rest are looked at. The pick is made on test seasons (the first half), which can only favour the baseline.
A model's verdict is `passes_against_strongest`: the pass rule above on the pooled row
against the strongest of the other models, so nobody picks the baseline after seeing the
result. A season's error is about 80 points, mostly games
missed. `three_year` is worse than `last_year` (+277 [+42, +520], 4 of 11): more years of
rate do not help while games missed dominate.

Guards added after review (PR 439):

- **Rookie level.** Rookie means use only draft classes inside the history. Counting
  earlier classes as zero points once made every rookie projection about a fifth of the
  real level and the baselines look 14% worse than they are. The run now prints mean error
  by position and rookie/veteran and fails when a baseline's rookie level is off by more
  than 25% of the mean actual points (n >= 30). Veterans are printed but not gated: the
  population is picked by last year's points, so projecting from last year over-projects
  them by construction (about +30%).
- **Reads are recorded.** The build helpers get the cache only through a recording
  wrapper, `provenance` lists the files actually read, and `assert_no_future` rejects any
  not on the allowlist, so a helper that reads the projected season raises `LeakError`.
- **The real season is read after every projector has run**, and each projector gets its
  own copy of the mutable mappings. A projector's output is checked (all scorings present,
  finite points, games at least 0) with the model and player named in the error.
- **PASS is printed on the pooled row only**: the rule is written for the pooled
  difference, and 5 rows x 3 pairs would pass one by chance.
- **Placebo.** History is rotated within each position among players who played in the
  last three seasons (plus the candidates), a derangement, so nobody keeps their own past.
  It breaks the link between a player and their stat history only; teams, ages and the
  draft are left alone, so a model that gains from those channels still shows it under the
  placebo. Real history scores 6.3-8.2k MSE, shuffled 15.5-16.3k with rank correlation
  about 0.1: the harness is not leaking.
- **Command input**: `--resamples` is 1 to 100,000 (the draw is chunked), the output
  folder is checked before the run, `projection teams` fails cleanly on a bad
  `--first-season`, and the JSON has `null` instead of `NaN`.

Known limits: `cutoff_date` is documentation only (stats are cut at the season boundary,
the draft is in April); `team_games` counts 16 vs 17 only and ignores the 2022 cancelled
game and strike years.

The baselines are weak by design (a season's error is about 95 points, mostly games
missed). `age_curve` beats `three_year` pooled (-447 [-605, -291], better in 11 of 11
seasons) and on RB and WR; `three_year` does not beat `last_year` (more years of rate do
not help while games missed dominate). The placebo more than doubles the error and drops
the rank correlation to about zero, so the harness is not leaking. The first real model
(team layer, shares, games) has to beat `age_curve`, the strongest of the three.

## The team layer (`ontheclock projection team-layer`)

The first piece of the stat model predicts each team's pass attempts and carries per game
from its own last two seasons (ridge regression, ridge 1.0, intercept unshrunk). Run it
with `ontheclock projection team-layer --data data/nflverse --seasons 2015-2025`
(`--placebo` shuffles which team owns which history).

Two models, one decision made before looking at the test seasons: `ridge` (above) and
`ridge_level`, which predicts the deviation from last season's league mean from the
teams' deviations in the last two seasons, so a league-wide shift moves the forecast.
Test seasons 2015-2025, history from 2012, paired and clustered by team (MSE differences,
negative is better):

| Target        | ridge vs last year       | ridge vs league mean     | ridge_level vs league mean | ridge_level vs ridge       |
| ------------- | ------------------------ | ------------------------ | -------------------------- | -------------------------- |
| pass attempts | -4.2 [-5.9, -2.7], 10/11 | -1.2 [-2.4, -0.1], 9/11  | -1.6 [-2.9, -0.6], 11/11   | -0.39 [-0.70, -0.10], 7/11 |
| carries       | -3.2 [-4.8, -1.8], 11/11 | -1.4 [-2.5, -0.5], 10/11 | -1.3 [-2.4, -0.5], 9/11    | +0.08 [-0.05, +0.22], 6/11 |

**Bias.** The run prints mean predicted minus actual per game, pooled and by season.
`ridge` runs high on pass attempts (+0.63 pooled; +1.4 to +1.7 in 2022 and 2024-2025,
+0.5 in 2023): league pass volume rose over those years while the fitted intercept is an
average over earlier years. Last year's rate and the league mean sit at +0.26 pooled
(+0.7 to +1.6 in 2017, 2021-2022, 2024-2025). `ridge_level` removes the extra drift
(+0.26 pooled, the same level as last year's league mean, since the deviations sum to
zero); what is left is the league-wide rise itself, which no history-only level model
sees coming. Carries are flat (-0.08 and -0.01). `ridge_level` is the team layer used
downstream: better than `ridge` on pass attempts (CI below 0, 7 of 11 seasons), level on
carries.

**Placebo** (team histories rotated between teams, no team keeps its own): `ridge` loses
to the league mean on both targets (pass attempts +3.0 [+1.9, +3.9], 0 of 11 seasons;
carries +1.7 [+1.1, +2.3], 1 of 11), as it must. Raw output is in the project files under
`projection-research/stat-model/`.

A head-coach-change term got a coefficient of -0.10 attempts per game and no MSE change,
so it was dropped. Old team codes (OAK, SD, STL) are mapped to LV, LAC and LA.

## The usage layer (`ontheclock projection usage`)

Turns team volume into a player's stats **per game played** (games played are a separate
layer): per-game opportunities are the player's predicted share of the team's attempts,
carries or targets times the team layer's `ridge_level` volume, and each stat is
opportunities times an efficiency rate (completions, yards and touchdowns per attempt;
yards and touchdowns per carry; catches, yards and touchdowns per target).

- **Shares**: a ridge per position and opportunity on the player's share (per game played)
  in each of the last two seasons, fitted on earlier seasons only. Shares are not
  constrained to add up to the team total: per-game-played shares are not additive (they
  would have to be weighted by the games each player is expected to play), so the
  constraint belongs to the assembly item (#420), where the games distribution lives.
- **Efficiency**: the player's pooled last-two-season rate shrunk toward the position's
  last-three-season rate, `(n r + k r0) / (n + k)`, with `k` picked per position and rate
  from earlier transitions (grid 0 to 1,600 opportunities).
- **Population**: players with at least 8 games last season (position as of last season)
  who played at least 4 games in the test season; the stat is per game played. This drops
  exactly the players whose role vanished in camp or who were hurt early, so these are
  conditional errors, not draft-time errors; games played are scored in their own layer.
  The score mixes stayers with players who changed teams in the test season (scored with
  their prior team's volume); the table below is also split into the two.
- **Baselines** (all fitted from earlier seasons only): `last_year` (the player's own
  last-season rate per game), `position_mean` (the position's mean per game), and
  `shrunk_last_year`, `w * last_year + (1 - w) * position_mean` with one least-squares
  weight `w` per position and stat fitted on earlier transitions (clipped to 0..1). The
  last is the strongest bar, the same lesson as the harness (`shrunk` there): a one-
  parameter regression to the mean already beats raw last year on most stats (the review
  that asked for it counted 20 of 23).
- **Acceptance rule** (the harness's pass rule): the model is used for a stat only when
  its paired, team-clustered MSE difference against `shrunk_last_year` has an interval
  entirely below 0 **and** it is better in at least 8 of 11 test seasons; otherwise the
  layer uses `shrunk_last_year` for that stat. About 20 stats are judged at 95% each, so
  expect about one false win in 20 without correction; the wins below are large.

Test seasons 2015-2025, history from 2012 (raw JSON and text in the project files under
`projection-research/stat-model/`). `full` against `shrunk_last_year`, MSE per game:

| Stat               | full minus blend, all [interval], seasons better | Layer uses            |
| ------------------ | ------------------------------------------------ | --------------------- |
| RB rushing TDs     | -0.0042 [-0.0071, -0.0013], 9/11                 | **full**              |
| WR receiving TDs   | -0.0037 [-0.0051, -0.0024], 11/11                | **full**              |
| TE receiving TDs   | -0.0021 [-0.0036, -0.0006], 10/11                | **full**              |
| RB receiving TDs   | -0.0005 [-0.0009, -0.0001], 7/11                 | blend (7 of 11)       |
| QB interceptions   | -0.0053 [-0.0109, +0.0004], 7/11                 | blend                 |
| RB rushing yards   | +14.6 [+0.5, +29.2], 5/11                        | blend (full is worse) |
| the other 16 stats | intervals include 0                              | blend                 |

So the touchdown rates are the one thing the layer adds; shares, the team layer and the age
term add nothing measurable per game over a one-parameter shrink. Against raw `last_year`
(the weaker bar of an earlier draft of this layer) `full` looked better on 16 of 23 stats;
that was mostly the regression to the mean that the blend gives with one parameter.
Stayers and movers (by stat, full minus blend): the TD gains hold for both; for movers the
model is ahead of the blend on several volume stats (for example QB attempts -11.4,
RB rushing yards -13.8, TE receiving yards -4.9, n = 68 to 350 rows, not significant),
while for stayers it is level or behind (RB rushing yards +23.9). Movers are the players
who most need a layer that knows the new team: see the next paragraph.

**Does knowing the new team help?** `projection usage --team-mode week1_roster` assigns each
player the team on the week-1 roster instead of last season's, so the layer prices a mover
at his new team's volume. That roster is known only in September and leaks late cuts, so
it is an upper bound on what a dated preseason roster could give. A mover is a player whose
team changed since last season (66 to 354 per position and stat, 2015-2025). Full minus
blend for movers (intervals below 0 as printed, 1,000 resamples): with last year's team,
RB rushing TDs -0.006 [-0.012, -0.002] 10/11 (the one win by the 8-of-11 rule), QB carries
-0.24 [-0.47, -0.04] 6/11 and RB receiving TDs -0.0007 [-0.0013, -0.0001] 6/11 (below zero,
not enough seasons); with the new team known, RB rushing TDs -0.007 [-0.012, -0.002] 9/11 and
WR receiving TDs -0.002 [-0.004, -0.000] 9/11 are wins and RB receiving TDs is again below
zero in 6/11. About two of the 46 intervals would fall below 0 by chance, which is what the
non-TD ones look like; a rerun with another resampling seed moves edge cases (TE receptions
is on the edge in some runs). Volume stats stay inside noise: QB attempts -9.0 [-26.4, +5.9]
against -11.3 [-25.4, +0.5]; RB carries +0.2 against -0.3; WR targets +0.01 against -0.00;
TE receiving yards -8.3 against -4.8. The mover flag is read from the test season's team (the team he
played most weeks for), so it includes in-season trades and players who signed elsewhere after
the cutoff: it only labels the rows, the model never sees it, and under `prior_team` the movers
are the ones the model could not have known, and the blend baseline is the same in
both modes. The only difference between the modes is WR receiving TDs crossing the line when
the new team is known (an edge, from -0.0020 [-0.004, 0.000] to -0.0022 [-0.004, -0.000]). So
the new team does not help volume per game over a one-parameter shrink, and the movers part
of #419 closes with no gain; the rookie layer
is where team context was tried (and added nothing either). Raw output:
`/mnt/project-files/projection-research/stat-model/movers/`.

**Ablation** against `full` (positive = removing the piece hurts): the share ridge matters
only against _unshrunk_ last year; the touchdown shrinkage is what the wins above come
from (removing it costs +0.006 to +0.008 on RB rushing and WR receiving TDs); the team layer
and age change almost nothing per game. The full table is in the JSON.

**Placebo** (player histories shuffled within position): `full` beats `position_mean`
on none of the 23 stats, as it must. The blend baseline is not meaningful under the
placebo (its weights are fitted on real history and applied to shuffled rates), so only
the comparison with the position mean is read.

Not in this layer: rookies and players who changed teams (see "The rookie layer"), games played (see the next section) and
the conversion to fantasy points (#420).

## The games-played layer (`ontheclock projection games`)

Games missed are most of a season's error and repeat only weakly, so this layer predicts a
**distribution** over the share of the team's games a player plays (six bins: under 20%,
20-45%, 45-70%, 70-90%, 90-100%, every game), not a point. A multinomial logistic fit on
position, age (and its square), the last two seasons' share of team games and whether last
season was lost (share under 50%), trained on earlier seasons' veterans of the harness
population. It is scored by log score and CRPS (ranked probability score over the ordered
bins), paired and clustered by team, against:

- `flat`: the position's pooled distribution over earlier seasons;
- `history`: the player's own last three seasons' bins, mixed with the flat distribution
  (a weak baseline: three observations against two pseudo-seasons of flat, untuned, so the
  +0.207 below says how bad raw history is, not how good the model is);
- `lastbin`: the empirical distribution of this season's bin given the position and last
  season's bin (add-one smoothed), fitted on the same earlier seasons.

Test seasons 2015-2025, veterans only (rookies are #419). Positive = model better:

| vs      | metric    | all                            | QB      | RB      | WR      | TE     |
| ------- | --------- | ------------------------------ | ------- | ------- | ------- | ------ |
| flat    | log score | +0.026 [+0.015, +0.038], 9/11  | +0.038* | +0.025* | +0.032* | +0.002 |
| flat    | CRPS      | +0.030 [+0.020, +0.042], 10/11 | +0.034* | +0.036* | +0.032* | +0.010 |
| history | log score | +0.207 [+0.178, +0.236], 11/11 | +0.18*  | +0.20*  | +0.23*  | +0.18* |
| history | CRPS      | +0.072 [+0.054, +0.089], 11/11 | +0.06*  | +0.07*  | +0.08*  | +0.04* |
| lastbin | log score | +0.042 [+0.027, +0.056], 10/11 | +0.08*  | +0.03*  | +0.03*  | +0.06* |
| lastbin | CRPS      | +0.024 [+0.014, +0.034], 11/11 | +0.03   | +0.03*  | +0.02*  | +0.02  |

(`*` = interval above 0.) The gain over a flat position distribution is small, which is the
finding: last season's games repeat weakly, and a player's own history alone is _worse_
than flat (pooled log score -1.89 against -1.71; model -1.68; `lastbin` -1.72, its cells
are too thin to beat flat). The acceptance rule is the interval above 0 pooled and better
in at least 8 of 11 seasons against the best baseline by pooled score (flat: 9/11 and
10/11). TE shows no gain over flat. Placebo
(histories rotated between players of a position and season): the model loses to flat
(-0.009 [-0.015, -0.003], 3/11 seasons), as it must. The printed reliability table
compares the mean predicted probability of each bin with its observed frequency; the
model is a little low on the 70-90% bin (0.20 against 0.25) and high on full seasons
(0.31 against 0.27), which is the drift between seasons that a fit on earlier ones cannot
see.

`EDGES` and `RIDGE` were set by hand and not searched over or tuned, but the 2015-2025
scores were seen while the layer was built, so they are exploratory: the held-out check is
2026, scored once its games are in. The model's weaker year pairs (RB 6/11, QB 7/11 against
flat) are why the layer is a spread input, not a point forecast.

It changes no point projection. The acceptance rule of #418 is met (pooled interval above
0 against both baselines), so the only consumer is the Monte Carlo spread of the assembly
item (#420). A preseason injury-status feature (#408) would be one more column of the same
fit; free data has no preseason status (see "nflverse data"), so it waits for the dated
Sleeper snapshots and is scored on 2025 and 2026 only.

## The rookie layer (`ontheclock projection rookies`)

A rookie has no history, so the priors are what is known in April: the draft round and
pick, plus three team features: how much of the team's last-season volume one incumbent at
his position held (`incumbent_share`), the team's per-game volume of the position's
opportunity (`group_volume`) and how many players of his position the team took earlier in
the same draft (`ahead`). Per position and stat, a ridge on standardised features
(`RIDGE` 3.0, set by hand, not searched) predicts first-year stats **per game played**, for
rookies who played at least 4 games; it is fitted on earlier classes of rounds 1-7 and
scored on rounds 1-3 (the harness population), paired and clustered by team within season,
as squared error per game. Compared:

- `model`: the pick curve, a ridge on log pick and its square (a rank-implied rookie);
- `position_mean` and `round_mean`: means over earlier rookies by position, and by position
  and round (rounds 1-3, the rest pooled);
- `team_features`: the ablation, the pick curve plus the three team features.

Test classes 2015-2025 with history from 2002 (fetch 1999-2011 first: `ontheclock nflverse
fetch --seasons 1999-2011 --tables player_stats rosters`; classes 2003 on train, so the
early test years have 150+ rookies, not a handful). Counting stats where the challenger
wins (interval below 0 and better in at least 8 of 11 classes):

| comparison                 | wins (23 stats)                                                                                      |
| -------------------------- | ---------------------------------------------------------------------------------------------------- |
| `model` vs `position_mean` | 18: every stat except QB interceptions, carries, rushing yards and rushing TDs, and TE receiving TDs |
| `model` vs `round_mean`    | 3: QB attempts, TE targets, TE receiving yards                                                       |
| `team_features` vs `model` | 1: WR targets (-0.71 [-1.33, -0.10], 9/11)                                                           |

So the draft slot carries the signal, a smooth pick curve beats the round means on a few
stats, and the team features add nothing reliable. The one team-feature win is about what
chance gives across 23 stats (one expected at the 5% level) and it does not replicate:
with the classes fitted the other way round the same comparison is worse, +0.15 [+0.003,
+0.304], 1 of 10 classes better. They stay only as the ablation row. QBs have 44 scored
rookies. Placebo (draft slots and team features rotated between rookies of a position):
`model` beats `position_mean` on none of 23 stats, as it must (it does beat `round_mean`
on two QB rushing stats, which are noise: a pick-rotated QB has no rushing signal either way). The reverse check (fit later
classes, test earlier ones; not causal, it is the both-direction check #419 asks for)
agrees: `model` beats `position_mean` on 8 of 23 stats, all RB or WR.

Sensitivity to the history window: with history from 2012 only (classes 2013 on) the model
beat `position_mean` on 12 of 23 stats, `round_mean` on 1 (WR targets; WR receptions at
-0.15 [-0.32, +0.00] is a knife edge, not a win) and `team_features` beat it on none. The
shorter window is a power artifact: early test years fit on a handful of rookies per
position. Raw output for both windows, the placebo and the reverse run is in
`/mnt/project-files/projection-research/stat-model/rookies/` (`*-2002.txt` is the headline).

**Vacated share.** The issue asks for the opportunity of players who left the team. Free
agency exits are not in free data before the cutoff, but trades are: nflverse
`trades/trades.csv` has `trade_date` and a PFR id per player (about 300 trades a season,
roughly half with player ids), so trade departures before the cutoff are knowable. A
trade-departure term is the next step for this layer and is not built here; the incumbent
share (a proxy that ignores departures) adds nothing. Free-agent departures would come
from the dated Sleeper snapshots (#427), scored on 2025 and 2026 only. The 2015-2025
scores were seen while the layer was built, so the held-out check is 2026 once its games
are in. Veterans who changed team are measured separately.

## The stat model (`ontheclock projection backtest --stat-model`)

The layers assembled into a season points projection for the harness population
(`projection/statmodel.py`), as of the preseason and from earlier seasons only:

- **stats per game**: veterans get the usage layer where it beat the one-parameter blend
  (RB rushing TDs, WR and TE receiving TDs) and the blend of last season's rate and the
  position mean on every other stat; rookies get the pick curve of the rookie layer;
- **games**: veterans the expected share of team games from the games distribution (the
  mean share of each bin, from earlier seasons), rookies the mean first-year share of earlier
  classes by round (all picks of rounds 1-3, so players who never play count as zero);
- **points**: the stat line times nflverse's scoring (the answer key's weights; receptions
  add 1, 0.5 or 0) plus a position constant for what no layer models (fumbles lost,
  two-point conversions, a receiver's carries), fitted on the last three seasons, times
  expected games;
- a player a layer cannot price falls back to the `shrunk` baseline (`provenance` says
  which: `veteran` for every veteran the model priced, though only three of its stats come
  from the usage layer, `rookie`, or `shrunk`).

The run flags a biased rookie group of the stat model itself (`<-- BIASED`) without failing,
and prints a one-line count of them at the end; a biased baseline still fails it.

Scored on 2015-2025 with history from 2002 (fetch 1999-2011 first, see the rookie layer),
PPR points, the same population and answer key as the baselines:

| model                             | MSE all | QB     | RB    | WR    | TE    | Spearman | top-tier hit |
| --------------------------------- | ------- | ------ | ----- | ----- | ----- | -------- | ------------ |
| last_year                         | 7,895   | 11,554 | 8,476 | 7,267 | 4,734 | 0.545    | 0.610        |
| position_mean (no player history) | 8,600   |        |       |       |       | 0.267    | 0.588        |
| shrunk (strongest)                | 6,332   | 9,542  | 6,808 | 5,801 | 3,576 | 0.564    | 0.616        |
| stat_model                        | 6,214   | 9,343  | 6,772 | 5,621 | 3,538 | 0.592    | 0.613        |

Paired, team-clustered squared-error difference, negative = the stat model is better:
against `last_year` -1,681 [-2,092, -1,302] (11/11 seasons) and against `age_curve`
-1,398 [-1,806, -965] (11/11), both pass; against **`shrunk`, the strongest baseline, -118
[-299, +66], better in 8 of 11 seasons: no significant gain**. By position: WR -180
[-384, +17] (7/11), QB -199 [-1,030, +589], RB -36, TE -38 (all inside noise). The model
ranks a little better (Spearman +0.03) and picks no more of the top tier. So as a season
points projector alone, the stat model equals the best one-parameter baseline. **No single
piece is credited with the small gap**: no ablation (each piece swapped back to its
`shrunk` equivalent) was run, and the split below and the placebo say the gap is not
evidence about player history.

Split against `shrunk`, all 11 seasons (the run prints it, `veterans` and `rookies` rows):

|     | veterans                | rookies                    |
| --- | ----------------------- | -------------------------- |
| all | -117 [-321, +89] (9/11) | -123 [-409, +162] (6/11)   |
| QB  | -71                     | -761 [-1,772, +252] (8/11) |
| RB  | -46                     | **+53** (5/11, worse)      |
| WR  | -235 [-465, -6] (8/11)  | **+111** (4/11, worse)     |
| TE  | +18                     | -296 [-539, -90] (9/11)    |

Of the 8 position cells about one interval is expected to clear zero by chance; the two
that do (WR veterans, TE rookies) show gains of the same size on shuffled history below
(-135 and -199), so they are not evidence about player history. The rookie pick curve, in particular, is better than
a position mean (rookie layer) but not better than the `shrunk` baseline's rookie mean for
running backs and receivers.

**Placebo** (each player's history rotated to another player of the position, drafts, teams
and ages untouched; 500 resamples): the stat model scores 16,593 MSE (real 6,214), `shrunk`
16,743, and a `position_mean` reference that uses no player history at all, 9,081. Two
checks follow:

- the stat model loses to the `position_mean` reference by +7,511 [+6,761, +8,279] (0 of 11
  seasons better), as a model built on history must when the history belongs to someone
  else. This catches a gross leak (a model reading its own season would beat the reference);
  it is insensitive to a small one, since a leak would have to be as large as most of the
  signal to show;
- the sharper number is the stat model against `shrunk` on the shuffled history: **-151
  [-282, -34], better in 9 of 11 seasons, which the pass rule would call a pass**: veterans
  -207 [-338, -89] (8/11), rookies +173 [-108, +445] (4/11) over all 11 seasons; by position
  QB -776, RB -98, WR +1, TE -85. That gap is as large as the real-history gap (-118). A
  shuffled player's history cannot carry information about him, so this gain comes from the
  parts that do not read the player (the games share by position, the constants, position
  means), not from anything learned from a player's own history, and the same parts are
  likely behind much of the real gap. A gain over `shrunk` on real history is only
  credible once it is clearly larger than this placebo gap; it is not.

Known weakness, left as measured: **rookies are projected low** (RB -40, WR -21 points a
season; the `shrunk` baseline's own rookie means are low too, -26 and -13) and the
harness's bias gate flags RB rookies. Rookies now play more and score more than the
average of all earlier classes since 2002 that the curve and the games share are fitted on
(a drift), so a recency window is the obvious variant; it was not tried here because the
2015-2025 numbers have been seen, and it would have to be fixed first and scored on 2026.
For the same reason the model does not fall back to `shrunk` for running back and receiver
rookies: that choice would be made on seen data, so it is left for the 2026 held-out check.
Veterans are about 5-10 points low, within the baseline's own bias.

### Against Sleeper's projections (#421)

On the two seasons with clean Sleeper preseason payloads (2025 and 2026), for the 414
players the harness population shares with Sleeper's file (2026 is a part season, weeks 1-15,
so every projection is scaled by 14/17 the same way), PPR season points:

|                             | MSE   |
| --------------------------- | ----- |
| Sleeper                     | 4,527 |
| stat model                  | 5,110 |
| best baseline (`shrunk`)    | 5,010 |
| 25% stat model, 75% Sleeper | 4,150 |
| 50% stat model, 50% Sleeper | 4,122 |

Alone, the stat model is worse than Sleeper (+583 [-314, +1,472]). The 25% blend is better
(-377 [-607, -159], both seasons), but on 2026 alone, the only season outside the model's
development window, it is -133 [-358, +108] and the 50% blend -11 [-464, +479].

The advice backtest decides, as it did for the consensus-rank blend. With every counting stat
of a blended player scaled to the blended points, the tune part of the paired backtest (2025:
50 drafts, 2026: 45 drafts, weeks 1-13; 25% and 22% of the tune set) gives blend minus live
advice on the wire measure of -6 [-35, +24] in 2025 and -2 [-35, +34] in 2026; projected
lineups +13 and -32, best ball +27 and -21. Nothing is clear and the signs flip. At this
power (about +-30 points a team) the backtest is inconclusive, not a proof of no effect: it
cannot exclude an effect of up to about 30 points either way. The blend is not built, and the
test part was not run.

Caveats: 2025 lies inside the stat model's development window, so the whole 2025 comparison
is exploratory and 2026 is the only held-out season; the blend weights (25% and 50%) were
fixed before looking and not tuned; the 2026 advice run was cut at 9 of 40 shards by an
environment restart; 2026 is a part season scaled by 14/17. What would reopen it: a season
or more of clean preseason payloads (2027), a stat model change that first wins against
`shrunk` beyond the placebo gap, or the full tune set run on both seasons with a result
that agrees in sign. The news layer does not depend on this (it needs a way to price an
event, which can start from Sleeper's own projection). Scripts and raw
results: `projection-research/stat-model/score421/` in the project files.

## The news layer's evidence (`ontheclock news`)

The news layer is only worth testing prospectively (the 2027 season) if nothing that
explains a result could have been added afterwards. This is the part that collects the
evidence and records when it was collected (#423); it scores nothing.

```
ontheclock news collect --out data/news        # read each free source, append to the log
ontheclock news verify  --out data/news --expect SEQ:HASH --recent 10
ontheclock news list                           # the sources and their terms
ontheclock news coverage --data data/nflverse --season 2025 --from 2025-03-01 --to 2025-08-20
```

**The log** (`data/news/`, git-ignored): `evidence.jsonl` has one line per fetch: source,
URL, the time the body arrived (UTC), the sha256 and size of the body, the file that holds
it, and `prev`, the hash of the line before. A line's own `hash` covers all its other
fields, so changing, removing or reordering any earlier line breaks every hash after it.
Bodies are kept gzipped as received under `raw/<two hex>/<sha256>.gz`, named by content: a
body identical to the source's last one is not stored again, and its line says
`unchanged`, so the log still shows the source had not moved that day. `digests.jsonl` adds
a checkpoint at every run: the head of the chain at that moment.

**What `verify` can and cannot prove.** On its own it proves the store is consistent: every
line is exactly what the store writes (an added key or a number turned into text is
reported), the chain links, every body matches its hash, every checkpoint matches the log,
and it says so when the last line was cut off by a crash or there are no checkpoints. It
cannot prove the log was not rewritten from the start by someone who recomputes every hash.
Two things do, and `collect` does the first by itself:

- **Timestamp anchors.** After the day's checkpoint, `collect` asks two free public
  timestamp authorities (RFC 3161: DigiCert and FreeTSA, no account, no payment) to sign
  `SEQ:HASH`, the head of the chain. Each signed answer is kept as `anchors/SEQ-NAME.tsr`
  and named in `anchors.jsonl`. From then on the log cannot be rewritten up to that line
  without the authority's signature and time showing it. `verify` checks every anchor
  itself, with no network and no OpenSSL: the answer is for exactly that digest; its
  signature verifies (the signed content's hash, the signature over the signed attributes,
  the signer certificate allowed to sign timestamps); the certificate chain leads to a
  **pinned root** and every certificate was valid at the time stamped (not today, so an honest
  stamp stays good after the authority replaces its certificate); the time is not before
  the line it covers (a minute of clock difference allowed), not in the future, and not
  before an earlier line's stamp. An answer with a bad signature is never kept by `collect`.
  `verify` counts only anchors whose signature it checked (`N signature-checked timestamp anchor(s); latest covers seq ...`); when none was, for example before the FreeTSA root has been fetched, it says `no timestamp anchor is signature-checked: nothing here proves the log was not rewritten`. Not checked: revocation. A stamp that fails (no network, an authority down) is printed
  and never fails the run; the next run stamps the head again. `--no-anchor` skips it.
  - Pinned roots are known by the sha256 of their PEM file (`news/roots.py`). DigiCert's
    (Trusted Root G4, fingerprint `55:2F:7B:DC:...:C8:99:88`, valid to 2038) ships in the
    package. FreeTSA's is in no operating system's store: `collect` fetches
    `https://freetsa.org/files/cacert.pem` once into `roots/` and keeps it only if it has the
    pinned hash (`2151b611...`, taken from the PR 451 review, not re-checked from here as
    freetsa.org is not reachable from the build container: a wrong value fails closed and
    `verify` then says the FreeTSA anchors were NOT signature-checked).
  - DigiCert's own page gives its address as `http://timestamp.digicert.com` (`https` timed
    out on the owner's PC on 2026-12-24). Only a hash is sent, and the answer is signed and
    carries our nonce, so `http` is allowed for an authority whose root ships in the package,
    and its answer is kept only after the signature is checked. Every other authority and
    every fetched root is `https` only, and redirects are not followed.
  - Terms (FreeTSA's read 2026-12-22, DigiCert's 2026-12-24): FreeTSA's policy page allows commercial use, at most one
    request a second per IP, best effort, no uptime guarantee. DigiCert's page only says it
    offers an RFC 3161 server; it states nothing on who may use it or on limits. One request
    a day is made to each, nothing is redistributed. The authorities are listed in
    `news/anchor.py` with these notes; dropping DigiCert is deleting its entry.
  - Each service's real answer from the owner's PC (2026-12-24) is a test fixture and
    verifies against its pinned root. A signing authority built for the tests covers the
    failure cases.
- **A checkpoint copied out**, as a second, independent check: `collect` also prints
  `keep outside this folder: SEQ:HASH`, and `verify --expect SEQ:HASH` fails if the log no
  longer holds that line. It is optional now (a note on issue #412 once in a while is
  enough).

`--recent N` re-reads only the bodies of the last N lines (the chain, the checkpoints and
the anchors are always checked in full), so a year-old log does not need a long run every
time.

**The guards**, because the collector runs unattended on Caleb's PC: only `https`, only the
hosts a source names (GitHub's release files redirect to one more GitHub host, listed; any
other redirect is refused), at most 5 redirects, a size cap per source, one deadline for the
body (a server dripping its response headers is held by httpx's per-read timeout only; the
hosts are GitHub's, so that is accepted), one second between two fetches to a host, a source
read at most once per 20 hours (depth charts once a week), a body that is empty, not text
or missing the table's columns is refused (an error page is never evidence), one source
failing does not stop the next, one run, checkpoint included, at a time (a lock), and a
crash mid-append leaves a cut-off last line that is ignored and cut before the next line.

**The sources** are nflverse tables and one news feed. The tables: trades, draft picks, depth charts, injury
reports and rosters. Terms: see Licences above (nflverse's own CC BY 4.0, a private dated
copy for research; Sleeper's payload is not copied out, it carries licensed news). A source
is listed only after its terms were read, and `collect` refuses one without a check on record.
Text from team and league sites would be added only once its terms are read (NFL.com's forbid
building a collection from it).

**The news feed** (`gdelt.gal`) is the [GDELT Project](https://www.gdeltproject.org/)'s
Article List: the headline, one-sentence summary, URL and time of news articles worldwide, one
gzipped file a minute on `storage.googleapis.com`. GDELT's
[terms](https://www.gdeltproject.org/about.html) allow unlimited use and redistribution with a
citation and a link (read 2026-12-22); anything published from it credits GDELT this way.

```
ontheclock news collect --source gdelt.gal                    # the recent days not yet logged
ontheclock news collect --source gdelt.gal --day 2026-08-20   # one finished UTC day
```

- A day is logged as one line once it has been over for 6 hours. `collect` reads missing days
  newest first, at most 7 a run, none older than 30 days, and starts no further day after 10
  minutes (a day takes under a minute on a fast line).
- An article is kept when its title or summary holds the full name (suffixes such as Jr.
  dropped) of a QB, RB, WR or TE from the two newest season rosters in the log, so the run
  needs `nflverse.rosters` first (the default run reads it first). Two seasons, so a veteran
  not yet signed is not missed. A repeat (same title before the site's name and same first 60
  characters of summary) is dropped, keeping the earliest. Raw files are not stored.
- Old stories listed again are dropped: GDELT's `date` later than the file's minute, or more
  than 72 hours before it, or a year before the file's as a folder in the URL path (`/2023/`).
  The run prints the count for each. The date is kept as `published`, with `dated: false` when
  it equals the file's minute, which means the real publication time is unknown (most local
  radio items).
- The body is JSON lines sorted by (file, url): `item` (from 1), `file` (the minute),
  `stored_at` (the storage server's `Last-Modified`), `url`, `domain`, `title`, `desc`,
  `players` (gsis ids), `published`, `dated`.
- A minute with no file is normal. A day with a minute that still fails after 3 tries, fewer
  than 100 files, more than 1 line in 10 unreadable or no matching article is not saved and
  is retried by a later run. One host, no redirects, 8 requests at a time; caps of 20 MB a
  file compressed, 200 MB unpacked, 500 MB and 15 minutes a day.
- Measured on 2026-08-20: 195 files, 140 MB downloaded in about 30 s, 363 items after 64 old
  stories were dropped, about 55 kB stored. Among the 301 skill players with ADP under 250 it
  finds 95; without the old-story rules it finds the 101 the scoping run found.
  It is not full coverage: deeper players can have no article at all.

**Size** (measured 2026-12-22): the 2026 depth chart file is 90 MB (the 2025 file 53 MB, 10.6
MB gzipped) and grows by one scrape a day, so it is the only source that matters: a copy a
week is about 18 MB gzipped, about 1 GB a year; trades (0.3 MB), draft picks, rosters and injury
reports together are a few MB a year. `collect` prints the store size. The cap for depth
charts is 250 MB; the other sources' is 60 MB.

**Coverage** (a dry run on a past offseason, no scoring): for 1 March to 20 August 2025,
trades name 29 of 32 teams (215 rows; Cincinnati, Green Bay and Tampa Bay have none),
depth charts 32 of 32 (the daily scrape starts in August), draft picks and rosters 32 of 32
(undated for a window). Injury reports are in-season only (rows from week 1), so they are
not counted for an offseason window. The structured sources say little about the offseason
beyond trades, picks and depth charts, which is the case for adding free text sources before
the 2027 offseason does its work.

**Running it daily**: `deploy/news-task.ps1` registers a daily Windows task (10:30 by
default) like the Sleeper snapshot task: `.\deploy\news-task.ps1` shows what it would do,
`-Action RunNow` runs once, `-Action Register` registers it, `-Action Unregister` removes it.

## The news agents (`ontheclock news extract`)

```
ontheclock news extract --out data/news --cutoff 2027-08-20T00:00:00+00:00 [--since TIME]
                        --week-1 2027-09-09 [--read N] [--model ID] [--teams KC NONE]
                        [--dry-run]
```

Agents turn the news items in the evidence log into the events below. It runs on the
owner's PC through `claude -p`, so it draws on the subscription's own limits and is never
billed. Anthropic's help page says so (support.claude.com article 15036540, read
2026-12-22); check it again before the 2027 offseason.

**Never billed.** The child process has every `ANTHROPIC_*`, `CLAUDE*` and `AWS_*`
variable removed except the three that only locate the plan's sign-in. The run refuses to
start unless `claude auth status` reports a subscription sign-in, and stops if a call
reports an API key, a tool, or paid extra usage (drawn or available), or does not say.
**Turn extra usage off in the account before a run:** the CLI reports it only after a
call, so the guard cannot stop the first one.

**One agent per team**, plus `NONE` for players without one. Each gets the items about its
team's players, their Sleeper ids and the closed event list; an item about two teams goes
to both. Without `--since`, a team gets what no earlier run's agent for it has finished
reading (runs of the same `--read`); with it, items stored after that time. `--week-1` is the day
of week 1's first game: the agent needs it to say how long a stated time lasts. `--read 2` reads
the same news again, as a run of its own, for `audit --agree-with`. Pages from contract-listing
sites (spotrac.com) are undated and are left out of the batches, with a count in the run's notes;
they stay in the evidence log. A team too big for one call is split by
player. Nothing is dropped to save allowance. When the newest roster is newer than the
cutoff it only groups the players, and the agent is not told the team.

**News is untrusted.** The agent has no tools, web, MCP servers, settings or `CLAUDE.md`,
runs in an empty folder and answers once. An event is accepted only if it is about a player
(or team) the agent was given, cites items it was given (line and item number), and passes
`check-events`. A rejected or unreadable answer is asked again with the reasons, at most
three calls a batch; the valid events are then kept and the rest logged.

**Caps:** 5 minutes and 150,000 characters a call, 120 calls and 3 hours a run, 2 at a
time. On the usage limit the run stops at once, says which batches are left and exits 3 (a
run cap exits 4); it never waits. Running the same command again resumes: the batches were
fixed in `plan.json` and finished ones are skipped.

**Run folder** `<out>/runs/<id>/`: `plan.json`, `agents/<batch>.json` (prompt version and
hash, model, items, every raw answer, accepted and rejected events, tokens, time),
`events.json` (all accepted events) and `manifest.json` (a hash of each), which is also
added to the evidence log as source `news.run`. `--dry-run` prints the calls, characters
and estimated tokens and calls nothing. The prompt is `news/prompts/extract_v2.txt`; a
change to it is a new version and so a new run id.

## Auditing the agents (`ontheclock news audit`)

```
ontheclock news audit --out data/news --run RUN_ID [RUN_ID ...] [--agree-with RUN_ID]
                      [--off CLASS ...] [--dry-run]
```

Outcomes cannot test the agents on past news, but faithfulness can be checked (#425). Name the
run ids of the pass to audit (the folder names under `data/news/runs/`). A judge of a
different model (`claude-opus-5-6` by default) sees the claim, the quoted words, the
article, when it was published and stored, when week 1 starts and the class definitions, and
nothing else. Runs told different week 1 dates are audited apart.

- **Precision:** 200 events, at least 15 of each class (all of a smaller one), drawn with a
  fixed seed. 30 planted mistakes (a real event with its class, detail or player changed)
  are mixed in; if the judge catches fewer than 27, the result does not count.
- **Pass mark:** 95% supported ("unclear" counts against), both of the sampled events and
  weighted to every event by class size (small classes are over-sampled, so the plain sample
  share alone could hide a weak large class), and no class under 90%.
- **Recall:** 100 articles no event cites; the judge says whether an event of the list was
  missed. There is no pass mark.
- The page is `data/news/audits/<id>/report.md`: the shares with intervals, and every case
  not supported or missed with its text. It also shows each run's own supported share, with no
  pass mark.
- **On a pass** the audit writes `final-<run id>.json` beside the report, one per audited run:
  the events that passed (after `--agree-with` and `--off`), each file's SHA-256 printed. Those
  files, not `events.json`, are what the 2026 test scores; the 2027 commands below take
  `events.json`. Nothing is written without a pass.
- `--off CLASS` leaves a class out of the sample and the final files, and the report names it.
  `injury`, `suspension` and `role_change` cannot be switched off.

It runs on the plan like `extract`, through the same guards, lock and caps; running the same
command again asks only what has no answer. Exit code 0 passed, 2 did not pass, 1 cases
left unanswered or an error, 3 usage limit, 4 a cap. `--dry-run` counts the calls first.

If precision fails, make a second, independent read before dropping anything: `extract`
again with `--read 2` (or another `--model`) and the same `--cutoff` and `--since`, then audit
the first run with `--agree-with` the second, which keeps only events both report. A class
under 90% is tightened (new prompt version, then a fresh pass) or switched off with `--off`.

## The news layer's events and effects (`ontheclock news check-events`)

Agents read the evidence log and say _what happened_, from a closed list. They never say
how much it matters: that is read from a table of effects that an agent cannot edit, and
every effect is bounded (#422). The schema is `news/events.py`, the pricing `news/effects.py`.

**An event** has a class, a detail from that class's closed list, the player's id (a Sleeper
id of digits) or a team, a confidence (`low`, `medium`, `high`) and one to five pieces of
evidence. A piece of evidence is the number of a line in the evidence log, its URL and a
quote of 8 to 400 characters. Anything else (an unknown key, class, detail, team or id, a
number where a word belongs, a missing quote, a non-https URL) rejects the event, and the
rejection is listed, not dropped silently. Suspensions alone carry a number, the games
announced (1 to 17), which is a fact quoted from the source, not an estimate.

| Class             | About               | Details (closed)                                                                                                          | Priced how                                                                                                                                   |
| ----------------- | ------------------- | ------------------------------------------------------------------------------------------------------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------- |
| `injury`          | player              | `out_for_season`, `out_long` (8+ games), `out_short` (1-7), `back_by_week_1`, `length_unknown` (the text gives no length) | `out_for_season` is structural (no games); `out_long` and `out_short` are fitted (below); `back_by_week_1` and `length_unknown` are unpriced |
| `suspension`      | player              | none, with `games`                                                                                                        | structural ((17 - games) / 17)                                                                                                               |
| `retirement`      | player              | none                                                                                                                      | unpriced: its reading failed the audit (#425)                                                                                                |
| `departure`       | player (+ old team) | `traded`, `released`, `free_agent`                                                                                        | unpriced: it moves the player's _teammates_                                                                                                  |
| `arrival`         | player (+ new team) | `traded`, `signed`, `drafted`                                                                                             | unpriced until fitted                                                                                                                        |
| `role_change`     | player              | `up`, `down`                                                                                                              | needs a fit                                                                                                                                  |
| `rookie_role`     | player              | `expected_starter`, `rotation`, `depth`                                                                                   | needs a fit                                                                                                                                  |
| `qb_change`       | team                | `new_starter`, `starter_hurt`, `competition`                                                                              | unpriced: it moves a whole team                                                                                                              |
| `coaching_change` | team                | `head_coach`, `play_caller`, `coordinator`                                                                                | unpriced: the earlier team layer found no gain                                                                                               |
| `camp_report`     | player              | `positive`, `negative`                                                                                                    | unpriced: no history to fit it on                                                                                                            |

**Pricing.** An effect is _structural_ (true by definition, typed in code), _fitted_ (read
from an effect map, a JSON file with what it was fitted on written into it) or _unpriced_
(the event is kept and reported but moves nothing). A class is priced only when history can
price it; the prospective 2027 test then says whether the unpriced classes mattered. An
effect map is `{"version": 1, "fitted_on": "...", "effects": {"injury:out_long":
{"games_share": 0.4}, "role_change:up": {"volume": 1.2, "cap": 0.1}}}`: a games share
(0 to 1) is the share of the reference he keeps, a volume factor (0.5 to 1.5, and
within `cap` of 1, which is at most 0.5) multiplies every counting stat. A map with an
unknown key, a structural key, a value out of range or an extra field is refused whole.

**The fitted injury shares** (`news/effects.json`, shipped with the package; rebuild with
`ontheclock news fit-effects --data data/nflverse --out FILE` after fetching
`weekly_rosters` 2016-2025 and `player_stats` 2015-2025). Players: QB, RB, WR and TE on a
week-1 roster who averaged 8+ PPR points a game the season before. Share: games with a stat
line over the season's games (16 before 2021, 17 from 2021), relative to players active in
week 1. Each is shrunk toward 1 with the weight of 10 players (fixed in advance), and a
class with fewer than 15 player-seasons or a 95% interval (4,000 bootstrap resamples of
players) that reaches 1 is not priced. Seasons before 2016 are refused: their week-1 status
was written back from what happened later.

| Class              | Week-1 status                                           | Seasons   | n   | Games vs active | 95% interval | Priced at | Points kept vs last season (information) |
| ------------------ | ------------------------------------------------------- | --------- | --- | --------------- | ------------ | --------- | ---------------------------------------- |
| `injury:out_short` | inactive (`INA`, recorded from 2020)                    | 2020-2025 | 56  | 0.60            | 0.49 to 0.70 | 0.659     | 0.47                                     |
| `injury:out_long`  | reserve he can return from (`PUP`, `R04`, `R48`, `P04`) | 2016-2025 | 20  | 0.41            | 0.25 to 0.58 | 0.610     | 0.29                                     |

**Why games and not points.** The effect multiplies points, so the points a player keeps
looks like the thing to fit. But points against _last season's_ points a game also count
value he had lost before the injury (age, a smaller role), which a projection made before
the news already holds, so it would be taken off twice. The share multiplies such a
projection. A check against what was expected before the news (mid-July 2020-2025 consensus
rankings turned into expected points; that data is not in this repository) found points kept
of 0.63 [0.52, 0.75] for the inactive group (n=52) and 0.35 [0.16, 0.55] for the reserve group
(n=11), closer to the games share than to the figure against last season.

**`injury:out_long` is probably priced too mildly.** It is priced at 0.610, above its own
check: 0.35 [0.16, 0.55] against mid-July expectations and 0.45 against 10 August ones,
mostly because of the shrink toward 1. It is not tuned (the check's n=11 is under the floor
of 15). The 2027 test checks this class first.

Read these with care:

- The eras differ: `out_short` players played 0.42 as much as active ones in 2020 (n=9) and
  0.63 from 2021 (n=47); `out_long` 0.22 up to 2020 (n=6) and 0.50 from 2021 (n=14). The fit
  prints this split.
- The population counts anyone who played at all the season before. Asking for 8 or more
  games that season gives `out_short` n=43, 0.65 and `out_long` n=13, 0.50, which the floor
  of 15 would leave unpriced.
- Rookies and players with no stat line the season before are not in the fit. `adjust` does
  not know who they are and prices their news with the same shares.
- **2025 outcomes are in this fit**, so these effects must not be scored on 2025 as if it
  were unseen. Anything that needs 2025 held out refits with `--last-season 2024`; that fit
  gives `out_short` n=50, 0.58 [0.46, 0.69], priced 0.648, and leaves `out_long` unpriced
  (n=14, under the floor of 15).

These are week-1 statuses standing in for "out for 1-7 games" and "out for 8+ games": the
news is read before the draft and the status after it, so the match is approximate, and only
the 2027 test says how good it is.

**Applying** (`adjust(stats, player_id, events, effects, known=..., history=...)`). Sleeper
already prices much of the news, so an effect is never multiplied onto its current number.

1. The **reference** is the player's highest `pts_ppr` among all the season's copies of
   Sleeper's projections ([SNAPSHOTS.md](SNAPSHOTS.md) and [CAPTURES.md](CAPTURES.md),
   read by `news.reference.snapshot_history`) taken before the news was known
   (`known_by`); with several events, before the earliest. Copies from the last day before
   it are skipped: the sources are read once a day, so Sleeper may already have cut by
   then. All earlier copies count, not only recent ones, because news is often first
   collected long after Sleeper acted on it, and must not be taken off twice.
2. The **target** is the reference times the effects multiplied together.
3. The current line is scaled by `min(1, target / current points)`: cut to the target, or
   left alone if Sleeper has already cut as far ("already in the projection").
4. With no copy in the 14 days before that, nothing moves ("no projection from before the
   news"): a gap is not bridged by an older number.
   A season-ending injury needs none: it leaves nothing.

A suspension of N games is worth (17 - N) / 17 by the same rule. `gp` is left as it came:
Sleeper writes 18 for every drafted player, so it is not a forecast of games. Every counting
stat and `pts_*` are scaled; rates and ADP are not. A volume factor above 1 (none is fitted)
works the same way upward, from the lowest earlier points, and never more than 1.5 times.
**Limits:** if Sleeper cut a player before the first copy that lists him (the server's start
in April), the copies cannot show it and the news is priced again. An unrelated earlier drop
in Sleeper's number makes the cut smaller than it should be. Events below the minimum confidence (medium, to be pre-registered with the 2027 test)
are reported and move nothing; two different reports of one class for one player (an injury
said to be season-ending and also to be over by week 1) price nothing (a `length_unknown` report
is no conflict: the one naming a length is used); the same report twice
counts once; other players' events never count. An effect map is
`{"version": 1, "fitted_on": "...", "effects": {"injury:out_long": {"games_share": 0.4},
"role_change:up": {"volume": 1.2, "cap": 0.1}}}`: a games share (0 to 1) is the share of the
reference he keeps, a volume factor (0.5 to 1.5, and within `cap` of 1, which is at most
0.5) multiplies it too. A map with an unknown key, a structural key, a value out of range or
an extra field is refused whole.

No live advice uses any of this: only the `news` commands and tests call it.

**Evidence and leaks.** `ontheclock news check-events events.json --out data/news --cutoff
2027-08-20T00:00:00+00:00` checks an agent's file: the schema, that each cited line is in
the log with that URL, and that each quote appears in the stored body (spacing, case and
the shape of an apostrophe ignored) and mentions the player's surname (or the team code for a
team event). A news feed line holds hundreds of players, so evidence for it also carries
`item`, the article's number, and the quote and the player's full name (not only the surname,
which many share; suffixes and punctuation ignored) are looked for in that article's title
and summary only (a team event there needs the team's nickname, such as Chiefs, since
headlines do not use codes). `item` on any other line is a problem. The code
that feeds the advice (`usable`) applies the same check and also requires every cited line
to have been _fetched_ by the cutoff, read from the log, never from anything the agent
says. This proves the text exists and is about the right name; it does not prove the text
says what the event claims. That is the faithfulness audit (#425).

**What stays unpriced.** `role_change`, `rookie_role`, `arrival`, `departure`, `qb_change`,
`coaching_change` and `camp_report` are reported and move nothing. Clean Sleeper projections
exist only for 2025 and 2026, so history cannot show what they add beyond what Sleeper
already knows, and the stat model found no gain from team changes. The 2027 test measures
them.

## Building the forecast files (`ontheclock news arms`)

Writes what `news seal` takes for the 2027 test (#637). Run it after the cutoff.

```
ontheclock news ranks --cutoff 2027-08-27T23:59:00+00:00 --out data/arms/ranks.json
ontheclock news arms --season 2027 --cutoff 2027-08-27T23:59:00+00:00 \
    --events data/news/runs/RUN_ID/events.json [MORE ...] --ranks data/arms/ranks.json \
    --captures data/server-captures --snapshots data/snapshots --out data/arms/2027-08-27
```

**The expert ranks** (`news ranks`, #652) come from DynastyProcess' file of every scrape,
`db_fpecr.parquet` (its `csv.gz` twin stopped in August 2025), with `db_playerids.csv` for
Sleeper ids: `ecr_type` `ro`, page `ppr-cheatsheets`. It takes the newest scrape dated on or
before the cutoff's UTC day that has at least 20 QB, 50 RB, 60 WR and 20 TE with a Sleeper
id, at most 14 days old, and writes nothing if there is none. It writes the scrape's date,
the source and its SHA-256, and each player's id, position and rank, and prints the ranked
players without a Sleeper id. `--source` and `--ids` take a saved file instead. Reading
parquet needs `pyarrow`, which a plain `uv sync` installs. The ranks are FantasyPros'
(personal, non-commercial use only): keep them in `data/`.

**Where Sleeper's earlier numbers come from.** `--captures` is the folder `admin captures
pull` writes (the server saves the season's projections by itself, [CAPTURES.md](CAPTURES.md)),
`--snapshots` the folder of the PC's daily task ([SNAPSHOTS.md](SNAPSHOTS.md)). Give one or
both. Their copies are merged by time, and a copy taken after the cutoff is never read.

**The arms** are the entries of `ARMS` in `news/arms.py`:

| Arm                  | File                      | What it is                                                  |
| -------------------- | ------------------------- | ----------------------------------------------------------- |
| `sleeper`            | `sleeper.json`            | the newest copy at the cutoff                               |
| `sleeper-news`       | `sleeper-news.json`       | the same after `adjust`, with the events that pass `usable` |
| `sleeper-ranks`      | `sleeper-ranks.json`      | 75% `sleeper`, 25% rank number                              |
| `sleeper-news-ranks` | `sleeper-news-ranks.json` | 75% `sleeper-news`, 25% the same rank number; 0 stays 0     |

**Rank number.** At each of QB, RB, WR and TE (Sleeper's position), among the players with
both a rank and Sleeper points, the one the experts rank k-th gets the k-th highest of their
points in `sleeper` (equal ranks: the higher projection first, then the lower id). The mix
scales the whole line by one factor. Unranked players, kickers and defenses keep their line.
Without `--ranks` these two are skipped, and said so. With it, the ranks file is written
beside the arms and sealed with them (`--support ranks=...`). It is refused if dated after
the cutoff's day or more than 14 days before it.

A forecast file is a JSON list of Sleeper projection rows sorted by player id, holding only
players with projected points (all a server capture keeps). Another arm (a stat model, say)
is one more entry: a name and a function from the shared inputs, and the arms listed before
it, to its rows.

Beside them it writes `effects.json` (the effect map used, the packaged one unless
`--effects`), `events.json` (the usable events), and `report.json`: the copy each arm starts
from, and each event as `applied` (with the copy and points it was measured against),
`already in the projection`, `no earlier copy` (with the last one before the 14-day window:
a gap is reported, never filled), `unpriced`, `below the minimum confidence`, `conflicting
reports`, `repeat of another report`, `no games left after another event`, `player not in
the newest copy`, `evidence fetched after the cutoff` or `evidence does not check out`,
with counts per class. The same inputs give the same bytes. It refuses, writing nothing,
before the cutoff, with a rejected event, with no copy at the cutoff or with a damaged
store, and warns when the newest copy is more than 8 days old. It ends by printing the
`news seal` command for these files. `--deadline` fills in that command's deadline.

These files hold Sleeper's numbers: keep them in the git-ignored `data/`.

### The August sequence

On the owner's PC, for each cutoff. `news-task.ps1`, registered beforehand, runs the
`collect` step daily by itself; turn extra usage off before `extract`.

```
ontheclock news collect --out data/news
ontheclock news extract --out data/news --cutoff CUTOFF --week-1 WEEK1
ontheclock admin captures pull --out data/server-captures --server https://<the server>
ontheclock news ranks --cutoff CUTOFF --out data/arms/ranks.json
ontheclock news arms --season 2027 --cutoff CUTOFF --deadline DEADLINE --ranks data/arms/ranks.json --events data/news/runs/RUN_ID/events.json --captures data/server-captures --snapshots data/snapshots --out data/arms/NAME
ontheclock news seal ...        # the command `arms` printed, before DEADLINE
ontheclock news seal --verify --out data/news --protocol CUTOFF=DEADLINE
```

`WEEK1` is the day of week 1's first game that season. Give `--events` the `events.json` of every extraction run of the season: a run reads only
what earlier runs did not. Leave out `--snapshots` if that task was never registered. Then
commit the block `seal` printed, before the deadline.

## The expert ranks for the owner's drafts only

`ONTHECLOCK_ADVICE_CONSENSUS` takes `off` (default), `owner` or `all` (`true` and `false`
still mean `all` and `off`). `AdviceService.inputs` mixes the ranks only when
the caller says it is the operator (`owner=True`, from `feature_on(request, EXPERT_MIX)`: the
shared token, or an account signed in with an admin email, the rule the stand-in forecast
uses). Every way in passes it: the live channel (Sleeper, ESPN and practice drafts),
`/advice`, the sheet and the auction sheet, the planner (it runs on the advice's own
numbers), the draft report and the printed cheat sheet. The mixed rows carry a stamp of
their own, and the advice, planner and report compare it before reusing anything, so
nobody gets the other kind. They keep one version at a time per draft and team (the
report per draft), whichever kind was asked for last: an owner and another viewer on the
same team's slot make the server work the advice out again on each turn. A caller who is
not the operator gets exactly the unmixed advice, with no `expertRanks`.
`tests/unit/test_expert_ranks_owner.py` walks the routes and the channel, and reads the
API code so a new way in that forgets the caller fails. To turn it on for your own draft
see [DEPLOY.md](DEPLOY.md#expert-ranks-on-a-server-others-use). The server refuses to
start with `all` while `ONTHECLOCK_SIGNUP=open`.

## Scoring the 2027 tests (`ontheclock news score-2027`)

Written before any 2027 result (#653), as [PRESEASON_TEST_2027.md](PRESEASON_TEST_2027.md) lays
the tests down. `--check` runs everything that needs no results and opens no results file.

```
ontheclock news score-2027 weekly --captures data/server-captures --ranks data/score/db_fpecr.parquet --ids data/score/db_playerids.csv --schedule data/score/games.csv --results data/score/weekly
ontheclock news score-2027 preseason --evidence data/news --results data/score/weekly
```

`--captures` is the server's copies (`admin captures pull`). `--ranks` and `--ids` are
DynastyProcess' two files, `--schedule` is nflverse's `schedules/games.csv`, and `--results`
holds one file a week of Sleeper's results, as `sleeper weekly` saves them (#611). The weekly
test reads weeks 2 to 17. The preseason test needs weeks 1 to 18, runs `seal --verify` first and
stops unless it passes, and reads the forecasts only from the sealed copies. `--pool DIR` with
`--pool-protocol CUTOFF=DEADLINE` adds the 2028 seal; `--alone` scores 2028 by itself. For the
weekly second look, give `--season 2027 --season 2028`.

Each report starts with the version and SHA-256 of `news/score2027.py` (`news/combined2027.py` for the combined number) and the SHA-256 of every
input. The same inputs give the same report. After the merge, and before 7 September 2027, the
script's hash goes into #428.

### The preseason test's level

The preseason verdict is made at 2.0% (a 96% range, and better than 98% of the dealt versions),
the weekly one at 2.5% (95%, 97.5%): amendment 5 of [PRESEASON_TEST_2027.md](PRESEASON_TEST_2027.md)
gave the combined number 0.5% of the preseason test's 2.5%. Each report says which level its
lines were made at.

## The combined number (`ontheclock news score-2027 combined`)

One draft number from the experts' ranks, paid drafters' prices and injury status, fixed by
amendment 5 of [PRESEASON_TEST_2027.md](PRESEASON_TEST_2027.md) (#871). Nothing is fitted here: every
coefficient comes from `news/combined2027.json`, and the run stops unless that file has the SHA-256
the amendment names. Its verdict comes only with exactly 2027 and 2028 together (`--seasons 2027 2028`), once, in
January 2029; one season is reported without a verdict, and no other season is accepted.

```
ontheclock news combined-prices --picks data/combined/bbm-round1.csv --seasons 2027 2028 --out data/combined
ontheclock news score-2027 combined --seasons 2027 2028 --ranks data/score/db_fpecr.parquet --ids data/score/db_playerids.csv --captures data/server-captures --prices 2027=data/combined/prices-2027.csv --prices 2028=data/combined/prices-2028.csv --catches data/score/nflverse --results data/score/weekly [--main-shown] [--check]
```

- **Prices.** `combined-prices` streams the released Best Ball Mania round-one picks (a local file or
  an https address, several GB). Drafts that started 21 to 27 August, `tournament_round_number` 1.
  `adp` is the mean overall pick, a room that left the player out counts as pick 217, `share` is the
  share of rooms that took him and `rooms` how many did; under 2% is dropped. Only the pick columns
  (draft, time, round, overall pick, player, position) are read: no result column and no user name is
  read, kept, written or printed. It prints the file's SHA-256 (put it in #762 in September). Output
  goes to the git-ignored `data/`.
- **Inputs.** `--ranks`/`--ids` are DynastyProcess' two files (pages `qb-cheat`, `ppr-rb-cheat`,
  `ppr-wr-cheat`, `ppr-te-cheat` of `ecr_type` `rp`: the newest scrape holding all four, on or before
  the cutoff's day and at most 14 days old; a player missing from one list gets that list's last rank
  plus 5). `--captures` is the server's copies: the last `players` copy before the cutoff (at most 3 days
  older than it) gives status and team (a player without a team is a group of his own). `--catches` is a folder holding nflverse's
  `stats_player_week_<last season>.csv`. `--results` holds `sleeper weekly` files, weeks 1 to 17. The
  cutoff is 27 August 23:59 UTC of each season unless `--cutoff SEASON=ISO` says otherwise.
- **Level.** 0.5%, or 2.5% with `--main-shown` (the preseason test's main version was shown).
- **Report.** Hashes of the script, of `score2027.py` and `ranks.py` (which it uses as they are), the
  coefficients and every input, and the cutoff used; each season's player counts,
  players without a price, Questionable and reserve; the agreement with its range and its dealt
  limit; side results without a verdict (gap alone, status alone, squared error, each position,
  points per game x 17). `--check` runs all that needs no results and opens no results file.
- **Giving the study back.** `score-2027 combined-fit --table FILE.csv` (columns
  `y,pos,erank,urank,tag,rpg,v`; 2020 to 2024 only) leaves each season out of its own fit and prints
  the error cut of the gap alone, the status alone and both: 28.4, 8.8 and 37.9 on the study's table.

## Sealing the forecasts (`ontheclock news seal`)

The prospective test (#426) is fair only if every arm's forecasts are fixed before the
season. A seal has two times, both with a zone: the **cutoff**, the last moment of
information the arms may use, and the **deadline**, by which the seal must exist (before
the first kickoff).

```
ontheclock news seal --out data/news --cutoff 2027-08-27T23:59:00+00:00 \
    --deadline 2027-09-07T00:00:00+00:00 --require sleeper sleeper-news \
    --arm sleeper=a.json --arm sleeper-news=b.json --support effects=map.json
ontheclock news seal --verify --out data/news \
    --protocol 2027-08-27T23:59:00+00:00=2027-09-07T00:00:00+00:00 --require sleeper sleeper-news --expect SEQ:HASH
```

`seal` copies each arm and support file (effect map, prompt, player list, model id) into
`data/news/seals/`, adds a manifest of names, sizes and sha256 digests to the evidence log
and has its head time-stamped. It prints a block of digests to commit; no forecast rows are
printed or logged. It refuses to seal before the cutoff or after the deadline, to seal the
same cutoff twice, or to seal with a required arm missing or an unnamed one present.

The times in a seal are whatever was typed when sealing, so `--verify` takes the protocol's:
`--protocol CUTOFF=DEADLINE`, once for each cutoff sealed so far. Every seal in the folder must
carry one of those cutoffs with its own deadline, and each cutoff must be sealed exactly once.

`--verify` exits 0 when everything holds, 1 on a problem (a changed, missing or added file,
a broken log) and 2 when the files are intact but **not proven**: no signature-checked
timestamp on this line or a later one is dated by the deadline, or the protocol's times were
not given. If no authority answers,
the seal is kept, and `news collect` before the deadline stamps it. One seal per cutoff is
enforced per evidence folder. A second folder is outside what any tool can see, so **commit
the printed block before the deadline**: it shows which seal counts.

CI rehearses all of this on made-up values with a throwaway timestamp authority
(`tests/unit/news/test_seal.py`). The cutoffs, deadlines, pass rules and the summer calendar
are in [PRESEASON_TEST_2027.md](PRESEASON_TEST_2027.md).
