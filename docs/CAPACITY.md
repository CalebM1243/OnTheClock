# Capacity: how many drafts one server handles

> **In short (25 December 2026): one CPU carries 200 snake drafts at once with advice for the person on the clock in about 2 s (three CPUs: 400, about 5 s), and 300 people opening Lineup and Waivers within five minutes. On a draft evening the CPU gives out first, on a Sunday our own Sleeper call queue. Drafts nobody's extension feeds are the exception: 7 at once, whatever the server.** Settings per size are in the next section.
>
> **A live Sunday, with pages left open: 100 people are carried with nothing to wait for; at 200 nothing is refused but one read in twenty takes 4 s or more, and what gives out first is our own Sleeper call queue** (27 December, "A live Sunday: pages that read" below).
>
> **With the season pages opened too: 100 people are carried; at 200 about one page in eight times out after 60 s or is refused, for want of Sleeper calls; memory now peaks at about 430 MB of the 512 MB plan** (28 December, next section).

Measured 2026-12-15 with the load test (`backend/tests/load/run.py`) against a server
process of its own, never production. The server ran as it does on Railway (the same app
and uvicorn options), pinned to **one CPU** like Railway's free plan, with the real
2025 models (`models-train2025-*`). Each simulated draft had one person following it on
the live channel with advice on, and made a pick every 30 seconds.

## A Sunday with the new pages (issue #2144, measured 2026-12-28)

The table below this one measures Lineup and This week only. Since then the League tab has
gained standings during games, all NFL games, all players, free players as rows, team
strength, weeks ahead and more. `python -m tests.load.run --sunday N --window 300
--stay 600 --visit` (in `backend/`) plays a visit: each person opens This week, then two
or three other pages picked by the weights written in `tests/load/sunday_live.py`, stays on
the last one and leaves; the games are on and a third of the leagues are ESPN. The
stand-in Sleeper fails the run if it is asked for something it has no answer for.

### What each route asks of Sleeper for one league

`python -m tests.load.sunday_routes` (a server just started for each line). "After This
week" is what the page adds for a person who has been there. Asked again at once, every
route costs nothing.

| Sleeper route | Asked alone | After This week | What it reads alone |
| --- | ---: | ---: | --- |
| draft report, week recap, trades and pickups | 40 | 33 | 16 weeks of matchups, 15 of transactions |
| playoff odds | 22 | 15 | 16 weeks of matchups |
| power rankings | 19 | 15 | 15 weeks of matchups |
| league history, rivalries | 18 | 14 | 14 weeks of matchups |
| strengths | 18 | 14 | 15 weeks of transactions |
| Lineup / This week (lineup, then pickups) | 9, 8 | 4, 3 | |
| compare lineups, all players, free players, weeks ahead | 8, 6, 5, 5 | 0 | |
| pictures, NFL games, league rules | 2, 1, 1 | 0 | |

An ESPN league's pages cost Sleeper nothing of its own, but for the week's stats and the
scores (at most 2 calls, one each for the whole server).

### A visit

Server: one CPU, 600 Sleeper calls a minute, half the people with phone alerts on, main of
28 December. **Before** is main; **after** is this change (below). Each cell is two runs a
row. Seconds are p50 / p95 of the pages that opened.

| People | | Pages refused | This week | Trades and pickups | Week recap | Standings | Sleeper calls a minute, average / busiest | Peak memory |
|---|---|---|---|---|---|---|---|---|
| 50 | before | 0, 0 | 0.24 / 0.42, 0.24 / 0.36 | 2.5 / 3.3, 2.4 / 2.8 | 2.5 / 2.9, 2.5 / 2.8 | 2.3 / 3.0, 2.3 / 3.0 | 127 / 387, 127 / 352 | 402, 343 MB |
| 50 | after | 0, 0 | 0.27 / 0.41, 0.26 / 0.42 | **1.1 / 1.5, 1.1 / 1.5** | **1.2 / 1.5, 1.1 / 1.6** | **0.96 / 1.5, 1.0 / 1.3** | 127 / 389, 127 / 390 | 324, 323 MB |
| 100 | before | 0, 0 | 0.25 / 1.4, 0.26 / 1.3 | 2.6 / 9.7, 2.5 / 12 | 2.7 / 8.6, 2.8 / 8.0 | 1.2 / 7.8, 1.2 / 7.0 | 238 / 660, 237 / 659 | 396, 390 MB |
| 100 | after | 0, 0 | 0.27 / 1.6, 0.27 / 1.7 | **1.1** / 9.7, **1.1** / 12 | **1.2** / 7.6, **1.2** / 8.3 | 0.89 / 5.7, 0.88 / 6.3 | 234 / 659, 234 / 657 | 386, 385 MB |
| 200 | before | 177 of 1,419, 173 of 1,405 | 3.0 / 17, 1.0 / 18 | 0.01 / 51, 0.05 / 57 | 2.6 / 55, 2.3 / 60 | 0.03 / 26, 0.06 / 29 | 366 / 660, 361 / 659 | 487, 490 MB |
| 200 | after | 164 of 1,420, 174 of 1,461 | 1.3 / 15, 1.3 / 17 | 0.01 / 51, 0.01 / 57 | 1.2 / 53, 8.0 / 59 | 0.05 / 43, 0.04 / 42 | 354 / 659, 366 / 658 | **532**, 489 MB |

