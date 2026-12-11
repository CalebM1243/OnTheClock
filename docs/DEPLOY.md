# Deploying OnTheClock to Railway

This puts the server (the API, the live channel and the phone dashboard) on
[Railway](https://railway.com), where Sleeper can be reached and your phone can use it
from anywhere. It is written for Windows PowerShell, run from the repository folder.

What you end up with:

* one Railway service built from `backend/Dockerfile` (it also builds the dashboard),
  served at `https://<name>.up.railway.app`;
* a small volume at `/data` that holds the accounts file;
* **invite-only accounts**: nobody can sign up. Only someone you give a key to gets in.
  At first that is only you.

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

### 1. Install the Railway CLI

```powershell
npm install -g @railway/cli
railway --version
```

(Without Node: `scoop install railway`, or see
[the CLI docs](https://docs.railway.com/cli).)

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
cd "C:\Users\Caleb'\Source\Repos\OnTheClock"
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

Leave `ONTHECLOCK_API_TOKEN` unset: accounts replace it on the server. The image already
sets `ONTHECLOCK_ENVIRONMENT=production` and serves the dashboard.

Optional, for predictions that use managers' past drafts: deploy with `-Exclusions`
(step 7) and also add `ONTHECLOCK_PROFILE_SALT=<the contents of
%USERPROFILE%\.ontheclock\profile_salt>`. Without both, the server predicts from the
draft alone.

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

Add `-Research <a research run folder>` once you have findings worth serving, and
`-Exclusions $HOME\.ontheclock\profile_exclusions` for past drafts (see step 5).

The script deploys the **committed** code at your current commit (it warns about
uncommitted edits and leaves them out), copies the models in next to it, uploads it,
and streams Railway's build log. A build takes a few minutes. It ends with "Deployed
commit ...".

If PowerShell refuses to run scripts, allow your own for this window only:
`Set-ExecutionPolicy -Scope Process RemoteSigned`.

### 8. Check it

Open `https://<your domain>/healthz`. It should say `"status":"ok"` and
`"environment":"production"`. Until step 9, every API call answers 401: the server is
up, and closed.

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

## If something goes wrong

* **502 from the domain while the deploy is healthy**: the domain's target port is
  not the one the server listens on. Service **Settings**, **Networking**: set it to
  8080 (Railway's `PORT`).
* **Container exits with "docker-entrypoint.sh: No such file"**: the script got
  Windows line endings. The deploy script archives with `core.autocrlf=false` and
  `.gitattributes` keeps `*.sh` as LF; make sure you deploy a commit that has both.
* **"No linked project" though you ran `railway link`**: the link is stored per
  folder path, letter case included. Run the script from the same spelling of the
  folder you linked from (`C:\Users\Caleb'\Source\Repos\OnTheClock`).
* **"Service not found"**: the folder's link doesn't match a service. `railway status`
  shows the link; run `railway link` again and pick the project, environment and
  service. (`-Service <name>` deploys to another service of the linked project.)
* **Build fails**: the script prints Railway's build log. The same image is built and
  smoke-tested by CI on every pull request, so a failure that CI didn't see is usually
  the bundle (a wrong `-Models` folder).
* **Healthcheck fails / "OOM"**: open the deploy's logs in Railway. Out of memory on
  Free means switching to Hobby or lowering `ONTHECLOCK_PREDICTION_RUNS`.
* **"The API is closed"** (503): `ONTHECLOCK_ACCOUNTS_DB` is not set.
* **Admin commands say "no admin routes"**: `ONTHECLOCK_ADMIN_TOKEN` is not set on the
  service. Railway holds variable changes until you press **Deploy** on the banner it
  shows.
* **Lost the admin token**: make a new one (step 5) and replace the variable. Accounts
  are not affected.
* **Lost the volume**: every account is gone; create them again (new keys).
* **Roll back**: in the service's **Deployments**, pick an earlier one, **Redeploy**.

## Why deploy from the PC and not from GitHub

Railway can also build every push to GitHub. That is left off on purpose: the models
and research findings are on your PC and stay out of the public repository, and the
server is useless without the models. The script deploys exactly one commit plus those
files. (Whether Railway's GitHub builds handle this repository's SHA-256 git format was
never needed, so it is untested.)

## Checked by CI

`deploy/smoke-test.sh` runs on every pull request against the built image, the way
Railway runs it: production mode, a root-owned volume at `/data`, the server running as
an unprivileged user, the API closed without keys, an account created through the admin
API and still valid after a restart, the dashboard served with its security policy,
and no API docs exposed.
