# OnTheClock backend

Python 3.13 + FastAPI. See [`docs/ARCHITECTURE.md`](../docs/ARCHITECTURE.md) for how this
fits with the browser extension and dashboard.

## Setup

Install [uv](https://docs.astral.sh/uv/) (it manages Python, the virtualenv and the
lockfile; think of it as NuGet + `dotnet` CLI for Python):

```bash
cd backend
uv sync            # creates .venv with runtime + dev dependencies from uv.lock
```

## Everyday commands

| Task | Command |
|---|---|
| Run the API with reload | `uv run uvicorn ontheclock.main:app --reload` then open http://127.0.0.1:8000/docs |
| Tests | `uv run pytest` |
| Tests with coverage | `uv run pytest --cov` |
| Tests on every core (what CI runs) | `uv run pytest -n auto --dist loadfile --cov` |
| Format | `uv run ruff format .` |
| Lint | `uv run ruff check .` (`--fix` to auto-fix) |
| Type-check | `uv run mypy` |
| Add a dependency | `uv add <package>` (or `uv add --dev <package>`) |
| Build the Docker image | `docker build -t ontheclock-backend .` |
| Run the Docker image | `docker run --rm -p 8000:8000 ontheclock-backend` |

CI runs format, lint, type-check, tests (coverage of lines and branches must stay at 95% or
more), the timed real-draft replays, the sanity grid, the chaos tests and a Docker build on
every pull request that touches `backend/` (`.github/workflows/backend.yml`).

## Trying it against a real Sleeper draft

Sleeper's API is public, so the easiest end-to-end check is a mock draft:

1. Start a mock draft on sleeper.com and copy the draft id from the URL
   (`sleeper.com/draft/nfl/<draft_id>`).
2. Watch it live:

   ```bash
   uv run ontheclock sleeper watch <draft_id>
   ```

   ```
   [context] Mock Draft: snake draft, 12 teams x 15 rounds, mock, status drafting, ...
   1.01 (#1) Team 1: Ja'Marr Chase WR CIN
   1.02 (#2) Team 2: Bijan Robinson RB ATL
   ```

3. Or through the API: `GET /api/v1/sleeper/drafts/<draft_id>/context` and `/picks`, or
   `GET /api/v1/sleeper/leagues/<league_id>/draft` for a league's current draft. To have
   the server follow the draft, ask for `GET /api/v1/sleeper/drafts/<draft_id>/live`
   (see "Following a live draft through the server" below).
4. Run the live test suite against it to check our assumptions about Sleeper's data:

   ```bash
   ONTHECLOCK_LIVE_TESTS=1 ONTHECLOCK_LIVE_DRAFT_ID=<draft_id> uv run pytest tests/live
   ```

5. Save it as a test fixture: `uv run ontheclock sleeper record <draft_id> tests/fixtures/sleeper/<name>`.

## Collecting training drafts from Sleeper

Pick prediction trains on finished public Sleeper drafts. The crawler starts from one or
more seed users (any Sleeper username works, e.g. your own) and snowballs through the
other managers in their drafts. Run it on your own computer (Sleeper isn't reachable from
the cloud build environment):

```bash
uv run ontheclock sleeper crawl --seed <your_sleeper_username> \
    --season 2024 --season 2025 --season 2026 \
    --out data/sleeper --max-drafts 20000 --max-hours 3
```

* `--from-day 08-20 --to-day 09-09` keeps only drafts started between those days of
  their season (UTC), to collect preseason drafts of past years without spending calls on
  the rest. Each pick keeps the player's injury status as it stood when he was taken, and
  `uv run ontheclock sleeper statuses --corpus <dir> --out <dir>` writes it as one table
  per season, with the share of the first 150 players that have one.
* It stays at 600 requests a minute by default (`--per-minute`, at most 900; Sleeper asks
  for under 1,000). About 190 drafts a minute.
* It stops at `--max-drafts`, `--max-requests`, `--max-hours`, after 20 failures in a
  row, or when it runs out of users. Ctrl-C (or even a crash) is safe: every finished
  draft is already saved, each run writes its own shard file in `--out`, and running the
  same command again resumes and skips drafts it has. Because of that, a corpus crawled
  with an older version is never refreshed: after an upgrade that adds a field (such as
  the draft's week), crawl into a new, empty directory.
* Mock and dynasty drafts are skipped unless `--include-mocks` / `--include-dynasty`;
  leagues outside 8-16 teams are skipped (`--min-teams`, `--max-teams`). "Dynasty" means
  a dynasty league, and also any draft whose room ran on dynasty rankings (its scoring
  label says `dynasty_...`) whatever the league calls itself: those are startup drafts.
  Boards deeper than 22 rounds (what training uses) are skipped too (`--max-rounds`, 0
  keeps every depth), and so are boards with fewer rounds than starting slots (rookie
  drafts). A draft that won't be kept is dropped as early as possible (often without a
  single call), and its managers are still queued, but behind the managers of drafts
  that were kept, so the crawl stays among the leagues we want.
* **Corpus size.** The crawl is limited by its budgets, not by Sleeper: the first crawl
  (December 2026) stopped on its 50,000-call budget after visiting 1,712 of the 50,678
  managers it had queued. For a big corpus, crawl overnight into a new directory:

  ```bash
  uv run ontheclock sleeper crawl --seed <your_sleeper_username> \
      --season 2024 --season 2025 --season 2026 \
      --out data/sleeper-big --max-drafts 200000 --max-requests 400000 --max-hours 12
  ```

  The run's last line gives the yield (drafts per 1,000 calls) and how often users'
  lists carried the board size. A draft takes about 250 kB of memory once read, so
  the commands stream the corpus instead of holding it: training, `stats`, `formats`,
  `history` and the ADP check keep only running totals or a capped sample, and the
  backtest keeps only the drafts it replays (cap them with `--max-drafts` if memory is
  short). Never hold a whole corpus in a list.
* The last line of a run says how many drafts were skipped and why. For answers that
  could not be read ("bad payload", "bad list entry") and drafts that could not be
  converted ("unusable") it also lists the most common problems as field names and
  error kinds, with every value and number removed. Send that line along when something
  looks off: it is what tells us what Sleeper sends that the code does not expect.
* Privacy: the corpus stores no platform ids. Managers, leagues and drafts are salted
  hashes; the salt lives in `~/.ontheclock/corpus_salt` (keep it private). `data/` is
  git-ignored.

## Training and checking the pick-prediction models

Once a corpus exists, five commands cover the modelling work. They are plain statistics
on your own machine: no API calls and no cost.

```bash
uv run ontheclock predict stats --corpus data/sleeper      # what the crawl collected
uv run ontheclock predict formats --corpus data/sleeper    # do its groups draft alike?
uv run ontheclock predict train --corpus data/sleeper --out models/
uv run ontheclock predict train --corpus data/sleeper --out models-next/ --fit-latest-season   # the server's model
uv run ontheclock predict history --corpus data/sleeper --models models/   # does history help?
uv run ontheclock predict demo                             # same pipeline, made-up drafts
```

`stats` is the first thing to look at after a crawl. It counts the corpus by season,
league kind, team count, scoring, the platform's own scoring label and league type
number, board depth and best ball; then says how many drafts are usable, how many are
left out and why, and breaks the usable ones down by format (league kind, one QB or
superflex, rounds). A snowball crawl is not a random sample, so check that table before
trusting anything trained on it: if most of it is one kind of league, the ADP and the
models describe that kind of league.

Not used for ADP, training or testing, whatever the league calls itself: drafts run on
dynasty rankings, IDP drafts (by label or by lineup), and leagues of a type number
Sleeper does not document (the corpus keeps the number; older corpora did not record it,
so there the label is all there is to go by). The same goes for boards of more than 22
rounds ("deep board", see below) and for scoring nobody plays with (more than 5 points a
reception; a real crawl had a tight-end bonus of 99,999). These rules apply when the
corpus is read, so they also clean up a corpus that was crawled before they existed.

`formats` answers the question the `stats` table raises: is a large group of unusual
drafts (say, 23-round superflex boards in leagues that call themselves redraft) more of
the same data, or a different kind of draft that would bend the ADP for everyone else?
For each season and scoring format it compares every group's ADP for the top 100
players with the ordinary group (redraft, up to 16 rounds).

The comparison goes week by week. ADP moves through the year with every injury, and
groups don't draft at the same time (the first real corpus showed stars who got hurt in
September as the players that "differ most", which is the calendar and not the format).
So a group's drafts of a week are compared with the ordinary drafts of the same week,
and the weeks are averaged by how many of the group's drafts they hold. Weeks with fewer
than 5 ordinary drafts are left out (`--min-week-drafts`). It prints:

- `drafts`: how many of the group's drafts could be compared, of how many it has, and on
  the next line when the group drafted;
- `gap`: the average difference in a player's ADP, in picks of a 12-team draft;
- `by chance`: the gap samples of those sizes from the same kind of draft would show,
  and `x chance`, the ratio (about 1 means no real difference);
- `season`: the gap over the whole season with timing ignored. Where it is much larger
  than `gap`, the group simply drafted at another time of year;
- a first row with two random halves of the ordinary group, which is chance and nothing
  else, so you can see what "no difference" looks like on this corpus;
- the players whose ADP differs most, by name. Rookies and young players many rounds
  earlier and veterans later is what a dynasty startup looks like.

It decides nothing. With thousands of drafts even a one-pick difference is many times
chance, so read `gap` first: a few picks is more of the same, tens of picks is another
kind of draft. Groups and formats with too few drafts to judge are listed at the end.
Drafts with kept players are left out and counted: with stars off the board everyone
else goes earlier, and training takes no ADP from those drafts either.

