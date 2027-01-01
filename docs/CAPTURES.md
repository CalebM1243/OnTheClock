# In-season captures

## Why

A waiver helper can only be backtested fairly on what was known at the time: the
projections, injury news and roster status as they stood on a Tuesday night, not as
they read in December. Sleeper keeps no old copies of any of these (its weekly and
season projections are rewritten as the season goes, and each projection row carries
the player's injury status as of the moment it is read). So the only way to have
them is to save them while the season is played. The waiver helper plan (Dec 2026,
phase 0) asks for this from the 2027 season on; it runs from the moment it is
deployed, so it also keeps the end of the 2026 season.

## Where it runs

On the live server, by itself. The server is always on (the PC is not), and every
automatic deploy restarts it, so nothing needs registering and no one has to do
anything. Captures go to `/data/captures` on the server's volume (the image's
entrypoint sets `ONTHECLOCK_CAPTURES_DIR`; without a writable volume nothing is
captured). `ontheclock sleeper captures --out data/captures` does the same once, by
hand, anywhere (for a test, or as a stand-in if the server is down).

Once an hour the server reads Sleeper's NFL calendar (`/state/nfl`) and fetches
whatever is due:

| What | Sleeper endpoint | How often | Kept |
| --- | --- | --- | --- |
| NFL calendar | `/v1/state/nfl` (published) | read hourly, kept every 6 h or when it changes | as sent |
| This week's projections | `api.sleeper.app/projections/nfl/<season>/<week>` (unpublished) | every 8 h | rows with projected points, as sent (each with the player's injury status then) |
| Next week's projections | same, week + 1 | daily | same |
| Later weeks' projections | same, week + 2 to 18 (in preseason, 2 to 18) | every 47 h and on Wednesdays, at most 6 weeks a run | same |
| Season projections | `api.sleeper.com/projections/nfl/<season>` (unpublished) | daily | rows with projected points |
| Player status | `/v1/players/nfl` (published; Sleeper asks for at most once a day) | daily | fantasy players on a team: roster, injury, practice and depth-chart fields |
| Trending adds and drops | `/v1/players/nfl/trending/add` and `/drop`, last 24 h, top 100 (published) | every 8 h | as sent |
| Player lines | `api.sleeper.com/lines/available` (unpublished) | regular season: every 4 h; hourly 9 AM to 9 PM Eastern on days with a kickoff | NFL lines: player id, game id, what is bet on, line type, game and line status, `updated_at`, each side's value and payout |

