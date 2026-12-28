# Draft rewind

![The rewind on a phone (a made-up draft: 2026 players picked by noisy ADP)](images/rewind/rewind-phone.png)

Pick one of your past drafts, and see it replayed with OnTheClock's advice in your seat,
pick by pick, with both teams scored on how the season really went. Page: `/app/rewind/`.

It is the backtest (docs/BACKTEST.md) for one seat, built from the same code
(`backend/src/ontheclock/backtest/rewind.py` calls the backtest's own replay, drafter and
scoring), so its gain is the number `ontheclock backtest run` gives for that seat:
`tests/unit/test_rewind.py` holds the two equal on made-up boards for every seat and
every way of setting lineups, and `tests/unit/test_rewind_api.py` does the same for a
draft read through the API. On real 2025 drafts the two agree to the cent (December 2026).

## What it shows

- **Per pick:** who you took, who the advice took in the replay, and the advice's
  "draft-day edge": how much higher it scored its player than yours at that pick
  (`Option.behind_best`: what he adds to the team plus what the team's following picks
  were expected to add, as it saw things then; blank when your player was not among the
  options it scored that far). Each player's season points are shown too, labelled as hindsight.
- **The season, three ways:** lineups set by preseason projection with waiver fill-ins
  (`wire`, the headline, as in the backtests), by projection alone, and best ball
  (hindsight). A gain only best ball shows is not one to trust, and the page lets the
  reader see that.
- **Head to head:** weekly wins against every other team, playoffs and title, over random
  schedules against the league's real other teams (docs/BACKTEST.md, step 6).

## Keeping it fair

The backtest's rules, unchanged:

| Rule                                            | How                                                                                                                                                                                                                                                                                                                       |
| ----------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Projections from before the draft               | Only 2025 and 2026 (`CLEAN_SEASONS`): older Sleeper payloads were revised during their season. And only drafts held from the week the payload's ADP dates it to (2025-W34, 2026-W34) up to the first games (W37): an earlier draft would get projections that know news from after it. Refused drafts say why.            |
| Projections checked when loaded                 | The server reads Sleeper's season projections once and keeps that copy for good; on every load they must pass `adp-check`'s leak test against the season's stats (projections may not rank the season clearly better than their own ADP in two positions; a payload without ADP or PPR points to compare is refused too). |
| ADP from before the draft                       | `AdpBook.table_for`: the corpus drafts of earlier weeks only. The server gets them in the season's pack (below).                                                                                                                                                                                                          |
| Pick odds from a model that never saw the draft | Only a model whose report holds the season out (`predict train --test-season`). Otherwise the advice runs without odds and the page says why.                                                                                                                                                                             |
| Everyone else as they really drafted            | Other teams take their real picks (a stand-in by ADP when the advice already took their player); your real players leave the board at your real pick.                                                                                                                                                                     |
| Placed against the real league                  | Places and odds are against the league's real other teams.                                                                                                                                                                                                                                                                |

## On the server

- `GET /api/v1/rewind`: the seasons whose draft-position pack is on the server, oldest
  first; `[]` when none are. The season's projections and stats are read by its first
  rewind.
  With none, the page says "No past season is ready to replay yet", asks for nothing,
  and the How it did pages leave "Your past draft" out of their row of links. A slow or
  failed answer keeps the link.
- `GET /api/v1/rewind/sleeper/drafts?user=NAME`: your finished Sleeper drafts of 2025
  and 2026, with why any can't be rewound.
- `GET /api/v1/rewind/sleeper/{draftId}?user=NAME` (or `&seat=N`): the rewind. Read
  with the same key as the rest of the API.
- ESPN leagues have their own addresses (see "ESPN leagues" below).

The replay runs in **one worker process** at low priority, one rewind at a time, under a
40 s limit (60 s for the first rewind of a season, which reads the season's files into
the worker); past it the worker is ended and the request answers 504. Measured on one
core: under 1 s without pick odds, 9 to 13 s with them for a 12-team, 15-round seat. Up
to 4 more may wait; past that, 429. **No rewind starts while a live draft is under way**
on the server (429, "try again later"): a pick must never wait for a rewind. A rewind
already running when a draft starts still finishes (up to about 13 s, at low priority).

