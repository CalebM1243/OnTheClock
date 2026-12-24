# Moving to a new PC

Several things exist only on the PC you use now. Copy them in the order below and the
new PC carries on where the old one stopped. Skip a step and something is lost for good,
most of all the news evidence log that the 2027 preseason test counts on
([PRESEASON_TEST_2027.md](PRESEASON_TEST_2027.md)).

**Rules, before anything else**

1. **Don't move between 9 July and 7 September 2027.** The news log and the Sleeper copies
   must come in every day then, and the three seals (mid-July, mid-August, late August)
   and the check over all of them on 7 September are made from the PC's log. If the new PC
   comes in that window anyway, set it up and check it, but **leave the old PC working
   until the last seal has been verified** (`ontheclock news seal --verify`, in
   PRESEASON_TEST_2027.md, "Step B"), and don't start the tasks on the new one.
2. **Never run the news task on both PCs with copies of one log.** Each PC then
   adds different lines after the same line number: two chains that can't be joined
   afterwards (`deploy\move-check.ps1` and the test in
   `backend/tests/unit/news/test_move_evidence.py` show it). The old PC's tasks are
   removed in step 1 and its log is never touched again after the copy.
3. Nothing here costs money. The old PC stays as it is until step 6 says it is safe to
   wipe.

## What lives only on the old PC

`deploy\move-check.ps1` lists every row of this table as OK or MISSING, with its size and
newest file date. It only reads, prints no secret, and runs on either PC.

| What | Where | If it is left behind |
| --- | --- | --- |
| News evidence log (hash chain, signed time stamps, seals) | `data\news` | Seals already made can't be verified. A new log started in the middle of the summer breaks `news seal --verify` over all cutoffs |
| Dated Sleeper copies, copies of the server's captures | `data\snapshots`, `data\server-captures` | The second copy the test counts on is gone |
| Trained models, promote and job records | `data\models-*`, `data\promote`, `data\jobs` | Models can't be sent again after a lost server disk |
| Crawled training drafts and their salt | `data\sleeper-big`, `%USERPROFILE%\.ontheclock\corpus_salt` | Under another salt the same draft gets another id, so the split between training, test and sealed drafts no longer matches |
| Models token | `%USERPROFILE%\.ontheclock\models_token.dpapi` | **Can't be copied:** it is encrypted for that Windows user on that PC. Step 4 makes a new one |
| Scheduled tasks, the unpacked extension, the Railway and Claude Code sign-ins | Windows, Chrome | Made again by `deploy\home-setup.ps1` and by hand (step 4) |

Sizes: run `deploy\move-check.ps1` on the old PC; it prints each one. The news log and the
models are small next to `data\sleeper-big`. What can be skipped:

* `data\jobs`, `data\promote\done`: only records of finished work. `home-setup.ps1` queues
  the waiting jobs again.
* `data\sleeper-big`: only if you accept fewer training drafts. With the same salt a new
  crawl gives the same ids to the drafts it finds again, but Sleeper may no longer return
  every old league, so a later crawl isn't a copy. The salt itself is **never** skipped.
* Everything else in the table is copied.

`data\tasks` is **not** copied on purpose: its "removed on purpose" markers (step 1 makes
them) would stop the new PC's tasks from registering.

## 1. On the old PC: stop everything

Windows PowerShell, in the repository folder.

```powershell
.\deploy\setup-pc.ps1 -Action Unregister
.\deploy\news-task.ps1 -Action Unregister
```

The first removes the job runner, model promote, captures copy and Sleeper snapshot
tasks, the second the daily news task. Each leaves a marker so that nothing registers
them again. If a task was running (the news task takes minutes), wait until it has
finished before copying: Task Scheduler shows "Running" while it works.

Then check the news log and write down its newest checkpoint:

```powershell
.\backend\.venv\Scripts\ontheclock.exe news verify --out data\news
.\deploy\move-check.ps1
```

`verify` must print `ok`. `move-check.ps1` ends with the checkpoint, **SEQ:HASH**: a
sequence number, a colon and 64 hex characters. Copy it somewhere outside this folder
(an email to yourself, a note on your phone). Keep the `move-check.ps1` output too: the
sizes are what step 3 compares against.

## 2. Copy the folders

Plug in an external drive (or a shared folder), and copy every folder of the table, but
not `models_token.dpapi`. `robocopy` keeps file dates; its exit codes below 8 mean success.

