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

| Table | Since | Notes (checked 2026-12-21) |
|---|---|---|
| `player_stats` | 1999 | weekly stat lines, release `stats_player`. The older `player_stats` release stops at 2024 (its 2025 file is 404), so only the new one has the 2025 test season |
| `pbp` | 1999 | play by play, about 50 MB gzipped a season |
| `snap_counts` | 2013 | offense, defense and special-teams snaps per player-game |
| `rosters`, `weekly_rosters` | 1999, 2002 | include Sleeper, ESPN and GSIS ids |
| `depth_charts` | 2001 | 2001-2024 weekly, week 1 on, regular season only. 2025 is a different layout: a timestamped scrape from August 2025 (about 220 snapshots), which does allow preseason as-of use |
| `injuries` | 2009 | weekly report, week 1 on, no preseason weeks. `date_modified` is filled 2012-2024 only |
| `draft_picks` | all | one file for every season |
| `schedules` | all | games with dates and lines |

### What this means for injury work (#408)

nflverse has the actual weekly injury statuses and the depth charts back to 2009, which is
enough to fit expected games missed from a status and a body part. It does **not** carry
preseason statuses or depth charts for past seasons (reports start in week 1, which is
after the draft), so the as-of-draft status for advice has to come from dated Sleeper
snapshots (`ontheclock sleeper snapshot`), which exist for 2025 on. Nothing here needs a
paid source for the fit; the as-of status test is limited to the seasons with snapshots.

### Licences

nflverse describes its data as open (mostly CC-BY 4.0). Terms are set per table, so check
a table's page before publishing anything derived from it (#222 covers the legal pass).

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

| Rule | What it knows | Leak |
|---|---|---|
| `prior_team` (default) | last team played for, plus this year's draft team for rookies | none, but misses free agency and trades |
| `week1_roster` | the week-1 roster, which includes offseason moves | final roster cuts (after the cutoff) |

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

| Model | MSE (all) | Spearman | Top-tier hit | MSE on shuffled history |
|---|---|---|---|---|
| last_year | 7,875 | 0.56 | 0.62 | 16,296 |
| shrunk | 6,323 | 0.57 | 0.62 | 16,187 |
| three_year | 8,152 | 0.52 | 0.60 | 15,493 |
| age_curve | 7,705 | 0.55 | 0.61 | 15,581 |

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

| Target | ridge vs last year | ridge vs league mean | ridge_level vs league mean | ridge_level vs ridge |
| --- | --- | --- | --- | --- |
| pass attempts | -4.2 [-5.9, -2.7], 10/11 | -1.2 [-2.4, -0.1], 9/11 | -1.6 [-2.9, -0.6], 11/11 | -0.39 [-0.70, -0.10], 7/11 |
| carries | -3.2 [-4.8, -1.8], 11/11 | -1.4 [-2.5, -0.5], 10/11 | -1.3 [-2.4, -0.5], 9/11 | +0.08 [-0.05, +0.22], 6/11 |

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
  in each of the last two seasons, fitted on earlier seasons only.
- **Efficiency**: the player's pooled last-two-season rate shrunk toward the position's
  last-three-season rate, `(n r + k r0) / (n + k)`, with `k` picked per position and rate
  from earlier transitions (grid 0 to 1,600 opportunities).
- **Population**: players with at least 8 games last season (position as of last season)
  who played at least 4 games in the test season; the stat is per game played.
- **Baselines**: the player's own last-season per-game rate (`last_year`) and the
  position's mean per game (`position_mean`). A stat uses the model only where its
  paired, team-clustered MSE difference against `last_year` has an interval entirely
  below 0, otherwise the baseline (the acceptance rule of #417).

Test seasons 2015-2025, history from 2012 (raw JSON and text in the project files under
`projection-research/stat-model/`). `full` against `last_year`, MSE per game, `*` = interval
below 0:

| Position | Stats where `full` wins | Stats where it does not |
|---|---|---|
| QB | passing TDs, interceptions | attempts (-4.9 [-11.3, +0.6]), completions, passing yards, carries, rushing yards and TDs |
| RB | all 7 (carries, rushing yards and TDs, targets, receptions, receiving yards and TDs) | none |
| WR | all 4 (targets, receptions, receiving yards, TDs) | none |
| TE | targets, receptions, receiving TDs | receiving yards (-9.3 [-21.7, +3.5]) |

`full` beats `position_mean` on every stat but QB interceptions (-0.007 [-0.017, +0.003]).

**Ablation** (each piece removed from `full`; positive = the piece helps):

- *Share ridge* is the piece that matters: removing it hurts every RB, WR and TE
  opportunity and yardage stat (for example WR receiving yards +11.5*, RB rushing yards
  +39.8*, QB attempts +5.8*).
- *Efficiency shrinkage* matters for touchdowns and interceptions (RB rushing TDs +0.0079*,
  WR receiving TDs +0.0064*, QB interceptions +0.022*) and for RB receptions and yards; it
  does nothing for volume stats, as it should.
- *The team layer* adds almost nothing per game: removing it changes most stats by less
  than their noise (only TE receiving yards +4.9* and TE receiving TDs, WR receptions help
  significantly). Team volume mostly carries over through the player's own share.
- *Age* (age and age squared in the share ridge, `full_age`) helps: lower MSE than `full`
  with an interval below 0 for RB carries, rushing yards and all receiving stats, WR
  targets, receptions and yards. It was one of the three pieces named in the issue, run
  once on all test seasons, so treat it as exploratory until 2026 is scored.

**Placebo** (player histories shuffled within position): `full` loses to `position_mean`
on every stat (0-3 of 11 seasons better), as it must; against the shuffled `last_year` it
wins, because it shrinks toward the position mean.

Not in this layer: rookies and players who changed teams (#419), games played (#418) and
the conversion to fantasy points (#420).