The rows of one size were run side by side. A first pair of runs at 200 refused 180 of
1,362 and 168 of 1,405 before, at 532 and 530 MB.

The old measurement (Lineup and This week left open, `--live`, next section) at 200 on the
same main in the same sitting: 2 and 0 refused of 4,200, read again 0.15 / 4.0 s and
0.15 / 4.1 s, busiest minute 659 calls, 351 and 352 MB. So the server does what it did on
27 December; it is the season pages that ask for more.

**What gives out first: our Sleeper calls, on the season pages.** A league's first season
page needs 15 to 33 calls. At 200 people some 134 of them play on Sleeper and arrive within
5 minutes, which is more than 600 calls a minute hold. About one page in eight is then
refused (503) or still waiting after the 60 s the tool waits, before and after alike, This
week and open pages' reads among them. A league's weeks cannot be asked for in fewer calls,
so beyond 100 people at once the next step is a higher
`ONTHECLOCK_SLEEPER_CALLS_PER_MINUTE` (840 is the most, not measured) or keeping finished
weeks on disk between visits (not built). CPU is not the limit (under 0.1 of a core).

**Memory at 200 was at the edge of the 512 MB plan**: peaks of 467 to 532 MB over all
runs, before and after alike (fixed for #2332, below).

### Memory and refused pages at 200 people (issue #2332, measured 2026-12-28)

The same visit at 200. The load test's server now has the image's memory settings
(`MALLOC_*` in `backend/Dockerfile`); they make little difference here. Two runs a row.

| Server | Peak memory | Pages refused or still waiting after 60 s |
|---|---|---|
| without the image's memory settings | 539, 548 MB | 172 of 1,428, 178 of 1,422 |
| with them, 120 MB of ESPN leagues (before) | 532, 521 MB | 177 of 1,438, 186 of 1,422 |
| with them, **60 MB of ESPN leagues (now the default)** | **433, 421 MB** | 160 of 1,357, 173 of 1,423 |
| the same, and 840 Sleeper calls a minute (not the default) | 438, 476 MB | **56 of 1,511, 64 of 1,534** |

**Memory** was mostly ESPN leagues kept ready: some 2 MB an account, 67 of them here, under
the 120 MB they were allowed (which is about 250 MB of process). At 60 MB some 24 real
leagues stay ready; another comes back from its saved copy on its next page, about 0.7 s
once for a season page (see "ESPN leagues in memory" below). Holding fewer graded report
cards as well made no clear difference and was not done.

**Refused pages** are a shortage of Sleeper calls, and only more calls help.
`ONTHECLOCK_SLEEPER_CALLS_PER_MINUTE=840` (the most the server allows; 600 is the default;
Sleeper asks for under 1,000 from one address) cuts them from about 12% to 4%, on the same
plan. It is a setting on the server, not changed here. A larger paid plan would add memory
and CPU, neither of which is what refuses pages.

### Libraries the server no longer loads at start (measured 2026-12-28)

Later the same day main peaked at 511 MB in one run of this visit: more features, on top of libraries
every start loaded and almost nothing used. Claude's SDK (only the paid news checks and week
recaps call it) is now imported by the code that calls it, and so is `scipy.stats` (fitting
and back tests). The lineup's one use of `scipy.signal` is now the same sum in `scipy.fft`,
to the last bit. One run each, side by side, against main as of that evening:

| Server, 200 people | Memory just after startup | Peak memory | Pages refused |
|---|---|---|---|
| main of 28 December | 450 MB | 443 MB | 160 of 1,333 |
| with the libraries left out | 406 MB | **397 MB** | 164 of 1,374 |

"Just after startup" is a test client that runs the app's startup steps, so it is not on the
same footing as the peak, which is the load test's reading of a real server. Main's peak
moved from 511 MB to 443 MB between two sittings, so compare only within one row pair.

With the news checks or week recaps switched on, the SDK's memory (some 50 MB) is back.
`tests/unit/test_start_memory.py` fails if one of the three is loaded at start again.

### What the #2144 change fixes

1. **A season page read its weeks one after another**, about 2.5 s with nothing else to
   wait for. With nobody queued for Sleeper it now asks for six at a time (the same calls,
   the same answers: `tests/unit/test_sleeper_week_reads.py`). Trades and pickups, the week
   recap and standings open in about 1 s at 50 and 100 people. While calls are queued it
   asks one at a time as before, because each waiting call may only wait so long for its
   turn. Nothing changes at 200.
