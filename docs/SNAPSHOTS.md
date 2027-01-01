# Sleeper preseason snapshots

## Why

Sleeper rewrites a season's "season projections" while the season is played. The 2024
payload, read in December 2026, carries in-season knowledge (advice from it won 69% of
leagues, which is the leak, not skill; see [BACKTEST.md](BACKTEST.md)). Only the 2025
and 2026 payloads pass the check, and even some of their points hold news from up to
early September. Two usable seasons are the bottleneck for every projection and advice
experiment (see the projection research report).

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

## Fantasy Football Calculator's draft prices (ADP)

Prices come from [Fantasy Football Calculator](https://fantasyfootballcalculator.com)
(its [ADP REST API](https://help.fantasyfootballcalculator.com/article/42-adp-rest-api)
is free to use with a mention, and asks not to be called too often since the numbers
change once a day). It is our longest ADP series (2010 to 2025), but it can't be extended
by asking later: the API takes a year, not a date, and answers with one window of a few
days.

* For 2018 to 2025 the window it kept ends on 1 to 4 September, before the first game.
* **For 2026 it covers 8 to 15 September, and the first game was on 9 September** (read
  23 December 2026). 2026's clean August prices are gone.

So from July 2027 a daily copy is kept. The live server keeps its own by itself
([CAPTURES.md](CAPTURES.md), `ffc-adp`); the same can be run by hand:

```bash
uv run ontheclock ffc snapshot --out data/ffc --season 2027            # inside the window
uv run ontheclock ffc snapshot --out data/ffc --season 2027 --any-date # ignore the window
uv run ontheclock ffc snapshot --out data/ffc --list --first-game 2027-09-09
```

It reads `ppr`, `half-ppr`, `standard` and `2qb` (12 teams, all positions): four calls,
2 seconds apart, 60-second timeout each, under the client name `adp-snapshot/1.0`, no
login. Each answer is kept as sent, gzipped, under
`adp/<season>/<format>/<UTC time>.json.gz`, with a line in `manifest.jsonl` (time, format,
SHA-256, players, the answer's `start_date`, `end_date` and `total_drafts`, file). The
same content as the last copy gives an `unchanged` line and no file. Guards:

* default window `07-01:09-15` (`--window`, or `--any-date`); a format read under 20
  hours ago is not read again;
* an answer that is not JSON, has a `status` other than `Success`, fewer than 100
  players, a player without `name`, `position` and a number in `adp`, or is over 2 MB,
  is refused: nothing is written, the exit code is 1, and the other formats still run;
* `Invalid year` (the year isn't served yet) prints `not open yet`, writes nothing and
  exits 0 until 31 July of the season; from 1 August it is a failure (exit 1), so that
  someone looks;
* a lock file against two runs, and files written under a temporary name and renamed.

`--list` prints the manifest. With `--first-game YYYY-MM-DD` it marks every window that
ends on or after that day `[NOT CLEAN]`: those hold prices from after the season began.
**A test uses the last copy whose `end_date` is before the first game.**

The data belongs to Fantasy Football Calculator: keep it out of the repository.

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