```powershell
robocopy "data\news" "E:\move\data\news" /E /COPY:DAT /DCOPY:DAT /R:1 /W:1
robocopy "data\snapshots" "E:\move\data\snapshots" /E /COPY:DAT /DCOPY:DAT /R:1 /W:1
robocopy "data\server-captures" "E:\move\data\server-captures" /E /COPY:DAT /DCOPY:DAT /R:1 /W:1
robocopy "data\promote" "E:\move\data\promote" /E /COPY:DAT /DCOPY:DAT /R:1 /W:1
robocopy "data\sleeper-big" "E:\move\data\sleeper-big" /E /COPY:DAT /DCOPY:DAT /R:1 /W:1
Get-ChildItem data -Directory -Filter "models-*" | ForEach-Object {
    robocopy $_.FullName "E:\move\data\$($_.Name)" /E /COPY:DAT /DCOPY:DAT /R:1 /W:1
}
Copy-Item "$env:USERPROFILE\.ontheclock\corpus_salt" "E:\move\corpus_salt"
```

(`E:\move` is where your drive is. Add `data\jobs` the same way if you want it.) The salt
is a secret that decides which drafts are test drafts: keep the drive private, and
delete the copy when the move is done.

## 3. On the new PC: put them in place

Install what [DEPLOY.md](DEPLOY.md) lists (steps 1 and 2: Node.js, the Railway CLI, then
`railway login`) and Git for Windows 2.42 or newer (this repository uses the SHA-256
object format; an older Git can't clone it). Then:

```powershell
git clone https://github.com/CalebM1243/OnTheClock.git
cd OnTheClock
```

Copy the folders back **before** step 4, so that no task starts a new log:

```powershell
robocopy "E:\move\data" "data" /E /COPY:DAT /DCOPY:DAT /R:1 /W:1
New-Item -ItemType Directory -Force "$env:USERPROFILE\.ontheclock" | Out-Null
Copy-Item "E:\move\corpus_salt" "$env:USERPROFILE\.ontheclock\corpus_salt"
```

Install the backend (`uv sync` in `backend`, see backend\README.md), then check the news
log against the checkpoint you wrote down. `verify` re-hashes the whole log, so it takes
a while on a big one:

```powershell
.\backend\.venv\Scripts\ontheclock.exe news verify --out data\news --expect <SEQ:HASH>
```

It must print `ok`. A line `the log does not hold the checkpoint` means the copy is
shorter than the original or is another log: stop, copy again, and don't go on.

Run `.\deploy\move-check.ps1` and compare each size with the old PC's. Everything is OK
except the token and the tasks, which the next step makes. `data\jobs` and `data\sleeper-big`
show as `absent`, not MISSING, when you skipped them.

## 4. On the new PC: tasks, token, extension

```powershell
railway link
powershell -ExecutionPolicy Bypass -File .\deploy\home-setup.ps1
```

`railway link` is run in the repository folder and picks the same project and service as
before ([DEPLOY.md](DEPLOY.md), step 3). `home-setup.ps1` registers the tasks, builds the
extension and makes a **new models token**, because the old one can't be copied; the new
one replaces the old on the server (Railway restarts the server once). From then on the
old PC's token no longer works, which is why step 1 removed its tasks first. If the token
step failed, run it alone:

```powershell
.\deploy\model-promote-task.ps1 -Action Register -NewToken
```

By hand, in Chrome (the old PC's Chrome profile doesn't move):

1. `chrome://extensions`: turn on Developer mode, **Load unpacked**, choose
   `clients\dist\extension` in the new clone. Open its settings and sign in again.
2. Open each ESPN league once, so the extension learns it.
3. In the extension's settings, tick **Keep my ESPN leagues current when Chrome is
   closed** again if you used it.
4. Sign in to Claude Code on the new PC, if you use it there.

## 5. Check it works

* `.\backend\.venv\Scripts\ontheclock.exe news verify --out data\news --expect <SEQ:HASH>`
  prints `ok` (again, now that the tasks have run once).
* Every task has run once: `.\deploy\news-task.ps1 -Action RunNow`,
  `.\deploy\snapshot-task.ps1 -Action RunNow`, `.\deploy\captures-task.ps1 -Action RunNow`
  and `.\deploy\model-promote-task.ps1 -Action RunNow` each end without an error, and
  `.\deploy\move-check.ps1` shows no MISSING.
* `https://<the server>/healthz` shows a fresh `capturesCopiedAt` after the captures run
  (CAPTURES.md, "The alarm").

## 6. Wipe the old PC

Only now, and only after the new PC's news task has added lines and `verify` still
says `ok`. Until then keep the old folders (not the tasks) as the fallback. Then delete
the copy on the external drive: it holds the corpus salt.

## What was and wasn't tested

The script and the evidence-log claims are tested on Linux in CI (`deploy/tests/move-check.tests.ps1`,
`backend/tests/unit/news/test_move_evidence.py`). A real move on Windows has never been done: the
`robocopy` lines, the Chrome steps and the new token were not run on a real PC.