2. **Finished weeks were pushed out before they could be used again.** The season pages
   share the weeks that are over (`adapters/sleeper/weeks.py`), but held 300 of them, some
   ten leagues. They are now held as compressed JSON up to 8 MB. The gain in this test is
   small, as each person has a league of their own and visits once: about 4% fewer Sleeper
   calls at 200 (8% fewer for matchups). Peak memory did not clearly change.

At 200, standings' slowest answers were slower after the change (35 to 53 s against 26 to
29 s), with as many of them refused. Why is not known; at that load a season page does not
work well either way.

What this does not say: every account had a league of its own and came once; the weights of
the pages are a judgement; Yahoo, guillotine and dynasty leagues were left out; ESPN's own
projections and news couldn't be read with no internet. Machines differ by about a fifth
between sittings, so only bigger differences count.

## A live Sunday: pages that read every half minute (issue #1929, measured 2026-12-27)

Since 27 December an open Lineup or This week reads again every 30 s while its matchup is
live, not every 5 minutes, and each read may need the week's stats, the game clocks and,
for ESPN leagues, our own count. `python -m tests.load.run --sunday N --stay S --live`
(in `backend/`; `tests/load/sunday_live.py`) plays that: the early games began an hour
ago, a third of the accounts are in an ESPN league read 10 minutes ago, and the stand-in
Sleeper's stats (300 KB) and points change every 30 s. N people arrive within 5 minutes,
open Lineup and then This week, and keep the page open until 10 minutes after they came,
so all of them are open at once for about 5 minutes.

Server: main at `1461b260`, one CPU, 600 Sleeper calls a minute, half the people with
phone alerts on. Two runs a row, one after the other. **Before** is the server at
`157d66bc`, the last one before the live reads, read every 5 minutes, measured in the
same sitting. Seconds are p50 / p95.

| People | | Refused | Lineup | This week | Read again | Sleeper calls a minute, average / busiest | Peak memory | CPU (cores) |
|---|---|---|---|---|---|---|---|---|
| 50 | now | 0 | 0.18 / 0.34, 0.20 / 0.34 | 0.18 / 0.29, 0.20 / 0.27 | 0.15 / 0.27, 0.15 / 0.27 | 123 / 212 | 419, 337 MB | 0.05 |
| 100 | before | 0 | 0.18 / 0.49, 0.18 / 0.37 | 0.19 / 0.50, 0.17 / 0.41 | 0.14 / 0.31, 0.14 / 0.28 | 96 / 328 | 392, 354 MB | 0.04 |
| 100 | now | 0 | 0.17 / 0.44, 0.18 / 0.42 | 0.16 / 0.34, 0.18 / 0.49 | 0.14 / 0.27, 0.15 / 0.27 | 236 / 407 | 357, 354 MB | 0.10 |
| 200 | before | 0 | 0.19 / 0.81, 0.20 / 0.82 | 0.19 / 0.56, 0.18 / 0.53 | 0.14 / 0.31, 0.14 / 0.27 | 185 / 548 | 387, 350 MB | 0.07 |
| 200 | now | 0 | 0.19 / **1.4**, 0.19 / **1.4** | 0.20 / 1.2, 0.19 / 1.3 | 0.16 / **3.9**, 0.15 / **4.0** | 456 / **660** | 397, 396 MB | 0.19 |

The slowest single answer at 200 was 6 to 10 s (100 people: 1 s). No run had a path the
stand-in didn't know, and every ESPN lineup carried our count.

Read: **a page read again now costs its league 2 Sleeper calls (rosters and matchups),
so 4 a minute**; the week's stats and the scores are one call each for everybody, and an
ESPN page costs Sleeper nothing of its own. At 200 people, 134 of them on Sleeper, that
alone is about 540 of the 600 calls a minute, and reads wait for their turn. In each run
at 200 the week's stats once weren't read in time, so for a short while rows could be
without their stat line. CPU and memory are not the limit. `tests/load/test_sunday_live.py`
holds the calls of a read again.

What this does not say: every account had a league of its own (the worst case:
leaguemates share a read kept 20 s); the pages read the lineup again but not This week's
pickups; alerts had nothing to send mid-afternoon; Yahoo leagues were left out (they keep
the 5 minute pace); ESPN's own projections couldn't be read with no internet. **Not
measured:** more than one CPU, or a higher `ONTHECLOCK_SLEEPER_CALLS_PER_MINUTE` (840 is
the most), which is the first thing to try before more than 100 people are on at once.

## Shared past drafts on disk (measured 2026-12-25)

