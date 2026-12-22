# FantasyPros dated copies

## Why

FantasyPros projections, expert rankings and news have no as-of archive anyone sells, so
the only fair test of them (a second projection source, news for waivers) is to keep dated
copies from now on. The 2027 frozen test and the in-season waiver replay (issues #440,
#441) read these files. Nothing here changes any advice.

## What it may do (the terms, read 2026-12-22)

From FantasyPros' [API terms](https://api.fantasypros.com/public/v2/terms-of-use) (a stored
copy; re-read them before relying on this): personal, non-commercial use only; one call a
second and 100 calls a day per key; no redistribution of the API or data; no use of
historical player statistics or player image URLs; cache instead of polling; credit
FantasyPros in published work. A free key is for building and testing; production use
for a personal app needs a paid plan that lists API access (the Hall of Fame plan).

So the code:

* reads the key only from the `FANTASYPROS_API_KEY` environment variable, never prints
  or stores it, and never puts it in an error message;
* calls only `projections`, `consensus-rankings` and `news` (never `player-points` or
  `targets`, which are historical statistics): the client refuses any other path;
* keeps the files on the PC (`data/` is git-ignored). They are never committed, served by
  the deployed server, or shown to another account;
* is **not scheduled**. Run it by hand. Do not register a daily task on a free key.

## Run it

Set the key in your own PowerShell window (never in chat or a file):

```powershell
$env:FANTASYPROS_API_KEY = Read-Host "FantasyPros key"
backend\.venv\Scripts\ontheclock.exe fantasypros plan --season 2027      # shows the calls, sends nothing
backend\.venv\Scripts\ontheclock.exe fantasypros capture --out data\fantasypros --season 2027
backend\.venv\Scripts\ontheclock.exe fantasypros capture --set news --out data\fantasypros --season 2027
backend\.venv\Scripts\ontheclock.exe fantasypros list --out data\fantasypros
```

Sets: `draft` (projections, expert consensus rank, ADP: 3 calls, at most one run every
6 hours), `news` (all news, injury news: 2 calls, at most every 15 minutes), `all` (both).

## What is kept

```
data/fantasypros/
  manifest.jsonl                                a started line per call sent, then its result
  projections/2027/20270801T120000Z.json.gz     {"fetchedAt", "name", "params", "body"}
  ecr/2027/...  adp/2027/...  news/...  news-injury/...
```

`body` is exactly what FantasyPros sent. Projections have no time of their own, so
`fetchedAt` is the stamp; each news item has its own `created`. An answer identical to the
last saved one is not written again (`unchanged`). `FantasyProsStore(root).as_of(name,
season, when)` returns the last copy taken at or before `when`; `load(entry)` checks its hash.

## Guards

* Every call writes a `started` line to the manifest *before* it is sent, so a call that
  dies in flight, or whose answer cannot be saved, still counts. A run is refused before
  any call if the calls started in the last 24 hours (a rolling window, the stricter
  reading of "a day") plus the due ones would pass `--max-calls-per-day` (default 40,
  never above the key's 100).
* A call whose last attempt is younger than its minimum gap is skipped, so running twice
  costs nothing. At least 1.2 seconds between calls, also between two runs (a run waits
  until 1.2 s after the newest call in the manifest). No retries.
* Only the season of the current year, the one before and the one after can be asked for:
  older rankings are the historical data the terms exclude.
* A 401, 403 or 429 stops the run at once and exits 1; nothing more is sent.
* An answer that is not an object with a non-empty list is logged as failed and not saved.
* Redirects are refused; one answer is capped at 25 MB; a whole run at 5 minutes; a lock
  file stops two runs at once; files are written atomically.

## Unverified until a key exists

The request parameters (`positions=QB:RB:WR:TE:K:DST`, `week=0`, `type=ADP`, `limit`,
`category=injury`) come from FantasyPros' published docs, which may describe a different
API version than the public v2 one. The first real run proves them: a call whose answer
has the wrong shape is logged as `failed` and costs one call of the day. Whether a free key
may read these endpoints is also unproven. If `capture` prints `HTTP 403`, the key does not
cover them and the run stopped; do not retry.
