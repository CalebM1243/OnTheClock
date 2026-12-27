# Handcuff clients

The browser extension that puts the Handcuff panel on a Sleeper or ESPN draft page, and
the dashboard: the same panel as a web page, for a phone, beside the site's other pages
(the League page, practice drafts, the keeper calculator and more; see "The other
pages"). TypeScript, [Preact](https://preactjs.com), Vite, Vitest.
See [`docs/ARCHITECTURE.md`](../docs/ARCHITECTURE.md) ("Clients") for how it fits with
the backend.

The panel shows, for your team in a live draft:

- **Advice**: the best pick now with plain-word reasons, the other options with how far
  behind they are, and the chance each one is still there at your next pick.
- **Who lasts**: every player's chance to still be on the board at your next pick and
  the one after. Above the table, "Likely gone by 3.07: 4 RB · 3 WR · 1 QB": the chances
  added up by position (`src/core/going.ts`), in whole players that sum to the picks the
  chances expect before yours. On your own turn it counts to the pick after. Only shown.
- **Since your pick** (the website's Draft page; `src/core/since.ts`): beside "Just taken"
  the line under the clock counts the picks made since your last one ("8 since your pick",
  with "RB run" in front when three of the last five were one position). It opens the Board
  tab on those picks, latest first: who took whom, and "12 picks early" or "9 picks late"
  where a player went at least half a round and a fifth of his usual pick away from it. A
  taken player's usual pick is the one a report named while he was still free, so a page
  opened after he went shows him without it. "Whole board" beside it shows the grid. Only
  shown: no advice, value or order changes.
- **Backup cheat sheet** (`/app/cheatsheet/`, from the dashboard's start page): one printed
  page for when the screen or the connection fails. Made from league settings (ESPN or any
  league; `POST /api/v1/sheet` drafts a made-up league of that shape with nothing picked) or
  from a Sleeper draft the server follows (`GET /api/v1/sleeper/drafts/{id}/sheet`). It has
  tiers per position from the whole board, and for each of your picks the players to take
  there (likely there now, likely gone by your next pick; the server's pick predictions for
  your next three, ADP after that). In an auction, every player's likely price up to the most
  worth bidding. Plain black on white in print.
- **Opponents**: who picks before your next turn, what they have drafted, who is likely
  on autopick, and the likeliest picks of the team on the clock.

## Setup

Node 22.6 or newer. The checks and the server build use Node 24.

```bash
cd clients
npm ci
```

## Everyday commands

| Task                                                                | Command                                                                                                                                            |
| ------------------------------------------------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------- |
| The panel in a browser, on made-up data                             | `npm run dev`, then open http://127.0.0.1:5173                                                                                                     |
| Tests                                                               | `npm test`                                                                                                                                         |
| Tests with coverage (what CI runs)                                  | `npm run test:coverage`                                                                                                                            |
| Type-check                                                          | `npm run typecheck`                                                                                                                                |
| Lint                                                                | `npm run lint`                                                                                                                                     |
| Format                                                              | `npm run format`                                                                                                                                   |
| Build the extension, dashboard and demo                             | `npm run build`                                                                                                                                    |
| The built extension and dashboard in a real Chromium                | `npm run build && npm run test:e2e` (once: `npx playwright-core install chromium`)                                                                 |
| The dashboard pages in WebKit (Safari's engine, as on every iPhone) | `npm run build && npx playwright-core install webkit && npm run test:e2e:webkit` (one check: `OTC_ENGINE=webkit node tests/e2e/dashboard.e2e.mjs`) |

The demo page needs no server: it feeds the real panel a made-up 12-team draft. Its
links switch between the panel's states (on the clock, waiting, choosing a team,
connecting, offline), and "Make the next pick" moves the draft along. The player names
are real; every number is invented.

## Trying the extension

1. `npm run build:extension`
2. In Chrome open `chrome://extensions`, switch on "Developer mode", choose "Load
   unpacked" and pick `clients/dist/extension`.
3. Start the backend (`backend/README.md`): for advice it needs
   `ONTHECLOCK_ADVICE_PROJECTIONS=sleeper`, for predictions a models folder.
4. Click the extension's icon to open its settings. Enter the server's address
   (`http://127.0.0.1:8000` for a local one) and its API token, if it has one. Save.
5. Open a Sleeper draft (a mock draft works): `https://sleeper.com/draft/nfl/<id>`. The
   panel appears on the right; choose your team in it.

**Updating:** run `npm run build:extension` again; nothing to click. A build made this
way reloads itself in Chrome within about half a minute, but never while a draft page
is open: it waits until the last one is closed (then reopen the draft page to get the
new panel). It reloads at most once per build, so a folder out of step with what
Chrome runs can't loop; if that happens, press reload on `chrome://extensions` once.
To publish, build with `npm run build:extension:store`: no self-reload, no `alarms` or `tabs`
permission.

The extension asks the browser for three things: to run on `sleeper.com`, to run in
ESPN's draft room (`fantasy.espn.com/football/draft`), and to reach the server address
you save (asked when you save it). On Sleeper it reads the draft's id from the page's
address and nothing else from the page.

**Giving it to someone.** `npm run package:extension` makes
`dist/ontheclock-extension-<version>.zip`: the publishing build (no self-reload, fewest
permissions) in a folder `Handcuff-<version>/`, plus `HOW-TO-INSTALL.txt` with the steps
in plain words (`scripts/install-steps.mjs`). The same sources always make the same bytes,
and CI checks that. Raise `version` in both `package.json` and `src/extension/manifest.json`
(a test holds them equal) before sending a new zip. The manifest's `key` keeps the
extension's id the same on every computer, which Google sign-in needs. The person's way in
is the settings page, which opens by itself on install: sign in, then "Check my setup"
(`GET /api/v1/access`: does the server answer, and does it let this key in). The toolbar
button opens the same page and says whether the page the person is on is a draft room,
and where to find one if not. The user guide for them is `/app/guide/`
(`src/dashboard/guide/`); its pictures come from `npm run guide:screenshots` after
`npm run build`. `npm run pictures` does both and retakes the store's pictures too: run it
whenever the look changes, then look at them.

**ESPN.** Open your league's draft room (a mock draft in your own league works). The
extension listens to the room's own connection (it never sends anything on it), reads
the league's settings from ESPN as the page does, with your ESPN login, and passes the
picks to the server. Your ESPN cookies stay in the browser. The panel picks your team
from the room's address; you can change it. Checked end to end in a real ESPN mock
draft (December 2026): ESPN's mock draft lobby (`fantasy.espn.com/football/mockdraftlobby`)
works for a test, and its rooms open at the same address as a league's draft room.

## How it is put together

```
api/openapi.json     the backend's description of its JSON (written by scripts/dump_openapi.py)
src/core/            no browser, no framework: everything here is plain functions and classes
  espn.ts            ESPN: which socket lines may leave the page, the room's address, trimming league JSON
  api.gen.ts         types generated from api/openapi.json (npm run gen:api)
  messages.ts        the live channel's messages; every incoming one is checked here
  channel.ts         the websocket client: hello, reconnects with back-off, gives up after a limit
  state.ts           the last board, predictions and advice, folded from messages
  view.ts            state -> what the panel shows (every word and number is decided here)
  format.ts          pick labels, percentages, names
  auction-block.ts   Sleeper auctions: the player on the block, read from the page's socket,
                     Sleeper's public API or the server's `block` message, every field checked
src/ui/              the panel (Preact) and its stylesheet; renders a view, decides nothing
src/extension/       Manifest V3 extension
  background.ts      service worker: holds the server address, the token and the websocket
  relay.ts           ...its logic, without chrome
  content.ts         content script on sleeper.com
  overlay.tsx        ...its logic: finds the draft in the address, mounts the panel in a shadow root
  sleeper-tap.ts     Sleeper, in the page itself: hears a pick on the page's socket, asks the server to look
                     now; in an auction, passes on the player on the block
  espn-tap.ts        ESPN, in the page itself: listens to the draft room's socket, passes on draft lines
  espn-capture.ts    ESPN content script logic: reads the league, collects the lines, talks to the worker
  espn-relay.ts      ...the worker's half: starts a feed on the server and posts the lines to it
  espn-content.ts    ESPN content script glue (capture + overlay)
  options.*          the settings page
src/dashboard/       the dashboard page: the front page for a stranger, or a form (draft link, token), then the panel, full screen
src/demo/            the demo page and the made-up draft (also the tests' fixture)
tests/               Vitest; tests/fixtures/channel-recorded.json is what the backend really sent
tests/e2e/           the built extension, and the built dashboard on a phone-sized screen,
                     in Chromium against a stand-in server. A new browser check needs only its
                     `tests/e2e/<name>.e2e.mjs` file: `scripts/run-e2e.mjs` finds it by itself
                     (a file meant to be run by hand only belongs outside `tests/e2e/`)
```

Things that are deliberate:

- **The page is not trusted, and neither is the server's text.** Team and player names
  are other people's words. They are rendered as text only (lint forbids `innerHTML`
  and friends), and nothing from the server is used as a link.
- **The token stays in the background worker.** The content script, which runs in the
  draft page, asks the worker for a draft by id and is sent only what the panel shows.
  The worker checks every message a page sends it and serves a bounded number of pages.
- **Nothing waits or retries without an end.** A socket that does not open is dropped
  after 10 seconds; reconnects back off (1, 2, 4 ... 5 seconds for the first 3 minutes
  of trouble, then up to 30 seconds; a minute when the server says it is full) and stop
  after 12 failed tries in a row and 30 minutes, with a "Try again" button (a "Try now"
  while the wait runs); the browser saying the network is gone drops the connection at
  once; a server that answers and hangs up straight away counts as failing. The
  content script reconnects to a restarted worker the same way. "Try again" pressed
  again within 3 seconds does nothing, so pressing it in a loop cannot get round this.
- **The page can't restyle the panel or reach into it** (a closed shadow root,
  `all: initial`): its script can neither read the panel nor press its buttons. The
  panel adds one element to the page.
- **In a Sleeper auction, the extension takes the player on the block from the page
  first.** Sleeper's draft names him (with the high bid, the bidder's board column and
  when bidding ends) in its `metadata`, which the page's socket sends with every
  change. The tap passes on just those fields, no user ids; the content script checks
  each one. The panel also reads the draft once from Sleeper's public API when it opens
  (no cookies), since the socket only sends changes. The server reads the same draft
  every couple of seconds and sends a `block` message on the channel: that is all the
  phone page has, and in the extension it only fills in behind the page's quicker word
  (the later of two words holds). The countdown runs on Sleeper's clock: each word
  says how far this one is off (its arrival less Sleeper's time for it, or less the
  server's `sentAt`). The card is dropped 5 seconds after Sleeper's end of bidding, or
  once the board shows the player sold.
- **A content script can't read the token.** The address and token are in
  `chrome.storage.local`, which the worker closes to content scripts
  (`TRUSTED_CONTEXTS`); what the panel remembers (your team per draft, folded or not)
  is in `chrome.storage.sync`, apart from it. The browser test checks both.

## The contract with the backend

The clients' types are generated from the backend's OpenAPI document, and the tests
check recorded server messages against it, with every property present. When a
response shape changes in `backend/`:

```bash
cd backend
uv run python ../clients/scripts/dump_openapi.py ../clients/api/openapi.json
uv run python ../clients/scripts/record_channel.py ../clients/tests/fixtures/channel-recorded.json
uv run python ../clients/scripts/record_lineup.py ../clients/tests/fixtures/lineup-recorded.json
cd ../clients
npm run gen:api
npm run typecheck && npm test
```

CI does the same on every pull request that touches `backend/` or `clients/` and fails
if `api/openapi.json` or `src/core/api.gen.ts` is out of date, so a changed shape shows
up as a type error here instead of as a broken panel during a draft. It also records
the channel and the Lineup route afresh and runs the contract tests on those recordings.

A field the server leaves out of an answer (`exclude_if`) must be marked
`json_schema_extra={"x-omitted": True}`; a backend test fails if one is not. The generated
type is then optional and never null (`survive?: LineupSurviveOut`), so a test can't
spell out `survive: null` for a key the server never sends (#1061).

## The dashboard

`npm run build:dashboard` writes `dist/dashboard`: an `index.html` and one script, with
relative paths. The backend serves it from its own origin at `/app/`, with the
Content-Security-Policy it was built for (`backend/src/ontheclock/api/web.py`); the
server image builds it (`backend/Dockerfile`). The page talks only to the origin it was
loaded from, so there is nothing to configure in it and no cross-origin request.

- A stranger (nothing saved in the browser, no `?draft=` in the address, no sign-in seen
  there) first gets the **front page** (`src/dashboard/front/`): one sentence on what it does,
  a picture of the panel, "Works with Sleeper and ESPN", Sign in with Google (its words follow
  `signup` from `/auth/me`: open, invite only or full; a server that says nothing is read as
  invite only), the extension, a practice draft after sign-in, and the access key folded under
  "I have an access key". Anyone else gets the form below, exactly as before, and a stranger who
  turns out to be signed in is sent on to it. The front page and the draft page are separate
  scripts fetched on demand (`main.tsx` picks), so a stranger never downloads the live-draft
  code; `check:weight` budgets each visit (`. +open`, `. +boot-app`). Its picture and the share
  picture are made from the demo by `npm run front:images` (checked in, never run in CI). The head
  carries the title, description and share picture; the backend serves `/robots.txt`, which lists
  only the front page, guide, privacy and terms. The share picture's address is relative
  (`/app/share.png`) because no web address is in the repo yet: once there is one, make it absolute.
- **Opening fast on a phone.** Five parts, each of which the page works without. (1) The build
  draws every page's header, title and grey shapes into its HTML (`src/site/first-screen.tsx`,
  `scripts/first-screen-plugin.mjs`): change a page's title and `tests/e2e/first-screen.e2e.mjs`
  asks for the same change there. (2) `src/site/early-start.ts`, a small script ahead of the
  page's own code, asks for the first answers, and `fetchEarly` (`src/core/early.ts`) hands them
  over once: a page's `fetch` prop should be `fetchEarly`. The Prep board asks for the list it
  showed last time (`lastBoardPath` there; `tests/e2e/prep-list.e2e.mjs`). A long list is drawn
  a screenful first and the rest in idle moments (`src/ui/growing.ts`), and on a phone the tiers
  off the screen are not laid out until scrolled near (`.otb-tier` in `src/board/styles.ts`). (3) Lineup, Waivers and This week open
  on the last visit's answer (`src/league/kept.ts`) with its time beside it. (4) Three seconds
  after a page is up, the other pages of the bottom bar are fetched into the browser's store,
  the pages themselves first and then their code (`next.json`), never on a weak signal or
  during a draft; the server lets a browser keep a bar page for five minutes (`PAGE_CACHE` in
  `backend/src/ontheclock/api/web.py`), so a tap on the bar asks the server for nothing but
  the league's numbers (`tests/e2e/bar-ahead.e2e.mjs`). (5) The build leaves a
  brotli-packed copy beside each script (`scripts/packed-plugin.mjs`) and the server sends
  that copy to browsers that take it: an eighth less to download on a first open.
- It opens on a form: the draft's link (or number) and the server's access token.
  `?draft=<number>` in the address skips the form, so a link can be sent to a phone.
- The token, the last draft and the team chosen per draft are kept in that browser's
  local storage, for that origin only. Unlike the extension there is no worker to
  hold the token away from the page, so the page that shows the panel holds it; the
  page loads no script from anywhere else and renders everything it receives as text.
- Like the extension, it sends the token only over https (or to this computer): opened
  over plain http on a network, it says so and connects nowhere.
- On touch screens the panel's tabs, buttons and rows are larger (44 px and up).

### The stats page

The same build has a second page, `stats/index.html`, served at `/app/stats/`
(`src/stats/`): the measured numbers of `docs/SCOREBOARD.md` as charts, each with what it
means, its interval and its source. It reads them from `GET /api/v1/stats`, which serves
`backend/src/ontheclock/showcase/scoreboard.json`, so the page holds no number of its
own. It needs the same access key as the dashboard (and finds the one the dashboard
remembered) unless the server sets `ONTHECLOCK_STATS_PUBLIC=true`. Charts are plain
SVG drawn at the width they are shown at; below 520 px the labels go above the marks.

### The account, privacy and terms pages

- `account/index.html` at `/app/account/` (`src/account/`): what the server keeps for
  the signed-in account (`GET /api/v1/account`) and a button that deletes all of it
  (`DELETE /api/v1/account`, after the person types the account's name). It signs in
  like the dashboard: Google's cookie, or the remembered key, which it forgets after a
  delete.
- `privacy/index.html` (`/app/privacy/`) and `terms/index.html` (`/app/terms/`): static,
  no script, the privacy policy and terms of use the store listing links to.

### The other pages

The same build serves the rest of the site, each page in its own folder of `src/` and
`src/dashboard/` (the full list is in `vite.dashboard.config.ts`, and what each does is
mapped in `docs/ARCHITECTURE.md`, "Beyond the draft room"):

| Page                                                                                     | Code                   | Doc                                                                      |
| ---------------------------------------------------------------------------------------- | ---------------------- | ------------------------------------------------------------------------ |
| `/app/league/`: the League page, one file per tab listed in `src/league/tabs.ts`         | `src/league/`          | `docs/WAIVERS.md`, `docs/TRANSACTIONS.md` and the other League page docs |
| `/app/practice/`: a draft against computer leaguemates                                   | `src/practice/`        | `docs/PRACTICE.md`                                                       |
| `/app/keepers/`: the keeper calculator                                                   | `src/keepers/`         | `docs/KEEPERS.md`                                                        |
| `/app/cheatsheet/`: the printable backup cheat sheet                                     | `src/cheatsheet/`      |                                                                          |
| `/app/strategies/`: draft strategies tested on real drafts                               | `src/strategies/`      | `docs/STRATEGIES.md`                                                     |
| `/app/board/`: the pre-draft prep board                                                  | `src/board/`           | `docs/PREP_BOARD.md`                                                     |
| `/app/scouting/`: the pre-draft scouting report                                          | `src/scouting/`        | `docs/SCOUTING.md`                                                       |
| `/app/rewind/`: a past draft replayed against the advice                                 | `src/rewind/`          | `docs/REWIND.md`                                                         |
| `/app/dynasty/`: the dynasty trade value chart and checker                               | `src/dynasty/`         | `docs/DYNASTY_TRADES.md`                                                 |
| `/app/guide/`: the user guide (no script; pictures from `scripts/guide-screenshots.mjs`) | `src/dashboard/guide/` |                                                                          |

## Publishing to the Chrome Web Store

`npm run package:webstore` writes the zip to upload, checked against the store's rules
and ours (`scripts/webstore.mjs`). `npm run icons` redraws the icons
(`src/extension/icons/`, checked in; a test compares them), `npm run store:images` the
listing's pictures (`store/`). The listing's text, the permission justifications, the
release steps and what is still the operator's to decide: `docs/STORE_LISTING.md`.

## Not built yet

- Finding the person's team by itself on Sleeper (today: a picker, remembered per
  draft). On ESPN the panel takes it from the room's address.
- A try in a private ESPN league, and with keepers or an auction, in a real draft room.
