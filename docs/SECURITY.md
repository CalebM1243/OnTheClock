# Security and privacy: how OnTheClock keeps data, and how to remove it

The December 2026 security review's model and runbook. Findings and their status:
the review's findings list (linked from the project). Read this before giving anyone
else access, and whenever someone asks to be removed.

## What is kept, where

Every piece of user and league data the server receives, feature by feature (where,
how long, encrypted, deleted with the account, named in the notice): [DATA_MAP.md](DATA_MAP.md).
The table below is the summary, with the PC-side copies.

| Data                                                                                                                                                           | Where                                                                           | Protection                                                                                                                                                                                                                                                                                                                         |
| -------------------------------------------------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Accounts: name, SHA-256 of the key, created/last seen; for Google sign-in also the email and Google's user id                                                  | `accounts.sqlite3` on the Railway volume                                        | No key or session token is ever stored (SHA-256 only). Emails and Google ids sealed with AES-256-GCM (`ONTHECLOCK_DATA_KEY`), each bound to its account; plain until that variable is set                                                                                                                                          |
| Signed-in sessions (browser cookie or extension)                                                                                                               | `accounts.sqlite3`                                                              | SHA-256 of the token only; end after 30 days unused, 180 days at most, and at once when the account is disabled, deleted or its email leaves the invite list                                                                                                                                                                       |
| Invite list (emails allowed to sign in)                                                                                                                        | `accounts.sqlite3`; the operator's own emails in `ONTHECLOCK_ADMIN_EMAILS`      | Sealed like account emails; shown only on the operator's admin page                                                                                                                                                                                                                                                                |
| Shared league drafts (a private league's past seasons, saved only after a member presses "Share past drafts"; draft-room and scouting reads then refresh them) | `imports.sqlite3` on the Railway volume                                         | Ids are keyed hashes (`ONTHECLOCK_IMPORT_SALT`); each draft sealed with AES-256-GCM (`ONTHECLOCK_DATA_KEY`). Both secrets are Railway variables, never on the volume. A season not read again for 3 years is deleted (`RETENTION`); copies already exported into the training corpus are not, and follow the removal runbook below |
| Profile exclusion list (who must not be profiled)                                                                                                              | the deploy bundle / PC `~/.ontheclock/profile_exclusions`                       | Keyed hashes only (profile salt)                                                                                                                                                                                                                                                                                                   |
| Training corpus (crawled public Sleeper drafts), **every copy**:                                                                                               |                                                                                 | Ids are keyed hashes under the corpus salt (`~/.ontheclock/corpus_salt`); never committed to the repository                                                                                                                                                                                                                        |
| - the big crawl                                                                                                                                                | PC `data\sleeper-big`                                                           | as above                                                                                                                                                                                                                                                                                                                           |
| - the first crawl                                                                                                                                              | PC `data\sleeper`                                                               | as above                                                                                                                                                                                                                                                                                                                           |
| - the dynasty crawl (startups and rookie drafts, `--only-dynasty`)                                                                                             | PC `data\sleeper-dynasty`                                                       | as above                                                                                                                                                                                                                                                                                                                           |
| - the backtest's copy                                                                                                                                          | project files `backtest/corpus/sleeper/` (one shard)                            | as above                                                                                                                                                                                                                                                                                                                           |
| - the dynasty crawl's copy                                                                                                                                     | project files `dynasty/corpus/` (one shard)                                     | as above                                                                                                                                                                                                                                                                                                                           |
| ESPN waiver advice from the extension (docs/WAIVERS.md): player names, projections, the person's roster and the league's rostered player ids                   | Server memory, and the upload sealed on disk (`espn_leagues.sqlite3`)           | Per account, at most 10 leagues, dropped after 7 days (45 for a league that has not drafted); the snapshot carries no account ids or team, manager or league names                                                                                                                                                                 |
| Past league seasons for the waiver backtest (`sleeper seasons`, docs/WAIVERS.md): weekly lineups, points, claims and bids                                      | PC `data\sleeper-seasons`                                                       | Ids are keyed hashes under the corpus salt; no names or transaction notes; never committed. `sleeper forget` copies it without a person or league                                                                                                                                                                                  |
| Auction extracts                                                                                                                                               | project files `auction-extract-sleeper.json`, `auction-extract-sleeper-big.zip` | Draft hashes and picks only: no manager or league hashes, so no one can be found (or needs removing) in them                                                                                                                                                                                                                       |
| Caleb's own mock draft recordings                                                                                                                              | project files `draft-*.json`                                                    | Raw Sleeper data; the only account id in them is Caleb's                                                                                                                                                                                                                                                                           |
| Forgotten list (who was taken out of the corpus)                                                                                                               | PC `~/.ontheclock/corpus_forgotten`                                             | Keyed hashes only (corpus salt)                                                                                                                                                                                                                                                                                                    |
| Trained models                                                                                                                                                 | PC `data\models-*`, the volume                                                  | Averages (ADP, style clusters); no one's drafts                                                                                                                                                                                                                                                                                    |
| Dynasty ADP tables (`dynasty adp`)                                                                                                                             | project files `dynasty/adp/`                                                    | Averages per player; no draft, manager or league ids                                                                                                                                                                                                                                                                               |
| Live drafts followed                                                                                                                                           | server memory only                                                              | ESPN feeds readable only by the account that started them. `GET /api/v1/espn/feeds/mine` lists an account its own open feeds (league name, size, team, picks; never the write key), and an old feed's channel names its replacement only to a caller allowed to read the new one                                                   |

Secrets: `ONTHECLOCK_ADMIN_TOKEN`, `ONTHECLOCK_MODELS_TOKEN`, `ONTHECLOCK_STATUS_TOKEN`,
`ONTHECLOCK_DATA_KEY`, `ONTHECLOCK_IMPORT_SALT`, and on GitHub `RAILWAY_TOKEN` and
`OTC_STATUS_TOKEN`, live only in Railway's variables or GitHub's secrets; the PC keeps the models token DPAPI-encrypted. None is in the repository
(the git history was scanned in December 2026; since then `secret-scan.yml` runs `deploy/secret_scan.py` on every
pull request and push, plus every commit a pull request adds; a fake in a test goes in `KNOWN_FAKES` by exact
text and file, and is allowed nowhere else) or printed by any command.

## Sites the server reads on its own

- **Sleeper** (`api.sleeper.app`, `api.sleeper.com`): leagues, rosters, projections, player list.
- **ESPN's public fantasy site** (`lm-api-reads.fantasy.espn.com`, since 23 December 2026):
  this week's projections for Sleeper lineups (docs/LINEUP.md, "ESPN's number in Sleeper
  leagues"). One GET with the same fixed filter for everyone: no login, no cookie, and no
  user, league or account data is sent. The answer is parsed off the event loop with a
  size limit (40 MB), a 30 s timeout and a 10-minute keep, and a wrong, slow or missing
  answer only means Sleeper's number is used. Off with
  `ONTHECLOCK_SLEEPER_PROJECTION_AVERAGE=false`. Nothing from ESPN's answer is stored.

- **NOAA's public HRRR files** (`noaa-hrrr-bdp-pds.s3.amazonaws.com`, since the rain rule,
  December 2026): the rain forecast for the open-air stadiums (docs/LINEUP.md, "Rain"). GETs of an
  `.idx` text file and byte ranges of a GRIB2 file, the same for everyone: no login, and only
  a run time and forecast hour in the address, nothing about a user, league or account. A
  field is limited to 4 MB, the whole read has a 15 s timeout, and the field is decoded by
  our own numpy code (`adapters/grib2.py`), which refuses anything it does not recognise. A
  wrong, slow or missing answer only means no rain adjustment. Off with
  `ONTHECLOCK_RAIN=false`. Nothing from the answer is stored. Data credit: NOAA.

