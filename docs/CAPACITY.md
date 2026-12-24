# Capacity: how many drafts one server handles

Measured 2026-12-15 with the load test (`backend/tests/load/run.py`) against a server
process of its own, never production. The server ran as it does on Railway (the same app
and uvicorn options), pinned to **one CPU** like Railway's free plan, with the real
2025 models (`models-train2025-*`). Each simulated draft had one person following it on
the live channel with advice on, and made a pick every 30 seconds.

## The short answer

| What | Limit on the free plan (1 vCPU, 0.5 GB) | Why |
|---|---|---|
| Snake drafts drafting at once, Sleeper and ESPN together | **about 15** with advice in about 2 s (p90); 20 is too many | CPU: each pick costs about 2 CPU seconds (pick odds about 1.2 s, advice about 0.7 s) |
| Sleeper drafts drafting at once (snake or auction) | **no limit of their own while the extension feeds them** and one person watches each (15 measured, then the CPU limit above). A draft nobody feeds, or that two people watch, is read by the server: **7** of those at once, the 8th is told "already reading 7 drafts from the platform" | Sleeper's call limit: 600 calls a minute, 70% for live drafts, 54 a minute per polled draft. A fed draft with one viewer costs the server about 1.4 calls a minute |
| ESPN drafts | no limit of their own below the CPU one (200 feeds) | the extension sends the board; no Sleeper calls |
| Auctions | nearly free in CPU (no pick odds); count toward the 7 on Sleeper | |
| Memory | **fits the 512 MB of the small plan** (12-23, #1020). On `--memory 512m --memory-swap 512m --cpus 1` with four people opening every page and six alert accounts for 11.5 minutes (made-up leagues, a local stand-in for every outside service, no ESPN copies): before the change the kernel killed the server 72 s after the start (the weekly files and the Wednesday forecast peak at 494 MB, then 483 MB at rest); after it, two runs with no kill, peaks of 452 and 438 MB, 390 to 397 MB at rest. About 1 MB more per draft | the odds kept per draft are dropped once nobody has asked about it for `live_idle_seconds` (5 minutes), so they grow with drafts followed now, not with every draft seen since the server started. What did it: `MALLOC_TRIM_THRESHOLD_` and `MALLOC_MMAP_THRESHOLD_` in the image (freed memory goes back to the system) and one shared record of given fields per distinct combination for the parsed projection rows (`share_field_sets`: about 89,000 sets, 43 MB). `/healthz` shows `memoryLimitMb`, `memoryUsedMb` and `memoryPeakMb`; the peak is the system's own and counts file pages, so it can sit at the limit with nothing near a kill: read the used number |

Real drafts are usually slower than a pick every 30 seconds (60 to 90 second clocks),
and the CPU cost follows picks per second, not drafts: the server handles about **0.5
snake picks a second** across all drafts. At a pick a minute that would be about 30
drafts (an estimate from the measured cost, not a run; Sleeper's 7 still applies).

When the server is past its limit, the boards still come at once (they cost almost
nothing); only advice slows down. The **slowAdvice** alert (docs/MONITORING.md) fires
when it does: it did at 20 drafts.

**Weekly stats** for the live waiver and trade pages ([WAIVERS.md](WAIVERS.md)) are
kept in a compact form: with 17 weeks of 2025 (669 rows a week) the process grew by
27 MB, and each built season (at most 4 kept) holds about 2 MB more. Kept as parsed rows
they would take several times that. Building one takes about 0.4 s late in a season.

**Draft rewinds** ([REWIND.md](REWIND.md)) add a worker process of up to about 270 MB
while one runs and for 60 s after. Together with the server that is about 500 MB, so on
the 512 MB plan keep `ONTHECLOCK_ADVICE_WORKERS` at 1. No rewind starts during a
live draft, the worker isn't started with less than 300 MB free, and it ends within 5 s
of a draft starting (a rewind already running finishes first).

**Kept ESPN uploads** (injury news, [WAIVERS.md](WAIVERS.md)): the server holds what the
extension last sent for each kept league, compressed (about 13 KB for a real 12-team
league), 40 MB in all (`ONTHECLOCK_ESPN_UPLOADS_TOTAL_MB`); past that the heaviest account's
oldest are dropped and keep their advice without newer news.

**Auction sheets** add one process of about 85 MB, started at the first auction sheet
and kept: the roster plan behind the bids runs in it ([ARCHITECTURE.md](ARCHITECTURE.md),
auction advice). On the 512 MB plan that leaves less room beside a draft rewind's worker.

## Saved ESPN data: accounts against disk and memory (issue #1109, 2026-12-24)

Three stores hold what the extension sends from ESPN league pages, each with a total
that is a setting. Bytes per account were measured by posting the test fixtures (a real
12-team league's waiver, history, rivalries and scouting uploads and a practice league)
as 1, 2 and 10 leagues of one account through the real app (`league_copies` and `espn_store`),
and 18 weekly copies a league through `EspnNumbers`. Memory is the growth of Python's
allocations (`tracemalloc`, a little above what the process shows) for those posts, the
first 3.5 MB of which also includes caches loaded at first use.

| Store | Setting (default) | 1 league | 2 leagues | 10 leagues | Where |
|---|---|---|---|---|---|
| `league_copies.py`: pages after a restart | `ONTHECLOCK_LEAGUE_COPIES_TOTAL_MB` (50) | 40 KB | 81 KB | 403 KB | disk, sealed; at most 8 MB an account |
| `waivers/espn_store.py`: uploads, for newer injury news | `ONTHECLOCK_ESPN_UPLOADS_TOTAL_MB` (40) | 13 KB | 26 KB | 131 KB | memory; at most 4 MB an account |
| `waivers/espn_numbers.py`: ESPN's dated numbers, a full 18-week season | `ONTHECLOCK_ESPN_NUMBERS_TOTAL_MB` (20) | 88 KB | 175 KB | 877 KB | disk; at most 5 MB an account |
| Everything the server keeps in memory for those leagues (all pages) | none: 7 days after the last read | about 1.6 MB | about 3.3 MB | about 16 MB | memory |

**Accounts that fit, at the defaults** (the total divided by one account's size; every
account at the same size):

| Accounts with | `league_copies` 50 MB | uploads 40 MB | `espn_numbers` 20 MB, invite-only |
|---|---|---|---|
| 1 league | 1,240 | 3,060 | 228 |
| 2 leagues | 620 | 1,530 | 114 |
| 10 leagues | 124 | 306 | 22 |

With sign-up open, `espn_numbers` keeps the operator's account only (the table above is
for an invite-only server): everyone else's league read writes nothing there.

**The two volumes.** The server looks at the size of its volume when it starts and picks
the totals itself; the settings only override it. On a volume of **1 GB or less** (Railway's
0.5 GB) the saved league pages get 20 MB, the shared past drafts 20 MB in all and 3 MB an
account (reserve 5 MB), and ESPN's dated numbers 20 MB: 65 MB of disk in all, so the
in-season captures (up to 300 MB, and the weekly files need 260 MB free, issue 859) keep
their room. On a larger volume (the 5 GB one) they are 50, 100 and 10 MB, 20 MB for the
numbers and 12 MB of reserve: 182 MB at most. Nothing has to be set on Railway for either.
With a 5 GB volume and many accounts, set `ONTHECLOCK_LEAGUE_COPIES_TOTAL_MB=500` (about
12,000 accounts of one league or 1,200 of ten, so the 5,000 account limit is reached first
for the usual one or two leagues) and raise `ONTHECLOCK_IMPORTS_TOTAL_MB` if many share
drafts.

**Memory is the limit, not disk.** The leagues of accounts that sent something in the last
7 days stay in memory: 200 accounts of two leagues is about 650 MB on top of the server's
own 350 to 450 MB. On the 1 GB server that is the number to watch (`/healthz`
`memoryUsedMb`), well before any of the three totals. The memory stores
are bound by the 7-day timer, 10 leagues an account, and since issue #1122 the count and
size above (the next section).

**Shared past drafts** (`imports.py`): size limits of a draft (32 teams, 60 rounds, 2,000 picks), 10 MB an account and 100 MB in all (`ONTHECLOCK_IMPORTS_ACCOUNT_MB`, `ONTHECLOCK_IMPORTS_TOTAL_MB`), nothing new with under 100 MB free (`ONTHECLOCK_IMPORTS_MIN_FREE_MB`). A real 10-team, 16-round league of 5 seasons is about 0.3 MB stored. A save that makes a season smaller is always allowed, and a reserve file the size of one account's share is given back when a delete finds the disk full. `storeUse.sharedDrafts` and `diskFreeMb` are in `/healthz`.

**When a total is full**, the account that uses the most gives up its oldest read (or, in
`espn_numbers`, its oldest file that has a newer one of the same league or season; the
operator's own files never give way there).
Nobody loses their only league to someone else's saves, and an account at its own limit
cannot push out another's. If nothing else can be given up, the new read is the one not
kept (a league sent again that no longer fits keeps its older copy). `/healthz` shows each store's `storeUse` (`usedMb`, `share`), and the server alert
(`deploy/server_alert.py`) opens an issue when one reaches 80%.

## ESPN leagues in memory (issue #1122, 2026-12-24)

The leagues of accounts that sent something in the last 7 days used to stay in memory all
that time. Now they are held to a count (`ONTHECLOCK_ESPN_LEAGUES_IN_MEMORY`, default 150)
and a size (`ONTHECLOCK_ESPN_LEAGUES_MEMORY_MB`, default 120). The size is worked out from
what was sent: 10 bytes of memory for each byte of the reads (a real 12-team league sends
about 250 KB and counts about 2.5 MB; the largest a read may be, about 540 KB, counts about
5.4 MB). The process grows by about twice the worked-out size (pages freed by leagues that
came and went are not all returned), so 120 MB of leagues is about 250 MB of process.

**Order of letting go.** Past the count or the size, the league **unused for longest** leaves
every per-page store at once and comes back from its saved copy (`espn_leagues.sqlite3`) on
the next page or phone alert that needs it. Past the size only, and when that is not
enough, the rounds reach further, each longest unused first:

1. leagues with a copy on the file that nothing needs: not used in the last 10 minutes
   (an account's latest two leagues are held back for that) and not just asked for;
2. the same, holding back only an account's latest one;
3. any league with a copy on the file, in use or not, except one being saved, restored or
   read by an ask right now;
4. leagues with **no copy on the file** (the file dropped it for its own total, or a save
   failed), longest unused first, never an account's latest league. That league's page then
   asks for ESPN to be opened again, as after a restart.

The count alone never touches a league in use (rounds 2 to 4 are for the size).

- **Used** is: sent, or read by a page. A phone alert and the daily look over everyone's
  leagues are the server's own reads: they bring a league back, count as used 570 seconds
  ago, and are the first to go again. What any ask brings back or lists (a page, the league
  list, an alert, "Alert me for all my leagues", starting a practice draft) is busy until that
  ask's route has run (not until the client has read the answer), like a league being saved:
  nothing lets it go meanwhile, whatever the size, but for 60 seconds at most per ask, so a
  stuck read can never pin memory. Bringing leagues back from the file has its own room:
  before a read is unpacked, everything in memory plus what is being unpacked plus this read
  must fit the size; idle leagues are let go of first, and if that is not enough the ask waits
  its turn (up to 20 seconds, woken when an ask ends), then answers 503 with `Retry-After` (a
  server's own read fails the same way, so an alert counts it as not read, never as a league
  that was never sent). Room is made for all the reads of one ask at once, so asks that need
  several never wait for each other with part in hand; a read cut off while waiting or
  working leaves its league on the file for the next ask. Only leagues being brought
  back, saved or read by a running ask are busy (not all of an account's leagues while its
  lock is held), and an ask's 60 seconds start once its restore is done. So many accounts
  opening at once after a restart stay near the size; one read bigger than the whole size
  goes in alone. The league list (`/espn/leagues`) looks at each league on the file in turn and lets it go at once.
- **Counted**: an account's latest ten leagues (the stores and the file keep ten; the eleventh
  takes the oldest out of the stores), and a read until its keep time (7 days; `history_over`
  180 days, the practice league 14). History is one upload, kept as `history` or
  `history_over`: only the kind that was sent is in memory, and it ages by its own time. When a
  read passes its time it is taken out of the memory stores at once (they otherwise drop it only
  when its account asks again); the account's other reads of the league stay.
- **Only with copies on disk, in the first three rounds.** A league leaves only if every read
  of it is on the file as it is in memory. One found to have no copy is remembered until
  it is sent again, so a full file does not make every page open look them up again.
- **What a restart loses today, and so what leaving loses**: the time of the last background
  check, the players whose games have started, Sleeper's injury statuses and projections the
  lineup was last checked with, and newer injury corrections. They are worked out again when
  the page is next opened; nothing a person typed is kept in these stores. Trade offers and
  practice drafts in progress are not in them and stay.
- `/healthz` details: `espnLeaguesInMemory`, `espnLeaguesLimit`, `espnLeaguesMemoryMb`
  (worked out) and `espnLeaguesMemoryLimitMb`, `espnLeaguesReleased` and `espnReadsRestored`
  since the start.

**Measured** (one 1-CPU cloud machine, the real app, the real 12-team test league sent
through the extension's routes, one account a league, memory is the process's RSS after the
sends; the process starts at about 420 MB here, 340 to 450 on the server):

| Leagues sent | Before: all stay | After (defaults) | Leagues in memory after |
|---|---|---|---|
| 200 | 737 MB | 514 MB | 56 |
| 400 | 1,062 MB | 509 MB | 56 |
| 1,000 | about 2,050 MB (worked out: 1.64 MB a league) | flat (not rerun at 120 MB; 613 MB at the earlier 250 MB) | |

| Largest leagues the extension may send (2,000 players, 540 KB), 150 of them | Before | After |
|---|---|---|
| Process | about 1,300 MB (worked out) | 558 MB, 23 leagues in memory |

**First open after a league left**: the first League page that needs the history read takes
about 0.7 s (grading it again), the waiver page about 0.05 to 0.16 s, once; the next ask is 5
to 30 ms, as before.

The disk is now what holds everyone's leagues: keep the 5 GB volume advice for
`ONTHECLOCK_LEAGUE_COPIES_TOTAL_MB` below. Memory stays about level past the limit; only the
count of reads brought back from disk grows with use. The measured runs have one league an
account; how an account's own leagues are held back, and every round above, are tested in
`tests/unit/test_league_memory.py` (including 60 accounts with two large leagues each and a
small file).

## Faster pick odds (issue 827, 2026-12-23)

The pick odds were the biggest cost of a pick. Two changes, with the same reports (every
report and every simulated room equal field for field on 450+ recorded boards, and in
the tests, which keep a plain copy of the old calculation): the position part of each
simulated pick no longer builds a mostly-empty (runs, positions, features) table, and
the sum, rank and best player are one compiled loop (numba, loaded with the whole-draft
planner; without it, the same steps in numpy). `NUMBA_CPU_NAME=generic`, one 2.3 GHz
cloud core, real 2025 models, old and new run in turns on the same calls:

| | Before | After |
|---|---|---|
| Odds for one pick, 12-team draft (mean) | 0.82 to 0.87 s | 0.29 to 0.31 s (2.7 to 2.9x) |
| The same without numba (numpy steps only) | 0.82 to 0.87 s | 0.46 to 0.48 s (1.8x) |
| 3 Sleeper + 9 ESPN drafts, one core, a pick every 20 s, 4 picks each: ESPN advice p50 / p90 / max | 0.32 / 0.73 / 2.9 s | 0.26 / 0.38 / 0.5 s |
| The same, Sleeper snake advice p90 | 8.6 s | 2.5 s |
| CPU used in that run | 0.75 | 0.37 |
| Server memory peak | 446 MB | 355 MB (not higher) |

One run each, with the timed check's own start-up slowness (every draft connecting at
once, the test server importing the app twice, issue 826) taken out of both sides; with
it in, both sides fire **slowAdvice**. A draft alone on the server already got advice
on the clock in about 0.3 s from the odds of a pick earlier; the gain is for the moment
right after your own pick and for several drafts on one core. The cost per pick above
(about 1.2 s of odds) is now about 0.4 s.

## More than one CPU (issue 272)

Advice used to run on one thread, so a second CPU did nothing for it. It now runs in
worker processes. `ONTHECLOCK_ADVICE_WORKERS` sets how many: 1 (the default) is the old
single thread, with no extra process and no extra memory; 0 means one per core the server
may use (at most 4); 2 or more is that many. Set it to the plan's CPUs. The workers come from a fork server
that has imported the app once, so they share its pages; the season's rows go to them
once per read of the projections, in a file, not with every request. A test checks that
advice from processes equals advice from a thread, field for field.

ESPN snake drafts, a pick every 30 s, 15 picks, real 2025 models, server pinned to the
CPUs named (memory counts pages shared between the server's processes once):

| Drafts | CPUs | Advice workers | CPU used | Advice p50 / p90 / max | Memory peak | Health |
|---|---|---|---|---|---|---|
| 20 | 2 | 1 (before) | 0.97 | 0.75 / **5.8** / 141 | 268 MB | ok |
| 20 | 2 | 2 | 1.33 | 0.73 / **1.6** / 3.1 | 428 MB | ok |
| 30 | 3 | 3 | 1.78 | 0.61 / **2.0** / 8.0 | 440 MB | ok |

Before, the second CPU stood idle (0.97 of 2 used) and 20 drafts were already past the
limit. With the workers, 20 drafts on 2 CPUs and 30 on 3 are within it (30 drafts was
past it on one CPU). The cost is memory: +160 MB with 2 workers, +170 MB with 3 (the fork server and the
workers' copies of the rows), so use it on a plan with room. It is off by default
(1), so the free plan is unchanged; the runs above set it to the CPU count.
Raw results: `load-test/g-*.json`.

## Sleeper drafts fed by the extension (issue 265)

Before this the server read Sleeper for every live draft it followed, so Sleeper's per
address limit capped it at 7 drafts. Now the extension, open on the draft page, reads
the picks from Sleeper in the person's own browser (their own address, so their own
budget) and posts them to the server (`POST /api/v1/sleeper/drafts/<id>/feed`): on every
pick the page hears, and every 10 seconds otherwise (every 2.5 seconds in an auction,
whose draft says who is up for bids). While a feed is fresh (30 seconds) the server
makes no regular reads for the draft: the draft is looked at every 2 minutes and the
picks are checked against Sleeper itself once a minute, which is about 1.4 calls a
minute instead of 54.

* **Final picks come from Sleeper.** Once a draft is complete its picks are read from
  Sleeper, fed or not; if that read fails the board stays as it was and it is tried again.
* **A feed can only add picks, and is not believed after it has been wrong.** If it
  disagrees with a pick already on the board it is dropped and Sleeper is asked at once.
  A wrong or hostile feed can show an invented pick for up to one check (60 seconds);
  when the check removes it, feeds for that draft are refused for 5 minutes
  (`distrust_seconds`; the answer is `taken: false`, and the server reads Sleeper itself),
  so the same lie can't come straight back. In an auction the fed draft is used only
  within a minute of a read of Sleeper's own, and a fed block that Sleeper's read
  contradicts starts the same 5 minutes. The threat model is in docs/SECURITY.md.
* **Two viewers, no saving.** What one person feeds is never shown to another
  (docs/SECURITY.md), so a draft that two accounts watch is read by the server like one
  nobody feeds, and counts as one of those while it is followed.
* **Fallback.** A draft nobody feeds (the phone page without the extension, an old
  extension, a feed that stopped) is read by the server as before, and only those
  count against the 7 (`SessionLimits.max_polled`). A fed draft that goes quiet turns
  into one of them. A new feed is let in up to `max_live_drafts` in all (15 by default),
  so if every fed draft went quiet at once there could be up to 15 polled drafts, about
  800 calls a minute against a live budget of about 420. The shared limiter keeps the
  server under Sleeper's limit, and what people then see is slower boards (not refused
  drafts) until the quiet ones are dropped, 5 minutes after their last viewer
  (`live_idle_seconds`); a draft someone is watching is not dropped.
* The extension feeds the server before it opens the channel, so the draft is fed from
  its first moment.

Measured with the load harness's `--fed` option (the harness plays the extension; not
yet with the real extension live on a Sleeper mock): 15 Sleeper snake drafts at a pick every 30 seconds,
one CPU, made-up small models: no draft refused, no problems, **1.4 Sleeper calls per
draft per minute**, CPU 0.66, advice 1.4 / 2.3 s (p50 / p90; the max, 18 s, is the
start, where every draft needs its first odds, as in the runs below). The same 15
drafts at a pick every 6 seconds are past the CPU limit and slow, as above.

## The runs

Pick every 30 s, 15 picks per draft, one CPU. Advice: seconds from the pick to advice on
a board that has it. Board: seconds from the pick to the board showing it (Sleeper's is
the polling interval).

| Drafts | CPU used | Advice p50 / p90 / max | Board p90 | Health |
|---|---|---|---|---|
| 6 ESPN | 0.39 | 0.97 / 1.2 / 2.4 | 0.01 | ok |
| 12 ESPN | 0.78 | 1.0 / 1.6 / 4.5 | 0.02 | ok |
| 16 ESPN | 0.93 | 1.2 / 2.0 / 8.4 | 0.04 | ok |
| 20 ESPN | 0.98 | 2.7 / **30** / 210 | 0.04 | **slowAdvice** |
| 5 Sleeper snake + 2 Sleeper auction + 10 ESPN | 0.93 | snake 2.8 / 6.1, auction 1.7 / 2.6, ESPN 1.3 / 2.5 | Sleeper 1.9, ESPN 0.04 | ok |
| 8 Sleeper snake | 0.48 | 2.6 / 4.3 / 4.5 | 1.9 | ok (the 8th refused) |

The highest delays in the mixed run (about 40 s) were at the start, when every draft
connected in the same second and each needed its first odds.

Raw results: the project's files, `load-test/f-*.json`.

## What the load test found and fixed

* **The odds cache held too few drafts.** It was sized at twice the Sleeper limit (14
  on the live server), but ESPN drafts use it too. Past 14 drafts at once, a followed
  draft's odds were dropped and simulated again every few seconds, so the CPU filled
  with repeated work. With 12 drafts (and a small cache) advice p90 went from 46 s to
  1.6 s once the cache counts ESPN feeds too. Its bound is now 2 x (Sleeper limit +
  ESPN feeds), and a draft left alone for `live_idle_seconds` is dropped from it, so
  memory follows the drafts followed now.
* **The slow-advice alert could not see an overloaded server.** It timed each advice
  calculation, which stays short; people waited 80 s while the server said "ok". It now
  times what people wait: from a new board on the live channel to the first advice on
  it.
* Tried and **not** kept: working advice out once per pick instead of twice (on the
  previous odds at once, then on the new ones) when the server is busy. It saved 14% of
  the CPU but made advice slower, so it was left out.

## The whole-draft planner (issue 682)

Measured 2026-12-23 on a cloud machine pinned to one CPU (not Railway's own core), real
2025 pick models, 5 Sleeper and 10 ESPN drafts, a pick every 30 s for 30 picks, compiled
planner loaded from a ready cache.

| | planner off | planner on |
|---|---|---|
| Today's advice, p90, ESPN / Sleeper | 1.47 s / 7.45 s | 1.10 s / 3.81 s |
| Peak memory of the server (RSS) | 305 MB (without `MALLOC_ARENA_MAX`) | 407 MB (with `MALLOC_ARENA_MAX=2`, as the image sets) |

The planner did not slow today's advice (the differences are run-to-run noise). Memory is
7 MB over the 400 MB the build aimed for, with 105 MB left on the 512 MB plan; about 60 MB
of it is the compiler library's file pages, which the system can reclaim.

**At 15 drafts the planner almost never finishes**: the one core is busy with odds and
advice (0.9 of it), and 34 of 35 plans passed the 3 s limit of that run, so today's advice
stood. A plan alone on a core takes 0.7 s on average for 12 teams (1.5 s at the slowest)
and 0.9 s for 16 (2 s at the slowest).

**On a processor half as fast** (the server held to half of one core by a CPU quota, a 12 s
limit, 30 picks):

| | 1 ESPN draft, a pick every 15 s | 3 ESPN and 2 Sleeper drafts, a pick every 30 s |
|---|---|---|
| Plan times | 5.2 and 5.4 s (2 of 2 finished) | 4.3 to 10.9 s (12 of 12 finished) |
| Today's advice, p90 / slowest | 1.7 / 4.1 s | ESPN 2.0 / 5.6 s, Sleeper 3.4 / 5.6 s |
| Peak memory of the server (RSS) | 338 MB | 432 MB |

A 3 s limit would have dropped every one of those plans, so the limit is 12 s. Today's
advice is sent first either way; a longer limit only means the order can change later in
the turn. Two guards keep the planner from taking the server down: at most one plan runs
with one waiting, and none is started while the container uses more than 85% of its
memory. After a deploy, check the server's "plan for draft" lines on a practice draft, and
set `ONTHECLOCK_PLANNER_SECONDS` to 0 if plans don't finish.

Instead of reading the log, read the planner fields of `/healthz` after a practice draft
(`plannerFinished`, `plannerLate`, `plannerSkippedMemory`, `plannerSlowestSeconds`; see
[MONITORING.md](MONITORING.md)). The same check can be repeated after a change of hosting
plan.

## Running it

From `backend/`:

    uv run python -m tests.load.run --espn 12 --every 30 --picks 15 --cpus 0 \
        --models <folder with models-train2025-*.json> --out results.json

`--advice-workers N` sets the advice processes (default: one per pinned CPU; 1 is the old
thread). Add `--fed` to have each simulated extension post its Sleeper draft's picks, as the real
one does; the output then has `sleeperCallsPerDraftPerMinute`. `--cpus 0` pins the server to CPU 0 (one CPU, as on Railway). Without `--models` the
small made-up models are used, which makes predictions far cheaper than the real ones:
use the real ones for capacity numbers. A run takes `picks x every` seconds plus about a
minute.

## When more is needed

* More CPU (a paid Railway plan) helps both: the pick odds (`ONTHECLOCK_PREDICTION_WORKERS`
  threads, which numpy lets run side by side) and, since issue 272, the advice (worker
  processes, see above). Measured on 2 and 3 CPUs.
* More drafts that nobody feeds needs a larger share of Sleeper's limit
  (`ONTHECLOCK_SLEEPER_CALLS_PER_MINUTE`, at most about 1,000 a minute from one address)
  or fewer calls per draft. Fed drafts need neither.