Player lines are the over/under prices Sleeper shows on single players (yards, catches,
touchdowns). Prices like these from sportsbooks improved lineups over Sleeper's number
alone; Sleeper's own are saved to check they do as well, since nobody can fetch old ones.
Nothing shows or uses them yet. The days come from nflverse's schedule, with Sleeper's
kickoff times ([WAIVERS.md](WAIVERS.md), "Moved games"; Thursday, Sunday and Monday if it
can't be read). From 75% of the store's limit they are read every 4 hours
only, and from 90% not at all, so they can't turn the health check `full` by themselves.
A failed or changed answer is logged (see the admin route) and never affects the other
captures or the health check.

Sleeper projects every week left in the season, not just the next two, and rewrites
those numbers until kickoff (byes, opponents, expected returns, one-week fill-ins). Each
later week is read every 47 hours, the one with the oldest copy first, at most 6 a run
and after everything else. Every later week is also read again from Wednesday 00:00 UTC
(Tuesday evening in the US), so with hourly runs all of them are saved within about three
hours, before the Wednesday morning waiver claims. This week's (at most 8 hours old then)
and next week's (at most a day) are covered by their own rows above. Once the store is 75% full, each later week is kept only
once per NFL week (the run's log says so). Copies taken further ahead than next week
don't count as having saved a week for the health check.

In preseason (`pre`) weeks 1 to 18 are taken; after the regular season
(`post`, `off`) only the calendar is read.

From 1 April to 31 July, when most dynasty drafts are held, only the coming season's
projections are read, at most once a week, whatever Sleeper's calendar says. That copy
also keeps players who have a place on a dynasty list but no projected points yet.
Outside that and 1 August to 15 February nothing is fetched at all. Calls wait their turn behind live drafts (the server's slowest Sleeper
queue), and a run waits while a draft is under way (at most 4 hours), so captures never
slow a draft down.

A product that shows trending data must credit Sleeper (its API terms). These
captures are for backtests, not shown to anyone.

## ESPN's weekly numbers

In an ESPN league the waiver and trade pages value later weeks from ESPN's own average
per game, which ESPN rewrites every week and keeps no old copy of. So that a season can
be measured (ESPN's number, this season's games, or a mix?), the server keeps one copy
per account, league and NFL week of what the extension sends with a League page read
(issue #602). Nothing extra is asked of ESPN, nothing is shown to anyone and no advice
changes.

* `/data/espn-numbers/<account number>/<season>/<league tag>/w05.json.gz`, beside the
  accounts file, for signed-in accounts only. New copies are written while captures are
  on; listing and deleting work either way.
* Per player: ESPN id, position, injury status, this week's projection, season total
  left, average per game. With them the season, week, time read, the week's first
  kickoff, the league's `scoringType` and scoring rules (`scoringItems`, from the league
  page the extension already reads; null from an extension built before). No team,
  roster, owner, league name or league id, and no player names. The league tag is a hash
  of the id with a random secret in the same folder, so whoever holds the whole volume
  could confirm a guessed id.
* The last read before the week's first kickoff wins (nflverse's schedule). If the
  schedule can't be read, the first copy is kept, with `firstKickoff` null: check
  `takenAt` against the schedule before using it.
* At most 5 MB an account and 20 MB in all (`ONTHECLOCK_ESPN_NUMBERS_TOTAL_MB`; when the total is full the account holding the most gives up its oldest file that has a newer one of the same league, and an account is never emptied by others' reads; the operator's own files never give way, and if nothing of others' can go the new file is not written, with nothing deleted for it). While `ONTHECLOCK_SIGNUP=open`, new copies are kept for the operator's account only (one copy of a league is all the later check needs), and nothing is written below the captures' free-disk floor. A
  failed write never fails the League page. Deleted with the account.
* `GET /api/v1/admin/espn-numbers` lists the files with their SHA-256, and
  `.../file?path=<file>` downloads one (admin or models token). There is no hash chain:
  files are replaced within a week and deleted with accounts.

## ESPN's draft day numbers

ESPN overwrites its draft list, average draft positions, average auction prices and
whole-season projections after draft day, and for past seasons keeps them in some years
only (issue #761). So when an ESPN draft room opens, the server keeps a dated copy of
what the extension read, to settle two 2027 questions: how far pick odds in an ESPN
room should follow ESPN's own order, and whether averaging Sleeper's and ESPN's
projections drafts better. Nothing is asked of ESPN beyond the rankings read the
extension already makes (its filter now also asks for the season projection); the
numbers are never shown and no advice, odds or page changes.

* `/data/espn-numbers/<account number>/<season>/draft-lists/2027-08-27.json.gz`, in the
  weekly copies' store (same limits, listing, download and deletion with the account),
  for signed-in accounts only. One file per account, season and UTC day: the last read
  of the day wins. Saved after the draft's response, so a failed or slow save never
  touches the draft.
* Written only before the season's first kickoff (nflverse's week 1; if the schedule
  can't be read the file is kept with `firstKickoff` null: check `takenAt`), and only
  when at least 200 players have a rank. At most 40 files an account.
* Per player (best 700 by rank): ESPN id, position, ranks by kind, auction values by
  kind, average draft position, average auction price and the season projection (total
  and stat line). **No league, team, owner or player name.** An average draft position of
  170.0 for everyone is ESPN's "no data" and is stored as null; an extension built
  before sends ranks only and the rest is null.

## Proof of when

`manifest.jsonl` has one line per capture that reached Sleeper:

* `takenAt`: when the answer arrived (UTC, the server's clock);
* `sha256` of the payload, `file`, `rows`;
* `latestUpdate`: the newest time stamp Sleeper itself put in the payload (a payload
  can't hold news from after its capture);
* `prev`: the SHA-256 of the line before it.

The lines form a hash chain: changing, dropping, backdating or slipping in a line
afterwards breaks it, and `ontheclock sleeper captures --list` (or the admin route
below) says where. The chain alone can't show that the whole record was not rebuilt
from line 1, so its head (the hash of the last line) is published too: `/healthz`
shows it as `capturesHead`, and the daily health workflow writes it into its log on
GitHub, which the server can't change. A rebuilt record would end in a head that
doesn't match the logged ones. Within those limits the record is our own evidence for
our own backtests, not proof to a third party (the server's clock is trusted). A backtest reads captures only through `CaptureStore.as_of(kind,
key, when)`, which never returns one taken after `when`. A payload identical to the
last one saved under the same key is not written again: its line says `unchanged` and
names the earlier file, so the record still shows Sleeper had not moved.

## Storage

About 60-80 KB gzipped per weekly projections file, 90 KB per season projections file
and per player list, a few KB for the rest (measured on 2026). A whole season, if every
read differed from the one before (the worst case; a test simulates it): about 145 MB
from 1 August to 15 February, of which later weeks are about 65 MB. Player lines add
about 18 KB a copy (1,000 lines, December 2026) and about 20 MB a season, about
170 MB in all. Older seasons stay
until removed, so before a second full season, copy them off or raise the limit. The store refuses to save past
`ONTHECLOCK_CAPTURES_MAX_MB` (300) or when the disk has less than
`ONTHECLOCK_CAPTURES_MIN_FREE_MB` (100) left, so it can never fill the volume the
accounts and models live on. The files are Sleeper's (from its stats supplier): they
stay on the volume or in the git-ignored `data/` folder and are never committed.

## Guards

* Each fetch has a 2-minute limit and each run 15 minutes; the client retries a failed
  call twice with backoff; one fetch failing does not stop the others.
* A failed fetch writes nothing, so the next hourly run tries again.
* Every payload is checked before it is kept: shape, a sane size (at least 100
  projected rows for a week, 500 fantasy players), and the season and week it says it
  is for.
* A lock file stops two runs at once; files are written under a temporary name,
  flushed and renamed; a manifest line cut off by a crash is ignored and cut.
* A bug in a run is logged and the loop carries on.

## Health and the alert

`/healthz` reports `captures` (`off`, `ok`, `late`, `full`, or `disabled` when the
server keeps none), `capturesNote` (why, never an error's text: details are in the
server log and on the admin route) and `capturesHead` (the chain head) and
`capturesLinesAt` (the last read of player lines that worked, whether or not they had
changed; the workflow logs it) and `capturesRankersAt` (the same for ESPN's analysts' ranks, below). It is `late` when, in season, Sleeper's
calendar hasn't been read for 36 hours, this week's projections are more than 30 hours
old, player status more than 50 hours old, or any regular-season week since captures
began has no projections at all ("missed week 5"). It is `full` at 95% of the size
limit. From April to July it is `late` when the coming season's projections have not
been saved for 9 days (counted from 1 April), and `ok` otherwise. From 1 August
until the calendar says `regular` for this year it is `late` when this year's season
projections are more than 50 hours old (on 1 to 3 August the weekly spring copy, 9
days, still counts), when the calendar has not been read in 36 hours (after 3 August),
and, once the calendar has said `pre` or `regular` for this year, when player status is
more than 50 hours old. It is also `full` when the disk has less than 1.2 times the
free-space floor left (120 MB), since the floor can stop saving before the size limit does.

**August.** From 1 August to 7 September, while Sleeper's calendar has not yet
turned to this year's `pre` or `regular` (or can't be read), this calendar year's season
projections are saved daily, whatever the calendar says, as in spring. The 2027 tests
stand on these copies. The default limit is 300 MB (the volume is 500 MB): a second
season's files count too, and at 200 MB the store would thin its player lines from
mid-November 2027.

**ESPN's analysts' own ranks** (`espn-rankers`, issue #877). ESPN's open
default-league address (`.../leaguedefaults/3?view=kona_player_info&scoringPeriodId=0`, no
login) holds, on each player, `player.rankings["0"]`: the pre-season places of eight named
analysts (`rankSourceId` 3 Karabell, 5 Cockcroft, 6 Yates, 7 Clay, 9 Bowen, 10 Dopp,
11 Moody, 12 Loza) within position. **Id 0 is ESPN's own average and has `rank` 0: it is
kept as sent and 0 is never a place.** Unknown ids are kept too. ESPN wipes the lists when
the next season starts, so they are saved once a day (23 hours apart) from 1 August to the
first kickoff of the season (10 September if the schedule can't be read), whatever Sleeper's
calendar says. Per player only the ESPN id, position id and each entry's `rankType`,
`slotId`, `rankSourceId`, `rank` and `averageRank` are kept, nothing else (no names, no
other week). Places are within position: group by (`rankType`, `slotId`), never across.
An answer is kept only if at least 3 analysts (not id 0) each rank 150 or more players in
`PPR`, and it is read with a 40 MB limit (December's answer was 27 MB). A failure is logged
and never makes the health `late` or touches another kind; `capturesRankersAt` on
`/healthz` shows the last good read. The lists are for private measurement and are never
committed or shown.

**Fantasy Football Calculator's draft prices** (`ffc-adp`, issue #955). It keeps one window of
a few days for each year, so the prices of the weeks before a season are gone unless saved
then. From 1 July to 15 September the server reads its four formats (`ppr`, `halfppr`,
`standard`, `2qb`; 12 teams) once a day and keeps each answer whole under
`ffc-adp/<year>/<format>`, with the days it covers in the manifest line. A test uses the last
copy whose window ends before the season's first game. Until 1 August the site may not serve
the season yet; from then that is a failed read. A read that kept nothing waits 6 hours.
`capturesPricesAt` on `/healthz` shows the last good read, and the alert is in
[MONITORING.md](MONITORING.md). The prices are
[Fantasy Football Calculator](https://fantasyfootballcalculator.com)'s, free to use with a
mention.

`.github/workflows/captures-health.yml` checks it every morning from April to January and fails on `late`, `full`, or no answer. A failed scheduled run emails the
repository's owner.

### When the alert fires

1. Look at the run's error line: it says what is late.
2. `GET /api/v1/admin/captures` (admin or models token) shows the last run's
   outcome per item, with Sleeper's error if a fetch failed.
3. Sleeper down or changed: the hourly runs catch up by themselves once it answers. A
   changed payload shape needs a code fix; until then, `ontheclock sleeper captures
   --out data/captures --any-date` on the PC keeps the raw days that would be lost
   (it checks the same way, so a shape change fails there too; save the raw JSON with
   `ontheclock sleeper projections --save` meanwhile).
4. `full`: raise `ONTHECLOCK_CAPTURES_MAX_MB` (the volume is 500 MB) or copy the files
   off and remove old seasons.

## Getting the files

`GET /api/v1/admin/captures?since=N` lists the manifest (2,000 lines a page) with the
health and whether the chain is whole; `GET /api/v1/admin/captures/file?path=<file>`
downloads one file as stored. Both need the admin token or the models token (the PC
has the latter), and only read.

To copy them to a computer, with `ONTHECLOCK_MODELS_TOKEN` (or the admin token) set:

```
ontheclock admin captures pull --out data/server-captures --server https://<the server>
```

It fetches only what is new, and the folder opens directly as a `CaptureStore` (`as_of`,
`load`, `verify`), with the server's manifest and head. Before keeping anything it checks
that the new lines continue the chain already held; a record that was rebuilt or cut on
the server is refused and the copy left alone. Each file is checked against its hash and
a line is added only once its file is in place, so a stopped run goes on where it was.
Exit 3 means the server's rate limit kept refusing (run it again later), 1 any other
stop. Don't point `--out` at a folder `sleeper captures` writes: that is its own record,
with its own chain.

On the PC, `deploy\setup-pc.ps1 -Action Register` (or `deploy\captures-task.ps1 -Action
Register` after the model promote task has made the token) does this every day into
`data\server-captures`; output goes to `task.log` there.

### After the server lost its disk (#1023)

A server that starts again on an empty disk starts a new record. The pull refuses it, as
it must (a record that was cut or rebuilt is what the check exists to catch): exit 1, with
the old copy left byte for byte as it was. Since #1023 the refusal no longer ends the run:
the ESPN numbers and the Wednesday files are still copied, but the server is not told
"copied" (so the 14-day alarm keeps counting).

**Better: put the old copy back.** Follow [Server back with an empty
disk](DEPLOY.md#server-back-with-an-empty-disk), which has the whole order. The old files
replace the new server's own, so it does not matter that the new server has recorded
something by now (what it recorded is lost). The chain then goes on where it stopped and
the next pull sees a record that continues the held one (tried on one machine 24 December
2026: it worked). If the old files can't be put back, use the option below.

**Otherwise, `--new-record`, by hand, only if the server is known to have lost its disk:**

```
ontheclock admin captures pull --out data/server-captures --server https://<the server> --new-record
```

(on the PC: `.\deploy\captures-task.ps1 -Action RunNow -NewRecord`). It moves nothing of the
server and deletes nothing of the old record: the held manifest and capture files are
copied into `before-<date>/` inside the `--out` folder (a second closing on the same day
gets `-2`), checked there with the same chain check (`CaptureStore("before-<date>").verify()`
passes), and only then removed from the folder's root; the new record is copied beside
them. The ESPN numbers and Wednesday files are untouched. The daily task never passes the
option, and neither does anything else: a stop at any step leaves the old copy whole in
the root or a complete one in `before-<date>/`, and the next run (with or without the
option) finishes the cleanup. If the server's record does continue the held one, the
option changes nothing.

### The other two files that exist nowhere else (#862)

The same command, after the captures, also copies two stores into `espn-numbers/` and
`wednesday/` of the `--out` folder: the weekly copies of ESPN's numbers and the dated ESPN
draft lists (`/data/espn-numbers`, `GET /api/v1/admin/espn-numbers`, with `/file?path=`),
and the Wednesday forecast's dated files `wednesday-lines-<season>.json`,
`wednesday-ranks-<season>.json` and `wednesday-hurt-<season>.json` (`/data/own_week`,
`GET /api/v1/admin/wednesday`, `/file?path=`; their sources overwrite them, so the volume
holds the only record). No other file of those folders is ever listed or sent. The saved
ESPN data and the expert ranks are for the owner only: `data\` is not in the repository,
and the routes need the admin or models token.

* Only files whose SHA-256 differs are fetched. A changed file replaces the copy and the
  previous one stays once, as `<name>.prev`. A damaged download (size or hash differs from
  the list) is refused and the pull stops with exit 1. If a new file has lost entries (it
  lacks a week or a kind the held one has, or is under half its size: the server's file
  started again after damage), the fuller held file is also kept as `<name>.kept-<hash>`,
  which no later run replaces, and the pull says so.
* A store that answers 503 (not kept) while copies of it are held here is a failure, not a
  finished copy: the pull exits 1 and does not tell the server, so the alarm still counts.
* A file gone on the server stays on the PC. The exception is an account that was deleted:
  the list names the accounts that exist, and a folder under `espn-numbers/` of an account
  not in it is removed. Nothing is removed when the server names none of the accounts held
  here (a rebuilt accounts file): the copies are then what is left.
* An older server without the routes is skipped with one line; the exit code stays 0.
* **To put the files back** after losing the volume: follow [Server back with an empty
  disk](DEPLOY.md#server-back-with-an-empty-disk) (`espn-numbers\` goes to
  `/data/espn-numbers`, the files of `wednesday\` to `/data/own_week`; a store opened on
  the copy reads the same files, and `test_store_copies.py` checks it).

At the end of a complete pull the command posts `POST /api/v1/admin/captures/copied` (the
admin or models token, no body). The server keeps only that time, in `captures-copied.json`
beside the captures folder, with when it first looked, and shows them on `/healthz` as
`capturesCopiedAt` and `capturesWatchedSince`. The PC task that already runs the pull
daily (`deploy\captures-task.ps1`) needs no change (it is registered already).

**The alarm.** `captures-health.yml` fails from August to January when `capturesCopiedAt`
is more than 14 days old, or when it is empty 14 days after the server first looked. The
message says: "Turn on the PC for an hour, or run `deploy\captures-task.ps1 -Action
RunNow`." (GitHub emails the owner of a failed scheduled run.) The check's shell is tested
on made-up answers in `deploy/tests/test_captures_copy_check.py`.

## Are past weekly projections safe to backtest on?

Once a week's games are over (a day after the last), compare the captures taken before
kickoff with what Sleeper answers for that week now:

```
ontheclock sleeper leak-check --captures data/server-captures --season 2026 --week 15
```

A player's "before" is the newest capture from before 13:00 UTC on their game day (the
earlier of the day captured and the day Sleeper names now); a player missing from it had
no projection. `--week` repeats. The verdict is:

* `time-safe`: at least 99% of the players who played have the same projected stats
  (draft positions aside), and those who did not play were not rewritten;
* `time-safe for players who played only`: the players who did not play moved clearly
  more than projections ordinarily do (by 5 points of share, at least 5 players), so a
  past week fetched now may tell who sat. A backtest must then leave out, or handle,
  players it has no pre-game capture for;
* `not time-safe`: under 99%;
* `cannot tell`: under 100 players who played.

It covers projected stats only: each row's injury status is the one at the time of
reading, so a backtest must not use it. Unchanged two days after the games does not show
that a season read a year later is unchanged: run it on the same week again some weeks
later before trusting old weeks. The PC job queue runs it as `sleeper leak-check`, with
paths inside `data`.

## A Sunday of live scores (issue #2171)

So a change to the live pages can be tried on real games after the season. On the days in
`ONTHECLOCK_LIVE_DAY_DATES` (default `2027-01-03,2027-01-10`, Eastern), from 15 minutes
before the first kickoff until the last game is over (at most 6 hours after the last
kickoff), the server reads Sleeper's scores and the week's stats every 6 minutes. Public
NFL numbers only: no league, roster or matchup.

* One file a day, `/data/captures/live-day/2027-01-03.jsonl.gz`: a gzipped JSON line per
  read with the scores answer and the stat rows that changed (all of them on the first line
  after a start, which also says `gap` if the day had already begun). It is not in the
  manifest, so an older `captures pull` still works; a current one copies it to `live-day/`.
* A day stops at 15 MB, doesn't start with under 180 MB free and never writes under the
  captures' floor. The owner's alert says there is no room from the day before, while there
  is time to make some. It runs on its own loop, so it can't make another capture late.
* From the day's midnight (Eastern), before kickoff too, three looks in a row that keep nothing (a failed or changed
  answer, no games listed, no room), or a file at its size, set `liveDayFailing` on
  `/healthz`. The health check opens an alert and tells the owner at once.
* Routes, admin or models token: `GET /api/v1/admin/live-day` and `.../file?path=NAME`.
* `/healthz` shows `liveDay`: the next day to be kept, what the last look did (`waiting`,
  `kept`, `last`, `no room`, `no games` or `failed`), and how many reads the day's file
  holds with the time of the last one. No key is needed, so it can be watched on the day.
* To replay: `tests/live_day.py` (`Replay`). The full file is Sleeper's data and stays out
  of the repository; `OTC_LIVE_DAY=<folder> uv run pytest tests/unit/test_live_day.py -s`
  checks that no game went from over back to on and prints each total that went down.
* After the day, pull the captures and write the file's size into issue #2171.

## Saving finished weeks: results and projections

```
ontheclock sleeper weekly --kind stats --season 2026 --week 14 --week 15 --out data/weekly-stats
ontheclock sleeper weekly --kind projections --season 2025 --week 1 --out data/weekly
```

One file per week, `<season>-wNN.json`, as Sleeper sent it; `--season` and `--week`
repeat. Results go into `--out`, projections into its `projections` folder. The backtests
and the waiver replay read the results files unchanged.

* A week is saved only once its games are over (by Sleeper's calendar, and from the day
  after the last game day in the rows), and only if it looks whole: rows for that season
  and week only, at least 100 players who played (or have projected points) from at least
  24 teams. Otherwise no file is written and the command exits 1.
* Nothing is overwritten. A week already there is skipped; `--again` reads it once more
  into `<season>-wNN-YYYYMMDD.json` beside it, so stat corrections and rewrites show.
* `read-log.jsonl` in the same folder lists each file: when it was read, its size,
  SHA-256 and row count.
* Week 18 is skipped for seasons before 2021, which had 17 weeks.
* **Each row's injury status (and `player` block) is from the day of reading**, not from
  the week of the game, so a backtest must not use it.
* Past weeks' projections may have been rewritten after the games. Use them only after
  the leak check above says `time-safe`.
* Stat corrections come in during the week after a game, so read a season's last weeks
  about a week after they end.

The PC job queue runs it as `sleeper weekly`, with paths inside `data`.