**Past drafts are stored compressed** (issue #1638). Filling the 20 MB total of a volume of
1 GB or less with made-up 12-team, 15-round ESPN drafts (player names, positions and teams,
40 scoring values), five seasons an account and every league different:

| | A season | Accounts that fit |
|---|---|---|
| Before | 59 KB | **68** |
| Now | 7.8 KB | **514** |

Seasons stored before the change stay as they are (read as before) and shrink when they are
imported again. A server gone back to an earlier version starts, lists and deletes the
compressed ones; its export leaves them out until it goes forward again. At the total, or
with too little free disk, sharing answers "This server has no room for more shared drafts
just now." or "This server has too little disk space to save drafts just now."

## 100, 300 and 1,000 people (measured 2026-12-25)

Local server and stand-ins only, as in the sections below, real 2025 models. (The pages
left open here read every 5 minutes, the pace then; the live pace is measured above.) Two things
changed first, both about what happens when there is more to do than the server can:

* **A Sunday.** A page shown costs about 3 Sleeper calls instead of nearly 5, alerts
  included (1,000 people over half an hour: 17,679 calls for 5,709 pages, before 20,276 for
  4,243) (a league that is playing is kept 10 minutes and comes with the league list; last
  week's moves are read only while they can still matter; the draft list only before a
  draft), and a page that was started is finished before another is started
  (`adapters/fair.py`), so calls are not spent on pages that are then refused.
  Rosters are still never older than 20 s.
* **A draft evening.** A free worker takes the team that picks soonest, not the oldest
  request, and a full queue puts off its least urgent one (`sessions/urgency.py`). The
  advice itself is the same.

### A Sunday before kickoff

One CPU, 600 Sleeper calls a minute, half the people with phone alerts on. "Half an hour":
people arrive over 30 minutes, stay 10 and the page reads again every 5.

| People | Arriving within | Pages refused, before / after | Lineup p50 / p90, before | after | Alert accounts reached, before / after | Peak memory after |
|---|---|---|---|---|---|---|
| 100 | 5 min | 0 / not run | 0.18 / 0.38 s | not run | 50 of 50 / not run | (439 MB before) |
| 300 | 5 min | 38% / **0** | 5.2 / 7.0 s | 0.6 / 2.6 s | 150 / 150 of 150 | 278 MB |
| 1,000 | half an hour | 25% / **4%** | 4.5 / 6.7 s | 0.6 / 5.0 s | 327 / **500** of 500 | 355 MB |
| 1,000 | 5 min | 95% / 52% (840 calls a minute: 26%) | 4.4 / 9.5 s | 8.1 / 8.8 s | 431 / **500** of 500 | 343 MB |

CPU was 0.02 to 0.15 of a core throughout: a bigger server does nothing for a Sunday.
The half hour again with `ONTHECLOCK_SLEEPER_CALLS_PER_MINUTE=840`: **none of 6,000 pages
refused**, Lineup 0.2 / 1.3 s, Waivers 0.1 / 1.2 s, all 500 alert accounts reached, 394 MB.

### An August evening

Half ESPN, half Sleeper fed by the extension, a pick every 45 s, drafts at different
stages, no limit on advised drafts. **On the clock**: seconds from the moment it is a
followed person's turn to his advice for that board (Sleeper row / ESPN row).

| Drafts | CPUs | On the clock p50 / p90 / max | Peak memory |
|---|---|---|---|
| 100, before | 1 | 2.1 / 43 / 178, 14.7 / 163 / 190 | 459 MB |
| 100 | 1 | 0.6 / 0.9 / 10.5, 0.8 / 1.4 / 1.5 | 426 MB |
| 200 | 1 | 0.8 / 2.2 / 6.8, 1.1 / 2.0 / 8.0 | 495 MB |
| 300 | 2 | 0.5 / 1.8 / 10.7, 0.6 / 1.1 / 1.9 | 847 MB |
| 400 (ESPN only) | 3 | 2.9 / 4.9 / 8.3 | 975 MB |
| 1,000, 300 places for advice | 3 | 29 / 78 / 94: **fails** | 1,156 MB |

Read: what gives way is advice for people who are **not** up (at 100 drafts on one CPU
half of them wait 27 s, at 200 nearly half the picks pass before it comes), and boards
stay fast. 1,000 drafts are too many for one server: the odds and the live channels share
one Python process (it used 1.3 of 3 CPUs, with one thread for the odds), and 500 fed
Sleeper drafts ask for more than the live share of the calls. That needs a second server.
1,000 *people* on an August evening are far fewer drafts at one moment. When a hundred or
more Sleeper drafts start within the same seconds, boards take a few tries to open.
**Not run:** a real evening's mix of clocks, auctions, 8 CPUs.

**Drafts nobody feeds** (Sleeper on a phone without the extension) are the first thing to
run out: **7 at once** (10 at 840 calls a minute), the next is told the server is busy.

### Size, settings and cost

Railway's prices on 2026-12-24 ([railway.com/pricing](https://railway.com/pricing.md)): Free $0 (1 CPU, 0.5 GB),
Hobby $5 a month with $5 of use in it, then about $10 a month per GB and $20 a month per
CPU **actually used**. The costs are worked out from the runs, not billed: memory all
month, CPU for 30 evenings of four hours in August.

| Users | Server | Settings beside `ONTHECLOCK_MAX_ACCOUNTS` | A month in season | August |
|---|---|---|---|---|
| 100 | 1 CPU, 1 GB | none | about $5 | about $8 |
| 300 | 2 CPUs, 1 GB | `ONTHECLOCK_ADVICE_WORKERS=2` | about $5 to $8 | about $15 |
| 1,000 | 3 CPUs, 2 GB | `ONTHECLOCK_ADVICE_WORKERS=3`, `ONTHECLOCK_PREDICTION_WORKERS=3`, `ONTHECLOCK_SLEEPER_CALLS_PER_MINUTE=840` | about $10 | about $20 |

840 is the most the server allows itself: Sleeper blocks an address above 1,000 a minute.

### The final answer on your own turn (25 December 2026)

The numbers above are the first answer. The final one is the whole-draft planner's
(`orderedBy: planner`). `python -m tests.load.run --snake 50 --espn 50 --every 45 --picks 5
--spread 60 --fed --cpus 0 --models DIR`, one CPU, real 2025 models, 46 own turns a run,
seconds from the pick before yours. Before and after ran side by side, each server on a
CPU of its own.

| | before (3 runs) | after (5 runs) |
|---|---|---|
| turns that got a final answer | 27, 31, 35 | 45, 46, 46, 46, 46 |
| of those, within 10 s | 15, 19, 27 | 40, 44, 45, 46, 46 |
| final answers turned away (queue full) | 32, 27, 22 | 2, 0, 0, 0, 0 |

The first two runs of each shared the machine with other work. The first answer is no
slower (middle 0.6 to 1.7 s after, 0.9 to 1.3 s before), and people far from their turn
wait long either way. What changed: while a plan is wanted, odds and advice for teams
more than one pick away wait (`sessions/urgency.py`), five plans may be running or
waiting instead of two, and the planner runs at the server's priority. The advice is the
same: 12 turns of one draft compared before and after, every name and number identical.

**Far-off teams.** At the same load (100 drafts, one CPU, five picks each) only 57 to 66 of
the 100 drafts got any pick odds while their team was more than one pick from its turn
(four runs): about a third or more got none. That is what one processor holds; count it in
when choosing how many people to let sign up.

## What is on the volume

The server's volume is 500 MB (issue #2170, 28 December 2026). `/healthz` showed 315 MB free on 25 December and 240 MB on
28 December. Under 200 MB the owner is told; at 100 MB saving stops.

`/healthz` (readers of the details) shows `diskUse`: MB on disk for each store that holds
something, its limit, `other` for what no store claims, and the volume's own `volumeUsedMb`
to compare the sum with (the file system's own records make up a little of the difference).
It is counted every 10 minutes in the background. The list is `disk_stores.py`; a new file
under `/data` needs an entry there.

| Under `/data` | In `diskUse` | Limit, MB | At the limit | Can it be made again? |
|---|---|---|---|---|
| `accounts.sqlite3` | accounts | 20 | the owner is told | a person's |
| `phone_alerts.sqlite3` | phoneAlerts | 20 | the owner is told | a person's |
| `espn_leagues.sqlite3` | leagueCopies | 20 | the owner is told | a person's |
| `imports.sqlite3` | sharedDrafts | 20 | the owner is told | a person's |
| `notes.sqlite3` | notes | 10 | the owner is told | a person's |
| `picks.sqlite3` | picks | 10 | the owner is told | a person's |
| `followed.sqlite3`, `champions.sqlite3`, `trade_offers.sqlite3`, `connector.sqlite3`, `yahoo.sqlite3` | followed, champions, tradeOffers, connector, yahoo | 5 each | the owner is told | a person's |
| `advice_record.sqlite3` | adviceRecord | 20 | the owner is told | a person's |
| `problems.sqlite3`, `usage.sqlite3` | problems, usage | 10 each | the owner is told | a person's |
| `shared_recaps.sqlite3` | sharedRecaps | 10 | the owner is told | a person's |
| `espn-numbers/` | espnNumbers | 20 | its oldest copies go | only copy |
| `captures/` | captures | 300 | saving stops | only copy |
| `own_week/wednesday-*`, `own_week/preseason-ranks-*` | datedFiles | 20 | the owner is told | only copy |
| `own_week/` (the rest) | weeklyFiles | 170 | the owner is told | public, fetched again |
| `kept/` | keptSleeper | 40 | the owner is told | public, fetched again |
| `earlier_assets/` | earlierScripts | 30 | the oldest go | made again |
| `bundle/` | models | 120 | the owner is told | made again (from the PC) |
| `rewind/` | rewind | 60 | the owner is told | only copy (the operator's packs) |
| `adp_history.json`, `dynasty_values.json` | adpHistory, dynastyValues | 10 each | the owner is told | only copy |
| `route_times.json` | routeTimes | 10 | the owner is told | only copy |
| salts and the exclusion list | secrets | 1 | the owner is told | only copy |
| `outside.json`, `watched.json`, `lost+found/` | serverNotes, filesystem | 1 each | the owner is told | made again |
| `*.damaged-*` | damaged | 10 | the owner is told | only copy |

The limits add up to about 900 MB, more than the volume: they are what each store may reach
on its own, not a plan for all at once. What the big ones are expected to hold together
this season is about 150 (weekly files) + 30 (earlier scripts) + captures + models.
"The owner is told" is a server alert when a store is 30% over its limit; nothing is
removed for it.

**Short of room.** With under 200 MB free the server removes what can be made again, until
there is that much: earlier scripts older than 2 days, then kept Sleeper projections of
older seasons. Never captures, ESPN's numbers, Wednesday's files or anything of a person's.
The alert names the three largest stores.

**Why it was filling.** Measured by building versions of the pages, not read from the
server: every version's scripts were kept (about 2.5 MB on disk each, up to 60 MB, about
72 MB on disk), and 14 versions sampled from 25 to 27 December already held 26 MB of
different files. The limit was then 24 MB of file lengths, expected to be about 30 MB on
disk. It was not: the pages became hundreds of small files, each taking whole disk blocks, and
`/healthz` showed 31.4 MB. The limit is now 28 MB counted on disk, the way `diskUse` counts.

**What else could go, if room is ever needed** (nothing does this on its own): the weekly
files, about 150 MB, which only the stand-in for Sleeper's weekly numbers reads
(`ONTHECLOCK_WEEKLY_SOURCE=sleeper` stops fetching them; then delete the folder's files
other than `wednesday-*` and
`preseason-ranks-*`). That gives up the stand-in.

## Busy times (issue #1108, measured 2026-12-24)

Local server only, never production, no real Sleeper or ESPN: the server as on Railway
(`tests.chaos.serve`), real 2025 models, the planner on, the stand-ins on this machine.
Raw JSON: `/mnt/project-files/capacity-1108/raw/` (project files; one file per run).
The machine has 4 cores, so the generator and the server share them: the server is
pinned with `taskset`, the generator takes the rest.

### A late-August evening: many snake drafts at once

Half ESPN, half Sleeper (`--fed`, the extension posts the picks), a pick every 45 s, 5
or 6 picks each (the first run per row has 6). **Advice p50 / p90 / max, seconds**, snake
rows (Sleeper) then ESPN rows; "never" is picks that got no advice in 60 s.

| Drafts | 1 CPU | 2 CPUs | 4 CPUs (shared with the generator) |
|---|---|---|---|
| 15 | 0.57 / 0.93 / 1.1 (ESPN 0.37 / 0.55 / 1.0), 0.48 cores | not run | not run |
| 30 | 0.96 / **6.1** / 46 (ESPN 0.78 / 2.4 / 10) | 0.35 / 0.84 / 1.4 (ESPN 0.27 / 0.38 / 0.76) | not run |
| 60 | 3.1 / **48** / 158 (ESPN 3.2 / 13 / 202) | 0.54 / 1.1 / 2.4 (ESPN 0.35 / 1.7 / 7.8) | 0.40 / 0.99 / 1.8 (ESPN 0.23 / 0.43 / 1.3) |
| 100 | 26 / **148** / 275, 16 picks never advised | 0.88 / **33** / 118 (ESPN 0.57 / 1.5 / 117) | 0.48 / **37** / 102 (ESPN 0.25 / 1.3 / 42) |

Read: **one CPU holds about 20 drafts** with advice in a second or so (15 measured
clean, 30 already has a slow tenth); **two CPUs hold about 60**; four CPUs also did 60
cleanly and fail at 100 (run on the same four cores as the generator, so that cell is
a floor). Server memory peaked at 409 to 475 MB on one CPU, 653 to 734 MB on two and
791 to 854 MB on four (each advice worker holds the season's rows, about 80 MB).
Sleeper calls were 1.3 to 1.4 per draft per minute in every run (fed drafts).
**Not run:** 8 CPUs (the machine has 4), 15 drafts on 2 and 4 CPUs, 30 on 4 CPUs.
Auctions were not re-run (nearly free in CPU, see above).

### A Sunday morning in season

`python -m tests.load.run --sunday N`: N accounts, each with a made-up 12-team Sleeper
league of its own whose first team starts its worst players (so Lineup has swaps to
show and the alert has something to say), open Lineup then Waivers at a random moment
within **5 minutes** (the issue asks for 10: five is the harsher case, and a run must
fit one foreground command), half with phone alerts on. The stand-in Sleeper answers in
about 60 ms (log-normal), counts every call, and the push service is a stand-in too.
One CPU, the server's real Sleeper budget (600 a minute, 30% for pages while drafts run).

| Accounts | Refused | Lineup p50 / p90 / max (s) | Waivers p50 / p90 / max (s) | Sleeper calls per account | Alerts: first / last sent (s after start), accounts reached |
|---|---|---|---|---|---|
| 25 | 0 | 0.20 / 0.34 / 2.1 | 0.27 / 0.36 / 0.8 | 20 (max 29) | 28 / 35, 12 of 12 |
| 50 | 0 | 0.24 / 2.7 / 3.6 | 0.28 / 1.8 / 3.9 | 20 (max 29) | 33 / 53, 25 of 25 |
| 100 | 2 of 200 page requests (1%) "Sleeper is unavailable" | 0.27 / **5.4** / 6.4 | 0.32 / **5.2** / 6.4 | 20 (max 31) | 61 / **343**, 50 of 50 |
| 200 | **82 of 334 (25%)** "Sleeper is unavailable" | 6.7 / 7.4 / 7.7 | 6.5 / 7.5 / 7.9 | 14 (fewer: refused ones read nothing) | 76 / 230, 87 of 100 |

Read: **up to 50 accounts in five minutes is clean; at 100 the slowest tenth waits
5 s and the last alert goes out about 5.5 minutes in (the second check), at 200 a
quarter of the pages are refused.** The server's CPU is not the limit (about 0.1 of a
core averaged over the run); the limit is our own Sleeper queue (a call that would wait
more than `sleeper_max_wait_seconds`, 5 s, for its turn fails), which is why it is
under 100; the fix (reading each league in the person's browser, as live drafts do) is
issue #1123, not part of this change. This stand-in league has no history, so a first
read here costs 20 calls, not the 35 to 110 of a real league with every tab opened;
the real number of accounts that fit is therefore lower than this table for people who
open more than Lineup and Waivers.
**Not run:** the 10-minute window, more than one CPU, real league histories, the
Wednesday forecast job and the other tabs.

### Sunday again, with shared reads (issue #1123, measured 2026-12-24)

The season pages and alerts now keep a few answers and share one call between requests
for the same thing (`adapters/sleeper/shared.py`: the week 60 s, a username's id 1 h,
league members 1 day, league, rosters, matchups, transactions and a user's league list
20 s; a person's Refresh skips them; `ONTHECLOCK_SLEEPER_SHARE_READS=false` is the "before"
switch). Calls for the pages also take turns between accounts (`adapters/fair.py`), and
the server's own calls (phone alerts) take every second turn and may wait 30 s; kept answers are dropped once past their time and held to 8 MB of JSON; an account that asks for 20 league numbers Sleeper doesn't know in 10 minutes is refused
more first reads of leagues for a while. Same run as above (5-minute window, one CPU,
600 calls a minute), raw JSON in `/mnt/project-files/capacity-1123/raw/`.

| Accounts | Refused | Lineup p50 / p90 / max (s) | Waivers p50 / p90 / max (s) | Sleeper calls per account | Alerts: first / last sent (s), accounts reached |
|---|---|---|---|---|---|
| 50 | 0 | 0.19 / 0.29 / 2.2 | 0.12 / 0.22 / 0.45 | 13.0 (max 19) | 29 / 33, 25 of 25 |
| 100 | 0 (was 1%) | 0.21 / **0.36** / 1.9 | 0.13 / 0.31 / 0.67 | 13.0 (max 19) | 36 / **47**, 50 of 50 (was 343 s) |
| 200 | 0 (was 25%) | 0.22 / 1.4 / 2.2 | 0.14 / 0.76 / 1.9 | 13.9 (max 21) | 60 / 115, 100 of 100 |
| 400 | **50 of 1,161 (4%)**, "Sleeper is unavailable" | 4.7 / 6.5 / 7.1 | 2.6 / 3.5 / 4.3 | 12.5 | 150 / 455, 200 of 200 |

These four rows were measured before alert work got its own turns (the stand-in accounts pause between pages, so the difference is not expected to show); they were not rerun. Calls by kind at 100 accounts, before (2,021 calls) and after (1,302): the week 497 to 6,
username lookups 495 to 50 (one per account that alerts), league members 198 to 100,
league 350 to 245, rosters 349 to 245, matchups 197 to 242, transactions 282 to 284,
user leagues 150 to 136 (matchups and transactions went up a little: more pages
finished, none refused). **Refusals now start between 200 and 400 accounts** in this
window. The issue's aim of 10 calls an account was not reached (13): the rest are
reads of the person's own league, each read once or twice, and Lineup and Waivers
are usually opened more than 20 s apart, so a longer keep would be the only way to
share them, and it would put an alert on an older roster. This stand-in league has no
history (see above), so the real number is lower for people who open more tabs.
**Not run:** the 10-minute window, more than one CPU, real histories.

### Refusing kindly: `ONTHECLOCK_MAX_ADVISED_DRAFTS`

A draft takes a **place** the first time someone following it asks for advice and keeps
it until the draft ends, through reloads, a second device or a restart (the places are
kept in `advice-places.json` beside the other kept files; one nobody asks for in two
hours lets go). An account has at most five places, and when all are taken someone with
fewer gets the least recently used one of the account with the most. A draft that finds
every place taken keeps its board and predictions and gets `{"type": "busy"}`: the panel says "Busy right now: the board works, advice is
waiting for a free place" and asks again every 30 s. Auctions need no place. Default
when the setting is not set: **100 per advice worker, at most 300** (half of what was measured
on 25 December, first section; it was 20 and 60 while everyone waited for everyone); `0` means no limit. A server with a few users never reaches
it, so it behaves exactly as before. With the defaults (15 followed drafts, `ONTHECLOCK_MAX_LIVE_DRAFTS`, against 100 places) the limit only bites once `ONTHECLOCK_MAX_LIVE_DRAFTS` is raised, and a place is also held by a draft whose advice then fails for another reason, until the draft ends or two hours pass.


The More list reads a league's season card once when a device has none of its standings,
luck or lineup regret for the week (issue #1963): on a Sleeper league about two Sleeper
calls a week played, held 10 minutes on the server. That is reasoning, not a measurement.

## The short answer

| What | Limit on the free plan (1 vCPU, 0.5 GB) | Why |
|---|---|---|
| Snake drafts drafting at once, Sleeper and ESPN together | **about 15** with advice in about 2 s (p90); 20 is too many | CPU: each pick costs about 2 CPU seconds (pick odds about 1.2 s, advice about 0.7 s) |
| Sleeper drafts drafting at once (snake or auction) | **Two limits, apart.** Drafts the server reads itself (nobody feeds them, or two people watch): **7** at once on the default budget, the 8th is told "already reading 7 drafts from the platform"; a draft that has not started takes no one of those places: it is read once a minute, and every 5 seconds from 5 minutes before its start time until an hour after it (about 14 calls a minute; when many are about to start, they share what the free places would cost and are read less often). Drafts an extension feeds: their own limit, `ONTHECLOCK_MAX_FED_DRAFTS` (default 100), because each costs the server about 1.4 calls a minute. When a limit is full, the account holding most of its places gives up its least recently used one that only it holds, for an account holding fewer (at least two, and more than the asker holds plus one: nobody is pushed out of their only draft; a draft in its draft goes last, after paused or ended ones). Drafts that have not started take no place, so a pile of them can start together and pass the limit: then the same give-way is tried, and if nothing can go every draft the server reads is read less often by the share it is over (picks, hint reads and the draft itself), which keeps the calls inside the live share — the Sleeper call limiter is the second guard, not the only one). Earlier text here said fed drafts had no limit of their own; they were counted in the 15 of `ONTHECLOCK_MAX_LIVE_DRAFTS`, which was wrong | Sleeper's call limit: 600 calls a minute, 70% for live drafts, 54 a minute per polled draft |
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
and a size (`ONTHECLOCK_ESPN_LEAGUES_MEMORY_MB`, default 60 since 28 December, #2332; 120 before). The size is worked out from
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
  goes in alone. The league list (`/espn/leagues`) looks at each league on the file in turn and lets it go at once,
  and remembers the few fields it shows, so it opens a saved league once. Of one account's asks,
  at most 20 wait for their turn (not the server's own reads); the next is told to try again (429).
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

## Weeks ahead (issue #1978, 2026-12-27)

Working out every week left (17 weeks, a 16-player roster) takes under 1 ms, on a thread in
the caller's turn; reading the league costs what `/free` costs.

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
* **Fallback.** A draft nobody feeds (an old extension, a feed that stopped, a draft
  page that can't read Sleeper) is read by the server as before, and only those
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

### The draft page without the extension (issue 1461)

The draft page on a phone now feeds the server too (`clients/src/dashboard/page-feed.ts`), so
such a draft no longer takes one of the 7 places. Nothing tells the page of a pick, so it
reads the picks every 2.5 s while the draft runs and the page is in sight (28 Sleeper calls a
minute from the person's own address, with the draft and its traded picks every 30 s), every
5 s while hidden and every 10 s before the start or in a pause. An auction reads the draft
with the picks, about 48 a minute. It posts to the server when the picks or the draft it read
are new, and at least every 10 s. After three tries on which Sleeper can't be read it stops,
and the server reads the draft itself; so it does while the phone sleeps.

Measured 2026-12-25 with 20 pages in one Chromium, one draft each, against a local server and
a stand-in Sleeper, one pick per draft every 15 s: none refused, **0.96 server calls to
Sleeper per draft per minute**, 27.7 calls a minute at most from a page, and a pick on the
board after 1.4 s (p50), 2.9 s (p95), 3.9 s at worst with all 20 pages sharing the machine.
Not measured: real Sleeper, a real phone.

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