What it found on the first real corpus (7,700 usable drafts, three seasons): boards of
17 to 22 rounds draft like ordinary ones, 1 to 4 picks apart. Superflex boards of 23
rounds or more do not, in any season: 5 to 12 picks apart, 4 to 6 times chance, with
starting quarterbacks going 20 to 30 picks later. They are a league type of their own
(typically 26 rounds, 10 teams, no kicker or defense, 15 bench spots, tight-end
premium), and they were 59% of the superflex drafts, so pooled in they would have set
the superflex ADP for everyone. So `train` leaves out boards of more than 22 rounds
(`--max-rounds`, 0 for no limit), `stats` counts them as "deep board", and `formats`
keeps comparing them so the decision can be checked again on the next crawl. Nothing
is lost by it today: training samples 1,500 drafts and the ordinary ones fill that.
Live drafts are still predicted up to 30 rounds (see `live.LIVE_MAX_ROUNDS`).

`sleeper predict` refuses a live draft the models were never fitted on (a dynasty
league, a draft room running on dynasty rankings, an IDP draft, a board deeper than 30
rounds (or than the training run's `--max-rounds`, if that is more), scoring out of range) and says so, instead of giving
numbers that only look like predictions.

`train` does the whole build order and prints a report:

1. Splits the usable drafts in two by a hash of the draft id. One half only produces ADP;
   the models are fitted and tested on the other half, so no draft is scored with an ADP
   it contributed to. Each draft gets the ADP as it stood before its own week, from at
   least `--min-adp-drafts` drafts (default 30) of earlier weeks; drafts held before
   that many exist are left out, and the report says how many (`drafts_without_adp`).
   A corpus crawled before draft weeks were recorded has no dates, falls back to
   whole-season ADP, and is flagged in `stats` and in the report. Drafts with keepers
   give no ADP but are fitted and tested on, with the kept players off the board from
   the first pick.
2. Holds out the latest season (or 20% of the drafts if there is only one season).
3. Fits the ADP-plus-noise baseline, the choice model, then archetypes (trying
   `--archetypes 3,5,7` and keeping the K that does best on a validation slice of the
   training data).
4. Fits the availability correction for the choice and archetype models on training
   drafts that were set aside before fitting (`--calibration-drafts`, default 150, at
   most a fifth of the training drafts; 0 for none). Simulated odds ran too low at
   the bottom on real drafts (a "4%" player was still there 10% of the time); the
   correction is a monotone lookup from simulated odds to what really happened, saved
   inside the model file and applied to live odds. Players already 18 or more picks
   past their usual pick get a lookup of their own when the set-aside drafts hold
   enough of them (they last longer than their odds say).
5. Scores all three on the held-out drafts: log-loss of the real pick, top-1 and top-5
   hit rates, the Brier score and calibration of "will this player still be available at
   my next pick", and the streak checks. A model is reported as **BEATS** the one before
   only if its log-loss is lower beyond what resampling the held-out drafts can explain
   and its availability score is not worse. Availability is shown as simulated and
   corrected, with a line saying whether the correction **HELPS** (same rule: beyond
   what resampling can explain), and broken down by how many picks ahead the window
   looks and by how overdue the player already was.

`--out` gets `baseline.json`, `choice.json`, `archetypes.json`, `adp.json`,
`report.json` and `report.txt`. Expect minutes to an hour depending on
`--max-train-drafts` (default 1,500) and the machine. `demo` runs on synthetic drafts and
says so in its output: it proves the pipeline works, not that the models are good.

### Checking whether a manager's past drafts help

`predict history` answers one question on held-out drafts: is a manager's pick predicted
better when the model starts from what their **earlier** drafts showed, instead of from
the population? It uses the trained `archetypes.json` and only drafts strictly before each
held-out draft (an earlier season, or an earlier week of the same one). The held-out
drafts are the ones the training run held out: the check reads that split from
`report.json` in the models folder and refuses to run without it. It never plans a split
of its own, because a corpus that has grown since training (the crawl adds a season) would
plan a different one, and drafts the model was trained on would be scored as if it had
never seen them. So keep `report.json` next to the models. It prints the log-loss with no
history, with same-league history only, and with all history at half, full and double the
default weights, each with a 95% interval against "no history", overall and for rounds 1
to 3 (where a starting point matters most). The last line is the verdict. `--baseline
SCALE,CAP` adds fixed weights to hold the current ones against; with
`--baseline-start-only` that baseline uses history the way it was used before a manager's
past drafts were kept apart from the room's shared belief (it only matters for a model
that shares beliefs across a room), so `--baseline 1,0.6 --baseline-start-only` holds the
two forms against each other at the live weights. `--out FILE`
saves the numbers as JSON. Run it after `train` and send the output back with the training
report: it decides whether history stays on by default and how strong it should be.

### Trying it on a live draft

With trained models, point it at any Sleeper snake or linear draft of a season the crawl
covered (a mock draft works; the draft id is in its URL):

```bash
uv run ontheclock sleeper predict <draft_id> --models models/ --slot 3
uv run ontheclock sleeper predict <draft_id> --models models/ --manager "team name" --json
```

It reads the draft once and prints, for the team in that board column (or with that
name), every player still available with the chance they are there at the team's next
pick and at the one after, the likeliest picks for the team on the clock, and which
teams look like they are on autopick. Run it again after more picks for fresh numbers.
`--runs` sets the number of simulated drafts (default 5,000), `--model` picks
`archetypes`, `choice` or `baseline`.

If the league has position limits and its draft room enforces them (Sleeper's
`position_limit_qb` and so on, with `enforce_position_limits` on), they are hard rules
here too: a team that has drafted that many players of a position is given no chance
of taking another, now or in any simulated draft. (Kept players are not counted: it is
not yet confirmed that Sleeper counts them, and wrongly ruling a pick out is worse than
leaving a small chance on one that can't happen.) The report lists the
limits it applied (`position limits: QB 3, K 1 ...`, `positionLimits` in the JSON). A
limit the draft has already gone past (a team has drafted more than it allows) is not
applied and not listed: something let that pick through, so it is not a rule to rely
on.

For a league draft it also reads the league's last three seasons from Sleeper (a few
calls) and starts each manager from the style their own past drafts showed, lightly: one
past season moves a manager at most 30% of the way from the population towards it, all
seasons together at most 60%, and this draft's picks take over from there. Managers are
matched by Sleeper account, never by team name or draft slot. The report says what it
found, for example `league history: 10 of 12 managers matched in 1 past draft (2026)`, and
why a season was left out (most often: the crawl has no drafts of that season, so there is
no ADP to replay it with; also a past draft of a kind the model was not trained on, such
as fewer than 8 teams or a dynasty league). History can't stop a prediction: a past draft
that can't be read or replayed is left out and noted. `--no-history` turns it off;
`--history-seasons N` reads more or fewer seasons (1 to 5).

It also looks at each opponent's drafts in their **other** Sleeper leagues (this season
and the last, up to three finished snake or linear league drafts each; mocks, auctions
and dynasty leagues are skipped). Those count for less than the league's own history:
15% for a league with the same format, 6% for a different one, inside the same 60% cap.
The first line then reads, for example,
`past drafts: 11 of 12 managers matched in 1 league draft and 9 drafts from their other leagues (2026)`.
This costs up to about 120 Sleeper calls for a 12-team league. The calls are paced at 10
a second, so allow up to about 12 seconds. The rules it keeps to:

- It only runs for a real league draft that is under way or scheduled within a week,
  and only for that draft's managers. Your own account is not looked up.
- Nothing is saved. Other people in those leagues are dropped as soon as a draft is
  read, and no account id is printed or logged.
