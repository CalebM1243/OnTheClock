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
  the usual share of games), `three_year` (3-2-1 weighted rate) and `age_curve` (the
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
| last_year | 9,116 | 0.51 | 0.61 | 23,256 |
| three_year | 9,301 | 0.48 | 0.60 | 21,064 |
| age_curve | 8,854 | 0.50 | 0.61 | 21,148 |

The baselines are weak by design (a season's error is about 95 points, mostly games
missed). `age_curve` beats `three_year` pooled (-447 [-605, -291], better in 11 of 11
seasons) and on RB and WR; `three_year` does not beat `last_year` (more years of rate do
not help while games missed dominate). The placebo more than doubles the error and drops
the rank correlation to about zero, so the harness is not leaking. The first real model
(team layer, shares, games) has to beat `age_curve`, the strongest of the three.
