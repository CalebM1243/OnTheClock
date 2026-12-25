# Data map: what the server keeps about people and leagues

An audit of every piece of user or league data the extension and the dashboard send,
and what the server does with it (December 16, 2026, brought up to date on
December 22, 2026 with the stores added since). It complements [SECURITY.md](SECURITY.md), which has the removal
runbook and the PC-side copies (training corpus, crawls, exclusion and forgotten
lists). Read this before adding a route that receives or keeps anything about a person
or a league.

Two tests keep it true:

* `backend/tests/unit/test_data_notice.py`: every account-data holder (the per-account
  stores that account deletion drops, `ontheclock/account_data.py`) must have a row
  here (its name in backticks) and a line in the public privacy notice
  (`clients/src/dashboard/privacy/index.html`).
* `backend/tests/unit/test_account_api.py`: the list of holders a server has.

Columns: **Deleted with the account** means `DELETE /api/v1/account` (and the operator's
`admin accounts delete`) drops it. **Notice** says where the privacy notice names it.

## On the server's disk (Railway volume `/data`)

| Data | Sent by | File | Kept for | Encrypted | Deleted with the account | Notice |
|---|---|---|---|---|---|---|
| Account: name (the operator's choice, or the email's part before the @ with Google sign-in), SHA-256 of the key, key hint, created, last seen, disabled | operator or Google sign-in | `accounts.sqlite3` | until deleted | name plain; key never stored | yes | "If you use it" |
| Google email and Google id | Google sign-in | `accounts.sqlite3` | until deleted | AES-256-GCM (`ONTHECLOCK_DATA_KEY`) | yes | "If you use it" |
| Sessions: SHA-256 of the token, kind, times | sign-in | `accounts.sqlite3` | 30 days idle, 180 days max | hash only | yes | "If you use it" |
| Chosen accounts for a feature: account number, feature name, when ticked (no personal details) | operator, on `/admin` | `accounts.sqlite3` (`account_features`) | until unticked or the account is deleted | no (nothing personal) | yes | no (not shown to the person) |
| Invite list (emails) | operator | `accounts.sqlite3` | until removed | AES-256-GCM | the person's own entry, on self-delete | "If you use it" |
| Open sign-up's day count: a date and a number of accounts made (no person); and, in memory only, a keyed hash of the Google id of each person it made an account for today | sign-up | `accounts.sqlite3` (the number); server memory (the hashes) | the number 7 days; the hashes until 00:00 UTC, also after the account is deleted, and not past a restart | hash key made at start-up, never stored | no (not about a person; the hash is in memory only) | "If you use it" |
| A random id of the accounts file itself (says nothing of anyone); listed with ESPN's numbers so the PC's copy can tell a rebuilt server | made by the server | `accounts.sqlite3` | as long as the file | plain | no (not about a person) | not needed |
| `league-imports`: an ESPN league's past drafts (players, picks, settings; league, draft and owner ids as keyed hashes; no names) | extension, once a league member presses "Share past drafts" on the ESPN league page and agrees; the draft room and scouting report then only refresh it | `imports.sqlite3` | 3 years after that season was last read, or until deleted there or on the account page (at most 10 MB an account and 100 MB in all, and a draft of at most 32 teams, 60 rounds and 2,000 picks) | AES-256-GCM, ids HMAC (`ONTHECLOCK_IMPORT_SALT`) | yes | "If you draft in a league…" and "If you use it" |
| `phone-alerts`: the push address and keys of each phone turned on for alerts, the leagues turned on (platform, league id, Sleeper username, the phone's time zone, the NFL teams on the roster, whether the waiver alerts are on (the evening before claims run, Sunday and Monday night, and before the trade deadline), which trade deadline was last told, whether the "all my leagues" switch found the league, the league's name (on ESPN, the person's own team name where the league's isn't known) as last read), what was sent for each kickoff (ids of the starters named, sealed), the "Alert me for all my leagues" setting (on or off, waivers on or off, the Sleeper username, the time zone, the leagues left out as hashes, when the last look was), with "Remind me before my drafts" on, each undrafted league's id, draft id, name, draft time, your draft spot, when it was read and which reminders went out, and the server's own signing key ([ALERTS.md](ALERTS.md)) | dashboard ("Turn on alerts", "Alert me before kickoff", "Alert me for all my leagues") | `phone_alerts.sqlite3` | until turned off, refused by the push service (404 or 410) or the account is deleted (phones also go on "sign out everywhere else" and on the operator's sign-out or removal from the invite list); 5 phones and 10 leagues an account; sent records 14 days | AES-256-GCM (`ONTHECLOCK_DATA_KEY`), phone and league named by an HMAC; account number and kickoff time plain; off without the key | yes | "If you use it" |
| `espn-season-numbers`: (a) one copy per league and NFL week of the league's scoring rules and ESPN player ids, positions, injury statuses, this week's and the season's projection, average per game, `scoringType`; leagues told apart by a salted hash of the id; (b) one copy per season and day before the first kickoff, from an ESPN draft room, of ESPN's player ids, positions, ranks, auction values, average draft position, average auction price and season projection (`draft-lists/`); no team, roster, owner, league name, league id or player name (issues #602 and #761, [CAPTURES.md](CAPTURES.md)) | extension on an ESPN league page (same upload as the waiver advice) | `/data/espn-numbers/<account number>/` | until the account is deleted (5 MB an account, 20 MB in all, `ONTHECLOCK_ESPN_NUMBERS_TOTAL_MB`; when full, the account that holds the most gives up its oldest file that has a newer one, never the operator's); while sign-up is open to anyone, kept for the operator's account only | no: no names or league details; account number plain | yes | "If you use it" |
| `claude-connector`: the apps connected to an account through the Claude connector ([CONNECTOR.md](CONNECTOR.md)): which app (Claude), when connected and last used, SHA-256 of each access and refresh token (never the tokens); and the Sleeper username the person typed on the consent page | the consent page (Allow) | `connector.sqlite3` (a file found damaged is moved aside like the others) | access tokens 1 hour, refresh tokens 30 days since last use, until disconnected or the account is deleted; 10 connections an account | token hashes only; the Sleeper username AES-256-GCM (`ONTHECLOCK_DATA_KEY`), bound to its account, and not kept without the key; account number and times plain | yes | "If you use it" |
| `problem-reports`: what a person writes under "Report a problem" (kind, text, the page's name from a fixed list, the app's and extension's version, browser and system names and the browser's version, the window's size, whether the sender may be emailed, which account sent it if signed in; never the page's address, the user agent, an address or a screenshot; an email is looked up from the account when the box was ticked, never stored here) ([issue #1162](https://github.com/CalebM1243/OnTheClock/issues/1162)) | the report page (`/app/problem/`), signed in or not; the page's own list shows every value before sending; a signed-in person sees their own reports there (date, first 120 characters, done or not, at most 20) | `problems.sqlite3` (a file found damaged is moved aside; without the data key nothing is kept or read, but reports already there can still be deleted) | 180 days; a report marked handled goes 30 days after that; 1,000 at most (handled first, oldest first, never an open one); 5 a day an account, 3 an hour an address (counted in memory, never stored), 30 a day signed out | text AES-256-GCM (`ONTHECLOCK_DATA_KEY`); the short fields, account number and times plain | yes | "If you use it" |
| `saved-league`: the platform, league number and Sleeper username an account follows ([issue #1319](https://github.com/CalebM1243/OnTheClock/issues/1319)) | the League page, when signed in with Google and a league is picked there (or the account has none yet) | `accounts.sqlite3`, one row per account (a request body over 1 kB is refused) | until the account is deleted; replaced by the next pick | AES-256-GCM (`ONTHECLOCK_DATA_KEY`); account number plain | yes | "If you use it" |
| `usage-days`: which parts of the app an account used on which day (one bit per part: live draft, lineup, waivers and so on, and Sleeper, ESPN or Yahoo); no time, league, draft, player or address; the operator's own account and the shared token are not noted ([issue #1157](https://github.com/CalebM1243/OnTheClock/issues/1157)) | the server, as it answers a signed-in request or lets a draft channel in | `usage.sqlite3` (a file found damaged is moved aside; `ONTHECLOCK_USAGE_COUNTS=off` stops noting) | 35 days; deleting the account removes them | account number and a day, plain | yes | "If you use it" |
| Sign-up message: how many new accounts the owner has not been told about yet and where they signed up, since when, when a message was last tried, and whether it is on; no account and no person | sign-up, the usage page | `usage.sqlite3` | until told | plain numbers | no | "If you use it" |
| A link's tag: `?from=reddit` is held in memory with a sign-in in progress; a new account adds one to that tag's count, and the tag is not kept with the account. Nothing is stored in the browser | the link a person came through | memory, then the count below | ten minutes | plain | no | "If you use it" |
| Usage totals: people per part and day, people active in a day, 7 days and 30; new accounts per day and where they signed up (`direct`, `extension`, a link's tag such as `reddit` from `?from=reddit`, at most 20 a day, or `other`); refused sign-ins per day and reason. No account and no person | the same | `usage.sqlite3` | 800 days | plain numbers | no: they are numbers about nobody | "If you use it" |
| Pages that broke: per day, the page's name from a fixed list, the error's type, up to two places in our own scripts (file, line, column), the build or extension version, phone or computer, and how many. No account, address, message, league, player or typed text; at most 200 different rows a day ([issue #1345](https://github.com/CalebM1243/OnTheClock/issues/1345)) | a page or the panel, when it breaks (`POST /api/v1/page-errors`, open without a key) | `usage.sqlite3` | 90 days | plain | no: nothing in them is about a person | "If you use it" |
| The handcuffs page's list: each NFL team's first and second running back and the depth chart's date, from nflverse's public files (CC BY 4.0); no person or league in it | the server, once a day | `/data/kept/handcuffs.json` | until the next good read replaces it | no (nothing personal) | no (not about a person) | no |
| Try-draft totals: how many tries were opened, started and finished each day, and how many new accounts came from one ([issue #1188](https://github.com/CalebM1243/OnTheClock/issues/1188)); day, name and number only. A sign-in started from the try page holds that fact in memory with the sign-in in progress | the server, from the try-draft answers it sends (the owner signed in is not counted) | `usage.sqlite3` | 800 days | plain numbers | no: they are numbers about nobody | "If you use it" |
| Try-draft answers: every path of a four-pick draft against computer teams (names, positions, NFL teams and our own numbers) ([PRACTICE.md](PRACTICE.md#trying-a-draft-without-an-account)); no person or league in it | the server, by itself | `/data/kept/try/` | until replaced (the newest two) | no (nothing personal) | no (not about a person) | no |
| `trade-offers`: the trade ideas a person marked offered, accepted, refused or not interested: players on both sides, the other team's name, the week, the planned weekly numbers shown, the status and its time | trade page (Sleeper and ESPN) | `trade_offers.sqlite3` (a file found damaged is moved aside like the others) | until undone or the account is deleted; 200 a league, 2,000 an account, oldest out first | AES-256-GCM (`ONTHECLOCK_DATA_KEY`), league and idea as HMACs; account number, status and time plain; nothing is kept without the key | yes | "If you use it" |
| `board-notes`: a person's own notes and tags on players | dashboard (prep board) | `notes.sqlite3` (a file found damaged is moved aside as `*.damaged-<time>`, two kept per file; deleting any account deletes all such files, since they can't be searched) | until cleared (the person can also save their own notes to a file on their device from My notes, and load it back; the file holds only player ids, tags, note text and dates, and nothing is copied to the owner) | note text AES-256-GCM (`ONTHECLOCK_DATA_KEY`); player id and tag plain | yes | "If you use it" |
| `espn-league-copies`: the last ESPN league page reads, as the extension sent them (rosters, records, team names, weekly points, moves, league settings, and in the playoffs the winners bracket: team numbers and who won each game, no names or account ids), and the scouting report worked out from them (never its past drafts) | extension on an ESPN league page | `espn_leagues.sqlite3` | 7 days (practice league 14; 45 days for the waivers and scouting copies of a league ESPN says has not drafted; the season-history copy and the rivalries copy 180 days once the league's last week has been played), 10 leagues and 8 MB an account, 50 MB in all (`ONTHECLOCK_LEAGUE_COPIES_TOTAL_MB`; when full, the account that holds the most gives up its oldest read). When a waivers or scouting copy runs out, a marker without data (account number, league as an HMAC, which read, when) stays up to a year, so pages say "expired" instead of "never read"; deleted with the account | AES-256-GCM (`ONTHECLOCK_DATA_KEY`), league id as an HMAC; account number and kind of page plain; nothing is written without the key | yes | "If you use it" and "If you draft…" |
| Live news spend: today's and this month's dollars, per account under an HMAC tag | server | `<live news dir>/spend.json` (+ `.salt`) | the current day (account lines), month total | tags keyed | no (one day, a dollar figure under a keyed tag) | "who else sees it" |
| Live news findings: time, draft tag, player id, outcome, cost, the finding | server | `<live news dir>/findings.jsonl` (+ one rotated `.1`) | until the size cap rotates it out | draft named by an HMAC under a per-run random key (fixed here) | no (holds no account) | "who else sees it" |
| In-season captures of Sleeper (projections, player status, trending) | server, from Sleeper | `/data/captures` | for backtests | n/a | n/a: no person or league in them | not needed |
| Daily copy from 1 August to kickoff of ESPN's named analysts' own pre-season ranks (`espn-rankers`: ESPN player id, position id, rank type, slot, analyst id, place) | server, from ESPN's open fantasy address (no login, nothing about a user) | `/data/captures` | for measuring whether the best rankers beat the crowd; never shown | n/a | n/a: no person or league in them, no names | not needed |
| Models | operator | `/data/models` | until replaced | n/a | n/a: averages | not needed |
| Weekly stand-in forecast (`waivers/own_week`, owner only): public nflverse, ffopportunity and DynastyProcess files, and the preseason FantasyPros ranks. **The ranks are for personal use only**: never committed, never sent in a response | server, downloaded from GitHub | `ONTHECLOCK_OWN_WEEK_DIR` (`/data/own_week`) | replaced daily in season; ranks one file a season | n/a | n/a: no person or league in them | not needed |
| Wednesday forecast (`waivers/wednesday`, owner only): nflverse play by play, and copies of each Wednesday's betting lines, of the injured players it names, of Sleeper's preseason projections, and of **dated FantasyPros ranks** (weekly and rest of season, through DynastyProcess). **The ranks and anything made from them are for personal use only**: never committed, logged or sent to another account | server, downloaded from GitHub and Sleeper | `ONTHECLOCK_OWN_WEEK_DIR` (`wednesday-*`) | until removed; a few MB a season | n/a | n/a: no person or league in them | not needed |
| Advice worker hand-off (projection rows only) | server | a temp dir, 3 files at most, removed on shutdown | minutes | n/a | n/a: no person or league | not needed |

Deleting rows: all four SQLite files run with `secure_delete`, and the three with a
write-ahead log truncate it after a delete, and after plain emails are sealed (`ontheclock/sqlite_erase.py`), so a deleted account's
name, email ciphertext and imported drafts are overwritten in the files, not only marked
free (fixed here; before, a copy of the volume taken after a deletion still held them).
What was deleted before that is erased too: the first time the server opens each file, it
rewrites it whole (`erase_earlier`) and marks it as done.

## In the server's memory

Gone on a restart, except that the ESPN league page rows come back from
`espn-league-copies` above when the server has a data key. The same copies bring a league
back when the server let go of it earlier to keep memory in bounds (the league unused for
longest leaves memory first, only while its copies are on disk; `ONTHECLOCK_ESPN_LEAGUES_IN_MEMORY`
and `ONTHECLOCK_ESPN_LEAGUES_MEMORY_MB`). Nothing is kept longer or sent anywhere by that.

Per account (account-data holders):

| Holder | What | Sent by | Kept for | Notice |
|---|---|---|---|---|
| `espn-waivers` | ESPN waiver advice: the league's name and lineup settings, every team's player ids and display names, free agents, projections; the person's roster; the upload itself, compressed (to apply newer injury news) | extension on an ESPN league page | 7 days (45 days before the league's draft, none of it used as this week's advice after 7), 10 leagues | "If you use it" and "If you draft…" |
| `espn-lineups` | this week for the lineup tab: the lineup slots, every team's player ids, starters and display names, projections and who plays whom | same upload as `espn-waivers` | 7 days, 10 leagues | "If you draft…" |
| `espn-transactions` | graded trades, pickups and draft picks, team names, and the facts of each finished week (each team's score, record, starters and bench players with their points, awards; [STORY.md](STORY.md)) | extension (league history upload) | 7 days (180 days once the league's last week has been played), 10 leagues | "If you draft…" |
| `espn-power-rankings` | each team's points per week | same upload | 7 days (180 days once the league's last week has been played), 10 leagues | "If you draft…" (added here) |
| `espn-playoff-odds` | each team's playoff and title odds after each week; in the playoffs also each team's points per week (what the bracket needs) | same upload | 7 days (180 days once the league's last week has been played), 10 leagues | "If you draft…" (added here) |
| `espn-title-lines` (same holder as `espn-lineups`) | in the playoffs, each team's expected points for this week and the weeks after (numbers per team number, no player ids or names) and the empty spots of its lineup in words | same upload as `espn-waivers` | 7 days, 10 leagues | "If you use it" |
| `espn-trades` | the league as the trade analyzer reads it: rosters, records, team names, and how many trades and moves each team number made (from the league-history upload; no names) | same upload as `espn-waivers` | 7 days, 10 leagues | "If you draft…" |
| `espn-rivalries` | each pair of teams' head-to-head record, the regular-season games behind it (scores by team number), team names | extension on an ESPN league page | 7 days (180 days once the league's last week has been played), 10 leagues | "If you draft…" |
| `espn-scouting` | the scouting report: each team's drafting habits, team names (never the drafts) | extension on an ESPN league page | 7 days (45 days before the league's draft), 10 leagues | "If you draft…" |
| `espn-live-drafts` | an ESPN draft room: league settings, team names, owner keys (hashed in the browser), ESPN's player list, the picks | extension in the draft room | while followed: 12 h at most, 30 min after the tab goes quiet. The league's number and ESPN's player list are remembered after that, for a reload, until a restart or the account is deleted | "If you draft…" (added here) |
| `autopick-marks` | which teams of a draft you marked "on autopick" or "there" (team ids, no names), per draft; they change only your own odds and advice | your clicks on the draft page | until a restart (8 drafts at most per account) or the account is deleted | "If you draft…" |
| `yahoo-live-drafts` | a Yahoo draft room: league settings, team names, Yahoo's player list, the picks | extension in the draft room | while followed: 12 h at most, 30 min after the tab goes quiet. The league's number and Yahoo's player list are remembered after that, for a reload, until a restart or the account is deleted | "If you draft…" (added here) |
| `practice-espn-leagues` | an ESPN league's settings and team names for practice drafts | extension on a league page | 14 days, 10 leagues | "If you draft…" (added here) |
| `practice-drafts` | practice drafts being held (board, the league's names) | dashboard | while held | "If you draft…" (added here) |
| `draft-rewinds` | the result of rewinding a past Sleeper draft | dashboard | until a restart or the season's files change; 64 results or fewer in all | "If you use it" |

Shared, not per account (public data, or counters):

| What | Kept for | Why it isn't deleted with an account |
|---|---|---|
| Sleeper drafts being followed (board, Sleeper display names), fed by the server or by the extension's picks | while followed | public draft rooms shared by everyone watching |
| Sleeper league reads for the report card (with the facts of each finished week, [STORY.md](STORY.md)), draft report, playoff odds, waivers (`?user=` username) | 10 minutes, 50 leagues; usernames-to-ids 1,000; the shared Sleeper reader keeps the week 60 s, a username's id 1 hour, league members 1 day and league, rosters, matchups and transactions 20 s, at most 8 MB of JSON | public Sleeper data, not tied to the account that asked |
| Who is picking for a team in a Sleeper draft ("on autopick", "back"), as someone watching said | while the draft is followed | about the draft room, not the account; shared by everyone watching it |
| Draft allowance: which drafts an account follows | the idle time of a draft (minutes) | counter for per-account limits; holds ids only |
| Live news per-draft flags | the last 200 drafts | keyed by draft, holds player news only |

## Logs (Railway's log view)

* **Railway's own HTTP log** records every request to the public address: client IP,
  user agent, time, method and path (draft and league ids are in some paths). Railway
  deletes it after 90 days; no plan can turn it off, redact it or delete an entry
  ([Railway staff's answer](https://station.railway.com/questions/can-http-request-logging-be-disabled-or-30c1f581),
  [fields](https://docs.railway.com/observability/railql/data-sources)). The notice says so.
* No access log of the server's own (`--no-access-log`, Dockerfile).
* The app's own lines named Sleeper draft and league ids (for example "draft <id>:
  Sleeper returned no picks", "league <id>: season settings make no season") and could
  carry ids inside exception text. **Fixed here:** `ontheclock/log_privacy.py` wraps the
  formatter of every server log handler (root and uvicorn's), so every line and
  traceback has league, draft and account ids, usernames, ESPN SWIDs, emails and IP
  addresses (uvicorn names each websocket's client) replaced before it is written, whoever
  logged it. A number of six or more digits counts as an id unless its unit is beside it
  (`bytes`, `ms`), so ESPN player ids go too. Random ids the server makes
  (ESPN feeds, practice drafts) stay readable.
* Sign-in lines name the account number only (not personal).

## Sent to other services

| Service | What | When |
|---|---|---|
| Google | the sign-in flow | Sign in with Google |
| Anthropic API | a player's name, position and NFL team | live news checks, only when the operator turns them on |
| ESPN / Sleeper image servers | the viewer's IP and the player ids pictured | every page that lists players with pictures, from the browser |
| Apple, Google, Mozilla or Microsoft push service | an encrypted notification and the phone's push address | a test alert, kickoff alerts, Sunday waiver alerts and the trade deadline message, only for a phone turned on |
| Sleeper API | league, draft and user ids the person asks about | Sleeper league pages and drafts (read by the server) |
| Fantasy Football Calculator API | nothing about a person: public ADP lists, read by the `ffc snapshot` command | daily July to mid-September, run by the owner or a scheduled job, never by the server |

## In the browser (the web app's storage and cache)

The x on the "Add it to your Home Screen" row is kept in `localStorage`
(`ontheclock.add-to-phone.v1`, the number 1). Signing out leaves it: it is about the phone.

The service worker (`clients/src/dashboard/public/sw.js`) keeps two files of ours in the
browser's cache, `offline.html` and `offline.js`, the "No signal" screen, and, once the
app is on the home screen, a record holding only the word `installed`. Never a league,
a lineup, an API answer or a normal page.

While the League page shows an iPhone or iPad the steps to add it to the Home Screen, it
keeps one cookie, `otc_carry` (that page's path only, `Secure`, `SameSite=Strict`, one
day): the chosen league as an alert's link writes it, `lineup/sleeper/{league}/{username}`
or `lineup/espn/{league}`, never an access key or a sign-in. It comes to the server with
that page's requests; the server reads and logs none of it. The home-screen app reads it
once and deletes it; signing out, deleting the account or saving another key deletes it.

## In the browser (extension storage)

Settings, the sign-in (or access key), the panel's layout, and for the ESPN leagues kept
up to date in the background (up to 10; WAIVERS.md): per league its number, season, the
person's team number, when it was last sent and why it stopped, and a switch. No ESPN
login, cookie, league name or team name; signing out, saving a different key or server, or the switch stops it. The ESPN account id (SWID)
and members' names are used in the page to find the person's team and match past seasons
by owner id, and are never sent.

The website keeps `ontheclock.league.last.v1`: the last short line under a few League pages
(your place, your record) for a few leagues, so that More can say how you stand before a
page is opened. It belongs to one sign-in and goes at sign-out.

## Findings of this audit

| # | Finding | Status |
|---|---|---|
| 1 | Server log lines carried Sleeper draft and league ids, against the notice ("no logs of the drafts you follow") | fixed, `test_log_privacy.py` |
| 2 | Deleted accounts and imported drafts stayed readable in the SQLite files and their logs | fixed, `test_sqlite_erase.py` |
| 3 | The live news findings log on the volume kept Sleeper draft ids with no time limit | fixed, `test_live_news.py` |
| 4 | Privacy notice did not name ESPN draft room data, practice drafts, power rankings, playoff odds, or the live news checks and their use of Anthropic's API | fixed, `test_data_notice.py` |
| 5 | Nothing tied new holders to the notice | fixed, `test_data_notice.py` |
| 6 | `PowerStore.count` doesn't drop expired leagues before counting, so the account page can count a league already expired (nothing expired is ever shown) | open, cosmetic |
| 7 | With Google sign-in the account name is made from the email's part before the @ and kept plain, though the email itself is sealed; the notice said the operator chose every name | notice corrected here; sealing names (they are looked up by name) left for before open sign-up |
| 8 | Draft allowance entries and the live news day spend outlive a deleted account by minutes and a day | accepted: ids and a dollar figure only, never reused |
| 9 | The notice said no request log is kept, but Railway keeps one for 90 days and it can't be turned off | notice corrected here |
