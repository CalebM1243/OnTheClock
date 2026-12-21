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