- `--no-profiles` turns it off (`--no-history` turns off the league's history too).
- Anyone can ask to be left out: `uv run ontheclock sleeper exclude <username>` adds
  their account to the exclusion list (`~/.ontheclock/profile_exclusions`, stored as
  keyed hashes with the secret in `~/.ontheclock/profile_salt`; keep both files
  together). An excluded account is never looked up and starts every draft like a
  manager nobody has seen before. If the list can't be read, nobody is profiled; that
  includes a list read with a different secret than it was written with (for example
  `ONTHECLOCK_PROFILE_SALT` set to something else), which is refused instead of being
  read as empty. `--remove` takes an account off again.
- Being left out of profiles is not being taken out of the training corpus. That is
  `uv run ontheclock sleeper forget <username> --corpus <dir> --out <new dir>`: the
  account goes on the forgotten list (`~/.ontheclock/corpus_forgotten`, keyed hashes
  under the corpus salt), which every later crawl reads, and the corpus is copied
  without the drafts it was in (`--league` does the same for a league id). The full
  removal runbook is in `docs/SECURITY.md`.
- The exclusion list covers these profiles only. It does not remove anyone's drafts
  from the training corpus (ids there are hashed with a different secret, so the two
  can't be matched); that is a separate step that is not built yet.

## Queuing jobs on your PC

`ontheclock jobs run` lets a Claude session queue a free job (training, a crawl, a
backtest, a corpus report) on your PC without you or another session typing it in.
Only a session that has been given write access to `data\jobs` on the PC (a folder
grant) can drop a job there. A cloud session without that grant still asks the PC
session to queue it, but no longer has to dictate the command.

Set it up once, from the repo root (no admin rights; Windows PowerShell). After that the
PC looks after itself: the same task keeps the other PC tasks registered (the list is
`deploy/pc-tasks.json`), queues new files of `deploy/pc-jobs` once, and keeps Windows awake
while a job runs. See "The PC looks after itself" below.

```powershell
.\deploy\job-runner-task.ps1 -Action Register
```

That registers a scheduled task, "OnTheClock job runner", that runs at sign-in and
every 15 minutes while you are signed in. When no runner is running, it brings its own
copy of the code (a git worktree in `%LOCALAPPDATA%\OnTheClock\job-runner`, never your
working copy) to `origin/main`, installs the backend there when the dependencies
changed (uv if installed, else pip pinned to `uv.lock`), and starts
`ontheclock jobs run --data <repo>\data --max-hours 1`. When `clients/` changed on
main it first rebuilds the browser extension in its copy (`npm ci`, `npm run
build:extension`) and swaps it into `clients\dist\extension` in your clone, the folder
Chrome loads (same folder, so the extension keeps its id and settings). It skips that
while your own `clients\` folder has uncommitted changes; `-NoExtension` turns it off.
Crawls and retrains hold the runner copy for hours, so while the runner runs the task
looks at main every 15 minutes and, when `clients/` changed, builds the extension in a
second copy of its own (`%LOCALAPPDATA%\OnTheClock\job-runner-extension`) and swaps it
in the same way; a runner started by hand gets the same. The extension is never more
than about 15 minutes behind main, and two builds never swap the folder at once. The runner only stops between
jobs, so new code on main reaches the queue within about an hour without cutting a
job short. Log: `data\logs\job-runner.log`. `-Action Status` shows the task, the
copy's commit, the queue and the last log lines; `-Action Unregister -RemoveCheckout`
removes it all (both copies). To pause the queue, create `data\jobs\STOP` (delete it to resume).
`ontheclock jobs status --data data` says whether a runner is running (exit 3) and
what waits.

**The PC looks after itself.** Every tick, once the runner copy is current, the task also:

- *Keeps the other tasks registered* (model promote, captures copy, Sleeper snapshot, news
  evidence; `deploy/pc-tasks.json`). A task that is missing, or was made by an older version
  of its script (compared by a hash kept in `data\tasks\stamps`), is registered again with
  the runner copy's script, as you and without admin rights. A task you removed with its
  script's `-Action Unregister` stays removed (a marker in `data\tasks\removed`) until you
  run its `-Action Register` yourself. It never makes or changes the models token: a task
  that needs one is skipped (and logged) until `deploy\model-promote-task.ps1 -Action
  Register` has been run once. It never touches its own task.
- *Queues waiting jobs*: a new file in `deploy/pc-jobs` is queued once, by the same allowlist
  check as `home-setup.ps1`, never when it was already queued, run, refused or moved to
  `data\jobs\superseded`, and not while `data\jobs\STOP` exists.
- *Runs the daily news and Sleeper snapshot tasks from the runner copy's backend* (always
  current main), or from your clone's `backend\.venv` when the runner copy's `ontheclock`
  does not start; their `task.log` says which. The output folders did not move.
- *Keeps Windows awake only while a job runs* (`SetThreadExecutionState`, asked when the
  job starts, given back when it ends, also after a failure, a time limit or Ctrl+C). The
  screen may still turn off, no power setting changes, and a closed laptop lid still sleeps.

The first two steps are logged to `data\logs\job-runner.log` and never stop the runner or
the extension build. To switch them off without removing the task, create the file
`data\tasks\OFF`; delete it to switch them on again. `data\jobs\STOP` still pauses the
queue as before. To get this the first time, run `deploy\home-setup.ps1` once more; after
that nothing needs to be run by hand.

To run one by hand instead, in its own window:

```powershell
backend\.venv\Scripts\ontheclock.exe jobs run --data data
```

A session queues a job by writing a JSON file into `data\jobs\queue\`:

```json
{"id": "train-big-2026", "command": "predict train",
 "args": {"corpus": "sleeper-big", "out": "models-big", "archetypes": "24", "em-rounds": 60},
 "timeout_hours": 3, "note": "who asked and why"}
```

The runner takes jobs oldest first, one at a time, and leaves `output.log`, `job.json`
and `result.json` in `data\jobs\results\<id>\`; the job file ends in `done\`,
`failed\` or `rejected\`. `ontheclock jobs check <file> --data data` says whether a
file would run and with what arguments.

What keeps it safe:

* **Allowlist.** Only `predict train|stats|formats|history|auctions`, `backtest run|adp-check`,
  `sanity run` and `sleeper crawl`, each with the options listed in
  `src/ontheclock/jobs/spec.py` and bounds on every value. Nothing that costs money
  (`research`), changes a server (`admin`) or deploys. No shell: values are passed as
  arguments, never interpreted. The crawl can't go above 600 calls a minute or change
  the salt that hashes account ids.
* **Paths** are relative to `data\` and must stay inside it (no `..`, drive letters or
  links leading out), never point into `data\jobs\` itself, and never use a name Windows
  keeps for a device (`NUL`, `CON`, `COM1`...), which goes for job ids too. Inputs must
  exist; outputs (`out`) must be new, so a job can never
  overwrite a model folder. The crawl's `out` may be an existing corpus (it only adds a
  shard).
* **Guards.** A job starts only with 2 GB free (`--min-free-gb`) and is stopped, with
  every process it started, if free memory stays under 0.75 GB (`--stop-below-gb`) or
  it passes its time limit. The runner stops after 24 hours (`--max-hours`), or after
  the running job when a file named `STOP` appears in `data\jobs\`. Ctrl+C in the
  runner's window stops the running job too (its `result.json` says `interrupted`).
  Only one runner can run at a time; a job that was running when the runner died is
  filed as failed, also with an `interrupted` result.
* **One job never stops the queue.** A job whose files can't be written (a full disk)
  is failed and the next one runs; a job file another program holds open (a virus
  scanner) is passed over for 5 minutes, or until it changes, while the jobs behind it
  run.
* Jobs run at normal priority with `data\` as their working folder, and without any
  environment variable that looks like a key, token or password (`ANTHROPIC_*`,
  `RAILWAY_*`, `*TOKEN*`...).

## Projected points in a league's scoring

Player value and pick advice start from each player's projected season points. The
first source is Sleeper's own season projections:

```bash
uv run ontheclock sleeper projections 2027 --league <league_id>     # that league's scoring table
uv run ontheclock sleeper projections 2027 --scoring half --top 100  # or std / half / ppr
uv run ontheclock sleeper projections 2027 --save data/projections-2027.json
uv run ontheclock sleeper projections 2027 --from-file data/projections-2027.json --json
```

- It reads `https://api.sleeper.com/projections/nfl/<season>` (one call, about 3 MB).
  That endpoint is what Sleeper's apps use and is **not in Sleeper's published API**:
  it can change without notice. A network that only allows `api.sleeper.app` must
  allow `api.sleeper.com` too.
- The third line of the output is a self-check: how many rows' stats add up to the
  total Sleeper itself gives under standard scoring. It should be nearly all of them
  (643 of 645 when first tried). If it drops, Sleeper changed something and league
  points would be off.
- Kicker and defense totals run low: the projections have no field goals under 40
  yards, and no points allowed or touchdowns for defenses. That is the same for the
  whole position, so rankings within it hold.
- League rules the projections have no stat for (a bonus per 100-yard game, for
  example) are listed and not counted.
- Do not commit a saved payload: the numbers belong to the company that supplies them
  to Sleeper. `data/` is ignored by git.

To keep dated copies of the payload through draft season (for backtests that must
not see in-season rewrites), run `uv run ontheclock sleeper snapshot --out
data/snapshots` daily; `deploy/snapshot-task.ps1` schedules it on Windows. See
docs/SNAPSHOTS.md.

The server uses the same projections for its pick advice when it is told to (see
"Advice for a team" below).

## What player research would cost

Research (models reading about each player and writing findings) costs money per call.
The tests never call a model (they use a fake API). Paid runs so far have been trials
of three to ten players; the cost of a run is worked out before it starts:

```bash
uv run ontheclock sleeper projections 2027 --save data/projections-2027.json
uv run ontheclock research plan --projections data/projections-2027.json --season 2027
uv run ontheclock research plan --projections data/projections-2027.json --season 2027 --top 10 --cap 5
```

- `plan` reads the saved payload, takes the top players by draft position (150 unless
  `--top` says otherwise; `--adp` picks which scoring's draft position) and prints the
  calls a run would make, the expected cost, the most it could cost, and what a `--cap`
  would do. It makes no calls, spends nothing and writes nothing.
- The expected cost uses list prices read on the date it prints and token counts per
  call **measured on small paid runs (10 players at most)**. For 150 players it comes
  to about $44, and the line under it says what the provider is likely to bill, about
  $34. The first figure counts a call that searches at the dearest rate it could be
  billed, and it is the one the cap is held to, so set `--cap` against it; the bill
  comes in lower ("Two figures, and why" in `docs/ARCHITECTURE.md`).
- Every finding about a player is checked against its notes by the cheapest model,
  and a finding the checker objects to seriously is given again once (a minor fault,
  such as a fact credited to the wrong page, is stored and counted and nothing more).
  The checker is shown what the judge was given besides the notes, including the
  player's age, which the program works out from the birth date in the notes. Each
  stored finding keeps the checker's words and the first answer, and
  `ontheclock research checks --season 2027 --dir <folder>` prints them (it calls
  nothing): read the minor ones after a paid run. The plan lists both
  (`review`, `revise`); the run's summary says how many were checked, objected to
  and given again. A finding that was objected to and could not be given again (the
  second call failed) is kept out of advice and out of `research check`, both of
  which count it, and the next run tries it once more.
- The line a judge is shown about a player ("Consensus: drafted 3rd ...") gives the
  drafted place on the list chosen with `--adp`, and projected points that are
  always PPR.
- `--dir` is the research cache (`data/research/` by default, which git ignores).
  Anything already there is not planned again, so the plan after a partial run is the
  cost of finishing it.

## Running player research (this one costs money)

```bash
# A dry run: prints the plan and its price, calls nothing.
uv run ontheclock research run --projections data/projections-2027.json --season 2027 --top 10 --cap 5
# The real thing: the same line with --spend.
uv run ontheclock research run --projections data/projections-2027.json --season 2027 --top 10 --cap 5 --spend
```

**`--spend` makes paid calls to Anthropic's API on the account the SDK finds on this
machine** (`ANTHROPIC_API_KEY`, or a profile from `ant auth login`). Nothing else in
this repository spends money, and nothing runs this command for you.

Before you use it:

1. Set a spend limit on the account in the Anthropic Console (a workspace can have
   its own). The cap below is this program's own; the provider's limit is the stop that
   holds even if this program is wrong.
2. Start small (`--top 10` or fewer). Token counts per call are guesses, and the
   run's report shows what each step really used: tokens in, tokens out and searches,
   with a line per kind of step in the printed summary.
3. Run it for a season that has not started. With the season under way the command
   says so and goes on; findings are about a whole season, and the news then is
   mostly about the weeks left.
4. Read the dry run. It names the models, the number of calls and searches, the
   expected cost and the most the run could cost.

What the command does to keep the bill under `--cap`:

- A call is made only if the most it could cost under its limits still fits under the
  cap with everything spent and reserved so far. One kind of call can go over its
  limits (a gathering call reads what its web searches return, and no request setting
  caps that); it is paid, and the run stops there. See "How firm the limits are" in
  `docs/ARCHITECTURE.md`.
- It refuses to start, having called nothing, when the cap is 0, when the expected
  cost is over the cap (`--allow-partial` starts anyway and stops at the cap), or when
  the price list in `research/costs.py` is more than 45 days old.
- Before the first paid call it checks for free that the account can use every model
  in the plan. A wrong key, a missing key or a model the account cannot reach ends the
  command with "nothing was spent", followed by what the API itself said was wrong
  (its error type and message; never the key). A 400 there is usually the account,
  not the request: look at its credit balance and spend limits.
- It stops after `--max-minutes` (180 unless told), on Ctrl-C, at the cap, or after
  five failed steps. What was finished is kept in `--dir`, the run's report is written
  to `<dir>/runs/<run id>.json`, the command prints what was spent, and the same
  command goes on from there without paying for finished work twice. A call that was
  still out when you stopped the run is counted at the most it could have cost, so the
  provider's bill can be lower than the figure printed, not higher.

Exit codes: 0 the plan was completed (or it was a dry run, or everything was cached
already); 2 the run stopped early (the summary says why); 130 it was stopped by hand;
143 it was stopped by a terminate signal.

Run it in a terminal you can see. On Linux and macOS a run in the background that is
sent a terminate signal (`kill`) winds up and saves its report as it does for Ctrl-C.
**On Windows a run that is killed (Task Manager, a closed window, a tool that started
it and stops it) leaves no report**: what it finished is still in `--dir`, but what it
spent is only in the Anthropic Console. `--max-minutes` and `--cap` stop a run cleanly
everywhere.

## Comparing two runs of research

```bash
uv run ontheclock research compare --season 2027 --dir data/research --other data/research-again
```

This calls nothing and costs nothing. It lists the findings both folders have, how
many differ in each number, the mean and largest difference, and every difference by
player. Use it to see how much the judges vary by themselves: copy a finished run's
`<season>/packs` folder into a new empty folder, run `research run` with `--dir` set
to it (the notes are reused, so only the judges are paid for), then compare the two
folders. A later change to the prompts has to move findings by more than that.

## Checking the research before it is used

```bash
uv run ontheclock research check --projections data/projections-2027.json --season 2027
```

This calls nothing and costs nothing. It applies the findings in `--dir` to the
projections, ranks the top players (`--top`, 150 unless told) by the value that
results, and compares the ranking with where those players are drafted (`--adp`), in a
standard league of `--teams` teams (12 unless told). It does that with and without the
findings and prints:

- how well each ranking agrees with the market (1.00 is the same order);
- every player the findings moved more than 24 spots on our own board, with the
  findings' own summaries as the reason;
- every player more than 24 spots from the market, and how far he was before the
  findings;
- `PASSED` or `FAILED`. The findings fail when:
  - the board has fewer than 30 valued players (too short to judge: one player
    changing places moves every measure; check on the board the findings are for);
  - they move more than 15% of the players that far on our own board;
  - they lower the agreement with the market by more than 0.05;
  - they add more than 10% of the board to the players more than 24 spots from the
    market;
  - they treat a position as a whole, which is a prompt leaning one way and not
    research about players: its points changed by more than 10% on average; more than
    a third of it raised by more than 10%, or lowered; more than 2 games missed on
    average, or more than a third of it missing more than 2; more than 35% of points
    as spread or 75% as upside on average;
  - more than 10% of the players have a finding near the edge of what a finding may
    say (after its confidence: a change to points of half or more, three quarters of
    the points as spread, one and a half times the points as upside, four games or
    fewer), which catches a
    pass that hands out extreme numbers without changing the order of the board;
  - there are findings and fewer than 10 players to compare with the market.

Every limit is on what the findings change. Where the board ends up against the
market is printed, and is not by itself a reason to fail: projections alone can sit
right at the market check's cap.

Stale findings are left out and counted in the output: those judged with an older
prompt, or from notes about the player that have been gathered again since. Run the
research again to replace them.

With an empty cache it checks the projections alone, which is worth a look by itself:
projections ranked by value never match draft position exactly. A board that is
already far from the market without any findings is printed as a note and is not held
against the research. Exit code 0 is a pass, 1 a fail. `--json` prints everything.

## Following a live draft through the server

`GET /api/v1/sleeper/drafts/<draft_id>/live` answers with the draft as the server sees
it: the settings, every pick, each team's roster, who is on the clock and the picks
still to come.

```bash
uv run uvicorn ontheclock.main:app
curl http://127.0.0.1:8000/api/v1/sleeper/drafts/<draft_id>/live
```

```json
{"feed": "following", "feedError": null, "snapshot": {"version": 41, "stale": false, ...}}
```

* The first request for a draft starts a feed for it (the server polls Sleeper every 3
  seconds while the draft runs) and waits for the first full read. Everyone asking about
  the same draft shares that one feed, so more viewers cost Sleeper nothing extra.
* Keep asking every second or two with `?since=<snapshot.version>`: the answer is an
  empty `204` while nothing has changed and the full board when something has.
* `feed` is `following` while the server keeps the board up to date
  (`snapshot.stale` is true while Sleeper can't be reached), `finished` once the draft
  is over, and `stopped` if the server gave up on Sleeper (`feedError` says why; asking
  again a little later starts a new attempt).
* A draft nobody has asked about for 5 minutes is dropped, and the server follows at
  most 15 drafts at once. One more gets `503` with `Retry-After`. So does a draft whose
  first read is not done after 15 seconds; ask again.
* In an auction, `GET /api/v1/sleeper/drafts/<draft_id>/block` says who is up for bids,
  from the same feed (it reads an auction's draft every 2 seconds):
  `{"block": {"platformId": "4034", "playerKey": "sleeper:4034", "bid": 7,
  "bidderSlot": 2, "nominatorSlot": 5, "endsAt": "..."}, "at": "...", "sentAt": "..."}`,
  with `block` null when nobody is up (and in a snake draft). The live channel below
  sends the same body as it changes.

### Predictions for a team

With a models folder (`ONTHECLOCK_MODELS_DIR`, what `predict train --out` wrote), the
server also answers "who will still be there?" for any team in a draft it follows:

```bash
ONTHECLOCK_MODELS_DIR=models uv run uvicorn ontheclock.main:app
curl "http://127.0.0.1:8000/api/v1/sleeper/drafts/<draft_id>/availability?slot=3"
```

The answer is the same report `sleeper predict --json` prints: for every player on the
board the chance they are still there at that team's next pick and the one after, the
likeliest picks of the team on the clock, how each opponent has been drafting, and the
position limits every team was held to (`positionLimits`, empty when the draft enforces
none). `oddsCorrected` is true when the odds went through the model's availability
correction (models trained before it existed have none, and their odds are the raw
share of simulated drafts).

* `slot` is the team's column on the board. `top` limits the players returned (150 by
  default, best ADP first).
* Pass `since=<engineVersion>` of the report you have: the answer is an empty `204`
  until the draft changes.
* A report is a simulation (about a second for a few thousand simulated drafts). It
  runs once per pick and team however many people ask, off the server's main loop, at
  most `ONTHECLOCK_PREDICTION_WORKERS` at a time. If it is not ready within 10 seconds
  the answer is `503` with `Retry-After`; the simulation carries on and the retry gets
  it.
* The queue is short on purpose: a few simulations may wait for a worker (twice the
  workers), and one client address may have `ONTHECLOCK_PREDICTION_PER_CLIENT` of its
  own running or waiting. Past either limit the answer is `503` with `Retry-After`
  straight away and nothing is queued, so one client asking for every team of every
  draft can't make everyone else wait. Ask for your own team and retry when told to.
* `409` means this draft can't be predicted, and the message says why (an auction, a
  dynasty or IDP draft, a league of fewer than 8 or more than 16 teams, a board deeper
  than the models were fitted on, no ADP for its season, the draft order not set yet). `503` without `Retry-After` means the server has
  no models folder, or one it can't read.
* It uses the feed `/live` uses, so asking for predictions also keeps the draft followed.
* **Past drafts.** If the server has an exclusion list
  (`ONTHECLOCK_PROFILE_EXCLUSIONS_FILE`: the list `sleeper exclude` writes, described
  under "Trying it on a live draft"), the
  managers' starting styles come from the league's earlier drafts and their drafts in
  other leagues, as with `sleeper predict`. They are read once per followed draft, in
  the background, after the draft's first report; nothing is stored. Until they are in,
  `history.notes` says "past drafts are still being read" and everyone starts from the
  population; the next report after that uses them. A client that sees that note
  should ask again without `since` a little later (a `since` request answers `204`
  until the next pick, even though a better report is ready). Without an exclusion
  list the server reads no past drafts at all, because it can't know who asked to be
  left out, and `history` is `null`.

### Advice for a team

With a projection source the server also answers "who should this team take?":

```bash
ONTHECLOCK_ADVICE_PROJECTIONS=sleeper uv run uvicorn ontheclock.main:app
curl "http://127.0.0.1:8000/api/v1/sleeper/drafts/<draft_id>/advice?slot=3"
```

The answer lists the players left, best first, by what each adds to this team now plus
what the team can expect from its following pick if he is taken (`score`), with the
parts shown (`teamValue`, `nextBest`), the slot he would fill, and the team's open
slots.

* **It is off by default.** `ONTHECLOCK_ADVICE_PROJECTIONS=sleeper` makes the server
  read Sleeper's season projections from `https://api.sleeper.com`, the endpoint
  Sleeper's own apps use. It is not in Sleeper's published API and can change without
  notice; the host's network rules must allow it. Without the setting the route
  answers `503` and the endpoint is never called.
* The projections are read once per season and kept for
  `ONTHECLOCK_ADVICE_PROJECTIONS_HOURS` (6). If a later read fails, the ones held keep
  being used and Sleeper is asked again at most once a minute. If none are held, the
  answer is `503` with `Retry-After: 60`.
* There is advice for drafts of the season being played and of the next one (from
  March on, that year's season and the one after). A draft of any other season gets
  `409`, and nothing is read for it.
* **Odds are optional.** With a models folder the advice uses the same report as
  `/availability` (one simulation serves both) and looks one pick ahead. Without one,
  or for a draft the models can't predict, players are ranked by what they add today
  and `noOddsBecause` says why.
* `projections` says what the numbers are: season, source, how many players, and the
  league's scoring rules that no projection has a stat for (`rulesNotApplied`).
* `slot`, `since` and `503` with `Retry-After` work as for `/availability`. `top`
  limits the options returned (30 by default; the advice itself lists at most 60).
  One client address may have `ONTHECLOCK_ADVICE_PER_CLIENT` calculations of its own
  running or waiting.
* `409` means there is no advice for this draft, and the message says why (no
  projections for the season yet, say).
* **Auctions** get `auction` instead of pick options (`advice.options` is empty and
  there are no odds): the team's `budgetLeft`, `spotsLeft`, `maxBid` (the most it can
  bid and still fill every spot at $1) and `othersMaxBid` (the most any other team
  can), and per player still unsold his `worth` to the team, his likely `price` (what
  the other teams would pay, from Sleeper's ADP list for the league's format) and
  `bidUpTo` (the worth, no more than `maxBid`); `nominate` lists up to five players the
  room will pay more for than they are worth to the team. `pricesMissing` counts sales
  whose price the board does not have (every price is then too high by their share).
  `top` limits these options too.
* **Expert ranks are optional, and off by default.** `ONTHECLOCK_ADVICE_CONSENSUS=owner`
  (the operator's own account only) or `all` (the same for the mix: another account never gets it; `true` still means this) mixes FantasyPros' consensus ranks into the projections a draft is advised on: the
  player the experts rank k-th at his position gets Sleeper's k-th highest projection
  there, and his points become 75% his own and 25% that (QB, RB, WR, TE; a player
  listed as out is never raised). Measured on dated August projections of 2019, 2020,
  2021 and 2024, the mix minus the site alone was +25 points a season [+6, +43] on
  NFL.com's numbers, +20 [-1, +41] on CBS's and +2 [-19, +22] on ESPN's (issue #634);
  on Sleeper's +34 in 2025 and -13 over 13 weeks of 2026 (#310). Probably a small gain,
  not a proven one. The server reads the ranks from DynastyProcess' public files at
  start and daily, never making a pick wait. Ranks over 14 days old, of another season,
  or unreadable are left out, as is the whole mix while last season's projections stand
  in; `projections.expertRanks` says which. Waivers, trades, other league pages and the
  saved projection copies keep Sleeper's numbers. **Credit FantasyPros.** With `owner`,
  the operator (the shared token, or an account signed in with an admin email) gets the
  mix on every way into a draft's advice (the channel, `/advice`, the sheet, the draft
  report, practice drafts) and everyone else gets Sleeper's numbers with no
  `expertRanks`; a server with `ONTHECLOCK_SIGNUP=open` refuses to start with `all`
  (issues #222, #1111). To turn it on, add the variable to the service's variables and
  redeploy.
* **Research is optional.** Set `ONTHECLOCK_RESEARCH_DIR` to the folder a research run
  filled (`research run --dir`, `data/research` unless told) and the server applies
  the findings in it to the projections. It runs the check above by itself each time
  it reads the folder (every ten minutes, and when the projections are read again),
  in every scoring format the projections have draft positions for, and uses the
  findings only if they pass in all of them. A request waits 3 seconds for the folder
  at most; after that it is answered from the findings read before, or without any
  (`reason`: "the research is still being read"). It only reads the folder: it never runs
  research and never calls a model. `research` in the answer says what happened:

  ```json
  "research": {"used": true, "findings": 412, "players": 148, "newest": "2027-08-20",
               "leftOutAsOld": 0, "leftOutAsMisdated": 0, "leftOutAsStale": 3,
               "leftOutAsDisputed": 1, "reason": null}
  ```

  With `"used": false` every player is his projection, and `reason` says why: there
  is no research for the season, it is older than
  `ONTHECLOCK_RESEARCH_MAX_AGE_DAYS` (21), it is stale, or it did not pass its check
  (with the format, the check's first failure and how many more there are). Findings
  about players outside the top 150 by draft position are not used, because the check
  does not cover them; nor are findings dated after tomorrow. Without the
  setting `research` is `null`. (The numbers in the example are made up.)
* Kicker and defense points run low in Sleeper's projections (see "Projected points in
  a league's scoring").

### The live channel (websocket)

A client that follows a draft doesn't have to poll. It can open one websocket and be
sent the board, its team's predictions and (if it asks) pick advice whenever they
change:

```
ws://localhost:8000/api/v1/sleeper/drafts/<draft_id>/channel
```

1. Connect, then send one message within five seconds, the hello:
   `{"token": "<api token>", "slot": 3, "top": 150}`. `slot` is the team to predict for
   (leave it out to get the board only); `top` limits the players per report. Add
   `"advice": true` to be sent pick advice for that team as well (`"adviceTop": 30`
   limits its options). The token goes in this message, not in the URL or a header: a
   browser can't set headers on a websocket, and a URL ends up in logs.
2. The server then sends JSON messages, each with a `type`:
   * `live`: the body `/live` gives (`feed`, `feedError`, `snapshot`), on connect and
     after every change. Replace your board with each one; if the feed restarts, the
     version numbers start again from zero.
   * `availability`: `report` is the body `/availability` gives, after every change,
     and once more when the managers' past drafts have been read.
   * `unavailable`: `detail` says why there are no predictions (what `/availability`
     answers `409` or `503` with). Sent once per reason; the board keeps coming.
   * `advice`: the body `/advice` gives (`advice`, `projections`, `noOddsBecause`,
     `research`),
     after every change, and again when the predictions behind it change. Only for a
     hello with `"advice": true`.
   * `adviceUnavailable`: `detail` says why there is no advice (what `/advice` answers
     `409` or `503` with, or that it could not be worked out for this pick). Sent once
     per reason; the board and the predictions keep coming.
   * `block` (Sleeper auctions): who is up for bids. `block` is `null` when nobody is
     (a team is choosing whom to put up), else `platformId`, `playerKey`, `bid`,
     `bidderSlot`, `nominatorSlot` and `endsAt` (Sleeper's clock). `at` is Sleeper's
     time for the action behind it, `sentAt` the server's clock as it was sent: count
     down to `endsAt` by your own clock less how far it runs ahead of `sentAt`. Sent
     when the feed reads a change (it reads an auction's draft every 2 s); it is not
     part of the board, so no new `live`, `availability` or `advice` follows it.
   * `beat`: nothing new; the connection is alive. Sent whenever the connection has
     had nothing for `beatSeconds` (5 s, given on every `live`). A dead network tells a
     browser nothing (no close comes and the socket looks open for minutes), so a client
     that hears nothing for three beats (at least 15 s) should drop the connection and
     connect again. The extension and the phone page do.
3. After the hello the channel only sends. A client that sends anything else is
   disconnected.

The server closes the connection with a code that says why:

| Code | Meaning | What the client does |
| --- | --- | --- |
| `1000` | The draft is over (the final board was sent) | Nothing |
| `1001`, `1012` | The server is going down or restarting (`1012` comes from the web server itself) | Connect again in a few seconds |
| `1008` | The client sent a second message | Fix the client |
| `1009` | The message was larger than the web server allows (4 KB in the Docker image) | Fix the client |
| `4000` | The connection reached its age limit (six hours) | Connect again |
| `4400` | The first message was not a hello (or it asked for advice without a `slot`) | Fix the client |
| `4401` | Missing or wrong API token | Fix the token |
| `4404` | No such draft, or no team in that slot; after a `moved` message, an ESPN draft followed under a new id | Check the id and slot; after `moved`, connect to its `draftId` |
| `4408` | No hello within five seconds | Send it sooner |
| `4429` | Too many connections or requests from this address, or the server is full | Wait a minute |
| `4503` | The draft can't be read right now, or the API is closed | Try again later |

A client that stops reading (a sleeping laptop) is dropped after ten seconds of unsent
data and connects again when it wakes. Connecting counts as one request against the
per-client request limit. Everyone connected to a draft shares its one feed, one copy of
each board message, and one simulation and one advice calculation per pick and team,
the same as with `/live`, `/availability` and `/advice`, which stay available.

When the server faces the internet, start uvicorn with `--ws-max-size 4096`, as the
Docker image does. The hello is the only message a client sends and it is at most 2 KB,
but uvicorn reads a whole message into memory before the application can look at it,
and its own limit is 16 MB per message.

## Following an ESPN draft

ESPN has no public live-draft API, so the browser extension in ESPN's draft room sends
what the room hears (`clients/README.md`). The server side:

- `POST /api/v1/espn/feeds` with `{leagueId, season, league, players}` (the league and
  player JSON as ESPN's read API gives them, cut down by the extension) answers `201`
  with `{feedId, writeKey, context, scoringNotRead}`. `422` when the league can't be
  followed (an offline draft, a draft type or roster we can't read).
- `POST /api/v1/espn/feeds/{feedId}/frames` with `{writeKey, lines}` (at most 500 lines)
  applies them. `403` for a wrong key, `404` once the feed has ended, `429` (with
  `Retry-After`) past about two batches a second. Only one `INIT` line per batch is read.
- `GET /api/v1/espn/feeds/{feedId}/live` and the websocket
  `/api/v1/espn/feeds/{feedId}/channel` work like their Sleeper twins.

None of this has met a real ESPN draft yet: the tests use synthetic lines built from
open-source projects' notes on ESPN's draft room.

## Layout

```
src/ontheclock/
  domain/            platform-independent model: DraftPick, DraftContext, events, pick order math
  adapters/
    base.py          DraftSource protocol every platform implements
    sleeper/         client (HTTP) -> schemas (raw JSON) -> mapping (to domain) -> source (live polling)
                     crawler + corpus: collect finished drafts for training
                     history: a league's earlier drafts, for managers' starting styles
                     profiles: the managers' drafts in their other leagues, same purpose
                     projections: Sleeper's season projections -> points in a league's scoring
    ratelimit.py     one budget for every call to a platform (server and crawl)
  engine/            live draft state from events (rosters, order, picks until next turn)
  sessions/          the drafts the server follows: one feed and one engine per draft id;
                     predictions.py: availability reports for them, simulated off the main loop;
                     advice.py: pick advice for them, and the projections it needs, read rarely;
                     history.py: their managers' past drafts, read once per draft
  prediction/        training corpus, ADP, pick models, availability simulation, evaluation
  valuation/         what a player is worth: research findings + baseline -> value over replacement
  research/          the run that writes findings: plan, prices, hard cost cap, cache, runner,
                     the Claude client and the prompts (`research plan` prints what a
                     run would cost; `research run --spend` is the only paid command)
  recommend/         who to take: what each player adds to one team, now or at its next pick
                     (served by `/advice`; see sessions/advice.py)
  adapters/espn/     frames (draft-room lines) -> board (picks) -> source (a feed the hub follows);
                     mapping: league JSON -> DraftContext; players: ESPN ids -> Sleeper ids
  api/               FastAPI routes; security.py: API token and per-client request limit;
                     espn.py: ESPN feeds, started and fed by the browser extension;
                     channel.py: the websocket that pushes a draft's board, predictions and advice
  dynasty/           dynasty value over several seasons, startup and rookie drafts
  practice/          practice drafts against computer leaguemates (docs/PRACTICE.md)
  report/            the post-draft report: grades, power ranking, season odds
  backtest/          replaying past drafts with the advice (docs/BACKTEST.md)
  sanity/            simulated drafts that flag silly advice rosters (docs/SANITY.md)
  waivers/           the waiver helper and its backtest (docs/WAIVERS.md)
  inseason/          hourly in-season Sleeper captures (docs/CAPTURES.md)
  transactions/      League page: trades and pickups graded, what if, lineup regret,
                     manager profiles, draft vs reality (docs/TRANSACTIONS.md)
  luck/, playoffodds/, powerrank/
                     League page: schedule luck, playoff odds, power rankings
  showcase/          the numbers behind /app/stats/ and /app/strategies/
  jobs/              the PC job queue (`ontheclock jobs run`)
  accounts.py, signin.py, account_data.py, imports.py, sealing.py
                     accounts and keys, Google sign-in, what is kept per account,
                     imported league drafts, encryption at rest (docs/SECURITY.md)
  monitor.py         the server's own health alerts (docs/MONITORING.md)
  model_upload.py    swapping in new models without a deploy (docs/DEPLOY.md)
  sealed.py          the sealed final-test drafts
  workers.py         the process pool for advice, the backtest and the sanity check
  privacy.py         the exclusion list: accounts that asked not to be profiled
  main.py            app factory, /healthz
  config.py          settings from ONTHECLOCK_* environment variables
  cli.py             `ontheclock` command: wires in each command group's own module
  sleeper_cli.py     `ontheclock sleeper ...` (watch, record, crawl, predict, projections...)
  admin_cli.py, models_cli.py
                     `ontheclock admin ...` (accounts, new-secret, models)
tests/
  unit/              fast tests, no network (Sleeper is mocked with respx)
  live/              opt-in tests against the real Sleeper API
  espn_live/         the server the nightly ESPN mock draft test runs (docs/ESPN_MOCK_TEST.md)
  chaos/             server restarts and outages in the middle of a draft (a CI job)
  load/              how many drafts one server handles (docs/CAPACITY.md)
  fixtures/          Sleeper JSON responses (one folder per scenario) and ESPN recordings
```

## Configuration

All settings are environment variables with the `ONTHECLOCK_` prefix (a local `.env`
file works too). See `src/ontheclock/config.py`.

| Variable | Default | |
|---|---|---|
| `ONTHECLOCK_ENVIRONMENT` | `local` | `local`, `test` or `production` |
| `ONTHECLOCK_LOG_LEVEL` | `INFO` | |
| `ONTHECLOCK_SLEEPER_BASE_URL` | `https://api.sleeper.app/v1` | |
| `ONTHECLOCK_ACCOUNTS_DB` | none | The SQLite file of user accounts (invite only; created if missing). Each account sends its own key (`Authorization: Bearer otc_...`, or in the channel's hello) and has its own limits. On Railway it must be on the volume: `/data/accounts.sqlite3`. See `docs/DEPLOY.md` |
| `ONTHECLOCK_DATA_KEY` | none | Seals imported league drafts and Google sign-in emails and ids at rest (AES-256-GCM; at least 32 characters, from `ontheclock admin new-secret`). Keep it in the host's variables, never on the volume. In production no imports are kept without it and `ONTHECLOCK_IMPORT_SALT` |
| `ONTHECLOCK_IMPORT_SALT` | none (a file beside the imports) | Hex secret that imported drafts' league and manager ids are hashed with (`ontheclock admin new-secret --hex`). Required in production for imports to be kept |
| `ONTHECLOCK_CONNECTOR` | `owner` | The Claude connector at `/mcp` (docs/CONNECTOR.md): `owner` lets the operator's own account (an `ONTHECLOCK_ADMIN_EMAILS` email) connect Claude to it, and works only with Google sign-in and a public address; `off` is the kill switch. Any other value stops startup |
| `ONTHECLOCK_ADMIN_TOKEN` | none | Turns on `/api/v1/admin/accounts` for `ontheclock admin accounts ...`. Not set: those routes don't exist. At least 32 characters in production, and not the same as the API token. It can't read drafts |
| `ONTHECLOCK_USAGE_COUNTS` | on | Notes which parts of the app each account used on which day, for totals only (needs the accounts file). `off`: nothing new is noted; what is kept is still deleted on time. See `docs/DEPLOY.md`, "Usage counts" |
| `ONTHECLOCK_STATUS_TOKEN` | none | Hides `/healthz`'s details (commit, models, `liveDrafts`, alerts): without this token, or the admin or models token, it answers only `{"status": "ok"}`. Not set: the details are public. At least 32 characters in production, and not the same as the API token. See `docs/MONITORING.md` |
| `ONTHECLOCK_API_TOKEN` | none | One shared key for the operator (local use, or beside accounts). **In production the API needs accounts or this token**: with neither (or with the token left blank) it answers 503 and only `/healthz` works. In production it must be at least 32 characters, or the server refuses to start. |
| `ONTHECLOCK_API_REQUESTS_PER_MINUTE` | `240` | Per account (per client address for the shared token); over it the API answers 429 with `Retry-After`. Sized for a client that asks for the board every second or two and for predictions after each pick |
| `ONTHECLOCK_LIVE_DRAFTS_PER_ACCOUNT` | `3` | Live drafts one account may have the server follow at once (1 to 20); one more answers 429. A draft counts while the account watches it and for `LIVE_IDLE_SECONDS` after |
| `ONTHECLOCK_CHANNEL_CONNECTIONS_PER_ACCOUNT` | `6` | Live channels one account may hold |
| `ONTHECLOCK_DASHBOARD_DIR` | none (`/app/dashboard` in the image) | The built phone dashboard, served at `/app/` with its own Content-Security-Policy; `/` redirects there |
| `ONTHECLOCK_EARLIER_ASSETS_DIR` | none (`/data/earlier_assets` in the image) | Where earlier versions' script files are kept, so pages opened before an update go on working. Not set: nothing is kept. See `docs/DEPLOY.md` |
| `ONTHECLOCK_PLAYER_PICTURES` | `true` | Player pictures and team logos come from ESPN's and Sleeper's image servers. `off` drops both from the dashboard's Content-Security-Policy, so none are requested and players show letters |
| `ONTHECLOCK_FRONT_RESULTS` | `false` | Lets the public front page show the replay results (championships, playoffs). `/auth/me` carries it as `frontResults`; off, the page shows no numbers except the lineup one. Turn it on only after the results are rerun on the finished 2026 season |
| `ONTHECLOCK_SLEEPER_CALLS_PER_MINUTE` | `600` | Budget for every Sleeper call the server makes, all users together (at most 840, because the shared burst of 60 is added to it and the sum stays under 900; Sleeper blocks an IP above 1,000). Per process: with several workers or replicas behind one address, divide it by their number |
| `ONTHECLOCK_SLEEPER_PAGE_WAIT_SECONDS` | `8` | How long a League page's first Sleeper call waits for its turn before the page is refused; once it has had one, its other calls wait up to twice this. At most 12 |
| `ONTHECLOCK_SLEEPER_MAX_WAIT_SECONDS` | `5` | A Sleeper call that would wait longer than this for its turn fails (the API answers 503) instead of queueing |
| `ONTHECLOCK_SLEEPER_SHARE_READS` | `true` | The season pages and phone alerts keep Sleeper's repeated answers for a short time (the week 60 s, a username's id 1 h, league members 1 day, league, rosters, matchups and transactions 20 s) and requests for the same thing share one call; `false` makes every page ask Sleeper itself |
| `ONTHECLOCK_SLEEPER_BACKGROUND_SHARE` | `0.3` | The part of the Sleeper budget that one-off lookups may use. The rest is kept for following live drafts |
| `ONTHECLOCK_SLEEPER_TIMEOUT_SECONDS` | `10` | How long one Sleeper call may take |
| `ONTHECLOCK_SLEEPER_RETRY_BACKOFF_SECONDS` | `0.5` | Wait before the first retry of a failed Sleeper call; doubles per retry |
| `ONTHECLOCK_MAX_LIVE_DRAFTS` | `15` | Drafts followed at once. Lowered automatically if the live part of the Sleeper budget can't pay for that many (a draft the server polls costs about 54 calls a minute: docs/CAPACITY.md). Drafts that have not started take no place |
| `ONTHECLOCK_MAX_FED_DRAFTS` | `100` | Drafts followed at once that an extension feeds (about 1.4 calls a minute each), apart from `ONTHECLOCK_MAX_LIVE_DRAFTS`. When a limit is full, the account holding most places gives up its least recently used one for an account holding fewer. See `docs/CAPACITY.md` |
| `ONTHECLOCK_LIVE_IDLE_SECONDS` | `300` | A followed draft nobody has asked about for this long is dropped |
| `ONTHECLOCK_LIVE_READY_TIMEOUT_SECONDS` | `15` | How long the first request for a draft waits for the first full read before it is told to come back |
| `ONTHECLOCK_MODELS_DIR` | none | Folder written by `predict train --out`. Without it the server follows drafts but has no predictions |
| `ONTHECLOCK_PREDICTION_RUNS` | `3000` | Simulated drafts per availability report (100 to 100,000) |
| `ONTHECLOCK_PREDICTION_WORKERS` | `2` | Simulations running at once; each uses one processor core while it runs |
| `ONTHECLOCK_PREDICTION_ROOM_LIST` | `true` | For a seat on autopick, rank players by the draft room's own list where it can be read (Sleeper drafts, with `ONTHECLOCK_ADVICE_PROJECTIONS=sleeper`) |
| `ONTHECLOCK_PLANNER_SECONDS` | `12` | How long the whole-draft planner may take to reorder the advice for a pick on the clock in a snake redraft (docs/ARCHITECTURE.md). `0` turns it off |
| `ONTHECLOCK_PREDICTION_TIMEOUT_SECONDS` | `10` | How long a request waits for its report before it is told to ask again |
| `ONTHECLOCK_PROFILE_EXCLUSIONS_FILE` | (none) | The list of accounts that asked not to be profiled (`sleeper exclude --exclusions` writes it). Served predictions use past drafts only if this is set; the file may not exist yet. The Docker image sets it to `/data/profile_exclusions` (and the salt to `/data/profile_salt`) when no deploy brought a list |
| `ONTHECLOCK_PROFILE_SALT_FILE` | (none) | The secret the exclusion list is hashed with, if it is not in `ONTHECLOCK_PROFILE_SALT`. Must be the one the list was written with |
| `ONTHECLOCK_HISTORY_SEASONS` | `3` | Earlier seasons of a league read for starting styles (0 to 5; 0 turns past drafts off) |
| `ONTHECLOCK_HISTORY_TIMEOUT_SECONDS` | `180` | Reading one draft's past drafts is given up after this long |
| `ONTHECLOCK_CHANNEL_CONNECTIONS` | `300` | Live channels (websockets) open at once, all clients together |
| `ONTHECLOCK_CHANNEL_CONNECTIONS_PER_CLIENT` | `20` | Live channels one client address may hold |
| `ONTHECLOCK_PREDICTION_PER_CLIENT` | `2` | Simulations one client address may have running or waiting at once (1 to 64). Raise it if a proxy makes every client look like one address |
| `ONTHECLOCK_ADVICE_PROJECTIONS` | `off` | `sleeper`: give pick advice, from Sleeper's season projections (an endpoint outside its published API). `off`: no advice |
| `ONTHECLOCK_SLEEPER_PROJECTIONS_URL` | `https://api.sleeper.com` | Where those projections are read |
| `ONTHECLOCK_ADVICE_CONSENSUS` | `off` | `owner`: mix FantasyPros' expert ranks into the projections the operator's own drafts are advised on; `all`: the same as `owner`, refused with open sign-up; `true`/`false` = `all`/`off` (below) |
| `ONTHECLOCK_ADVICE_CONSENSUS_WEIGHT` | `0.25` | The ranks' share of that mix (0 to 1) |
| `ONTHECLOCK_ADVICE_PROJECTIONS_HOURS` | `6` | How long a season's projections are used before they are read again (up to 168) |
| `ONTHECLOCK_IN_SEASON_FORM` | `true` | On the live Sleeper waiver and trade pages, value the weeks after this one from this season's games. `false`: from the season projection, which Sleeper leaves at its draft-day value (docs/WAIVERS.md) |
| `ONTHECLOCK_LEAGUE_WARM_UP` | `true` | After a start, in the regular season, read once in the background what the first Waivers or Lineup page would (projections, weekly stats, schedule, ESPN's week). `false`: the first page reads them itself |
| `ONTHECLOCK_ADVICE_WORKERS` | `1` | Advice calculations at once. 1: a thread of this process. 2 or more: that many worker processes (about 80 MB each), so advice can use more than one core. 0: one per core this process may use, at most 4. See `docs/CAPACITY.md` |
| `ONTHECLOCK_MAX_ADVISED_DRAFTS` | 100 per advice worker, at most 300 | Snake drafts that get advice at once. A draft keeps its place until it ends (reloads and restarts too); one without a place keeps its live board, is told "Busy right now" and asks again every 30 s. Auctions need none. 0: no limit. See `docs/CAPACITY.md` |
| `ONTHECLOCK_ADVICE_TIMEOUT_SECONDS` | `10` | How long a request waits for its advice before it is told to ask again |
| `ONTHECLOCK_ADVICE_PER_CLIENT` | `4` | Advice calculations one client address may have running or waiting at once (1 to 64) |
| `ONTHECLOCK_RESEARCH_DIR` | none | The folder a research run filled. Its findings are applied to pick advice once they pass the check of a researched board; the server only reads it. Without it advice is from the projections alone |
| `ONTHECLOCK_RESEARCH_MAX_AGE_DAYS` | `21` | Findings dated longer ago than this are not used (1 to 366) |
| `ONTHECLOCK_ESPN_MAX_FEEDS` | `200` | ESPN drafts followed at once, all clients together |
| `ONTHECLOCK_ESPN_FEEDS_PER_CLIENT` | `4` | ESPN feeds one account (or address, with the shared token) may hold; a fifth replaces its oldest. Each feed is also one of the account's live drafts |
| `ONTHECLOCK_ESPN_GIVE_UP_SECONDS` | `1800` | An ESPN feed that hears nothing for this long is ended |
| `ONTHECLOCK_ESPN_PLAYER_LIST` | `true` | Read Sleeper's player list (about 5 MB, at most once a day) to match ESPN players to Sleeper's and for dynasty players' ages (off: no ages in dynasty advice) |
| `ONTHECLOCK_ESPN_INJURY_NEWS` | `true` | On ESPN leagues, use Sleeper's injury news where it is newer than the last ESPN read (docs/WAIVERS.md) |
| `ONTHECLOCK_ESPN_PROJECTION_AVERAGE` | `true` | On ESPN leagues, average ESPN's projection for this week with Sleeper's, in the league's scoring (docs/WAIVERS.md) |
| `ONTHECLOCK_SLEEPER_PROJECTION_AVERAGE` | `true` | In Sleeper leagues, the Lineup tab and the kickoff alert use the average of Sleeper's and ESPN's projection for this week; the server reads ESPN's public page itself (docs/LINEUP.md). Off, or ESPN unreachable: Sleeper's alone |
| `ONTHECLOCK_RAIN` | `true` | In the Lineup tab, its phone alerts and the win odds, count players at an open-air game with rain forecast for less (docs/LINEUP.md, "Rain"); the server reads NOAA's HRRR files itself. Off: no forecast is read and nothing changes |
| `ONTHECLOCK_SCHEDULE_FALLBACK` | `true` | With the NFL schedule file unreadable and no saved copy of it, take the week's kickoffs from Sleeper's scores feed (docs/ALERTS.md). Off: no schedule then, so no alerts, as before |
| `ONTHECLOCK_ESPN_WAIVER_FORM` | `true` | On ESPN league pages, value kickers and defenses in later weeks from this season's games and use the lower move floor. Needs `ONTHECLOCK_IN_SEASON_FORM` (docs/WAIVERS.md) |
| `ONTHECLOCK_LIVE_NEWS` | `false` | Live news checks between picks. **Costs money when on**: a cheap model searches the web for news on the players likely to be advised at a user's next pick, on the account of the `ANTHROPIC_API_KEY` variable. Stays off without `ONTHECLOCK_LIVE_NEWS_DIR` or a key. See `docs/ARCHITECTURE.md` ("Live news checks") and `docs/SECURITY.md` |
| `ONTHECLOCK_LIVE_NEWS_DIR` | none | Where the checks keep their spend (`spend.json`, so a restart doesn't reset the caps) and findings (`findings.jsonl`) |
| `ONTHECLOCK_LIVE_NEWS_DRAFT_CAP` | `0.25` | Dollars one draft's checks may cost |
| `ONTHECLOCK_LIVE_NEWS_ACCOUNT_DAY_CAP` | `0.5` | Dollars one account's checks may cost in a day (UTC) |
| `ONTHECLOCK_LIVE_NEWS_DAY_CAP` | `2` | Dollars all checks may cost in a day (UTC) |
| `ONTHECLOCK_LIVE_NEWS_MONTH_CAP` | `20` | Dollars all checks may cost in a month (UTC) |
| `ONTHECLOCK_MODELS_TOKEN` | none | Lets the operator's PC replace the server's models (`/api/v1/admin/models`, `ontheclock admin models`) and nothing else. Set by `deploy/model-promote-task.ps1 -Action Register`. See `docs/DEPLOY.md` ("New models without a deploy") |
| `ONTHECLOCK_MODEL_UPLOADS` | `false` | Whether the models folder may be replaced through `/api/v1/admin/models`. The image's entrypoint turns it on when the models are the copy kept on the volume |
| `ONTHECLOCK_DEPLOYED_COMMIT` | none | The commit `/healthz` reports, set by the image's entrypoint from the deploy bundle; anything but a hex commit id is ignored |
| `ONTHECLOCK_CAPTURES_DIR` | none (`/data/captures` in the image) | Where the hourly in-season Sleeper captures are kept. Not set: nothing is captured. See `docs/CAPTURES.md` |
| `ONTHECLOCK_REWIND_DIR` | none (`/data/rewind` in the image) | Where draft rewinds keep each season's files (Sleeper's projections and stats, and the operator's pack). Not set: rewinds answer 503. See `docs/REWIND.md` |
| `ONTHECLOCK_KEPT_DIR` | none (`/data/kept` in the image) | Where copies of Sleeper's season projections and player list are kept, used after a restart. Not set: nothing is kept. See `docs/DEPLOY.md` |
| `ONTHECLOCK_TRY_DRAFT_PACK` | `false` | Make the saved answers of the try-draft in quiet time (needs `ONTHECLOCK_KEPT_DIR`, pick models and advice). See `docs/PRACTICE.md` |
| `ONTHECLOCK_STORY_AI` | `false` | Claude's version of the weekly recap. **Costs money** when on, on the Anthropic account of `ANTHROPIC_API_KEY`; stays off without `ONTHECLOCK_STORY_DIR` and a key. See `docs/STORY.md` |
| `ONTHECLOCK_STORY_DIR` | _(unset)_ | Where the written recaps and what they cost are kept |
| `ONTHECLOCK_STORY_MODEL` | `claude-haiku-5-5` | The model that writes them |
| `ONTHECLOCK_STORY_WEEK_CAP` | `0.50` | Most dollars for one league's week, both styles together |
| `ONTHECLOCK_STORY_ACCOUNT_DAY_CAP` | `1` | Most dollars for one account in a day |
| `ONTHECLOCK_STORY_DAY_CAP` | `3` | Most dollars in a day, everyone together |
| `ONTHECLOCK_STORY_MONTH_CAP` | `20` | Most dollars in a month, everyone together |
| `ONTHECLOCK_OWN_WEEK_DIR` | none (`/data/own_week` in the image) | Where the files behind the stand-in for Sleeper's weekly numbers are kept (about 150 MB). Not set: no stand-in. See `docs/WAIVERS.md` |
| `ONTHECLOCK_WEEKLY_SOURCE` | `auto` | This week's numbers on the Sleeper League pages: `auto` (Sleeper's; the stand-in, for the owner, when they can't be read), `sleeper` or `own` |
| `ONTHECLOCK_CAPTURES_MAX_MB` | `300` | The most the captures may take on disk |
| `ONTHECLOCK_CAPTURES_MIN_FREE_MB` | `100` | Captures stop saving when the disk has less than this left |
| `ONTHECLOCK_LIVE_DAY_DATES` | `2027-01-03,2027-01-10` | Days (Eastern) whose live scores are kept whole for tests, comma separated; empty: none. Needs the captures folder |
| `ONTHECLOCK_STATS_PUBLIC` | `false` | Opens `GET /api/v1/stats` and `GET /api/v1/strategies` (the stats and strategies pages' data) to callers without a key. Nothing else is opened |
| `ONTHECLOCK_SEARCH_LISTING` | `false` | Lets search engines list the pages anyone can read, under `ONTHECLOCK_PUBLIC_URL` only, which must then be the site's own address ([DEPLOY.md](../docs/DEPLOY.md#being-found-on-google-and-bing)). Off: every answer says "noindex" |
| `ONTHECLOCK_PUBLIC_URL` | none (`https://` + `RAILWAY_PUBLIC_DOMAIN` if set) | This server's own address: where Google sends people back after sign-in, and the only origin that may use a sign-in cookie |
| `ONTHECLOCK_GOOGLE_CLIENT_ID` | none | The Google OAuth client's id. With the secret and `ONTHECLOCK_ACCOUNTS_DB` it turns on Sign in with Google (`docs/DEPLOY.md`) |
| `ONTHECLOCK_GOOGLE_CLIENT_SECRET` | none | The Google OAuth client's secret |
| `ONTHECLOCK_YAHOO_CLIENT_ID` | none | The Yahoo developer app's client id. With the secret, `ONTHECLOCK_ACCOUNTS_DB`, `ONTHECLOCK_DATA_KEY` and a public address, people can connect Yahoo leagues once the `yahoo_leagues` feature is on (`docs/YAHOO_SEASON.md`) |
| `ONTHECLOCK_YAHOO_CLIENT_SECRET` | none | The Yahoo developer app's client secret |
| `ONTHECLOCK_YAHOO_API_URL` | Yahoo's own | Where Yahoo's Fantasy API answers. Changed only in tests |
| `ONTHECLOCK_YAHOO_LOGIN_URL` | Yahoo's own | Where Yahoo's sign-in answers. Changed only in tests |
| `ONTHECLOCK_YAHOO_CALLS_PER_MINUTE` | `60` | Calls to Yahoo's Fantasy API a minute, all users together (0 to 600) |
| `ONTHECLOCK_ADMIN_EMAILS` | none | Comma-separated emails of the operator: they may always sign in, and only they see the admin page (`/admin`), where the invite list is kept |
| `ONTHECLOCK_FEATURES` | none | Feature switches (docs/DEPLOY.md, "Feature switches"): `name=level` pairs such as `stand_in=off`. Levels: `off` (always wins), `owner`, `chosen` (the owner and accounts ticked on `/admin`), `all`; none wider than the feature allows. A feature not named keeps its default. A wrong name or level stops startup |
| `ONTHECLOCK_ESPN_LINEUP_NOTICE` | none | What someone reads and agrees to before the first ESPN lineup change (docs/LINEUP.md): plain text, a blank line between paragraphs, at most 6000 characters. Written by the owner and kept out of this repository. None: the button never shows. Changing it asks everyone again |
| `ONTHECLOCK_SIGNUP` | `invite` | `invite`: only the operator's emails and the invite list may sign in with Google. `open`: anyone, up to the two caps below (invited people and the operator skip them). In production `open` needs `ONTHECLOCK_DATA_KEY`. See docs/DEPLOY.md, "Opening sign-up to anyone" |
| `ONTHECLOCK_MAX_ACCOUNTS` | `200` | With open sign-up, accounts in all after which new people are told it is full (1 to 5000) |
| `ONTHECLOCK_NEW_ACCOUNTS_PER_DAY` | `50` | With open sign-up, new accounts per UTC day (1 to 5000) |
| `ONTHECLOCK_FORGET_AFTER_DAYS` | `0` (off) | Remove accounts from open sign-up that nothing has used for this many days (300 to 3650; 400 suggested). See `docs/DEPLOY.md`, Unused accounts |
| `ONTHECLOCK_LEAGUE_COPIES_TOTAL_MB` | `50` (20 on a volume of 1 GB or less) | The most the saved ESPN league pages hold in all (MB); when full the account using the most gives up its oldest read |
| `ONTHECLOCK_ESPN_UPLOADS_TOTAL_MB` | `40` | The most the ESPN uploads kept in memory (for newer injury news) hold in all (MB) |
| `ONTHECLOCK_ESPN_LEAGUES_IN_MEMORY` | `150` | How many ESPN leagues stay in memory; past it the league unused for longest leaves memory and comes back from its saved copy on the next page or alert |
| `ONTHECLOCK_ESPN_LEAGUES_MEMORY_MB` | `120` | The most the ESPN leagues in memory may take in all (MB), worked out from the size of what was sent; same effect as the count, whichever is reached first |
| `ONTHECLOCK_ESPN_NUMBERS_TOTAL_MB` | `20` | The most the dated copies of ESPN's numbers hold in all (MB); kept for the operator's account only while sign-up is open |
| `ONTHECLOCK_IMPORTS_ACCOUNT_MB` | `10` (3 on a volume of 1 GB or less) | The most the shared past drafts of one account hold (MB) |
| `ONTHECLOCK_IMPORTS_TOTAL_MB` | `100` (20 on a volume of 1 GB or less) | The most the shared past drafts of all accounts hold (MB) |
| `ONTHECLOCK_IMPORTS_MIN_FREE_MB` | `100` | Nothing new is saved to the shared past drafts with less than this free on the disk (MB); a reserve of the account share is also held back for deleting |
| `ONTHECLOCK_EXTENSION_IDS` | the store extension's id | Comma-separated ids of the browser extensions sign-in may hand a session to |
| `ONTHECLOCK_PRACTICE_MAX_DRAFTS` | `60` | Practice drafts held at once (memory only; no platform calls). See `docs/PRACTICE.md` |
| `ONTHECLOCK_PRACTICE_PER_CLIENT` | `2` | Practice drafts one account may have; a new one past this replaces its oldest |
| `PORT` | `8000` | Set by Railway; only read by the Docker image |
| `FORWARDED_ALLOW_IPS` | `*` in the image | Which proxies may report the client's address. Fine behind Railway; set it to the proxy's address if the port is ever exposed directly |
| `ONTHECLOCK_CLIENT_IP_HEADER` | `X-Real-IP` in the image, none otherwise | The header the host's own proxy sets to the client's address (Railway's edge always overwrites `X-Real-IP`). The wrong-key and per-address limits count it, not the first `X-Forwarded-For` entry, which the client writes. Elsewhere, set it to your proxy's header, or unset it |

For deploying and accounts, follow `docs/DEPLOY.md`. For a shared token on your own
computer, choose a long random one, for example `uv run ontheclock admin new-secret`,
and set it in the host's settings (Railway: the service's Variables tab). Never commit it.
With a token set locally:

```bash
curl -H "Authorization: Bearer $ONTHECLOCK_API_TOKEN" http://127.0.0.1:8000/api/v1/sleeper/drafts/<draft_id>/context
```