## Removing someone, on request

The public notice at `<server>/app/privacy/` tells people they can ask. Do every step
that applies, from the repository root on the PC, and tell them when it is done.

**A Sleeper user** (by username, or `--is-id` with the account id):

```powershell
$ot = "backend\.venv\Scripts\ontheclock.exe"
& $ot sleeper exclude <username>                       # never profiled again (live drafts)
& $ot sleeper forget  <username> --corpus data\sleeper-big --out data\sleeper-big-v2
```

`forget` puts them on the forgotten list (later crawls leave out every draft they are in)
and writes a copy of the corpus without those drafts. Do it for **every corpus copy** in
the table above, each into a new folder:

```powershell
& $ot sleeper forget <username> --corpus data\sleeper --out data\sleeper-v2
& $ot sleeper forget <username> --corpus data\sleeper-dynasty --out data\sleeper-dynasty-v2
& $ot sleeper forget <username> --corpus data\sleeper-seasons --out data\sleeper-seasons-v2
# the project files' copy: from a cloud session (same salt file), or delete it
ontheclock sleeper forget <account id> --is-id --corpus backtest/corpus/sleeper --out backtest/corpus/sleeper-v2
```

Check the counts each prints, train the next models from the new folders, then delete the
old folders (the project files' one too, or replace it with the new copy). Redeploy with
the updated exclusion list (`-Exclusions`) so the server stops profiling them too.

**A whole league** (any platform's league id): `sleeper forget <league id> --league` the
same way. For an ESPN league imported through the extension, also delete it on the server
for every account: `POST /api/v1/admin/imports/delete` with
`{"platform": "espn", "leagueId": "<league id>"}` and the admin token (from the password
manager; never put it in a file).

**A user of the product** can do it themselves: the account page (`<server>/app/account/`,
linked from the extension's settings, the dashboard and the privacy policy) shows what is
kept and deletes the account, its sessions, what the server keeps for it
(`ontheclock/account_data.py`) and their email's invite-list entry, in one go. For
them, `admin accounts delete <name>` (or the admin page) deletes the account, its
sessions and what the server keeps for it; also take their email off the invite list on
the admin page, or they can sign in again and get a new account.

## Before anyone else gets access

1. Set `ONTHECLOCK_DATA_KEY` and `ONTHECLOCK_IMPORT_SALT` (DEPLOY.md, step 5).
2. Make an address for removal requests and put it in the notice: the placeholder
   comment "REMOVAL CONTACT" in `clients/src/dashboard/privacy/index.html` says where
   (or ask a Claude thread to do it). Until then the notice says "the operator who gave
   them access". Tell each person you invite.
3. Check the findings list: every High item fixed.
4. Re-run the dependency audit (`dependency audit` workflow, Run workflow) and read the
   latest run.
5. Know that the server can't check who shares a league: that the sender has a team in it,
   and read the drafts from ESPN, is checked only in the extension, so any signed-in
   account could send invented drafts under any league id (as draft-room history always
   could). Weigh this before imported drafts are used for training.

## Sleeper picks fed by the extension (threat model)

The extension posts the picks it read from Sleeper's public API to
`POST /api/v1/sleeper/drafts/<id>/feed`, so the server need not poll (docs/CAPACITY.md).
It is the one place where a client writes into draft state that other people follow.

- **Who can write.** Any invited account (or the shared token), for any Sleeper draft
  id: Sleeper drafts are public, and one board is shared by everyone following the draft.
- **Who sees what is fed.** Only the one who fed it. A made-up bid can't be told from
  an honest read that is one bid behind, so what is fed is used only while the draft has
  a single viewer: one account, or one address for the shared token. Once a second one
  watches or feeds it, the server reads Sleeper itself, as for a draft nobody feeds,
  until it stops following that draft. The newcomer's first answer already comes from
  Sleeper. A lying feed therefore changes nobody's board but the liar's own.
- **What it can show (to the liar alone).** Invented picks, or (in an auction) an
  invented block. It cannot change or remove a pick already on the board, read anything
  private, or touch ESPN feeds (those are owned by the account that started them).
- **The check.** While one viewer's feed is used, the picks are still checked against
  Sleeper at most 60 seconds apart (`verify_seconds`). The check removes what Sleeper
  doesn't have, and then feeds for that draft are refused for 5 minutes
  (`distrust_seconds`). A different auction block is a lie when Sleeper's
  `last_action_at` says nothing happened since, or the fed draft claims a later action
  than Sleeper knows of.
- **What it costs.** A draft two people watch takes about 54 Sleeper calls a minute
  instead of about 1.4 (docs/CAPACITY.md). Anyone with a key can cause that for a draft
  they know the id of, within their account's draft allowance.
- **What bounds the rest.** The body is at most 1 MB and 1,000 picks; every pick and the
  draft are checked with the models the server's own reads use, and refused if they name
  another draft; the per-address limit and the account's draft allowance apply.
- **Not done.** Feeds aren't tied to a league the account belongs to (the server has no
  way to know). Before opening sign-up to people who aren't vetted, decide whether an
  account that contradicted a feed twice should lose the right to feed.

## Request bodies (all routes)

Every request body is capped before anything reads it (`api/body_limit.py`): at most
2 MB (`DEFAULT_LIMIT`, the largest any route takes), refused with 413 by its declared
`Content-Length` or, when it streams in without one, as soon as it passes the cap. This
matters because FastAPI reads a route's JSON body parameter _before_ the route's token
check runs: without the cap, anyone (no key needed) could make the server buffer a body
of any size on a route such as `DELETE /api/v1/account`. Routes still keep their own,
smaller caps after authentication (the ESPN history 1.5 MB, waivers 1 MB, and so on).
The operator's model upload (`/api/v1/admin/models`) is the one larger allowance
(`LARGER`); it checks its token and size as it streams. A route that needs more than
2 MB must be added to `LARGER`: `test_body_limit.py` fails otherwise.

Two more bounds sit in the same place. A body must be complete within 60 seconds
(`BODY_SECONDS`), or the request ends with 408. And without a key or session that lets
someone in, at most 16 KB is held (`UNKNOWN_LIMIT`); the rest is read and thrown away and
the answer is the route's own 401. Asking whether a key is good for this never replaces
the route's check (`Gate.knows` counts and records nothing).

## Install scripts (npm)

No npm package may run a script of its own while it is installed: `clients/.npmrc` and
`.railway/.npmrc` say `ignore-scripts=true`, which covers CI, the image and the PC that
rebuilds the extension. Nothing we install needs one. The one exception is the Railway
CLI in `deploy.yml`, whose install script downloads its program; its version is pinned.

## The League page features (review, December 2026)

Reviewed on 2026-12-16: the league routes merged since PR 283 (transactions report card,
manager profiles, season recap, ESPN trade reading) and the open League page and draft
tool PRs (300-333).

- **Login.** Every new route sits on a router with the token check and the per-client
  request limit. Live channels for practice drafts check the key in the first message,
  as the draft channels do.
- **One account's data.** Every ESPN-derived store (report card, power rankings, playoff
  odds, rivalries, trade analyzer, draft report, prep board notes, practice drafts) is
  keyed by the calling account, is registered as an account-data holder (so deleting
  the account drops it), and writers call `forget_if_deleted` after storing. A practice
  draft has a 128-bit random id and is readable only by the account that started it.
  Prep board notes are sealed on disk with `ONTHECLOCK_DATA_KEY`, at most 500 characters and
  400 players per account. The last ESPN league page reads are too
  (`ontheclock/league_copies.py`, issue #503), so a restart can work them out again; the
  league id is a keyed hash and the oldest go past 8 MB an account or 50 MB in all.
- **What the extension sends.** ESPN account ids (SWID), owner ids and member names
  stay in the page: past-season teams are matched to this season's by owner id in the
  page, and the server gets team numbers and team names only. Team names are kept in
  server memory and, sealed with `ONTHECLOCK_DATA_KEY`, in `espn_leagues.sqlite3` (7 days, 45 before the league's draft; [DATA_MAP.md](DATA_MAP.md)).
- **Bounds.** Uploads are capped in size and in every list (teams, weeks, moves,
  players). The slowest case measured (32 teams, 22 weeks, 60-player rosters, 800
  trades) grades with the what-if table in about 2.5 s on one core, inside the
  one-at-a-time grading slot; playoff odds add well under a second. Sleeper league pages
  read through the background share of the Sleeper budget, so they cannot slow a live
  draft.
- **Logs.** No new log line carries a league id, team, owner or account; validation
  errors name fields, never values.
- **Pictures.** Player headshots on the trades page load from `a.espncdn.com` and
  `sleepercdn.com` only (the dashboard CSP's `img-src`), with no referrer; the privacy
  notice says so. Addresses are built on the server from player ids.
- **News links (paid news checks, off by default).** Links are kept only if they are
  http(s), on the server and again in the panel.
- **The real-league fixture (PR 332).** Its 36 recorded ESPN answers were checked for
  names, ids and free text: team and manager names, the league id, every account id and
  transaction id are replaced, logos are placeholders, and no chat text is present.
  What is left is the league's real moves, lineups and scores with their dates, so a
  member of that league could recognize it; nobody else can tell which league it is.
- **Accepted for now (invite-only).** Any invited account can make the server read any
  public Sleeper league (about 35 to 110 Sleeper calls a read, cached 10 minutes); the
  per-client limit and the background Sleeper share bound it. Revisit before open
  sign-up.

## The full review before sharing (December 22, 2026)

The whole of `main` was read again, and a production-mode server on the reviewer's own
machine was attacked with two accounts, a signed-in browser session and no key at all.

- **Another account's data.** Every ESPN league page, live draft, live channel, practice
  league and import of one account answered 404 or empty to the other. `test_route_auth.py`
  covers every route without a key.
- **Forged requests.** Changes sent with a signed-in browser's cookie but from another
  site, with no `Origin`, a `null` one or a look-alike were refused, on the API, the admin
  forms and the websocket. A forged `X-Forwarded-For` doesn't dodge the sign-in limit.
- **Revoking.** Turning an account off closes its open live channel and refuses its key.
- **Files.** Model and rewind uploads refuse paths, links, duplicates, bombs and anything
  but the known names; captures are served only through their manifest.
- **The extension.** The key and sessions stay in the worker; pages and content scripts
  get only what the panel shows. The ESPN account id is read and compared in the page and
  never sent; the login cookie itself is never read.
- **Dependencies.** No known vulnerability in what runs. Five moderate ones in a build-only
  chain (`css-what`), which only ever reads our own pages; later lifted to fixed versions by
  the `overrides` in `clients/package.json`.

Known and accepted while access is invite-only; decide again before open sign-up:

- **Who is picking.** Anyone with an account who watches a Sleeper draft can say that a
  team is on autopick or back, and that changes the predictions of everyone watching the
  same draft on this server. ESPN drafts take it only from the account that started them.
- **Imported ESPN drafts are believed.** Any account can send past drafts for any league
  id, and the operator's export keeps the newest copy of a season. Nothing trains on them
  today. Before anything does, have the export compare copies from different accounts.

### Rechecked the same afternoon

What merged after that review was read and attacked the same way: sharing past ESPN drafts,
copying the captures to the PC, following an ESPN draft on a phone, Knockout leagues, the
log cleaner and the CI changes.

- **Shared drafts.** One account can't see, refresh or delete what another shared; the
  operator's export needs the admin token. Neither the league's number nor owner keys are
  on the disk or in the log, and deleting the account removes the rows from the file.
- **An ESPN draft on a phone.** Only the account that started a draft is listed it, may
  watch it, or is told which one took over after a reload. The write key is never listed.
- **The captures copy.** Needs the models or admin token and serves nothing outside its
  folder. The PC checks every name and hash, follows no redirect, and keeps the token out
  of the command line and the log. The files hold no person or league.
- **Forgotten with the account.** The league numbers and player lists remembered for a
  reload are now dropped when the account is deleted (they were in memory until a restart).

### Rechecked that evening

The 49 merges since then (through PR 654) were read, and the new ESPN routes were tried on a
local server with two accounts, before and after a restart.

- **Saved ESPN league reads.** One account gets nothing of another's, on any League page tab
  or after a restart. The file shows no team name or league id, and deleting the account
  removes its rows and its weekly copies of ESPN's numbers.
- **The weekly copies** are listed and served only with the admin or models token, and by
  exact file name.
- **Fed Sleeper picks** are used only while their sender is the draft's one viewer.
- **Turns.** ESPN waiver advice is worked out for one league at a time per account and two
  at a time in all, and an account with six running or waiting gets a 429
  (`api/turns.py`). The size limits of the weekly copies count replaced files too.
- **Dependencies and secrets.** `npm audit` finds nothing, build tools included, no Python
  package changed, and the secret scan of every commit is clean.

### Rechecked that night

The merges after PR 654 (through PR 711) were read, and phone alerts were attacked on a
local server, with the push services stood in for.

- **Push addresses.** The server only sends to the browser makers' push services: 45 odd
  addresses (internal hosts, look-alike names, encoded and split ones) were tried, and
  none led it anywhere else. It follows no redirect.
- **Phones belong to an account.** One account can't test, remove or count another's. The
  file shows no push address or key, no log line names one, and deleting the account
  removes its rows.
- **Player-line captures** hold no person or league; size, rows and fields are checked.
- **Taking turns** now covers the season stats behind ESPN advice and every Sleeper page
  of the League tab, so one account's many leagues wait for each other, not for
  everyone (`api/turns.py`, `waivers/espn_form.py`).
- **Forgotten with the account.** Trade ideas kept in memory for an ESPN league.
- **Dependencies and secrets.** `pip-audit` and `npm audit` find nothing; the one new
  package (`pyarrow`) is not in the server's image. The secret scan of every commit is
  clean.

### Rechecked on December 23

The merges after PR 711 (through PR 835) were read, and the League page and phone alerts
were run on a local server with a stand-in Sleeper.

- **One account's data.** Four accounts on the same ESPN league number each got alerts
  about their own copy only; a disabled and a deleted account got none.
- **Opened ESPN leagues are read in the background** (PR 822). The extension asks for
  one more site permission (ESPN's data host) and never for cookies: Chrome adds the
  login, and only the league's number, season and team number are kept on the computer.
- **The PC tasks** (PR 824) register themselves from `main`, which that PC already ran.
  They need no admin rights and make no token; jobs still pass their allowlist. Whoever
  can merge to `main` runs code on that PC ([DEPLOY.md](DEPLOY.md)).
- **Taking turns** covers the list of a Sleeper user's leagues and the keeper league
  read too. `tests/unit/test_league_places.py` fails on a new Sleeper league page without it.
- **Team names** on Sleeper leagues are the names given to teams, never a manager's own.
- **Dependencies and secrets.** `pip-audit`, `npm audit` and the secret scan find nothing.

### Rechecked that afternoon

The merges after PR 835 (through PR 897) were read and tried on a local server.

- **Saved trade offers** belong to one account: another can't see or undo them, the file
  shows no team, player or league, and deleting the account removes them.
- **After a damaged accounts file** new accounts are numbered above every number the other
  files hold, the saved offers and the "all my leagues" setting included. A damaged offers
  file is moved aside like the others and no longer stops the start.
- **"Alert me for all my leagues"** takes turns with the account's League pages when it
  looks leagues up, and notes at most 200 leagues left out.
- **Outside reads.** NOAA's forecast is asked for by time only, never followed to another
  address, and limited in size and time.
- **Copies to the PC** need the admin or models token and take only exact file names.
- **The draft-night backup** listens on that PC only and runs without accounts or secrets.
- **Dependencies and secrets.** `pip-audit`, `npm audit` and the secret scan find nothing.

## Live news checks between picks (money)

When the owner turns them on (`ONTHECLOCK_LIVE_NEWS`, docs/ARCHITECTURE.md "Live news
checks between picks"), every draft a client asks advice for can spend the owner's
API money.

- **What bounds it.** Per draft $0.25 and 8 checks, per account $0.50 a day, per day
  $2, per month $20 (UTC), enforced before each call is sent; the day's, the month's
  and each account's day spend survives restarts.
- **Per account.** A check counts against the day cap of whoever's advice asked for it:
  the caller's key on the channel (`account:<id>`, or the client address for the
  operator's shared token). Opening new mock drafts doesn't help: one account stops at
  $0.50 a day (about two drafts' checks), so it can use at most a quarter of the day's
  $2. The spend file keeps accounts under an HMAC of that key, not the id or address.
  Its key is random, made once and kept beside it in `spend.json.salt` (mode 600), so
  the spend file alone can't be turned back into addresses by trying them all; someone
  who can read both files can.
- **What's left.** Five or more busy accounts on one day can still use the whole $2
  between them, so later ones get no checks that day. Money stays within the owner's
  caps either way. Raise `ONTHECLOCK_LIVE_NEWS_DAY_CAP` (or lower
  `_ACCOUNT_DAY_CAP`) if many people draft on the same day.
