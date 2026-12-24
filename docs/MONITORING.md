# Monitoring: alerts when the live server is in trouble

Draft night allows no second chance. If the server is down, slow or failing, the owner
needs to hear about it before the next draft, not from a friend in the middle of one.
Everything here is free: it uses GitHub Actions (free on a public repository) and
GitHub issues. GitHub emails each new issue and comment, and its phone app sends
notifications.

## What raises an alert

| Alert                 | Raised when                                                                                                                                                                                                                                                                                                                                                                                                                                    | Checked by                                                                   |
| --------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ---------------------------------------------------------------------------- |
| **Down**              | `/healthz` gives no answer after three tries over two minutes (a deploy's restart is shorter)                                                                                                                                                                                                                                                                                                                                                  | `server-health.yml`, every 15 min                                            |
| **Status**            | `/healthz` answers with a status other than `ok`                                                                                                                                                                                                                                                                                                                                                                                               | same                                                                         |
| **Models**            | the server has no models it can read (`models` is not `present`), so predictions fall back to ADP order                                                                                                                                                                                                                                                                                                                                        | same                                                                         |
| **Errors**            | the server logged 3 or more errors in the last hour: an exception in a request, a websocket, a feed or a background task, or a "failed" line of its own                                                                                                                                                                                                                                                                                        | the server itself (`backend/src/ontheclock/monitor.py`), shown on `/healthz` |
| **Slow advice**       | in the last hour, at least 5 pieces of advice were timed and more than one in ten had people waiting over 8 s for it: from a new board on the live channel to the first advice on that board (waiting for the odds, a full queue and picks coming faster than the advice all count)                                                                                                                                                            | same                                                                         |
| **Weekly files late** | the Wednesday forecast's files and Sleeper's weekly stand-in (`/data/own_week`) were not fully refreshed in over 36 hours (`weeklyFiles` is `late` on `/healthz`; 2 hours after a first start, 36 hours after 1 August). Look at the server log for `weekly stand-in:` lines: not enough disk (the two numbers are logged), or a download that failed. The dated Wednesday copies are overwritten at their source, so each missed week is lost | the server itself (`waivers/stand_in.py`), shown on `/healthz`               |
| **Data damaged**      | a side file on the volume (notes, imports or accounts) was not a database and was moved aside as `<name>.damaged-<time>` in the last 7 days, or a store is off because its file is locked or the disk is full (`data` is `damaged` on `/healthz`). The server started without it                                                                                                                                                               | the server itself (`damaged.py`), shown on `/healthz`                        |
| **No accounts**       | the accounts file holds no account, so every key answers 401 (`accounts` is `none`): the file was lost or replaced, or this is a new server                                                                                                                                                                                                                                                                                                    | same                                                                         |
| **Deploy**            | an automatic deploy failed, was rolled back, or did not run because a check failed on main                                                                                                                                                                                                                                                                                                                                                     | `deploy.yml`, after each deploy                                              |
| **ESPN mock**         | the nightly live ESPN mock draft failed two drafting runs in a row: ESPN changed its draft page, or our board, panel or advice fell behind it ([ESPN_MOCK_TEST.md](ESPN_MOCK_TEST.md))                                                                                                                                                                                                                                                         | `espn-mock.yml`, nightly                                                     |
| **Sleeper mock**      | the nightly live Sleeper check failed two runs in a row: Sleeper changed its API or draft page addresses, stopped letting the extension read it, or our board fell out of step with Sleeper's ([SLEEPER_MOCK_TEST.md](SLEEPER_MOCK_TEST.md))                                                                                                                                                                                                   | `sleeper-mock.yml`, nightly                                                  |

The in-season captures have their own daily check (`captures-health.yml`,
[CAPTURES.md](CAPTURES.md)).

`/healthz` is public, so it shows the server's own alerts only as short names:
`"health": "ok"` or `"degraded"`, and `"alerts": ["errors", "slowAdvice"]`. It never
shows messages or draft ids (the planner's counts below are the only counts, and only
for readers with the status token). The details are in the server's logs.

## The whole-draft planner (#682, #931)

`/healthz` also says whether the whole-draft planner finishes its plans, with counts since
the server started (they restart from 0 with each deploy). Counts and seconds only: no
draft id, league or account, and no error text. Like the other details, they follow the
status token rule below.

| Field                                         | Meaning                                                                                                                                             |
| --------------------------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------- |
| `planner`                                     | `off` (`ONTHECLOCK_PLANNER_SECONDS` is 0), `loading` (warm-up not over), `broken` (the compiler library can't run here; see the server log) or `ok` |
| `plannerStarted`                              | plans started. Each ends in exactly one of the next four, or is still running                                                                       |
| `plannerFinished`                             | made a plan in time                                                                                                                                 |
| `plannerLate`                                 | over its time limit (also one that waited behind another past it)                                                                                   |
| `plannerFailed`                               | raised an error                                                                                                                                     |
| `plannerDropped`                              | the board moved on, or the server shut down, before it ended                                                                                        |
| `plannerSkippedBusy`                          | boards that got no plan because one was running and one waiting                                                                                     |
| `plannerSkippedMemory`                        | boards that got no plan because the container used over 85% of its memory                                                                           |
| `plannerLastSeconds`, `plannerSlowestSeconds` | time of the last and the slowest plan that finished in time, from the pick being asked for; empty until one has                                     |

Drafts the planner is never meant for (auction, keeper, dynasty, best ball, linear) and
boards with no pick odds are counted nowhere. To settle #682, run one snake practice draft
and read these once: if `plannerLate` or `plannerSkippedMemory` is most of
`plannerStarted` plus the skips, plans mostly don't happen on this plan of the host. No
alert is raised for it.

## The status token

Without a status token, anyone can read `/healthz`, including `liveDrafts` (how many
drafts the server is following right now, which tells a stranger when someone is
drafting) and the alert names. With `ONTHECLOCK_STATUS_TOKEN` set on the server,
`/healthz` answers only `{"status": "ok"}` to everyone else, which is all Railway's own
health check needs. The details go to a request that sends
`Authorization: Bearer <status token>`; the admin and models tokens work too, so the
PC's model-promote task needs no change.

Everything in this repository that reads the details sends the GitHub secret
`OTC_STATUS_TOKEN`: the deploy workflow, the server health check and the captures check.
If the secret is missing or wrong once the server hides its details:

- the deploy stops **before uploading anything** and says to set the secret (no false
  rollback);
- the health check opens a `server-alert` issue that names the secret;
- a deploy or a model promote that can't read `liveDrafts` waits as if a draft were under
  way, so neither can restart the server in the middle of a draft.

To turn it on, from the repository root on the PC (the token is never shown):

1. Make the token and put it on the clipboard:
   ```powershell
   $t = backend\.venv\Scripts\ontheclock.exe admin new-secret
   $t | Set-Clipboard
   ```
2. **First** add it to GitHub: the repository's Settings > Secrets and variables >
   Actions > New repository secret, name `OTC_STATUS_TOKEN`, paste, Add secret.
3. **Then** set it on the server (this restarts it once):
   ```powershell
   $t | railway variable set ONTHECLOCK_STATUS_TOKEN --stdin --service OnTheClock
   Set-Clipboard -Value ' '; Remove-Variable t
   ```

In that order nothing breaks in between: a server without the variable still shows its
details to everyone, token or not. To turn it off, delete the Railway variable.

## How the alert reaches you

`deploy/server_alert.py` keeps **one open issue per kind**: `server-alert` for the
server, `deploy-alert` for deploys, `espn-mock-alert` for the nightly ESPN mock draft and
`sleeper-mock-alert` for the nightly Sleeper check (both open only after a second failure
in a row).

- **Trouble starts:** an issue opens, saying what is wrong and linking here. GitHub
  emails it.
- **Trouble continues:** nothing new is sent while the problem stays the same, so an
  outage is not an email every 15 minutes. If what is wrong changes (for example, it
  was down and now only slow), one comment says so.
- **All is well again:** a comment says when, and the issue closes itself.

You get these emails because you watch the repository, which is the default for its
owner. To check, open the repository on GitHub and look at the **Watch** button. It
should show "All Activity", or "Custom" with Issues ticked.

## When an alert fires

1. **Down.** Open the Railway dashboard (project "ontheclock", service "OnTheClock")
   and look at Deployments and Logs. If this is not a deploy, first check whether the
   plan or trial has ended (Railway stops the service then): choose a plan, then run
   Actions > deploy > Run workflow. If the disk came back empty, see "Server back with
   an empty disk" in [DEPLOY.md](DEPLOY.md). Railway restarts a server that crashed. If the
   last deploy is the cause, roll back from the Deployments tab, or run the deploy
   workflow by hand once a fix is on main.
2. **Errors.** Read the logs around the time in the issue: on Railway's Logs tab,
   filter by `ERROR`, or run `railway logs` from the PC in the repository folder. Each
   error line names what failed.
3. **Slow advice.** Usually the server is overloaded: more drafts than its one CPU can
   advise on in time. The logs have one line per piece of advice: `advice for draft …
: N s`. Look for long ones, and for many drafts at once.
4. **Models.** Deploy the models again from the PC:
   `.\deploy\railway-deploy.ps1 -Models data\models-…`
   ([DEPLOY.md](DEPLOY.md)).
5. **Deploy.** Open the run linked in the issue. A failed check on main means the next
   good commit deploys itself. A rollback means the new server was unwell, and the old
   one is still serving.

The issue closes itself after the next check that finds all well. Close it by hand
only if you want it gone sooner.

## Checks every 15 minutes

GitHub's cron is not to be trusted for this: after the check went live on 2026-12-15 it
started **1** of about 78 due runs in the first day ([#355](https://github.com/CalebM1243/OnTheClock/issues/355)).
So each run of the check ends with a second job, "monitor: start the next check after
the wait timer", that waits in the `health-timer` environment and then starts the next
run (`deploy/health_chain.py`). The wait holds no runner, so it doesn't slow CI.

**Owner step, once (free):** on GitHub, open the repository's **Settings > Environments**,
click **health-timer** (or **New environment** and name it `health-timer`), tick **Wait
timer**, enter **13** minutes and click **Save protection rules**. Add no secrets to it
and no required reviewers. Then run "server health" once by hand (Actions tab > server
health > Run workflow) to start the chain.

How it is kept safe:

- **No fast loop.** If the second job starts less than 10 minutes after its run did,
  there is no wait timer: it starts nothing and leaves a warning on the run. Without the
  timer, the check runs only when GitHub's cron gets to it, as before.
- **One chain.** Only the newest unfinished run starts the next one, so cron runs,
  manual runs and deploys never add up to several chains.
- **Survives a hung checkout.** On 12-18 the job's checkout hung, the job was
  cancelled and checks stopped for three hours until cron's next start. The job now
  times each checkout out at two minutes, tries once more, and starts the next run
  before anything optional.
- **Restarts by itself.** Every finished deploy on main runs the check too (the server
  just changed, so it is worth a look), which restarts a chain that stopped.
- **Doesn't hold back deploys.** The deploy waits for every check on the commit except
  those named `monitor:`, so a check waiting on its timer, or one that found the server
  down, never blocks the deploy that may fix it.
- **The other scheduled checks ride along.** Cron skipped those too (on 12-16 the
  nightly ESPN mock's first night never started, and the captures check ran 17 hours
  late). Each link of the chain starts the nightly mock drafts, the daily captures and
  League pages checks or the weekly dependency audit once if its time passed 45 minutes ago with no run
  since (`health_chain.py overdue`; their times are in `DAILY`, which a test keeps
  equal to each workflow's `cron:` line). The 45 minutes is a balance: on a day cron is more than an hour late, one extra run of that workflow can happen.
- **Quiet months.** GitHub switches a public repository's scheduled workflows off after
  60 days with no repository activity. On the first run of each UTC day the chain's last
  step (`health_chain.py keep-on`) enables every workflow that has a `schedule:`, and
  says in the run's summary if one had been switched off for inactivity. A workflow a
  person disabled by hand stays off. Its failures are warnings only.
  **Not verified:** GitHub does not document that enabling a workflow which is already
  on restarts its 60-day count, nor that the chain's own self-started runs keep going
  once the schedule is off. So on **1 August 2027** check by hand (also a step in issue
  #244): in the Actions tab no scheduled workflow says it is disabled, and each has a
  run in the last two days (the weekly audit: eight days; captures health runs April to
  January).
- To stop the checks, disable the "server health" workflow in the Actions tab (or
  remove the wait timer: the chain then stops after its current run).

## Changing it

- Thresholds: `MonitorLimits` in `backend/src/ontheclock/monitor.py`.
- How often the server is checked: the wait timer of the `health-timer` environment
  (above). The `cron` line in `.github/workflows/server-health.yml` is only a backup.
- The server checked: the `OTC_URL` repository variable (the default is the
  production URL).
- To pause alerts, disable the "server health" workflow in the Actions tab.

How many drafts the server handles before advice slows (and the alert fires):
[CAPACITY.md](CAPACITY.md).