**Memory.** The worker keeps the last season it read, and only that one. It ends after 60 s
without a rewind, and within 5 s of a live draft starting (once a rewind already running
has finished), so a draft doesn't share the server's memory with it. It isn't started with less than 300 MB available (the machine's
free memory or the container's room under its limit, the smaller): the rewind answers
503, "short of memory, try again later". With the server at up to 225 MB
([CAPACITY.md](CAPACITY.md)), a rewind brings the total to about 500 MB. **On the 512 MB
plan, keep `ONTHECLOCK_ADVICE_WORKERS` at 1** (two advice workers measured +160 MB, PR 280).
The worker's resident memory, measured on real 2025 and 2026 data (12-16):

| After                        | Worker RSS |
| ---------------------------- | ---------- |
| a 2025 rewind (no odds)      | 246 MB     |
| then a 2026 rewind with odds | 271 MB     |
| then a 2025 rewind again     | 259 MB     |

Before the slimming below, the same sequence reached 697 MB. A week's stats keep only the
rows that score, and only the id and stats of each row. Of the pack's ADP tables, the
worker holds only those a draft of the rewind window can be given (80 MB down to 16 MB
for 2025). When it switches season, the worker gives back the old season's memory.

Answers are kept in memory (64 in all) per account until the season's files change, are
listed on the account page and are dropped when the account is deleted. Nothing about the
person is written to disk: the season files hold only Sleeper's public stats.

Settings: `ONTHECLOCK_REWIND_DIR` (the image sets `/data/rewind` on the volume). A season
folder holds `projections.json` (saved once, never replaced), `stats.json` and
`weekly/<season>-wNN.json` (read again daily while the season is played, then once more
when it is over, which `final.json` marks), and `pack/`.

## Setting a season up

The pack holds what only the crawl corpus knows: the season's ADP tables week by week and,
optionally, a pick model that held the season out. Build it on the PC and upload it once
per season (with the models token, like a models push):

```
ontheclock backtest rewind-pack --corpus data/sleeper --season 2025 \
    --models data/models-train2024 --out data/rewind-pack-2025
ontheclock admin models rewind data/rewind-pack-2025 --season 2025
```

`rewind-pack` refuses a model whose training saw the season. For 2026,
`models-train2025` (held out 2026) is the one; for 2025, `models-train2024`.

## The best team you could have drafted (#2149)

`/app/hindsight/` asks `GET /api/v1/rewind/sleeper/{draftId}/hindsight?user=`
(`rewind/hindsight.py`): at each of the person's picks, the players still there then, and
the team with the most points with the best lineup each week. Everyone else drafts as in a
rewind. Kept players keep their pick, traded picks are whoever made them, auctions have no
answer, and the season being played waits for week 17. The search goes pick by pick and
then swaps one and two players: close to the best, not proved to be it. It runs in the
rewind's worker with its limits; 14 teams and 16 rounds take a few seconds.

## ESPN leagues (#2263)

`GET /api/v1/rewind/espn/drafts` lists the drafts of the caller's kept ESPN leagues;
`/espn/{league}/{season}` and `.../hindsight` answer as the Sleeper routes do, with
`notes` for the page. Nothing new is read at ESPN: the draft is in the history read
(kept a week, months once the season is over) and the scoring in the waivers read (kept
a week), so without either the answer is "Open your league on ESPN once".

- ESPN sends no draft date: the draft is taken as held the week before the season's first
  game (`rewind/espn.py`, `ASSUMED_WEEK`).
- ESPN sends no draft type: snake or straight is read from the order of the picks; a
  traded pick moves nobody.
- Players are matched to Sleeper's list. One that can't be matched is on the board with no
  points; more than two in the first ten rounds and the draft is refused.
- Pick odds were learned from Sleeper drafts, and the page says so.

## What it doesn't do (yet)

- Auctions.
- Habits across seasons ("you took a TE early three years running").
- Keepers, dynasty and traded picks are refused, as in the backtests.
