# Deploying OnTheClock to Railway

This puts the server (the API, the live channel and the phone dashboard) on
[Railway](https://railway.com), where Sleeper can be reached and your phone can use it
from anywhere. It is written for Windows PowerShell, run from the repository folder.

What you end up with:

* one Railway service built from `backend/Dockerfile` (it also builds the dashboard),
  served at `https://<name>.up.railway.app`, with its settings kept in
  `.railway/railway.ts` (see [Railway settings](#railway-settings));
* a small volume at `/data` that holds the accounts file and the models the last deploy
  from your PC brought;
* automatic deploys of `main` after every merge whose checks all pass, once you add one
  GitHub secret (see [Automatic deploys](#automatic-deploys)).
* **invite-only accounts** (until you open sign-up, see
  [Opening sign-up](#opening-sign-up-to-anyone)): only someone you give a key to, or
  invite, gets in. At first that is only you.

## After time away: one command

From the repository folder on your PC:

```powershell
git checkout main; git pull --ff-only; powershell -ExecutionPolicy Bypass -File .\deploy\home-setup.ps1
```

`home-setup.ps1` updates the clone and the backend, registers the PC tasks and the daily
news task, rebuilds the extension, queues the waiting training jobs (`deploy/pc-jobs`)
and, after asking, sets the two keys of step 5 if they are missing. It ends with what only
you can do. It is safe to run again.

Once the job runner task is registered it keeps the other PC tasks registered and queues
new files of `deploy/pc-jobs` by itself, and the daily news and snapshot tasks run the
latest code (`deploy/pc-tasks.json`; backend README, "The PC looks after itself"), so
`home-setup.ps1` is needed once more after this change and then only for the keys and the
steps only you can do. Create `data\tasks\OFF` to pause that.

Trust: the task list and the task scripts come from `main`, and the job runner tick registers
whatever `main` lists, so anything merged to `main` runs on this PC unattended, as you and
without admin rights. Jobs have their own allowlist; the task scripts do not. The safeguard
is who can merge, so keep merging to the reviewed flow.

## What it costs

Prices as of December 2026 ([Railway pricing](https://docs.railway.com/pricing/plans)):

| Plan | Price | Includes | Limits that matter here |
|---|---|---|---|
| Trial (new accounts) | $0 | a one-time $5 credit | 1 GB RAM, 0.5 GB volume |
| Free | $0, no card | $5 of usage a month | 0.5 GB RAM, 1 vCPU, 0.5 GB volume |
| Hobby | $5 a month | $5 of usage a month | 5 GB volume; you pay usage above $5 |

Usage is billed by the second: RAM $10 per GB-month, CPU $20 per vCPU-month, volume
$0.15 per GB-month, traffic $0.05 per GB. This server is idle almost all the time, so
expect roughly **$2-4 a month of usage** (most of it is the RAM the process keeps while
it waits), which the Free plan's $5 covers. During a live draft it uses more CPU for a
few hours, which is cents. **Start on Trial/Free; you need Hobby only if the server
runs out of memory** (Railway shows "OOM" in the deploy logs) or a month's usage goes
past $5. Nothing here signs you up for anything paid.

On Free, set `ONTHECLOCK_PREDICTION_WORKERS=1` (step 5) so only one simulation runs at
a time and memory stays under 0.5 GB.

## One-time setup

### 1. Install Node.js and the Railway CLI

The deploy script needs [Node.js](https://nodejs.org) 22.6 or newer (Railway's CLI uses
it to read `.railway/railway.ts`; take 24, as support for 22 ends in April 2027) and the
Railway CLI 5.80.5 or newer:

```powershell
node --version
npm install -g @railway/cli
railway --version
```

### 2. Create a Railway account and sign in

Sign up at <https://railway.com> (signing in with GitHub is easiest). Skip any prompt to
add a card. Then:

```powershell
railway login
```

### 3. Create the project and the service

On <https://railway.com/dashboard>:

1. **New Project**, then **Empty Project**. Rename it `OnTheClock` (top left).
2. In the project, **Create**, then **Empty Service**. Open the service, **Settings**,
   and rename it `ontheclock` (any name works: the script deploys to the service this
   folder is linked to).
3. Leave the service's **Source** unconnected (if you connected the GitHub repo,
   disconnect it in **Settings**, **Source**). You deploy from your PC with the script
   (step 7), because the prediction models are on your PC and never go to GitHub: a
   build from GitHub would replace the running server with one that has no models.

Then link your repository folder to it:

```powershell
cd "C:\path\to\OnTheClock"
railway link      # pick the OnTheClock project, the production environment, the ontheclock service
```

### 4. Add the volume

In the service: right-click (or the **+** menu) and **Attach Volume**, mount path
`/data`. The server keeps the accounts file there, so they survive deploys and restarts.

### 5. Set the variables

Make the admin token first. It lets you create and remove accounts; keep it in your
password manager:

```powershell
backend\.venv\Scripts\ontheclock.exe admin new-secret
```

In the service, **Variables**, then **Raw Editor**, paste (with your token):

```
ONTHECLOCK_ACCOUNTS_DB=/data/accounts.sqlite3
ONTHECLOCK_ADMIN_TOKEN=<the secret you just made>
ONTHECLOCK_ADVICE_PROJECTIONS=sleeper
ONTHECLOCK_PREDICTION_WORKERS=1
```

Leave `ONTHECLOCK_API_TOKEN` unset: accounts replace it on the server.

The Claude connector (docs/CONNECTOR.md) needs no variable: it turns on by itself for the
owner once Sign in with Google (steps 10 and 11), `ONTHECLOCK_PUBLIC_URL` and
`ONTHECLOCK_ADMIN_EMAILS` are set. To turn it off, set `ONTHECLOCK_CONNECTOR=off`; the
kill switch needs no deploy beyond the restart that follows a variable change. The image already
sets `ONTHECLOCK_ENVIRONMENT=production` and serves the dashboard.

Optional, for predictions that use managers' past drafts: deploy with `-Exclusions`
(step 7) and also add `ONTHECLOCK_PROFILE_SALT=<the contents of
%USERPROFILE%\.ontheclock\profile_salt>`. Without both, the server predicts from the
draft alone.

Imported league drafts (a private league's past seasons, sent by the extension) are
kept only **sealed** in production, with two secrets that live in Railway's variables and
never on the volume. Without them the server keeps none (it says so in its log) and
works as before. To set them, from the repository root in PowerShell, once (the secrets
go straight to Railway and are never shown; the server restarts once):

```powershell
backend\.venv\Scripts\ontheclock.exe admin new-secret | railway variable set ONTHECLOCK_DATA_KEY --stdin --service OnTheClock
backend\.venv\Scripts\ontheclock.exe admin new-secret --hex | railway variable set ONTHECLOCK_IMPORT_SALT --stdin --service OnTheClock
```

Never change or delete them afterwards: drafts sealed with a lost key can't be read
again (the server then keeps no imports until the file is removed, and still runs).

The stats page (`<server>/app/stats/`) asks for an access key like everything else.
To show it to anyone, add `ONTHECLOCK_STATS_PUBLIC=true`: that opens only its data
(`/api/v1/stats`, the checked-in scoreboard numbers), nothing about accounts or drafts.
Remove the variable to close it again.

### 6. Give it an address

Service **Settings**, **Networking**, **Generate Domain**. You get something like
`https://ontheclock-production-1234.up.railway.app`. If it asks for a port, enter
`8080`: Railway tells the server to listen on its own `PORT`, which is 8080 (the image's
8000 is only the default for running it elsewhere).

## Deploying (first time and every update)

### 7. Run the deploy script

From the repository folder, with the models folder you want to serve:

```powershell
.\deploy\railway-deploy.ps1 -Models data\models-<the newest one>
```

The first time, and whenever `.railway/railway.ts` changes, add `-ApplyConfig`: the
script then shows what it would change on the service and asks before applying it (see
[Railway settings](#railway-settings)). Without it, the script stops before uploading
if the service's settings differ from the file.

Add `-Research <a research run folder>` once you have findings worth serving, and
`-Exclusions $HOME\.ontheclock\profile_exclusions` for past drafts (see step 5).

Before uploading, the script checks the service's settings against
`.railway/railway.ts` (`railway config plan`); the first run also installs that file's
pinned SDK into `.railway\node_modules`. Then it deploys the **committed** code at your current commit (it warns about
uncommitted edits and leaves them out), copies the models in next to it, uploads it,
and streams Railway's build log. A build takes a few minutes. It ends with "Deployed
commit ...".

If PowerShell refuses to run scripts, allow your own for this window only:
`Set-ExecutionPolicy -Scope Process RemoteSigned`.

### 8. Check it

Open `https://<your domain>/healthz`. It should say `"status":"ok"`,
`"environment":"production"`, `"models":"present"` and the commit you deployed. Until
step 9, every API call answers 401: the server is up, and closed.

Once `ONTHECLOCK_STATUS_TOKEN` is set ([MONITORING.md](MONITORING.md), "The status
token"), a browser sees only `"status":"ok"`: the rest of `/healthz` goes only to a
request with that token (or the admin or models token).

### What a deploy brings along

The models, research findings and exclusion list never go to GitHub, so only a deploy
from your PC can bring them. The server **keeps what a PC deploy brought on its volume**
(`/data/bundle`) and serves it after every deploy that brings none, such as the
automatic ones:

* `-Models`, `-Research` or `-Exclusions` given: the server uses exactly what this deploy
  brought and replaces the kept copy **whole**. Leave `-Research` out and the server has
  no research afterwards, even if an earlier deploy brought some.
* none of them given: the script says "deploying the code only", and the server keeps
  what it has.

The kept copy is made once per deploy from the PC (its `DEPLOY_ID`): Railway restarting
or redeploying the same image does not copy it again, so models uploaded since (next
section) stay. A variable set on the service (`ONTHECLOCK_MODELS_DIR`, ...) still wins
over all of this, and then models can't be uploaded.

## New models without a deploy

A newly trained models folder can go to the server without a deploy and without you:
the server takes a zip of it at `/api/v1/admin/models`, loads it the way predictions
will, and only then switches to it. It keeps the folder it replaced, for one rollback.
Models that don't load are refused and the server keeps what it had. Drafts already
being followed get the new models from their next pick on.

On your PC, a scheduled task (`deploy/model-promote-task.ps1`) checks
`data\promote\` every 15 minutes. A Claude session asks for a folder by writing a
small file there:

```json
{"id": "promote-big-2026", "models": "models-big-2026", "note": "who asked and why"}
```

The task uploads only a folder named `models-...` directly in `data\`, only if it loads
on the PC first, and skips one the server already has. Like an automatic deploy, it
waits while a draft is under way (the server's `/healthz` `liveDrafts`): the request
stays and the next run tries again. What happened goes to
`data\promote\done\<id>.json` and `data\promote\task.log`.

It also refuses a folder whose newest average-pick tables hold fewer players than a draft
takes (224), or less than three quarters of what the folder sent before it had. Such
tables make waiting look free, so a kicker can lead early
([ROOM_LIST_ADP.md](ROOM_LIST_ADP.md)); a training run warns about them in its report. To
send one all the same, for example to go back to an older folder, add
`"short_tables": true` to the request.

Then it replays 12 made-up drafts here, two in each of six leagues, with the new folder and
with the live one (found by its hash among the `models-*` folders): same seat, same rooms,
nobody's real draft. That takes about four minutes on four cores and needs Sleeper's season
projections. These drafts only find a broken folder: at 12 drafts the range is about 12
points or wider, so they can't tell which of two good folders drafts better. The folder is
refused when

* its teams come out at least 10 season points a draft worse, and more than two standard
  errors, or
* a kicker or defense leads in the first 10 rounds in at least two more drafts than with
  the live folder, or
* the drafts can't be played (no projections, an error, under half done in ten minutes).

With the live folder not on this PC, only the kickers and defenses count here. The models
that went live on 24 December 2026 fail this (51 points a draft worse than the ones before).

**What else a change needs.** It depends on what the change is, told from the two folders:

| Change | How it is known | What it needs |
|---|---|---|
| Retrain | `report.json` names the same recipe (`adp_week_decay`, `adp_kept_drafts`, `split`, `max_rounds`, `min_teams`, `max_teams`) and `archetypes.json` has the same parts (`stacks`, `leans`, `format_start`, `room_share`, `switching`) | only the 12 drafts |
| Repair | only `adp.json` differs and the request names the fault in `"repairs"` (`--repairs` on a push) | a results file of at least 1,000 drafts; refused only when its whole range is below 0 |
| New recipe | anything else (also tables changed with no fault named), or the live folder is not on this PC | a results file of at least 1,600 drafts whose whole range is above -2 |

A folder trained before the report named `adp_kept_drafts` (29 December 2026) counts as
another recipe. When the server has no models at all there is nothing to compare with, and
no results file is asked for.

The results file is `replay-proof.json` beside the folder's model files. It is not sent to
the server and is not part of the folder's hash. It names both folders' hashes, so it holds
only for that folder against the models that are live: `drafts`, `mean`, `low` and `high`
(the 95% range, season points a draft, new less live), `early_new`, `early_against`, `kind`
(`real` or `made-up`), `played_at`, `code`. To make one from made-up drafts (hours; run the
same line again to go on after a stop):

```powershell
ontheclock admin models replay data\models-<new> --against data\models-<live> --proof --drafts 1600 --server https://<your server>
```

A test on real drafts writes the same file with `ontheclock.model_proof.write_proof`.

To send a folder without any of this, add `"skip_replay": true` and a `"note"` that says
why (`--skip-replay --note "why"` on a push). To run the 12 drafts by hand, sending nothing
(`--against` names another folder than the live one):

```powershell
ontheclock admin models replay data\models-<name> --server https://<your server>
```

A rollback and the hourly resend are never refused for any of this. Sending an older
folder by hand again is a change like any other: use `rollback`, or skip with a note.

**A server that lost its models.** If the server ever starts on an empty disk, its
`/healthz` says `models: missing` and predictions get weaker until models are put back.
After each send that worked the task remembers the folder and its hash
(`data\promote\state\last-sent.json`). Once an hour it then runs
`ontheclock admin models resend`, which sends that folder again if, and only if:
`/healthz` says exactly `missing` (no answer, `unknown` or an older server: nothing is
sent), no draft is under way, the folder still exists with the same hash (a changed or
half-deleted folder is never sent; the log says so), no try was made today (one a day,
whether it worked or not), and the server has not turned this very folder down (it is
then not sent again). Each run logs one line in `data\promote\task.log`. Between those
hourly runs the 15-minute runs start no Python. The first time after this was added
nothing is remembered: the log says so once a day and names what to do once, which is
to write a request for the folder the server uses now (the next run sees it is already
live and remembers it):

```powershell
Set-Content "data\promote\again.json" '{"id": "again", "models": "models-<name>"}'
```

If the server has other models than the remembered ones (a rollback, or a send from
elsewhere), the hourly run follows the server: it remembers the `models-*` folder here
with the server's hash, or forgets the memory when there is none. A send that went
through also clears an earlier "turned down" note.
Copying the PC's `data\server-captures` back is a separate matter ([CAPTURES.md](CAPTURES.md)).

It uses its own token, `ONTHECLOCK_MODELS_TOKEN`, which can replace models and nothing
else. **Set it up once**, from your repository folder (the one linked to Railway):

```powershell
.\deploy\setup-pc.ps1 -Action Register
```

`setup-pc.ps1` registers all the PC tasks in one go: the job runner
(`job-runner-task.ps1`), this model promote task, the daily copy of the server's
in-season captures (`captures-task.ps1`, [CAPTURES.md](CAPTURES.md)) and the Sleeper
snapshot (`snapshot-task.ps1`). It stops at the first one that fails and is safe to run again.
`.\deploy\model-promote-task.ps1 -Action Register` sets up this task alone.

For the model promote task, Register makes the token, sets it on the Railway service (Railway restarts the server once),
keeps a copy encrypted for your Windows user only, and registers the task. No secret is
printed, typed or committed. `-Action Show` shows the plan without changing anything;
`-Action RunNow` acts on waiting requests at once; `-Action Unregister` removes the task.

By hand, with the token in `ONTHECLOCK_MODELS_TOKEN` (or the admin token):

```powershell
backend\.venv\Scripts\ontheclock.exe admin models status   --server https://<your domain>
backend\.venv\Scripts\ontheclock.exe admin models push data\models-<name> --server https://<your domain>
backend\.venv\Scripts\ontheclock.exe admin models rollback --server https://<your domain>
```

`/healthz` says `"models":"present"` once the new folder is live.

How many drafts one server handles on the free plan, and what limits it:
[CAPACITY.md](CAPACITY.md).

## Kept copies of Sleeper's data

The server holds Sleeper's season projections and player list in memory, and saves a
compressed copy of each good read to `/data/kept` on the volume (`ONTHECLOCK_KEPT_DIR`;
the image sets it). After a restart the copies are used at once while a fresh read is
made, so a Sleeper outage does not leave an ESPN draft without advice. Two seasons and
one list are kept, a few megabytes at most. It is public data: no accounts, leagues or
keys. Deleting the folder is safe.

## Scripts of earlier versions

Each build gives its script files new names, and a page opened before an update asks for
the old ones when a part of it is first used. So each start copies its scripts to
`/data/earlier_assets` on the volume (`ONTHECLOCK_EARLIER_ASSETS_DIR`; the image sets it),
and `/app/assets/` answers from there for a file the new build no longer has. A running
server dates its own again once a day, so the 7 days start when its version is replaced: a
file no server has used for 7 days is removed, and the oldest first above 28 MB on disk
(one version is about 3 MB of files and 4 on disk, as most are small). With under 200 MB
free, those older than 2 days go too ([CAPACITY.md](CAPACITY.md#what-is-on-the-volume)). Only scripts and style sheets, never pages. Deleting the folder is safe.

## The stand-in for Sleeper's weekly numbers

The server also keeps about 150 MB of public nflverse, ffopportunity and DynastyProcess
files in `/data/own_week` (`ONTHECLOCK_OWN_WEEK_DIR`; the image sets it), fetched from
August to February. A refresh replaces files rather than adding them, so it runs when the
free disk plus what this folder already holds is at least 260 MB and at least 100 MB is free
(the volume is 500 MB; asking for 500 MB free never passed after the first run, #859). A
refusal is logged with both numbers. `/healthz` shows `weeklyFiles`: `off` (March to July, or
no folder), `ok`, or `late` when the last fully successful refresh is over 36 hours old
(`late` opens a server alert, [MONITORING.md](MONITORING.md)). `ONTHECLOCK_WEEKLY_SOURCE=sleeper`
turns it off. See [WAIVERS.md](WAIVERS.md), "This week's numbers without Sleeper".

## Automatic deploys

After a merge to `main`, GitHub deploys the new code by itself
(`.github/workflows/deploy.yml`, which runs `deploy/ci-deploy.sh`). A deploy that fails
or rolls back opens a `deploy-alert` issue, and you are emailed if it stays open for 3 hours
([MONITORING.md](MONITORING.md)). The steps:

1. it picks what to deploy: the **newest commit on main whose checks have all passed**,
   at or after the merged commit (`deploy/deploy_target.py`). It waits (an hour at
   most) while the merged commit's checks run, and deploys nothing if one failed. A commit
   with a cancelled check is never deployed itself, but while newer commits are still
   being checked the run waits for one of those instead of failing. When
   merges come faster than the checks run, each run still deploys the newest ready
   commit, so the server never falls more than one round of checks behind (before
   12-16 each run left it to the next, and production sat on one commit for over an
   hour). The run's summary says which commit it deployed and why. Only the checks the
   push itself started count: a scheduled check (the Sleeper league pages, the mock
   drafts, captures health, the weekly audit, the monthly build) attaches to whatever commit is newest on
   main, and a Sleeper or ESPN that misbehaves must not hold back a finished fix; each
   of those reports its own failure (#981). The server health check's own checks
   (`monitor:`) aren't waited for either, nor are the dependency audit and the store
   zip, though a failure of theirs seen by then stops the deploy;
2. it waits while a draft is under way: `/healthz` says how many running (or paused)
   drafts someone follows (`"liveDrafts"`; a practice draft used in the last 10 minutes
   and a by-hand board used in the last 30 count too), and a deploy restarts the server, which with
   a volume means a short outage and everyone's board and advice gone until it is back.
   It looks every minute, for 15 minutes at most (short, because all deploy runs share
   one queue). If drafts are still under way then, it
   does **not** deploy (the run ends green with a notice, exit status 3) and leaves the
   commit to the **quiet-hour run**: a scheduled run at **4:17 AM Central** all year
   (two crons, 09:17 and 10:17 UTC; its first step lets through only the one that is
   4 AM in Chicago, so a clock change day still has one run). It deploys the newest
   commit on main whose checks passed (several waiting commits go as one deploy), after
   waiting up to 20 minutes for zero drafts, then anyway if **five or fewer** are under
   way. With more (or a count it can't read) it fails, opening the `deploy-alert`
   issue, and tries again the next night. Nothing to deploy: it does nothing. To deploy
   at once, mid-draft on purpose: **Actions**, **deploy**, **Run workflow**, tick
   **Deploy now even if a draft is under way**. (Deploy runs share one queue with one
   running and one pending run, and a newer run replaces the pending one. A push run
   holds the queue for at most 15 minutes plus its checks, but a night run queued behind it
   can still be replaced by a push that lands in that gap; then that night's deploy
   is lost and the next night's run goes. The same happens when GitHub skips the cron
   or starts it late, past 05:00 Central.) Open panels show "Updating, back in a few seconds" while the server
   restarts, and boards come back by themselves;
3. it uploads that commit's code (no models) with the Railway CLI, the same way the
   script on your PC does, and waits for Railway's build and health check;
4. it reads `/healthz` until the new commit answers, with `"models":"present"` (the
   server loads its models at startup, so models this code can't read show as
   `"unreadable"`);
5. if the new server does not answer, or answers without the models the old one had,
   it **rolls back** to the deployment that was live before and fails, so you see a red
   run in **Actions**. If Railway's own health check already refused the new server, the
   old one never stopped, and nothing needs rolling back.

It is off until the `production` environment has the `RAILWAY_TOKEN` secret. To turn it on, once:

1. **Deploy once from your PC with the models**, using a commit that has this section:
   `.\deploy\railway-deploy.ps1 -Models data\models-<the newest one>`. That puts the
   models on the volume. Without it the first automatic deploy rolls itself back (the
   server it would replace has models, the new one would not).
2. **Make a Railway project token.** In Railway, open the project, **Settings**,
   **Tokens**. Name it `github-deploy`, pick the **production** environment, and
   **Create**. Copy the token (it is shown once). A project token can only deploy and
   read deployments in that one environment; it cannot see your account.
3. **Add it to GitHub, in the `production` environment** (not as a repository secret:
   those can be read by a workflow on any pushed branch). In the repository on GitHub:
   **Settings**, **Environments**, **production** (if it is not listed yet: **New
   environment**, name `production`, **Configure environment**). Under **Deployment
   branches and tags** pick **Selected branches and tags**, **Add deployment branch or
   tag rule**, type `main`, **Add rule**. Then under **Environment secrets**, **Add
   environment secret**. Name: `RAILWAY_TOKEN`. Value: the token. **Add secret**.
4. **Try it**: **Actions**, **deploy**, **Run workflow** (branch `main`). It deploys
   main's newest commit and ends with "deployed commit ...". Each later merge that
   changes the server does the same by itself.

If the domain or the service's name ever changes, set the repository *variables*
(**Settings**, **Secrets and variables**, **Actions**, **Variables** tab) `OTC_URL`
(`https://<your domain>`) and `OTC_SERVICE`.

To turn automatic deploys off, delete the `RAILWAY_TOKEN` environment secret (or, in Railway,
delete the token). New models still go up the usual way: step 7 with `-Models`.

### Server back with an empty disk

The trial or plan ended and the server stopped, and the volume came back empty, or the
volume was lost. Do these in this order.

1. On the PC, stop the daily copy and put a second copy of it somewhere else:
   `.\deploy\captures-task.ps1 -Action Unregister`, then copy `data\server-captures` to
   another folder. Do this first: until
   [#1296](https://github.com/CalebM1243/OnTheClock/issues/1296) is finished, a daily copy
   from a rebuilt server can delete the old accounts' ESPN numbers from the PC.
2. If [sign-up is open](#opening-sign-up-to-anyone), close it first: in Railway
   **Variables** set `ONTHECLOCK_SIGNUP=invite`. A stranger who signed in before step 4
   would get an old account's number, and with it that account's saved ESPN numbers.
   Then Actions > deploy > Run workflow brings the server back. When nothing answered
   `/healthz` before the deploy (it asks six times over about a minute) and the new server
   is healthy on the right commit, the deploy accepts it without models, prints a warning,
   and does not roll back. A live server that had models, or that answered without saying,
   followed by one without still rolls back. Then, from the PC,
   `deploy\railway-deploy.ps1 -Models <folder>` (add `-Exclusions <file>` if you have the
   list of people who asked not to be profiled). **Nobody signs in yet.**
3. Put the saved files back over the new server's own. It does not matter that it has
   recorded something by now: the old files replace it. With the Railway CLI (untested
   here; its [volume manual](https://docs.railway.com/cli/volume) describes it),
   `railway volume files upload <local> <remote> --overwrite`, where `<local>` is a file
   or folder and `<remote>` is a path from the volume's root, which the server sees as
   `/data`:
   * `manifest.jsonl` and each capture folder to `/captures` (not `task.log`,
     `espn-numbers`, `wednesday` or `before-*`)
   * `espn-numbers\` to `/espn-numbers`
   * the files in `wednesday\` to `/own_week`
4. Restart the service at once (the service's **Deployments**, the **...** menu,
   **Restart**). The start gives the uploaded files to the server's user, and new accounts
   are numbered above the old ones.
5. `.\deploy\captures-task.ps1 -Action RunNow` must end with exit 0. Then
   `-Action Register`. **Keep the second copy from step 1** until
   [#1296](https://github.com/CalebM1243/OnTheClock/issues/1296) is finished: once a new
   account has saved ESPN numbers, the daily copy removes the old accounts' folders from
   `data\server-captures`.
6. Now sign in, turn phone alerts on again on each phone, and open each ESPN league once.
   Set `ONTHECLOCK_SIGNUP` back to `open` if you closed it in step 2.

What can't come back: accounts, the invite list, notes, saved trade offers, shared past
drafts, phone alerts, and the list of people who asked not to be profiled if it was kept
only on the volume. Send that list again **before** past drafts are read. ESPN numbers
saved after the restore go into a second folder for the same league, because the folder's
name depends on a secret that is never copied; both folders are good.

**If the server doesn't start because its disk is full** ("database or disk is full" or
"disk I/O error" in the log), `railway ssh` can't open it. Delete `/own_week` files with
`railway volume files delete`, or make the volume bigger, then restart.

**Roll back by hand**: in Railway, the service's **Deployments**, an earlier one, the
**...** menu, **Rollback** (or **Redeploy**). The next merge deploys `main` again; to
stop that, turn automatic deploys off first. Railway keeps the old image for only 24
hours after it is replaced on the free plan (72 on Hobby): after that **Rollback** is
gone. Then check out the last good commit and run `deploy\railway-deploy.ps1` from the
PC without `-Models` (the models already on the volume stay). If the server stays down
on draft night, this PC can serve the draft instead: [DRAFT_DAY.md](DRAFT_DAY.md).

### Copies of the disk, and putting one back

Accounts, notes, saved offers, shared drafts and alert settings exist once, on the volume.
Railway can copy the volume on a schedule
([its manual](https://docs.railway.com/volumes/backups), read 24 December 2026): daily
copies are kept 6 days, weekly ones 27, monthly ones 89. They are off until someone turns
them on, only the changed part is charged, a copy can be put back only inside the same
project, and wiping the volume deletes its copies. So they cover a damaged file or a bad
release, not a deleted volume: for that there is [the section above](#server-back-with-an-empty-disk).

**Turning them on** (the owner;
[#1351](https://github.com/CalebM1243/OnTheClock/issues/1351)). Not done yet, so today
there are no copies, and a volume like ours starts with no schedule. Do it once a plan is
chosen; the manual does not say a paid one is needed (read 29 December 2026).

1. In the project on <https://railway.com/dashboard>, open the service `ontheclock`, then
   its **Backups** tab.
2. Edit the backup schedule and turn on **Daily** and **Weekly**. Leave **Monthly** off:
   a deleted account would stay in a monthly copy for 89 days.
3. Make one copy by hand on the same tab, so there is one today. (A copy by hand is
   refused when the volume is more than half full.)

**What it costs:** a copy is charged only for the data no other copy or the volume has, at
the volume's own rate, $0.15 per GB-month. The volume is 0.5 GB, so even if all of it
changed between every one of the 10 copies kept (6 daily, 4 weekly) it would be $0.75 a
month. Expect a few cents. It counts toward the plan's usage.

**A copy taken while the server writes is good.** The stores write through SQLite's
write-ahead log, and a copy holds each file with its log as they stood at one moment.
`backend/tests/unit/test_copy_while_writing.py` freezes a server that is making and
deleting accounts at arbitrary moments, copies the accounts file, and opens every copy
whole.

**A copy brings deleted accounts back.** Everyone who deleted their account after the
copy was taken is in it again, with everything kept for them. They were promised a
deletion, so it is repeated right after the restore, from a list of the deleted accounts'
numbers that is saved **before** it. The numbers say nothing about anyone.

Putting a copy back, in this order. Steps 3 to 5 follow Railway's manual and have not
been tried on the live service; try them once on a second service with made-up accounts
first ([#1351](https://github.com/CalebM1243/OnTheClock/issues/1351), item 3).

1. Merge nothing until step 7 (a merge deploys), and if
   [sign-up is open](#opening-sign-up-to-anyone), close it: `ONTHECLOCK_SIGNUP=invite`.
2. **While the server still answers**, save the list (PowerShell, in `backend`):

   ```powershell
   $env:ONTHECLOCK_ADMIN_TOKEN = Read-Host 'admin token'
   .\.venv\Scripts\ontheclock.exe admin deletions save --out deleted-accounts.json --server https://<your domain>
   ```

   It never overwrites a file: the list from before the restore is the only right one.
   If the server can't answer because its accounts file is the damaged one, there is no
   list, and the accounts deleted since the copy can't be deleted again by a command.
   Then take the newest copy, so that as few as possible come back.
3. Railway gives the restored volume **a new name with a date**, and
   `.railway/railway.ts` owns the volume by its name: with the old name gone, a plan
   would delete or detach. So first give up the file's ownership (this changes nothing
   on Railway): `railway config partials release OnTheClock --resource volume.ontheclock-volume`.
4. In Railway: the service's **Backups** tab, the copy, **Restore**. This only stages the
   change: look at it under **Details** on the project's canvas, then **Deploy**. The
   service restarts on the restored volume.
5. Name the restored volume `ontheclock-volume` again (the volume's settings), or put its
   new name in `VOLUME_NAME` in `.railway/railway.ts`. Then `railway config plan`: **stop
   if it would delete or detach anything, or shows `→ null` on the attachment.** Only a
   clean plan is applied (`deploy\railway-deploy.ps1 -ApplyConfig`).
6. `/healthz` must say `"data": "ok"`. Then repeat the deletions. The first run only
   says which deleted accounts are back; `--yes` deletes them, with everything kept for
   them, and can't be undone:

   ```powershell
   .\.venv\Scripts\ontheclock.exe admin deletions repeat deleted-accounts.json --server https://<your domain>
   .\.venv\Scripts\ontheclock.exe admin deletions repeat deleted-accounts.json --yes --server https://<your domain>
   ```

   `--yes` deletes exactly the accounts the first run showed: if they changed in
   between, it is refused and you look again. The server also refuses a list saved from
   another accounts file or dated in the future, never touches an account made after
   the list was saved, and deletes nobody when more than a tenth of all accounts came
   back at once (then check the list, and delete them by name if it is right). From the first run on, new accounts are
   numbered above every number given out before the restore, so nobody new gets the
   number (and the saved ESPN numbers on the PC) of someone who signed up after the copy.
   If it says some accounts were kept, run it again.
7. Open sign-up again if you closed it. Whoever signed up after the copy was taken has
   no account any more and signs up again; notes, offers and alert settings changed since
   the copy are as they were then.

#### Try a restore once

Before sign-up opens ([#1351](https://github.com/CalebM1243/OnTheClock/issues/1351), item
3), on a second service with a made-up account, so the live one is never touched. A copy
can only be put back where it was made, so the trial makes its own. It costs cents. Write
here how long it took. (`backend/tests/unit/test_restored_folder.py` already starts a
server on a copy of the data folder; this tries Railway's part.) Not tried yet.

1. In the `OnTheClock` project: **Create**, **Empty Service**, name it `restore-trial`.
   Attach a volume at `/data`. (If Railway refuses a second volume, it needs the Hobby
   plan.)
2. Its **Variables**, **Raw Editor**, with a new secret from
   `ontheclock.exe admin new-secret` as the token:

   ```
   ONTHECLOCK_ACCOUNTS_DB=/data/accounts.sqlite3
   ONTHECLOCK_ADMIN_TOKEN=<the new secret>
   ONTHECLOCK_ADVICE_PROJECTIONS=sleeper
   RAILWAY_DOCKERFILE_PATH=backend/Dockerfile
   ```

3. **Settings**, **Source**: connect this repository, branch `main`, and deploy. Do not
   `railway link` your PC's folder to it: the deploy script would then deploy there.
4. **Settings**, **Networking**, **Generate Domain**.
5. In PowerShell, in `backend`, make a made-up account and give it a note:

   ```powershell
   $env:ONTHECLOCK_ADMIN_TOKEN = Read-Host 'the trial token'
   $trial = 'https://<the trial domain>'
   .\.venv\Scripts\ontheclock.exe admin accounts create made-up --server $trial
   $head = @{ Authorization = "Bearer $(Read-Host 'the key it printed')" }
   $note = "$trial/api/v1/board/notes/sleeper:101"
   Invoke-RestMethod -Method Put -Uri $note -Headers $head -ContentType application/json -Body '{"note":"before the copy"}'
   ```

6. On the trial service's **Backups** tab, make a copy by hand. Then delete the note:
   `Invoke-RestMethod -Method Delete -Uri $note -Headers $head`.
7. Note the time. **Restore** the copy, **Details**, **Deploy**. When the service is up:

   ```powershell
   Invoke-RestMethod "$trial/healthz" | Select-Object status, data, accounts
   Invoke-RestMethod "$trial/api/v1/board/notes" -Headers $head
   ```

   It passed if this says `ok`, `ok`, `present` and lists the note "before the copy".
8. Delete the service `restore-trial` and its volume (and close the PowerShell window).

## Railway settings

The service's settings live in `.railway/railway.ts` (Railway's
[Infrastructure as Code](https://docs.railway.com/infrastructure-as-code)): the
Dockerfile build from the repository root, the `/healthz` health check (120 seconds),
restart on failure (5 tries), 15 seconds of draining, one replica. It replaced
`railway.json` (Config as Code), which Railway stops reading on 2027-01-01.

How it differs from `railway.json`:

* **Railway does not read the file when it deploys.** `railway config apply` writes
  its settings onto the service, and every deploy after that uses them. The deploy
  script checks that the service matches the file before each upload, and with
  `-ApplyConfig` applies it (it shows the changes and asks first).
* **It owns only what it declares** (`export const partial = "OnTheClock"`): the
  service's build and deploy settings and the `ontheclock-volume` volume attached at
  `/data`. The attachment has to be declared: it is a setting of the service, and a
  file without it plans detaching the volume (and every account with it). So are the
  volume's size (500 MB) and region, which a file without them plans to clear. The
  domain and the variables stay as they are in the dashboard; variables are
  never read or written (`variables: { managed: false }`), so no secret goes into the
  repository. If you rename, resize or move the volume in Railway, change the file too.
* **The deploy script never applies a plan that removes or detaches anything**, even
  with `-ApplyConfig`: it stops and asks you to fix the file.

To see what the file would change without deploying, from the repository folder:

```powershell
npm ci --prefix .railway     # once, and after .railway/package.json changes
railway config plan
```

The plan must not delete or detach anything, and must not show `→ null` on the volume
attachment: that volume holds every account.

## Accounts

### 9. Make your own account

```powershell
$env:ONTHECLOCK_ADMIN_TOKEN = Read-Host "admin token"
backend\.venv\Scripts\ontheclock.exe admin accounts create caleb --server https://<your domain>
```

It prints your key (`otc_...`) once. The server keeps only a hash of it, so save it
in your password manager. Then:

* **Phone**: open `https://<your domain>/app/`, paste the key, and enter a draft link.
* **Extension**: in its options, set the server to `https://<your domain>` (Chrome asks
  to allow that site) and paste the key.

### Later: inviting someone, and taking access away

```powershell
ontheclock.exe admin accounts create "Jake M" --server https://<your domain>   # send them the key privately
ontheclock.exe admin accounts list    --server https://<your domain>           # who, and when last seen
ontheclock.exe admin accounts rotate  "Jake M" --server ...                    # new key; the old one stops at once
ontheclock.exe admin accounts disable "Jake M" --server ...                    # key stops working (enable undoes)
ontheclock.exe admin accounts delete  "Jake M" --server ...
```

(`ontheclock.exe` is `backend\.venv\Scripts\ontheclock.exe`. Set
`$env:ONTHECLOCK_SERVER = "https://<your domain>"` to skip `--server`.)

Each account has its own limits, so one person can't crowd out the others: 240 requests
a minute, 3 live drafts followed at once, 6 open live connections, and its own share of
the simulation and advice queues. The whole server follows at most 15 drafts at once
(Sleeper's rate limit is per server).

## Week recaps written by a model (off)

Costs money. To turn it on: first run `ontheclock story try` (docs/STORY.md "Before turning
it on"), then set `ONTHECLOCK_STORY_AI=true`, `ONTHECLOCK_STORY_DIR` to a folder on the
volume and `ANTHROPIC_API_KEY`, and restart. Only you see it then; the `recap_ai` feature
("Feature switches" below) opens it to chosen accounts or everyone. Unset `ONTHECLOCK_STORY_AI` to turn it off.

## Feature switches (turn a feature on for you, chosen accounts or everyone)

A finished feature that is not public yet is a *listed feature* (`backend/src/ontheclock/
features.py`, `FEATURES`): a name, a one-line description, the **widest** it may ever be
opened to (`owner`, `chosen` or `all`) and a default (normally `off`).

* **Turn one on.** Set `ONTHECLOCK_FEATURES` to `name=level` pairs, for example
  `ONTHECLOCK_FEATURES=stand_in=off`, and restart. Levels: `off`, `owner`
  (you: the shared token, or an account signed in with an admin email), `chosen` (you and the
  accounts you tick) and `all`. A feature not named keeps its default. A wrong name or level,
  or a level wider than the feature's `widest`, stops the server from starting and says why.
* **Setting an ESPN lineup** (`espn_lineup_write`, default `off`): "Set my lineup on ESPN" on the
  Lineup page, through the browser extension. It also needs the note people agree to first,
  `ONTHECLOCK_ESPN_LINEUP_NOTICE`, which only the owner writes; with none there is no button.
  Read docs/LINEUP.md, "Setting an ESPN lineup from here", before turning it on. `off` also stops
  a change that was confirmed but not yet sent.
* **Ordering it from a phone** (`espn_lineup_phone`, default `off`): the same button on a phone,
  and "Set 2 ESPN lineups" on Your leagues; the person's computer makes the change. Works only
  with `espn_lineup_write` on too (docs/LINEUP.md, "Ordering it from a phone").
* **Shared week recaps** (`recap_link`, default `off`): a recap as a link anyone can read,
  so it puts team names on the open web. `recap_link=owner` to try it yourself signed in,
  `recap_link=all` to open it to people without an account, `recap_link=off` to close every
  link at once.
* **The try-draft** (`try_draft`, default `off`) needs both `ONTHECLOCK_TRY_DRAFT_PACK=true`
  (makes the saved answers in quiet time; `/healthz` shows `tryDraftPack`) and the switch:
  `try_draft=owner` to see it yourself signed in, `try_draft=all` to open it to people without
  an account, `try_draft=off` to close it at once (a board already in a browser can stay a day).
* **Grading a pasted draft** (`grade_draft`, default `off`): `grade_draft=owner` to try it
  signed in, `grade_draft=all` to open it to people without an account.
* **Chosen accounts.** With a feature at `chosen`, open `/admin`: each account has a button
  per such feature (`name: off` / `name: on`). The tick applies from that account's very next
  request; no sign-out, no restart. Deleting an account (by you or by the person) removes its
  ticks, and a new account never inherits any.
* **Ticks stay stored** while a feature is `off` or `owner`; `/admin` doesn't show them then,
  and they count again when it goes back to `chosen`.
* **Kill switch.** Set the feature to `off` and restart. `off` beats ticks and the owner.
* **Delete the flag** when the feature is public for good: remove its `FEATURES` entry and
  the `feature_on` calls, then drop it from the variable (a name that is no longer listed
  stops the server from starting, which is how a stale setting is noticed).

Listed now: `stand_in` (default `owner`) and `expert_mix` (default `owner`, and the server never mixes the ranks in for another account; it
only matters when `ONTHECLOCK_ADVICE_CONSENSUS` is not `off`, and `expert_mix=off` stops the
mix for everyone, the owner too).

The server's check protects a feature (`feature_on(request, name)` in routes,
`feature_on_for(features, account_id, name)` in background work). `GET /auth/me` lists the
features that are on for the caller (`features`) only so a page can show or hide things.

## Sign in with Google (replaces handing out keys)

Once this is set up, nobody types a server address or a key: the extension already knows
the server, and both it and the phone page have a **Sign in with Google** button. Only
emails on your invite list (and your own) get in; anyone else sees an "invite only" page.
Sessions renew themselves while used, end after 30 days unused (180 days at most), and
end at once when you remove someone. Keys (`otc_...`) keep working for scripts.

### 10. Create the Google OAuth client (free, about 10 minutes)

1. Open <https://console.cloud.google.com/auth/overview> signed in as yourself. Create a
   project when asked (name it `OnTheClock`). No billing account is needed.
2. **Get started** (Branding): app name `OnTheClock`, your email as the support email,
   Audience **External**, your email as the contact. Agree and create.
3. **Clients** > **Create client**: type **Web application**, name `OnTheClock server`.
   Under **Authorized redirect URIs** add exactly
   `https://ontheclock-production.up.railway.app/auth/google/callback`. Create.
4. Copy the **Client ID** and **Client secret** it shows (the secret is shown once; you
   can make a new one later).
5. **Audience** > **Publish app**. The app only asks for a person's email (no sensitive
   scopes), so Google does not review it. (Left in "Testing", only people you also add
   as test users there could sign in.)

### 11. Give them to the server

In Railway, open the service **OnTheClock** > **Variables** > **New Variable**, and add:

| Name | Value |
| --- | --- |
| `ONTHECLOCK_GOOGLE_CLIENT_ID` | the client id |
| `ONTHECLOCK_GOOGLE_CLIENT_SECRET` | the client secret |
| `ONTHECLOCK_ADMIN_EMAILS` | your Gmail address |

Deploy the change Railway offers; the server restarts. It works out
its own address from Railway (`RAILWAY_PUBLIC_DOMAIN`); set
`ONTHECLOCK_PUBLIC_URL=https://<your domain>` only for a custom domain.

### Opening sign-up to anyone

The server ships **closed** (`ONTHECLOCK_SIGNUP=invite`): only your emails and your
invite list can sign in. To let anyone with a Google account in, in Railway **Variables**
set:

| Name | Value |
| --- | --- |
| `ONTHECLOCK_SIGNUP` | `open` (or `invite` to close it again) |
| `ONTHECLOCK_MAX_ACCOUNTS` | accounts in all after which new people are told it is full (default 200, at most 5000) |
| `ONTHECLOCK_NEW_ACCOUNTS_PER_DAY` | new accounts per UTC day (default 50) |
| `ONTHECLOCK_ESPN_LEAGUES_IN_MEMORY` / `ONTHECLOCK_ESPN_LEAGUES_MEMORY_MB` | how many ESPN leagues, and how much memory in all (defaults 150 and 60 MB), stay in memory; the league unused for longest leaves it and comes back from `espn_leagues.sqlite3` on the next page or alert ([CAPACITY.md](CAPACITY.md#espn-leagues-in-memory-issue-1122-2026-12-24)). Needs the data key; without it nothing leaves |
| `ONTHECLOCK_LEAGUE_COPIES_TOTAL_MB` / `ONTHECLOCK_ESPN_UPLOADS_TOTAL_MB` / `ONTHECLOCK_ESPN_NUMBERS_TOTAL_MB` | the totals of the three saved-ESPN stores (defaults 50, 40, 20; the league pages are 20 on a volume of 1 GB or less; sizes in [CAPACITY.md](CAPACITY.md#saved-espn-data-accounts-against-disk-and-memory-issue-1109-2026-12-24)). While sign-up is open the dated numbers are kept for the operator's account only |
| `ONTHECLOCK_IMPORTS_ACCOUNT_MB` / `ONTHECLOCK_IMPORTS_TOTAL_MB` / `ONTHECLOCK_IMPORTS_MIN_FREE_MB` | size limits for the shared past drafts: one account (default 10, or 3 on a volume of 1 GB or less), all accounts (100, or 20), and the free disk below which nothing new is saved (100). Not set, the server picks from its volume's size when it starts. A draft is at most 32 teams, 60 rounds and 2,000 picks |

and deploy what Railway offers. In production the server **refuses to start** with
`open` unless `ONTHECLOCK_DATA_KEY` is set: strangers' emails would otherwise be stored
unsealed. Do this only after the security recheck in [SECURITY.md](SECURITY.md).

* **The day's count** is accounts made since 00:00 UTC, kept as a date and a number, so an account made and deleted still counts. One person can use only one of the day's places: someone whose account was deleted that day (by them or by you) is told "Your account was deleted today. You can sign up again tomorrow." (a keyed hash of their Google id is held in memory until 00:00 UTC, never on disk, and a restart clears it). Your own emails and invited people aren't counted or held to this.
* **Raising the cap**: change `ONTHECLOCK_MAX_ACCOUNTS` and deploy. Nobody is signed out.
* **Closing**: set `ONTHECLOCK_SIGNUP=invite`. Nobody is signed out, and everyone who is in
  can still sign in again, because the open door puts each new person on the invite list (marked, and hidden on `/admin`).
  New people are refused until you open it again.
* **Who skips the caps**: your own emails and everyone on the invite list. An account that
  exists already always gets in (unless turned off).
* **The page**: when open and at a cap, a new person is told "OnTheClock is full right now".
  At the day cap it adds "Try again tomorrow"; at the account cap it says check back later. There is no waiting list and no email is kept for them.
* **Watching it**: `/admin` shows accounts used, new today, seen in the last 7 days and
  the caps, and lists accounts 100 at a time. The server alert warns at 80% of the cap,
  at 100% and when the day's cap is reached ([MONITORING.md](MONITORING.md)).
* **Before opening**: **Turn off** every account that must stay out. Removing someone from
  the invite list only signs them out; while sign-up is open they can sign in again
  (and anyone you removed earlier can too). The open door's own entries are marked
  and are not shown in the invite list on `/admin`, which lists only the people you
  invited.
* **Banning**: turn an account off on `/admin`. A turned-off account can't sign in, use its
  key, or delete itself, and signing in again finds the same account, so a new one can't be
  made to escape it.
* A person who deletes their own account comes off the invite list; while sign-up is open
  they may come straight back with a new account.

### Being found on Google and Bing

Search engines list nothing from this server until you say so: every answer carries
`X-Robots-Tag: noindex`. `robots.txt` still lets them read the pages, on purpose: a page
they may not read is a page whose "noindex" they never see, and its bare address can end up
listed when someone links to it.

When the site has its own address and is open to the public, set in Railway **Variables**:

| Name | Value |
| --- | --- |
| `ONTHECLOCK_PUBLIC_URL` | `https://<your domain>` (needed: this is the one address that gets listed) |
| `ONTHECLOCK_STATS_PUBLIC` | `true`, so the Stats and Strategies pages show without signing in |
| `ONTHECLOCK_SEARCH_LISTING` | `true` (remove it, or `false`, to hide everything again) |

The server **refuses to start** with the last one while the address is missing or still a
`railway.app` one.

* **What is listed**: the pages in `PAGES` (`backend/src/ontheclock/api/search.py`), each only
  while a stranger can read it. Pages with a draft or league in their address, everything
  behind a sign-in, `/admin` and the API stay out, and so does every page under another
  host name of the server. A new page is unlisted until it is added there, with its
  description in `clients/scripts/search-head-plugin.mjs`.
* **Drawn pages**: the strategies page's words and numbers are built into its HTML
  (`clients/scripts/drawn-page-plugin.mjs`), so it reads without scripts. While
  `ONTHECLOCK_STATS_PUBLIC` is off the server takes them out again (`api/drawn.py`).
  The handcuffs page (`/app/handcuffs/`) is drawn too; the server adds its 32 rows, which
  it reads from nflverse's depth charts once a day and keeps in `ONTHECLOCK_KEPT_DIR`.
* **To check**: `https://<your domain>/sitemap.xml` shows the list (404 while off).
* **Taking it back** is slow: after switching off, pages leave the results as search
  engines come back, which takes days to weeks. Search Console's "Removals" hides them in
  about a day.
* The full web address of each page and of its share picture is filled in from
  `ONTHECLOCK_PUBLIC_URL` at start, listed or not, so link previews work before that.

### Expert ranks on a server others use

`ONTHECLOCK_ADVICE_CONSENSUS` decides who is advised on the expert-rank mix
([PROJECTIONS.md](PROJECTIONS.md#the-expert-ranks-for-the-owners-drafts-only)):

| Value | Who gets the mix |
| --- | --- |
| `off` (default) | nobody |
| `owner` | only you: the shared token, or an account signed in with one of your `ONTHECLOCK_ADMIN_EMAILS`; every other account gets Sleeper's numbers and no `expertRanks` |
| `all` | the same as `owner` for the mix (the ranks are never given to another account); `true` means this. With `ONTHECLOCK_SIGNUP=open` the server **refuses to start** |

For your own draft on the server the public uses, set `ONTHECLOCK_ADVICE_CONSENSUS=owner`
and deploy (in July, before the rehearsal), then sign in with your admin email. To check:
the advice you get has `projections.expertRanks`; a second account's does not.

### 12. Use it

* **Invite list**: open `https://<your domain>/admin`, sign in, add or remove emails,
  sign people out, or turn accounts off. Only `ONTHECLOCK_ADMIN_EMAILS` can open it.
* **Extension**: load the new build once with **Remove**, then **Load unpacked** (its id
  is now fixed by the manifest's `key`, so every copy, a friend's too, has the id
  `cjmjobcinpmnllffdhhbledmoggcebai` that sign-in accepts). Open its settings and press
  **Sign in with Google**.
* **Phone**: open `https://<your domain>/app/` and press **Sign in with Google**.
* **Giving someone the extension** (only once the steps in `docs/SECURITY.md` "Before
  anyone else gets access" are done): add their email to the invite list, then send them
  `https://<your domain>/app/extension/`. The image builds the hand-install zip itself
  (`backend/Dockerfile`: `npm run package:extension` then `clients/scripts/publish-extension.mjs`,
  which fails the build if the zip is missing) and serves it, with `extension.json` (version,
  size, SHA-256), from that page; it is the same file `npm run package:extension` makes
  from the same source, and never the web store one. The page is open to anyone (the source is
  public; the server still lets in invited people only). A copy installed by hand is never
  updated by Chrome, so it carries the fingerprint of the extension's own code
  (`scripts/extension-fingerprint.mjs`; `extension` in `/app/build-id.json`): after 24 hours
  of difference its toolbar button shows "!" and the settings page says to download the new
  zip. A change only to dashboard pages does not change that fingerprint. The zip holds
  `HOW-TO-INSTALL.txt`; the
  settings page opens on install and walks them through signing in and checking their
  setup. Point them at `https://<your domain>/app/guide/` for how to read the panel.

How it is kept safe: the server runs Google's code flow itself with state, PKCE and a
nonce; a browser's session is an `HttpOnly`, `Secure`, `SameSite=Lax` cookie that page
scripts can't read, and anything that changes something with it must come from the
server's own pages; the extension gets a one-use code at its own
`chromiumapp.org` address that only it can trade (with its own PKCE secret) for a
session. The database keeps only hashes of sessions, like keys. Details:
`backend/src/ontheclock/signin.py` and `api/auth.py`.

### Unused accounts

`ONTHECLOCK_FORGET_AFTER_DAYS` is **off** (not set, or 0). Leave it off until sign-up has
been open a while and you decide to switch it on. 400 is suggested; less than 300 is
refused. Look at `/admin` first: it says how many accounts would go in the next 30 days.

On, the server checks once a day at about 3 AM Central and removes, as "Delete your
account" does, at most 20 accounts the open sign-up made that nothing has used for that
long (a visit, a signed-in page or extension, or a delivered phone alert). Never removed:
your accounts, invited people, accounts you made by hand, turned off or ticked a feature
for, and accounts made before this was deployed. An account is checked on 30 separate
days before it goes (its phone alerts get one notice), and that count starts again if the
checks were interrupted. After a clock that went back, or more than 30 days without a
check (a wrong clock, an old copy of the accounts file put back, or the switch off),
everyone's unused time starts again from that day. If more than a tenth of all accounts are due
at once, or your email or the data key is missing, nothing is removed and `/healthz` says
`unusedAccounts: stopped`. The privacy notice and terms say so only while it is on. Before
restoring the whole volume from any backup, switch it off and leave it off for more than 30
days: the note that shows an older accounts file goes back with the volume.

## Reading problem reports

People write "Report a problem" at `/app/problem/` (linked from every page's footer). Reports go to `problems.sqlite3` beside the
accounts file and nowhere else (the repository is public, so never to GitHub).

* **Read them:** sign in with an admin email (`ONTHECLOCK_ADMIN_EMAILS`), then open
  `/admin`: its first line says "Problem reports: N open" and links to `/admin/problems`.
  Open reports come first, newest first, 50 a page. "Handled", "Open again" and "Delete"
  are buttons on each report.
* **Needs** the accounts file (`ONTHECLOCK_ACCOUNTS_DB`) and the data key
  (`ONTHECLOCK_DATA_KEY`): the text is sealed with it. Without either, the page says
  "Reports are switched off on this server" and the route answers 503. Reports stored
  before the key went missing can still be deleted, and go with their account.
* **Kept** 180 days; a report marked handled goes 30 days after that; 1,000 at most (a
  full store drops handled ones first and never an open one, and tells the sender "We
  have more reports than we can take right now"). Of the 1,000, at most 500 may be from
  people who are signed out. Pruned at start and once a day.
* **Limits:** 5 a day per account; signed out, 3 an hour per address (counted in memory
  only) and 30 a day in all.
* Someone's email shows next to a report only when they ticked "You may email me about
  this"; it is looked up from the account, never stored with the report.

## Usage counts

The server notes which parts of the app each account used on which day, for totals only
(`usage.sqlite3` beside the accounts file; docs/DATA_MAP.md says what is kept and for how
long). Days are Central time. Your own account and the shared token are not counted, nor
are the extension's uploads. `ONTHECLOCK_USAGE_COUNTS=off` stops noting without a
deploy; what is already kept is still deleted on time and with its account.

**Read them:** sign in with an admin email, open `/admin` and follow "Usage" (or go to
`/admin/usage`). `?days=7`, `30`, `90` or `365` picks how far back.

* **New** counts accounts made by signing in; **active** is people who used any part.
  "Before" is the same length of time just before, and shows once counting has run that long.
* **Newcomers still here:** of the accounts made 8 to 35 days ago, how many used the app
  in the last 7 days.
* **What people used:** different people per part over the last 30 days, then how many
  people used it on an average day of the chosen time (and the time before it).
* Totals only: the page names nobody.

**Where new people came from:** share a link with a tag on the end of the site's address,
such as `/?from=reddit`. A tag is up to 24 letters, digits and `-`. A new account that
signs in from that link counts under the tag on the usage page. Someone who goes to
another page before signing in counts as `direct`, as does a bad tag. At most 20 different
tags are counted a day; more go to `other`.

## If something goes wrong

* **502 from the domain while the deploy is healthy**: the domain's target port is
  not the one the server listens on. Service **Settings**, **Networking**: set it to
  8080 (Railway's `PORT`).
* **Container exits with "docker-entrypoint.sh: No such file"**: the script got
  Windows line endings. The deploy script archives with `core.autocrlf=false` and
  `.gitattributes` keeps `*.sh` as LF; make sure you deploy a commit that has both.
* **"No linked project" though you ran `railway link`**: the link is stored per
  folder path, letter case included. Run the script from the same spelling of the
  folder you linked from (`C:\path\to\OnTheClock`).
* **"Service not found"**: the folder's link doesn't match a service. `railway status`
  shows the link; run `railway link` again and pick the project, environment and
  service. (`-Service <name>` deploys to another service of the linked project.)
* **"The service's settings differ from .railway\railway.ts"**: someone changed a
  setting in the dashboard, or the file changed. Read the plan it printed; to make the
  service match the file, run the script again with `-ApplyConfig`. To keep a
  dashboard change instead, put it in `.railway/railway.ts` first.
* **"railway config plan failed"**: run `railway config plan` yourself to see why.
  "Config File path" in the message: run `railway config migrate cutover` once
  (it only stops the service reading `railway.json`, and `railway config migrate undo`
  reverts it). A Node or `railway/iac` error: run `npm ci --prefix .railway`.
* **Build fails**: the script prints Railway's build log. The same image is built and
  smoke-tested by CI on every pull request, so a failure that CI didn't see is usually
  the bundle (a wrong `-Models` folder).
* **Healthcheck fails / "OOM"**: open the deploy's logs in Railway. Out of memory on
  Free means switching to Hobby or lowering `ONTHECLOCK_PREDICTION_RUNS`.
* **Alert "Data damaged"** (`data: damaged` on `/healthz`): one of the files beside the
  accounts file (`notes.sqlite3`, `followed.sqlite3`, `champions.sqlite3`, `advice_record.sqlite3`, `chance_lines.sqlite3`, `called.sqlite3`, `imports.sqlite3`, `trade_offers.sqlite3`, `phone_alerts.sqlite3` or `accounts.sqlite3`) was not a
  database, or its integrity check failed (`PRAGMA quick_check` also reports a NOT NULL or
  CHECK violation, so a healthy file with one odd row is moved aside too: look in the
  `.damaged-` file first). The server moved it aside as `<name>.damaged-<UTC time>` (at most two are
  kept per file, with their `-wal` and `-shm`) and started with a new empty one. Nothing
  to do for notes, followed players, imports or saved trade offers unless someone wants them back (copy the aside file out with
  `railway ssh`, open it with `sqlite3` and read what is left). Alert stays for 7 days. A
  locked file or a full disk moves nothing aside: notes then run in memory and imports and
  saved trade offers are off; free the disk or restart. After a damaged phone alerts file,
  people turn alerts on again on each phone; while that file is locked or the disk is full,
  alerts are off and `data` says `damaged` until a restart finds it readable. A newer schema ("was written by a newer OnTheClock") or a
  full disk still stops the start, as before.
* **Alert "No accounts"** (`accounts: none`): the accounts file has no account, so every
  key answers 401. After a damaged file this is expected: make an account again
  (`ontheclock admin accounts create NAME --server URL`, or sign in with an admin email). New accounts are
  numbered above any number the other files still hold (notes, imports, saved trade offers,
  phone alerts and their settings, ESPN copies), so nobody sees another's data.
* **Changing `SCHEMA_VERSION`** in `accounts.py` or `imports.py`: a rolled-back server
  refuses a newer file. Release a version that can run on the new schema first, then the
  one that writes it (`test_damaged_files.py` pins both numbers). The drafts stored
  inside `imports.sqlite3` follow no such rule: an older server skips one it can't read
  (it stays in the file, and is read again on the newer version).
* **"The API is closed"** (503): `ONTHECLOCK_ACCOUNTS_DB` is not set.
* **"Sign-in is not set up"**: one of `ONTHECLOCK_GOOGLE_CLIENT_ID`,
  `ONTHECLOCK_GOOGLE_CLIENT_SECRET` or `ONTHECLOCK_ACCOUNTS_DB` is missing (the server's
  log says which). **Google says `redirect_uri_mismatch`**: the redirect URI in step 10
  must match the server's address exactly, `https://` and `/auth/google/callback`
  included.
* **Admin commands say "no admin routes"**: `ONTHECLOCK_ADMIN_TOKEN` is not set on the
  service. Railway holds variable changes until you press **Deploy** on the banner it
  shows.
* **Lost the admin token**: make a new one (step 5) and replace the variable. Accounts
  are not affected.
* **"sign-in data is sealed with a data key this server doesn't have"**: the server's
  `ONTHECLOCK_DATA_KEY` was removed or changed. If you still have the old key, set the
  variable back to it and nothing is lost. **Lost the data key** for good: Google
  sign-in and invite-list changes stay refused until you give up on what it sealed:
  `ontheclock admin accounts drop-unreadable --server https://...` (admin token as in
  step 9). It forgets the emails, Google ids and invite-list entries the server can't
  open and prints only how many. Accounts keep working by access key; a person who
  signed in with Google gets a new account at their next sign-in, once you add their
  email to the invite list again (the whole list has to be entered again). Imported
  league drafts sealed with the lost key can't be read either; see SECURITY.md. It also
  forgets the phones and leagues that phone alerts kept under the old key, and prints how
  many phones: restart the service, and people turn alerts on again on each phone. Until
  then alerts are off and `/healthz` says `data: damaged`; nothing kept for alerts is
  deleted, so setting the old key back brings every phone back.
* **The promote task does nothing**: read `data\promote\task.log` and the files in
  `data\promote\done\`. "no models routes": the service has no `ONTHECLOCK_MODELS_TOKEN`
  (run Register again) or `ONTHECLOCK_MODELS_DIR` is set on it. A lost or leaked models
  token: `.\deploy\model-promote-task.ps1 -Action Register -NewToken`.
* **New models are wrong**: `ontheclock admin models rollback` (above) puts the previous
  folder back; a deploy from the PC with `-Models` replaces them too.
* **Lost the volume**: every account is gone. Follow "Server back with an empty disk"
  above, in its order: saved files go back before anyone signs in.
* **Roll back**: in the service's **Deployments**, pick an earlier one, **Rollback**
  (or **Redeploy**).
* **The deploy workflow failed**: open the run in **Actions**. "a check did not pass":
  fix main first, nothing was deployed. "did not go live; the previous server is still
  answering": the build or Railway's health check failed, the old server kept running.
  "rolled back": the new server came up wrong (usually without models: deploy from the
  PC with `-Models` once). "settings differ": run the PC script with `-ApplyConfig`,
  then **Re-run jobs**.

## Why not Railway's own GitHub builds

Railway can build every push to GitHub by itself. That stays off (the service has no
source): it would build without waiting for the checks, without the `/healthz` check
and rollback above, and (untested) may not handle this repository's SHA-256 git format.
The deploy workflow uploads exactly one checked commit with the Railway CLI instead.

## Checked by CI

`.railway/config.test.ts` evaluates `.railway/railway.ts` against the pinned SDK and
checks it against the repository: the Dockerfile path exists, the health check is the
route the server serves and the smoke test calls, no source (so GitHub can't deploy a
server without models), no variables, the volume attached at `/data` under its live
name, one replica.
`deploy/tests/railway-deploy.tests.ps1` runs the deploy script against stand-ins for
the Railway CLI and checks that it uploads only when the settings match, applies only
with `-ApplyConfig`, never applies a plan that removes or detaches anything, and stops
on every failure before uploading.

`deploy/tests/ci-deploy.tests.sh` runs the automatic deploy against a stand-in Railway
CLI and a stand-in server, and checks that it uploads the code alone, skips a commit
that is already live or older than the live one, rolls back a server that lost its
models or does not answer, leaves alone an old server Railway kept running, and stops
on bad settings before uploading.

`deploy/tests/model-promote-task.tests.ps1` runs the promote task with stand-ins: it
starts Python only when a request waits or, once an hour, when a send is remembered,
hands the token to it through the environment
only (never a command line or the log), and stops a run that hangs; the token reaches
Railway through stdin. `backend/tests/unit/test_model_upload.py` covers the server side
(zip checks, load check before the swap, rollback, which token opens which route) and
the promote command's checks on each request.

`deploy/smoke-test.sh` runs on every pull request against the built image, the way
Railway runs it: production mode, a root-owned volume at `/data`, the server running as
an unprivileged user, the API closed without keys, an account created through the admin
API and still valid after a restart, the dashboard served with its security policy,
no API docs exposed, and a PC deploy's models kept on the volume for a code-only deploy.
