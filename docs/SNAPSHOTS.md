# Sleeper preseason snapshots

## Why

Sleeper rewrites a season's "season projections" while the season is played. The 2024
and 2026 payloads, read in December, carry in-season knowledge (a backtest that starts
from them won 69% of leagues, which is the leak, not skill). Only the 2025 payload was
read before kickoff. So today there are just two seasons (2023 and 2025) whose
projections are known to be clean, and that is the bottleneck for every projection and
advice experiment (see the projection research report).

The only way to score a projection, or the ADP in the same payload, as it stood on
draft day is to keep a dated copy from before the season. This job keeps one a day
through draft season, from July 2027 on, on Caleb's PC, with no paid service.

## What is kept

One call to `api.sleeper.com/projections/nfl/<season>` returns every player's
projected season totals and the season's ADP columns (`adp_ppr`, `adp_half_ppr`,
`adp_2qb`, ...), so one payload a day covers both. It is stored exactly as Sleeper sent
it, gzipped:

```
data/snapshots/
  manifest.jsonl                         one line per attempt that reached Sleeper
  projections/2027/20270701T150012Z.json.gz
  projections/2027/20270702T150009Z.json.gz
  task.log                               what the scheduled task printed
```

A manifest line holds: when (UTC), season, status, the content hash, how many rows,
how many carry projected points (`pts_ppr`) and ADP, the newest `updated_at` in the
payload, and the file. A payload identical to the season's last saved one is not
written again; its line says `unchanged` and names the earlier file, so the record
still shows Sleeper had not moved that day. A failed read writes nothing (the task
log has the reason), so the next run tries again.

Size: about 3 MB raw and 0.3 MB gzipped (the 2025 payload), so a 77-day window is about 22 MB a
season. `data/` is git-ignored: the numbers belong to Sleeper's supplier and are never
committed.

## The command

```bash
uv run ontheclock sleeper snapshot --out data/snapshots                 # this year's season
uv run ontheclock sleeper snapshot --out data/snapshots --season 2027 --season 2028
uv run ontheclock sleeper snapshot --out data/snapshots --any-date      # ignore the window (a test)
uv run ontheclock sleeper snapshot --out data/snapshots --list          # what is kept
```

Guards, because it runs unattended:

* Outside the window (`--window`, default `07-01:09-15`) nothing is fetched and it
  prints one line, so the task can stay registered all year.
* A season checked less than `--min-hours` ago (default 20) is not fetched again, so a
  task that fires twice, or a loop, costs nothing.
* A payload that is not a list of projection rows, or has fewer than 100 rows, is
  refused and nothing is written (also one with more rows than the projections reader accepts).
* Each read times out after 180 seconds; one season failing does not stop the others;
  the exit code is 1 if any season failed.
* A season keeps at most 400 files; a file or manifest past its size cap is refused.
* A lock file stops two runs at once (a lock older than an hour is taken over, by
  moving it aside so only one waiting run gets it). Files are written under a
  temporary name, flushed to disk and renamed, so a crash never leaves half a file.
* A crash in the middle of adding a manifest line leaves a cut-off last line. It is
  ignored (the run prints a note) and cut before the next line is written; a bad line
  anywhere else stops the run, because that is damage someone should look at.
* Reading a snapshot back checks its hash and refuses paths outside the folder.

A backtest asks the store for the payload as it stood at a time:
`SnapshotStore(root).as_of(season, when)` returns the last entry saved at or before
`when`, and `load(entry)` returns the payload.

## Scheduling it on Windows

`deploy/snapshot-task.ps1` registers a daily Windows scheduled task. It shows what it
would do by default and changes nothing until asked:

```powershell
.\deploy\snapshot-task.ps1                       # show the task (changes nothing)
.\deploy\snapshot-task.ps1 -Action RunNow        # run the command once and print its output
.\deploy\snapshot-task.ps1 -Action Register      # register it (daily 10:00; -At 07:30 to change)
.\deploy\snapshot-task.ps1 -Action Unregister    # remove it
```

The task runs `backend\.venv\Scripts\ontheclock.exe sleeper snapshot --out
data\snapshots`, appends its output to `data\snapshots\task.log`, runs as you while you
are signed in, never twice at once, stops after 30 minutes, and runs late if the PC was
off at the set time. Nothing is installed and nothing is paid for. Register it any
time before 1 July 2027; until then each run prints one line and exits.

To check it worked: `--list`, or the last lines of `task.log`.

## FantasyPros ECR: not fetched here

FantasyPros' terms of service do not allow scraping their site, so this job does not
read FantasyPros. It does not need to: the DynastyProcess open data repository already
archives FantasyPros' weekly expert consensus rankings (`db_fpecr.parquet` on
raw.githubusercontent.com) with a player id map to Sleeper (`db_playerids.csv`).
Research reads those files when it needs ECR. The rankings still belong to
FantasyPros; check their terms before ECR is shown to users of a public release.
For dated projections and news through the API (your own key, by hand), see
[FANTASYPROS.md](FANTASYPROS.md).

## Not built

* ESPN's projections (a second source for ESPN leagues).
* Weekly in-season projections: kept by the server itself, see [CAPTURES.md](CAPTURES.md).
