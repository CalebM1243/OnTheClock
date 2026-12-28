# OnTheClock architecture

OnTheClock is a live fantasy football draft assistant for **Sleeper** and **ESPN**. While a
draft runs it does two things:

1. **Pick prediction**: estimates which players the other managers will take before the
   user's next pick, from how each manager has drafted so far, and from that the chance
   each player is still available.
2. **Pick evaluation**: recommends who to take from the players likely to be available,
   using research that agents did before the draft plus deeper research done live,
   between the user's picks.

This document records the decisions made so far and where the boundaries between
components sit. Status markers: **Built** (in the repo), **Next** (designed, not built),
**Later**.

## Decisions

| Area            | Decision                                                                                                                                                                                                                                                                                                                                                  | Why                                                                                                                                                                                                                     |
| --------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Shape           | Hosted backend + thin clients                                                                                                                                                                                                                                                                                                                             | Research and prediction are heavy and shared across users; clients should only capture picks and display results. Keeps the door open to a public release.                                                              |
| Backend         | Python 3.13, FastAPI, Pydantic v2, uv                                                                                                                                                                                                                                                                                                                     | Best ecosystem for the modelling and LLM-agent work; async fits polling and websockets.                                                                                                                                 |
| Live updates    | Websockets from backend to clients                                                                                                                                                                                                                                                                                                                        | Picks and recommendations change every few seconds during a draft.                                                                                                                                                      |
| Storage         | No database server: accounts in SQLite on the service's volume, live sessions in memory, imported league drafts and in-season captures as sealed files on the volume, and the trained models and checked research findings as files made on the operator's PC, kept on the volume by a PC deploy or swapped in through the models upload (see Deployment) | One process with one volume needs nothing more. The first plan was Postgres (players, research cache, draft history) with Redis optional; it comes back if the service needs several replicas or keeps users' own data. |
| Background work | Research runs are a command (`ontheclock research run`) the owner starts on their PC, with a spending cap; the server only reads the checked findings. Simulations and advice run in worker pools inside the server process, off the event loop                                                                                                           | Research costs real money, so it runs only when the owner says so; that needs no job queue (the first plan). Live work must not block the request path, which the pools see to.                                         |
| Clients         | TypeScript browser extension with an **in-page overlay** first; **web dashboard** as the fallback (e.g. drafting on a phone). One package, Preact                                                                                                                                                                                                         | The overlay puts advice where the draft happens; the dashboard covers devices without extensions. Preact because the panel is injected into someone else's page: the whole content script is about 55 KB.               |
| Hosting         | Railway, one service from `backend/Dockerfile`, deployed automatically when a merge to main passes every check (code only), and from the operator's PC when the models or findings bundle changes; accounts in SQLite on a volume (see Deployment)                                                                                                        | Simple managed hosting on the free plan; Docker keeps it portable.                                                                                                                                                      |
| Draft types     | Snake, linear, auction and keeper, with settings read from the platform                                                                                                                                                                                                                                                                                   | Never ask the user to type in league settings. Dynasty startup and rookie drafts are supported too (`dynasty/`).                                                                                                        |
| Research models | Mixed: Haiku 5.5 gathers, Sonnet 5.5 judges, Opus 5.5 escalates hard cases; results cached per player and shared by all users                                                                                                                                                                                                                             | Keeps per-pass cost low while using strong judgment where it matters.                                                                                                                                                   |
| Prediction      | Choice model with manager archetypes trained on crawled Sleeper drafts, updated live; league history matched by account id                                                                                                                                                                                                                                | See "Pick prediction" below.                                                                                                                                                                                            |
| v1 scope        | Sleeper first (adapter, draft engine, prediction, research, overlay), ESPN second                                                                                                                                                                                                                                                                         | Sleeper's API is public and easy to test with mock drafts.                                                                                                                                                              |

## Components

```
            ┌───────────────────────── clients ─────────────────────────┐
            │  Browser extension (TS)            Web dashboard (TS)     │
            │   ├─ in-page overlay                (phone fallback)      │
            │   └─ ESPN capture: reads draft      │                     │
            │      websocket frames in the page   │                     │
            └──────┬───────────────▲──────────────┴──────────▲──────────┘
     ESPN picks    │               │ websocket: picks,       │
     (HTTPS POST)  │               │ predictions, recs       │
            ┌──────▼───────────────┴─────────────────────────┴──────────┐
            │  Backend (FastAPI)                                        │
            │                                                           │
            │  adapters/ ──► domain events ──► draft engine             │
            │   sleeper (polls API)              │   ├─ prediction       │
            │   espn (ingests frames)            │   └─ recommendation   │
            │                                    ▼                       │
            │                         research runs (capped) ──► LLMs    │
            └───────────────┬──────────────────────────────────────────┘
                            ▼
      accounts: SQLite on a volume; models and research findings: files
      shipped with each deploy (no database server)
```

### Domain model (Built): `backend/src/ontheclock/domain`

The contract between the adapters and everything else. Nothing downstream of the
adapters imports platform code.

- **`DraftContext`**: loaded when a draft is attached and reloaded when the platform
  reports a change. Holds platform, ids, season, league kind (redraft / keeper / dynasty /
  mock), status, `DraftSettings` (type, teams, rounds, timers, reversal round, auction
  budget), managers, the slot-to-manager map, traded picks, keepers, roster requirements
  (with any position limits the draft room enforces) and scoring. It answers the questions prediction needs: `owner_of_pick(n)`,
  `picks_owned_by(manager)`, `next_pick_for(manager, after)`.
- **`DraftPick`**: one pick in the shared format. Overall `pick_no`, `round`,
  `round_pick`, `draft_slot`, the owning `Manager`, a `PlayerRef` (platform id, our
  cross-platform `player_key`, name, normalized position and NFL team), keeper flag,
  auction price, who clicked, `observed_at` (when our adapter first saw it) and
  `picked_at` (when the platform says it was made). Sleeper times only its latest
  pick, through the draft's `last_picked`, and that matters only for the picks already
  on the board when the server starts following (a pick seen live is seen within one
  poll). So after the first picks read the draft is read once more, and its time goes
  to the latest pick of that read unless it is later than the read (then another pick
  was made in between and the time is its).
- **Events**: `ContextLoaded`, `PickMade`, `PicksInvalidated` (commissioner undo),
  `StatusChanged`, `SourceDegraded` / `SourceRecovered`. The draft engine consumes only
  these.
- **`draft_order`**: pure snake/linear/reversal-round arithmetic.

Models are immutable and serialize to **camelCase JSON**, matching the TypeScript type
the extension and dashboard will use:

```ts
type DraftPick = {
  platform: "sleeper" | "espn";
  draftId: string;
  pickNo: number; // overall, 1-based
  round: number;
  roundPick: number; // 1..teams within the round
  draftSlot: number; // board column
  manager: {
    platformId: string;
    userId: string | null;
    displayName: string | null;
    teamName: string | null;
    draftSlot: number | null;
  };
  player: {
    platformId: string;
    playerKey: string;
    name: string;
    position:
      "QB" | "RB" | "WR" | "TE" | "K" | "DEF" | "DL" | "LB" | "DB" | null;
    nflTeam: string | null;
  };
  isKeeper: boolean;
  auctionAmount: number | null;
  pickedByUserId: string | null;
  observedAt: string; // ISO 8601, when our adapter first saw the pick
  pickedAt: string | null; // when the platform says it was made, if it says
};
```

**Manager identity.** Within a draft, a manager is keyed by `platformId`: the Sleeper
`roster_id` (stable through the season, present on every pick even when `picked_by` is
empty), the draft slot in a Sleeper mock draft (no rosters), or the ESPN team id.
`userId` is the person's account id and is what links a manager across seasons and
leagues; team names are never used for that.

**Player identity.** `playerKey` is currently `sleeper:<sleeper_player_id>`. Sleeper's
player database is the canonical list; ESPN players will be mapped onto it through the
ESPN id that Sleeper's database carries (to verify), falling back to name, team and
position.

### Platform adapters: `backend/src/ontheclock/adapters`

Every adapter implements the `DraftSource` protocol: `load_context()`, `fetch_picks()`,
and `events()`, an async stream of domain events.

**Sleeper (Built).** Sleeper's API is public, read-only and needs no key.

| Layer       | File                 | Job                                                                                                            |
| ----------- | -------------------- | -------------------------------------------------------------------------------------------------------------- |
| HTTP        | `sleeper/client.py`  | Typed endpoints; retries timeouts, 429 and 5xx with backoff; Sleeper's `200 null` becomes `NotFoundError`.     |
| Raw schemas | `sleeper/schemas.py` | Lenient Pydantic models of Sleeper's JSON (string or number ids, blank strings, nulls). API changes fail here. |
| Mapping     | `sleeper/mapping.py` | Pure functions from raw payloads to `DraftContext` / `DraftPick`.                                              |
| Live source | `sleeper/source.py`  | Polling loop that diffs picks and emits events.                                                                |

Polling: picks every 2 s while drafting; the draft (status, order, traded picks) every
30 s while drafting and every 15 s before the start or while paused; an immediate status
check once the board is full.

Hints from the draft page (built; not yet tried against a real Sleeper draft):
Sleeper's own page hears each pick over its socket the moment it is made. The extension
listens to that socket in the page (`sleeper-tap.ts`, MAIN world, `document_start`,
wrapping `WebSocket` like the ESPN tap; it never sends on a socket or opens one). When a
message names the draft in the page's address and says "pick", it posts a bare hint to
the content script, and the worker sends `{"kind": "pickSeen"}` on the live channel: a
hint with no pick in it, sent only to a server whose `live` message says
`takesHints: true`, at most once a second. Sleeper's socket messages are undocumented, so
the match is loose on purpose; if it never matches, picks arrive at the 2 s poll as
before. The feed then reads the picks at once
(never two reads within 0.4 s), and again after 0.6 s and 1.2 s if the pick isn't on
Sleeper's answer yet. Hints are capped at 20 reads a minute per draft (bursts of 3) and
one a second per connection; past that they are ignored, and the regular polling goes
on. Since the board still comes only from Sleeper's API, a hint can make it quicker but
never wrong, and nothing from the page reaches the server.

The player on the block (auctions; recorded from a live Sleeper auction mock, December
2026): Sleeper's draft object carries the current nomination in `metadata`:
`nominated_player_id`, `highest_offer`, `offering_slot` (the high bidder's board
column), `nominating_slot`, `timer_end_at` and `last_action_at`, all strings. The page's
socket (Phoenix frames `[join_ref, ref, "draft:<id>", event, draft]`) sends the whole
draft with every change (`draft_updated`, `draft_updated_by_nomination`,
`draft_updated_by_offer`, `draft_updated_by_pick`, `draft_updated_by_hover`), and
`GET /v1/draft/<id>` returns the same metadata. After a sale it names no player until
the next nomination. In mocks the bid timer does not restart on a bid. The extension
reads it in the page (`clients/src/core/auction-block.ts`, posted by `sleeper-tap.ts`),
seeds it once from the public API when the panel opens, and shows that player's worth
and most-to-bid from the value sheet at the top of the auction view. The server reads
it too, for the phone page: while an auction runs, `SleeperDraftSource` reads the
_draft_ every 2 s in place of the picks and sends each change as an
`AuctionBlockChanged` event, which the engine ignores (no version, no new predictions)
and the `DraftSession` keeps as `block`; the channel sends it as a `block` message. The
picks are read only when the draft's `last_picked` says a player sold (one more read if
Sleeper's picks answer doesn't have him yet) and at each 30 s refresh, so an auction
costs about one call a sale more than before (measured on a simulated ten-minute
auction: 34.6 calls a minute before, 34.7 to 38.7 with a sale every 60 to 10 s). Those
sale reads come out of the hint allowance, and an auction takes no hints (the page's
socket talks about every bid and hover, which would spend it), so the most a draft can
cost a minute is unchanged. `timer_end_at` is Sleeper's clock, so the
panel counts down on it: each socket frame's arrival less its `last_action_at` gives how
far the computer's clock runs ahead (the smallest of the last five, which counts the trip
least), and a fast or slow PC clock neither hides the card early nor skews the count.
The phone does the same with the server's `sentAt` in place of `last_action_at`.

**Waiting for the start.** A draft that has not started is read once a minute. From 5
minutes before its start time until 60 minutes after it, the draft alone is read every 5
seconds, so the start is noticed at once; the traded picks and league stay at once a minute.
A draft with no start time, or one days past it, stays at once a minute.

All told, at most about 54 calls a minute per draft against Sleeper's limit of 1,000 a
minute per IP, which with the default budget (600 a minute, 70% of it for live drafts)
means 7 drafts followed at once _that the server reads itself_. A draft the extension or the draft
page feeds (it reads
Sleeper in the person's browser and posts the picks, `POST /sleeper/drafts/<id>/feed`) costs the
server about 1.4 calls a minute and doesn't count toward the 7 (unless a second person watches
the same draft: fed data is shown only to the one who fed it); see docs/CAPACITY.md. The extension
also sends the draft and its traded picks every 30 s, and at once when the draft page hears the draft
changed; where they differ from what the server has, the server reads Sleeper (from the hint
allowance). While a draft is paused its picks are read every 15 s, for undone and edited picks.
League, users and rosters load once per draft. Failures
back off exponentially (capped at 60 s); two failed polls in a row emit `SourceDegraded` so the UI can
warn that data is stale.

The loop always terminates: when the draft completes, when the consumer stops or
cancels, after 30 failed polls in a row (raises), or after a 24-hour watch cap
(raises). Every request has a 10 s timeout and at most 3 attempts. Tests prove each exit
path, pytest-timeout fails any test that runs over 30 s, and CI jobs have time limits.

Data that doesn't fit never ends the stream. A pick that can't be placed on the board
(the commissioner added a round and our copy of the draft is up to 30 s old, or a team
we don't know) is held back, the draft is re-read on the next poll, and the pick is sent
once it fits. A pick from a team Sleeper names but we don't know goes to the board's own
owner of that pick number. A pick that still has no place after the re-read is skipped,
and the consumer gets a `SourceDegraded` naming it, so the overlay can say the board is
missing a pick (`SourceRecovered` follows when nothing is missing and Sleeper is
reachable). An answer we can't read at all counts as a failed poll (retried with
backoff, like an outage). A board that had
picks and suddenly reads empty is believed only on the second poll in a row, so one
glitch doesn't wipe every client's board. One-shot reads (`fetch_picks`, the API, the
CLI) report data that doesn't fit as `UnexpectedPayloadError` (API: 502).

**One budget for Sleeper.** Sleeper blocks an IP above 1,000 calls a minute, and every
user's live draft would go down with it. So every Sleeper call the server makes goes
through one process-wide `RateLimiter` (600 a minute by default, plus a saved-up burst of
60 after a quiet spell, so a minute holds at most 660; the rate plus the burst may never
pass 900, and the server refuses a setting that does), retries included. It spaces calls evenly and has a bounded queue: a call that would wait
more than 5 s is refused (`RequestBudgetExceededError`, a kind of "platform
unavailable") so a flood fails fast: live feeds back off and retry, the API answers 503.
The crawler has its own limiter because it runs as a separate process on another
machine. The budget is per process: the server runs as one uvicorn process today, and
with several workers or replicas behind one address each must get its share
(`ONTHECLOCK_SLEEPER_CALLS_PER_MINUTE` divided by their number).

Part of the budget is kept for following live drafts, because a few API clients at their
per-client limit could otherwise use all of it (one picks request costs about six calls)
and every running draft's board would fall behind. The server has two Sleeper clients.
The live feeds use one that goes through the process-wide limiter alone. Everything else
(one-off lookups, reading past drafts) uses one whose calls first take a turn at a
slower limiter, 30% of the budget by default (`ONTHECLOCK_SLEEPER_BACKGROUND_SHARE`),
and then at the process-wide one (`LimiterChain`). That share applies only while the
server follows a Sleeper draft itself (`DraftHub.polled > 0`, decided at each call):
with none followed, which is nearly always during the season, pages and lookups skip it
and wait only at the process-wide limiter (`WhileQuiet`), so a League tab's dozen calls
don't queue behind 180 a minute while the other 420 sit unused. In that mode they also
leave 1 s of the 5 s queue limit free (`Headroom`), so a draft that starts meanwhile has
its first poll wait at most about 4.1 s and never be refused. The past-draft reader keeps
both slower limiters. That slower limiter lets 20 calls go
together after a quiet spell, since one lookup is a handful of calls; over a minute the
share still holds, and the process-wide limiter spaces every call whatever its source.

**ESPN (Built; checked in a real ESPN mock draft in December 2026, now a recorded replay
in CI. A private league's read checked in December 2026: refused without a login (401),
read with the page's login. Keepers built against ESPN's documented rules and synthetic
rooms; not yet seen in a real keeper room. A salary cap (auction) room recorded in a
public mock in December 2026, replayed in CI).** ESPN
publishes picks only after the draft ends, so the extension captures them in the draft
room: a script in the page (`espn-tap.ts`, MAIN world, `document_start`) wraps
`WebSocket` and listens to the draft socket on `fantasydraft.espn.com`. It never sends on
a socket or opens one (ESPN allows one connection per team). Only the draft lines
leave the page (`SELECTED`, `SELECTING`, `CLOCK`, `STATE`, `AUTODRAFT`, `INIT`, and
an auction room's `NOMINATION`, `BID` and `SOLD`); `TOKEN`, `JOINED` and `LEFT` carry
the person's account id and never do, and `SELECTED`, `SOLD`, `BID` and `NOMINATION`
lines are cut to the words the server reads (`team player slot`, `team player slot
price`...).

An auction room sends no `SELECTED`: each sale is `SOLD <team> <player> <slot> <price>`,
read as a pick (in the order won) with its price, so every team's budget follows the
room. `NOMINATION <team>` (choosing whom to put up), `BID <team> <player> <bid> <timer>
<left>` and the bid clock `CLOCK 2 <left> <team> <player> <bid>` say who is on the block
(an `AuctionBlockChanged`, as Sleeper's feed sends: the panel's on-the-block card). On a
reload the room's `INIT` lists every sale so far, each pick record carrying the price
after the lineup slot (then the nominating team), so the prices come back too. The
board is complete when every roster spot is sold.

The content script reads the league (`mSettings`, `mTeam`, `mDraftDetail`) and ESPN's
player list from ESPN's read API with the page's own login, cut down to what the
server reads (no member or owner ids; `leagueForServer` keeps the draft, roster,
scoring and season-schedule settings, the teams' names and the board), and hands them with the lines to the background
worker. The worker starts a _feed_ on the server (`POST /api/v1/espn/feeds`, answered
with a feed id `espn-<32 hex>` and a write key only the worker holds) and posts the lines
to it in order (`POST /api/v1/espn/feeds/{id}/frames`). The panel then follows the feed
like a Sleeper draft, on `/api/v1/espn/feeds/{id}/channel`. Login cookies never leave
the browser.

On the server (`adapters/espn`): `frames.py` reads lines (and the base64 `INIT` board
a reconnect sends, with a bounded search for its record size); `mapping.py` turns the
league into a `DraftContext` (lineup slots, ESPN scoring as Sleeper stat keys, draft
type; offline drafts refused); `players.py` maps ESPN player ids to Sleeper's; `board.py`
places picks (deduped by player, so replays are harmless; a missed pick marks the feed
degraded until `INIT` fills it); `source.py` is the `DraftSource` the hub follows, ended
after 40 s of silence is degraded (the extension beats every 10 s, and says goodbye with
`POST .../goodbye` when its draft tab's connection closes: degraded 3 s later if no batch or
new feed follows), 30 minutes of silence or 12 hours in all. A feed is
in memory only: after a server restart the worker starts a new one and sends every line
again.

**The room's board is the order.** A real room's `INIT` lists every pick of the board,
made or not, with the team that owns it. When that table reads cleanly and covers the
whole board, `board.py` takes it as the draft's order (a new `ContextLoaded`; how it
differs from the snake is kept as traded picks). That is how three things the league
JSON may not show are followed: ESPN's keeper rounds, which do not snake (by default
keepers fill the first rounds, each in board order: ESPN's "Keeper Leagues" help page),
traded picks, and an order ESPN sets only when the draft starts (`orderType`
`DRAFT_START`, seen in a real private league). With no order and no such table, the
first round's picks give the columns. Players on that board before the draft starts,
and any past its first empty pick, are keepers (`isKeeper`): on their team, off the
pool, their picks skipped when counting turns. Kept players the league lists
(`keeper`/`reservedForKeeper` picks in `mDraftDetail`) are placed too, with their
`bidAmount` as the price in an auction.

**How ESPN leagues use the Sleeper-trained models.** Players are mapped onto Sleeper's
ids: first the `espn_id` that Sleeper's `/players/nfl` carries, then name, position and
NFL team, and team defenses by team. Both need Sleeper's list: without it only defenses
match. Unmatched players stay as `espn:<id>` (shown, never predicted), and pick advice
also drops every projected player with an unmatched pick's name and position
(`recommend/taken.py`). One on the
advised team counts at his own projection when exactly one player fits that name. While an open feed has no list, the server reads it again after
15 s, 30 s, then every 60 s, and matches the board again when it arrives. A list of fewer
than 2,000 players counts as a failed read. The panel warns while more than one drafted
player in ten is unmatched. A pick that is only a number (not in ESPN's list either) can't be
kept off the pool by name, so while more than one in ten is, the server sends no
suggestions and says why. A restarted feed that brings no list uses the last one the same
client sent for the league. Predictions use Sleeper ADP for the league's scoring, with ESPN's own
draft ranking for the league's kind (PPR, standard or superflex) as the room's list,
the order ESPN's autodraft drafts from: the extension reads it from ESPN's public
rankings and sends it with the player list (docs/ESPN_RANKINGS.md). Advice uses Sleeper's projections with the league's ESPN scoring
translated to Sleeper stat keys (stats with no Sleeper equivalent are reported back as
`scoringNotRead`). **League history:** ESPN keeps a league's past seasons under the
same id, readable only with a member's login, so the extension reads up to three
earlier seasons (`status.previousSeasons`; the league, then just the drafted players by
id) when it reads this one, and sends them with the feed (`history`). Managers are
matched by **owner key**, a SHA-256 of the league id and the team's primary owner cut
to 32 hex digits, made in the page: ESPN account ids never leave it. The server turns
each season into a corpus draft (`adapters/espn/history.py`) and `EspnHistory` replays
them into starting styles with the same weights and caps as Sleeper's league history.
Past seasons are read side by side, one try each, all within a 6-second budget (a read is cut to the time left), so a feed start, a mid-draft reload included, waits for the slowest season's two reads and at most 6 s. This happens once, when the room opens; no pick waits on history: the server reads past drafts in the background, and each pick's prediction does the same work with or without them (`tests/unit/test_history_speed.py`).
There are no cross-league profiles for ESPN (no lookup of a member's other leagues), and auctions get the board, the block and auction advice from the room's sale
prices.

**Shared league drafts** (`backend/src/ontheclock/imports.py`, `api/share.py`,
`api/imports.py`): a league's past seasons are saved only when a member presses "Share
past drafts" on its ESPN page and agrees (`clients/src/extension/espn-share-panel.ts`;
`POST/GET/DELETE /api/v1/espn/leagues/{id}/share`). The extension reads only the league on
the page, only if the person has a team in it, and sends no team, manager or league name.
The draft-room and scouting reads then refresh a shared league and save nothing for any
other. Shared drafts are kept in `imports.sqlite3` beside the accounts file, so private
leagues can later join the data set the models learn from. Every id (league, draft, each
manager's owner key) is replaced by a keyed hash under the server's own `import_salt` (or
`ONTHECLOCK_IMPORT_SALT`); people on the exclusion list are stored as unknown managers,
and nothing is kept without that list or without an account. The account lists and
deletes its leagues (`GET`/`DELETE /api/v1/imports`); deleting the account deletes them.
The operator exports every draft once as corpus lines (`GET /api/v1/admin/imports`) and
deletes a league for every account by its ESPN league id (`POST
/api/v1/admin/imports/delete`, the id in the body, never stored). The drafts are not in
any training run until it is measured that they help. Before anyone but the operator
gets an account, the security review (encryption at rest among other things) is
required.

### Draft engine (Built): `backend/src/ontheclock/engine`

`DraftEngine` holds the live state of one attached draft. Adapters feed it domain events
(`apply`); it does no I/O, so it can't hang. It answers:

- every pick so far, with commissioner undos applied and anomalies (a player drafted
  twice, a pick past the board) recorded instead of crashing;
- each team's roster, position counts, open lineup slots (`engine/lineup.py`, a
  most-specific-slot-first fill) and, in auctions, budget spent, budget left and max bid;
- who is on the clock and every remaining pick in order, from `DraftContext` (snake,
  reversal round, linear, traded picks);
- `picks_until_next_turn(manager)`: the picks other teams make before that manager's
  next pick, which is the window pick prediction simulates;
- the available player pool (the pool minus picks and keepers).

Keepers: a keeper whose round is known occupies that round's pick of its team (so it is
skipped in the pick order); a keeper without a round, or whose round's pick was traded
away, sits on the roster before the draft. A keeper that also appears on the board as an
`is_keeper` pick (Sleeper's way) counts once.

`snapshot()` returns an immutable `DraftSnapshot` (camelCase JSON) for clients and
prediction. `copy()` gives an independent engine in the same state, for work that must
not see the board change under it.

### Live draft sessions (Built): `backend/src/ontheclock/sessions`

Following a draft costs platform calls for as long as it runs, so the server follows
each draft **once**, however many people watch it. `DraftHub` keeps one `DraftSession`
per draft id: one `DraftSource` feeding one `DraftEngine`. Every request about that
draft reads the same engine.

- **Start.** The first request for a draft starts its session. A request waits (15 s at
  most) until the source says it is `synced`, meaning the context and every pick made so
  far have been applied, so nobody is shown a board that is still filling up. If the
  first read takes longer the request gets 503 with `Retry-After: 2`, and the session
  keeps going for the next one.
- **Stop.** A session nobody has asked about for 5 minutes is stopped. The hub checks on
  every request and on a 30-second timer that runs only while sessions exist, so feeds
  also stop when requests stop altogether. A finished draft keeps its final board for 10
  minutes. Server shutdown stops every feed before the Sleeper clients close.
- **Failure.** If a feed gives up (draft not found, the platform down for good), the
  session keeps the error for 10 seconds: requests in that time get the same answer
  without new platform calls, and the first request after it starts over. A crash inside
  a feed is caught and reported the same way; it never takes the server down. Each feed
  runs inside the Sleeper client's log redaction, so the error text a client is shown
  (`feedError`) and the log name no account and quote no payload.
- **Limits.** At most `ONTHECLOCK_MAX_LIVE_DRAFTS` drafts are followed at once (15), or
  fewer if the live part of the Sleeper budget can't pay for that many at about 24 calls
  a minute each. One more is refused with 503 and `Retry-After: 60`. Ended sessions kept
  for their last answer are capped too.

`GET /api/v1/sleeper/drafts/{id}/live?since=<version>` is the first reader: it returns
`{feed, feedError, snapshot}`, or 204 while the snapshot version hasn't moved. `feed` is
`following`, `finished` or `stopped`.

Sessions live in the memory of one process. With several processes each would follow the
same draft once, which is the same caveat as the Sleeper budget and one more reason the
server runs as a single process today.

**Predictions for followed drafts** (`sessions/predictions.py`,
`GET /api/v1/sleeper/drafts/{id}/availability?slot=&since=&top=`). A report is a
simulation, about a second of processor time, so `PredictionService` keeps it away from
everything else:

- it runs on a small thread pool (`ONTHECLOCK_PREDICTION_WORKERS`, 2), on a **copy** of
  the session's engine (`DraftEngine.copy()`), never on the event loop and never on the
  engine the feed is updating;
- a request waits for a free worker in the event loop and copies the engine only when it
  has one, so a queued request never simulates a board that has moved on. A worker is
  busy until its thread has really finished, also when its result is no longer wanted;
- one simulation per draft and team at a time, and the last report per draft and team is
  kept until the engine's version changes. A room polling between picks costs nothing.
  A refusal ("this draft can't be predicted") is kept the same way;
- **a team's turn comes first.** When a team is on the clock and the simulation running
  for it is for an older board, that simulation is stopped at its next simulated pick
  (`simulate_availability(stop=...)`; its waiters are told to ask again at once) and the
  one for the board as it is gets the worker. Between the team's turns a running
  simulation is left to finish: picks can come faster than simulations, and its report
  is what the advice uses meanwhile;
- **advice doesn't wait for the newest odds.** `PredictionService.recent()` gives the
  last report for the team as long as it is still about the team's next two picks (the
  board may have moved by other teams' picks, not past one of the team's own). Advice
  uses it at once and starts the report for the board as it is; the answer's
  `oddsEngineVersion` says which board the odds come from, and the channel works the
  advice out again when that board's own report is in. So when the team's turn comes,
  advice is ready about as soon as the pick before it is seen, on odds worked out during
  the picks before. Each simulation and each advice logs its time (INFO), to see what
  a small server spends;
- **the queue is short.** At most workers + 2 x workers simulations are running or
  waiting (6 by default). Past that a request gets 503 with `Retry-After: 2` and nothing
  is queued for it, so a request that gets a place waits for a few simulations at most
  however many are asking. Without this, every team of every followed draft could be
  queued after each pick and everyone's own request would wait behind them;
- **one client can't fill it.** A client address may have
  `ONTHECLOCK_PREDICTION_PER_CLIENT` (2) simulations of its own running or waiting;
  joining one that someone else started is free. This is as good as the address is:
  behind a proxy that hides addresses everyone shares the two places (set it higher
  there), and until the forwarded address can't be forged a client can pose as several.
  The total stays bounded either way;
- a request waits at most 10 seconds (503 with `Retry-After: 2`). A simulation that has a
  worker carries on, since a thread can't be stopped, and its report is there for the
  retry; one still waiting for a worker when its last request gives up is dropped. If the
  simulation is dropped under a waiting request (the draft's feed restarted, shutdown),
  the request gets the same 503 and the retry is answered from the new feed;
- reports are kept for at most twice as many drafts as the server follows, and a new
  session for the same draft never gets the old session's reports (its versions start
  from zero again);
- the random numbers are seeded from the draft, team and engine version, so the same
  state gives the same report on any process.

The models (`ModelStore`) are read once, by the first prediction, from
`ONTHECLOCK_MODELS_DIR`. No folder, a folder missing a file, or one that can't be read:
503 without `Retry-After` (the server's fault, not the draft's; a file that failed to
parse is tried again after 30 seconds, not on every poll). A draft the models can't
answer for: 409 with the reason (`check_predictable`, the same rules as training).

**Past drafts for followed drafts** (`sessions/history.py`). On the command line every
`sleeper predict` reads the league's earlier drafts and the managers' other leagues
again. The server reads them **once per followed draft**:

- after the draft's first report (so a draft that can't be predicted costs Sleeper
  nothing), in a background task, one draft at a time, for at most
  `ONTHECLOCK_HISTORY_TIMEOUT_SECONDS` (180) counted from when its turn starts. A
  draft that has finished or is no longer followed when its turn comes is skipped, so
  it doesn't hold up the ones behind it;
- through a third Sleeper client whose limiter is half the background share (with the
  same small burst), chained before the background and shared limiters, with no limit
  on the wait: it can't crowd out lookups or live polling, and it doesn't fail for
  queueing. The server asks for less than the command line (two usable drafts per
  manager, at most 120 calls per draft), because its pace is slower;
- reports never wait for it. Until it is done they start everyone from the population
  and `history.notes` says so; when it is done the kept reports are dropped and the next
  request is worked out with the starting styles. A report that was being simulated
  when they arrived is returned but not kept. If the read fails or times out, the note
  says why and it is not tried again for that session. (The engine version does not
  change when history arrives, so a `since` request still gets 204 until the next
  pick; the live channel pushes the new report.)
- **the exclusion list is required** (`ONTHECLOCK_PROFILE_EXCLUSIONS_FILE`). A server
  that can't know who asked not to be profiled reads nobody's past drafts, and one whose
  list can't be read (a damaged file, the wrong salt) reads nobody's either. The image
  points it at the volume's own list (`/data/profile_exclusions`, empty until someone
  asks, salt beside it) when no deploy brought one, so past drafts are on by default;
  `/healthz` says `history: on|off`;
- every manager of the draft is looked up, the team a report is for included: until
  there are accounts the server doesn't know which team is its user's. A report never
  uses the style of the team it is for. Nothing is stored: the starting styles live in
  memory with the session and go when it does. The reads run under `redacting_logs()`.

**The live channel** (`api/channel.py`,
`WS /api/v1/sleeper/drafts/{id}/channel`) turns the polling around: one websocket per
client, and the server sends the `/live` body (`type: "live"`), the `/availability`
body for one team (`type: "availability"`, or `"unavailable"` with the reason) and, for
a client whose hello asks for it, the `/advice` body (`type: "advice"`, or
`"adviceUnavailable"` with the reason) whenever they change; in a Sleeper auction also
who is up for bids (`type: "block"`, from `DraftSession.block`, which wakes its own
`wait_block_changed` and so never asks for new predictions). `backend/README.md` has
the protocol and the close codes. How it is built:

- **It adds no work of its own.** A connection watches the hub's session
  (`DraftSession.wait_changed`, woken by every applied event, by the feed ending and by
  the prediction service when past drafts arrive) and asks the `PredictionService` like
  a request would, so a room still costs one feed and one simulation per pick and team.
  The board is serialised once per change, not once per connection. A connected client
  keeps the draft followed (`touch`), like a client that polls.
- **It starts watching before it looks.** Looking sends messages, and a send can wait
  on a slow client. A connection therefore holds its wait for the next change from
  before it looks at the draft until that change comes, and takes the next wait the
  moment one has fired, so a pick made while a message is on its way is still seen.
  (An earlier version began to watch only after its sends. A pick made during one was
  then found at the next tick for the board, but an "ask again when the draft changes"
  state, such as a season with no advice, stayed until the pick after.)
- **The token is in the first message**, not the URL (logs) or a header (browsers can't
  set one). Nothing is taken from cookies, so another site's page can't open a channel
  with a user's standing. The check is the one the requests use (`token_problem`).
- **Every wait has an end.** The hello (5 s), each send (10 s: a client that stops
  reading is dropped instead of having messages pile up for it), the connection itself
  (6 h, then the client reconnects), the tries to pick up a feed that stopped (30, ten
  seconds apart), and shutdown (connections are told and given 2 s). Connections are
  capped in total (`ONTHECLOCK_CHANNEL_CONNECTIONS`, 300) and per client address (20),
  and a connect counts against the per-client request limit.
- **The channel takes only pick hints.** After the hello, the one message a client may
  send is `{"kind": "pickSeen"}` (64 characters at most, checked exactly). Hints past one
  a second (bursts of 4) are ignored, 300 ignored hints close the connection (1008), and
  so does any other message.
- A report that was worked out for a board that has since moved is not sent; the next
  one is. A bug in one connection closes that connection (4503) and is logged; it can't
  reach the others or the feed.
- **Advice is an extra, and never costs the board.** A connection asks the
  `AdviceService` the way a request would (so a room costs one calculation per pick and
  team), after every change and at every tick, and sends an advice only when it is a
  new one for the board as it stands. "Busy" is retried without a word. A draft with no
  advice (a season with no projections, say) is asked about again only when the
  draft changes. If working the advice out fails, the client is told there is none for
  this pick and the connection stays open: the board and the predictions matter more.

Not built: resuming from a version on reconnect (a reconnecting client is sent the whole
board, which is what it needs after a gap), and per-user limits (they need accounts).

### Pick prediction (models, live report, league history and cross-league profiles Built): `backend/src/ontheclock/prediction`

The question it answers: for every player, what is the chance they are still on the
board at the user's next pick?

**Pick models** give, for the team on the clock, a probability for every available
player.

- _Baseline_ (`AdpNoiseModel`): each available player's draft slot is drawn around their
  ADP; the earliest draw is taken. It ignores rosters. Every other model must beat it.
- _Choice model_ (`LogitMixture` with one component): a softmax over the available
  players. A player's utility is linear in three blocks of features (`features.py`):
  value against ADP at this pick; position-level features for the picking team (lineup
  need, how many it already has, its current streak at the position, league-wide runs,
  stage of the draft, and what the top of the board holds: the position's share of the
  best round's worth of players left, whether exactly one of it is among them, and
  whether none is); and the player's rank among those still available. The board
  features were added after models were in use: a model file without them loads with
  their weights at zero and predicts as before, until a retrain fits them. So were the
  _slope_ weights: every value feature has one more weight per position (a kicker
  three rounds past his ADP is not a running back three rounds past his), and the
  three raw value numbers have one times the draft's progress (a reach in round 2 is
  not a reach in round 12). They only change which weights the value features get, so
  simulating costs the same. Measured on the small corpus (K=4, 600 training drafts,
  the same 300 held-out 2026 drafts, 55,129 picks): pick log-loss 3.189 to 3.166
  (-0.023, 95% interval -0.028 to -0.018 over drafts), the right player in the top
  five 51.1% to 51.4%; fitting takes about 1.6 times as long.
  And so were a position's own weights for six of the shared state features (open
  starting slot, open flex slot, picks since the team took the position, never took
  it, the league's run over the last picks, no room at all): an open slot or a long
  wait does not mean the same for a quarterback, a running back and a kicker. On the
  same 300 drafts, against the model with the slope weights: 3.166 to 3.151 (-0.015,
  interval -0.017 to -0.014), top five 51.4% to 51.7%. The streak features got no
  copies: per position they measured no gain.
  Last, the three raw value numbers are also weighed by six state features of the
  player's position at that pick (what the top of the board holds of it, and whether
  the team has a starting slot, a flex slot or any room for it): 18 weights, the only
  ones that make the value part of a utility differ from run to run in a simulation.
  On the usual 300 drafts: 3.151 to 3.141 (-0.010, interval -0.012 to -0.007), top
  five 51.7% to 51.9%. Because three additions in a row were chosen on those 300
  drafts, all were scored again on the next 300 held-out drafts by hash, which nothing
  had been chosen on (54,604 picks): slope weights -0.016 (interval -0.020 to -0.012),
  state weights -0.015 (-0.018 to -0.014), value by state -0.010 (-0.013 to -0.008);
  3.169 before the three, 3.128 after, top five 51.8% to 52.7%. The last addition is
  the dear one to fit: the small training run takes 15.7 minutes with it, 9.9 without.
  A position's own state weights (lineup need, the wait, the league-wide run) also
  come once more times the stage of the draft (`STATE_BY_STAGE`, 42 weights): an open
  quarterback slot pulls differently in round 2 than in round 12. Small but steady:
  -0.003 on the usual 300 drafts (interval -0.0036 to -0.0028) and -0.003 on the fresh
  300 (-0.0033 to -0.0025); fitting and simulating take the same time. The streaks by
  stage, and rank weights per position, were probed and left out (a loss, and too small).
  The largest single step came last, from the value features themselves: the gap to
  ADP in units of the player's own spread (`z = (expected - pick) / spread`, with
  hinges), and the value and round numbers times the log spread (`SPREAD_NAMES`, 14 alt
  features, each also per position). Two picks past ADP is a long way for a player
  every draft takes at the same spot and nothing for one drafts disagree on; the log
  ratio could not say that. A tree model on the fitted odds pointed there (a third of
  what it could still gain used only value, rounds, spread and rank). Small model:
  3.138 to 3.106 on the usual 300 drafts (-0.032, interval -0.037 to -0.026), top five
  52.0% to 52.5%; on the fresh 300, 3.125 to 3.096 (-0.029, interval -0.034 to
  -0.024). The small training run takes 23 minutes instead of 16; a 3,000-run
  simulation call 0.71-0.75 s instead of 0.63-0.64 s.
- _Archetypes_ (`LogitMixture` with K components): K sets of weights, one per draft
  style, fitted by EM (`archetypes.py`), plus an _autopick_ style that may only learn how
  strictly it follows the ranking and its roster-fit rules. Each manager carries a
  probability over styles that updates by Bayes' rule after each of their picks, which is
  how the model adapts to a manager during a draft.
- _How the weights are fitted_ (`training.py`). The loss of a softmax model is convex,
  so the weights are found by Newton's method: the exact gradient and Hessian from one
  pass over the training picks, a step, and a check that the loss went down (the step
  is halved until it has). A single model needs under ten passes; each EM round takes
  one step for all styles at once. A pass never builds a players-by-features matrix:
  a player's features are his own value numbers (also counted in his position's own
  columns), the rank features of his place in the list and his position's features,
  so every product comes from sums per pick and position and sums per position and
  place. The passes run in float32 over cache-sized blocks; tests compare them with
  the same sums done the slow, obvious way in float64, and the fitted weights with a
  general-purpose optimizer's. (The first version used L-BFGS, which ran out of steps
  before it finished and took most of a 155-minute training run.)

**Autopick that switches on and off** (`switching.py`; built, and used by a trained
model only when training shows it helps). One style per manager for the whole draft
cannot describe the manager who drafts six rounds by hand and then walks away: his hand
picks rule the autopick style out, and it takes a dozen list picks to bring it back.
So at each of his picks a manager is one of three things:

- _present_: he picks by his own style (one of the K learned ones, the same all draft);
- _away_: he has a style, but the platform picks for him right now, by the autopick
  style. After each pick a present manager leaves with chance `leave`, and an away one
  comes back with chance `back`. A share `away_at_start` is away at the first pick (the
  late arrivals);
- _never there_: the seat is on autopick for the whole draft (an empty seat the
  platform fills). This is the old autopick style, and it does not come back.

What is kept per manager is the probability of each of these at his next pick, and one
exact Bayes step updates it after each pick. A worked example with one style: a manager
is 70% present, 20% away, 10% never there, and takes the very top of the list, which
the autopick would take 9 times in 10 and his own style 1 time in 10. That pick is
0.7 x 0.1 from present against 0.2 x 0.9 and 0.1 x 0.9 from the other two, so he is now
21% present, 53% away and 26% never there; then present and away each move once by
`leave` and `back`. A clear hand pick the pick after swings it straight back to
"present" (and rules "never there" out for good), where the one-style model needed many
picks. "Never there" is kept apart from "away" on purpose: a room with empty seats and
with managers who step out for two rounds has both, and a single rate of coming back
fitted on such a room lands in between and predicts worse than no switching at all.

A platform may also say whether an account made a pick. Sleeper leaves `picked_by`
empty on some picks; the adapter passes that on as `DraftPick.account_recorded` (None
on ESPN and on simulated drafts, where nothing is said). It is a second clue with its
own three fitted odds: how often a pick carries no account when the manager is never
there, away, present. Fitted equal, the flag says nothing; with fewer than 50 such
picks in the fitting drafts it is not used, and no single flag may count for more than
a factor of 99 (a draft entered by hand afterwards has flags that mean something else).

The rates are fitted by maximum likelihood with the styles held fixed, three to six
numbers, each inside bounds. With `leave` and `away_at_start` at zero this is exactly
the one-style model, which lets the two be compared on the same picks: training fits
the rates on the fitting part, scores the validation part's picks both ways, and adopts
switching **only if** the gain per pick is positive with its whole 95% interval above
zero (resampling whole drafts, since the managers of one room share its list and its
empty seats). If adopted, the rates are refitted on all training picks,
the model saved as `archetypes` carries them, and the same styles without them are
saved and scored as `archetypes_fixed`, so the report shows the gain on the held-out
drafts too. `--no-switching` skips all of it. The report's "autopick check" line reads
the belief against the flags: the average chance the model gave to "the platform makes
this pick" just before picks without an account and before picks with one.

**One room, one style** (`room.py`; fitted in training, used by a model that adopted it).
Managers in one draft room draft alike, mostly because the styles follow the league's
format. A model may carry `room_share`: a team's starting point moves that far from its
own start (the population's shares, or its history prior) to the mean of the other teams'
current beliefs, and the team's own pick evidence is applied on top. Each of the others
counts with its real belief, its history included. As a start of its own, a team's
history would be all but replaced by the room at a high share (on the small model it
gained 0.0007 a pick on top of sharing, 0.0096 without it). So a team with past drafts is
shared from the start it would have without them, and what its history says is put back
on top as a ratio (`stand_apart`): its history start over the mean of the other teams'
starts when the past drafts are this league's own, so that what they say about the room,
which the others' beliefs already carry, is not counted twice and only the person is
left; over the population shares when they are from other leagues. `starting_points`
says whose history is the league's own (`Starts.same_league`); `PriorConfig.apart` off
is the form before. Beliefs are stored unshared and shared
on read by one function, used by the live report and the evaluation alike. A model may
also carry a `format_start`: a softmax map from the format (rounds, bench, kicker and
defense slots, TE premium, superflex, teams, in season, PPR) to the starting shares. Both
are fitted on the set-aside drafts and each is adopted only if a two-fold cross-fit gains
with its whole 95% interval below zero; `--no-room-share` skips the step. A model with
switching rates is left unshared, and so is a room with computer seats (measured on
league drafts only). The training report's "room sharing" line says what was done.

**The user's word** (`Presence`: `auto`, `autopick`, `present`). The user can often see
what the model has to guess: a seat marked CPU, a friend who says he is stepping out.
`PUT .../drafts/{id}/presence?slot=N` (Sleeper) and `PUT .../feeds/{id}/presence?slot=N`
(ESPN) with `{"presence": "autopick"}` say so for one team. `autopick` puts the whole
belief on "never there"; `present` rules autopick out and keeps what the picks said about
his style; `auto` takes the word back. It is applied on top of the belief each time a
report is worked out (`LogitMixture.hold`), so the belief the picks built keeps running
underneath and comes back the moment the word is withdrawn. It works with today's
one-style models too. The prediction service keeps the words by account and draft: a Sleeper
draft by its id, an ESPN draft by league and season, because an ESPN draft is followed
under a feed id that is made anew each time the room is opened (so a page reload keeps
the words; an ESPN mock with no league id keeps them by feed and loses them on a
reload). **They are the account's own** (issue #1110): they change only that account's
odds and advice. Reports are kept per team and per set of words, so accounts that said
nothing, or the same, share one simulation; at most four different non-empty sets are
simulated per draft at once, and a fifth sees the shared odds with
`marks_waiting: true` until a place frees. The operator's shared token and a server
without accounts have no account and share one set, as before. The `autopick-marks`
holder drops an account's words with the account. They are in memory only: a
server restart forgets them. A new word stops a simulation that is under way and tells
everyone watching. The report for the board is then worked out again, and the advice
with it: a report is "current" only if it was worked out at this version of the board
and from what is known now (`PredictionService.is_current`), so `/advice` answers on
the old report once more while it starts the new one, and the channel sends the new
report and, right after, advice built on it, without waiting for its five-second tick.
The same holds when the managers' past drafts finish being read. Each opponent in the
report carries `presence`. The word holds for everyone watching that draft on this
server, which is fine while accounts are invite-only. The overlay has no button for it
yet.

**Seats nobody holds.** Some seats have no account behind them at all: the CPU seats of
a Sleeper mock (every seat not in the mock's `draft_order`), or a league team with no
owner. The platform says so before the first pick (`Manager.has_account`: true, false,
or `None` where it does not say, as on ESPN today), and such a seat is far more likely
to be on autopick than a seat somebody holds. How much more is learned, not
assumed: training fits one number, the share of seats without an account that are on
autopick for the whole draft (`prediction/seats.py`; with the styles held fixed, by
maximum likelihood over those seats' picks, needing at least 30 of them). For example,
if the fitted share came out at 0.9 in a model whose autopick style holds 5% of all
seats, a CPU seat would start at 90% autopick where any other seat starts at 5%, so its
first-round pick is predicted off the default list from the start instead of after two
or three picks have given it away. It is only where the seat
starts: a seat without an account that then picks like a person is read as one within
a pick or two, a manager's own draft history wins over the seat, and the user's word
wins over both. The share is kept only if it predicts the held-back validation picks
better with the whole 95% interval above zero, resampling whole drafts, the same rule
as for switching, and it is fitted before the switching rates so those start from it.
It is saved in the model as `empty_seat_autopick`; a model without it (every model
trained before this) treats all seats alike. `--no-empty-seats` skips it; the training
report has it under `info.empty_seats`.

**The room's own list.** A draft room lists the players in the platform's order, and the
platform's autopick takes the best player on that list that fits the team. The models
rank players by the draft positions in the models folder (`adp.json`), which is another
order: for a mock held in December it is last summer's drafts, and it is never exactly
the platform's. So where the room's list can be read, the autopick style ranks the
players by it (`Universe.list_order`), both when reading the picks a seat has made and
when simulating the picks to come; the managers' own styles still go by `adp.json`. For
example, a CPU seat that takes the first player on Sleeper's list, 40 places down ours,
is read as "on autopick" at once instead of as a manager reaching, and its next pick is
predicted to be the next player on Sleeper's list. For Sleeper the list comes with the
season projections the advice already reads (`adp_std`, `adp_ppr`, `adp_half_ppr`,
`adp_2qb` by the draft's scoring; every season's payload carries the current list), so
it costs the platform no call of its own (`sessions/room_list.py`). In two real mock
drafts (December 2026) about 85% of the computer's picks other than kickers and
defenses were among the first five still on that list. The prediction service reads
the list once per followed draft: the first report waits up to a second for it
(`list_wait_seconds`; it is usually held already), a list that comes later has the
reports worked out again, and one that can't be read (20 s limit, any failure) just
means the draft is predicted as before, until the read is made again: a report asked
for a minute or more after a read that gave no list starts a new one
(`list_retry_seconds`, one read at a time). A list that places fewer than half of our
players is not used. The report says whether it was (`roomListUsed`).
`ONTHECLOCK_PREDICTION_ROOM_LIST=false` turns it off. What this does not do yet: the
autopick style's weights were fitted on our own order, not on the platform's list (the
corpus does not hold the lists of the day; the daily snapshots of `sleeper snapshot`
will, once they run), so how sharply it follows the list is still the fitted, more careful figure;
players on the room's list that `adp.json` does not have (next year's rookies, for a
mock held before anyone drafted them) are still unknown to the models; and ESPN's own
ranking is not read, so ESPN drafts are predicted as before.

**The computer's seats in a Sleeper mock** (`prediction/cpu_seats.py`). A mock is the
one room where both of the gaps above can be closed without a retrain, because nothing
is uncertain about it: a draft with no league whose seat has no account is drafted by
Sleeper's computer from the first pick to the last. No empty-seat share has been
adopted in training (in league drafts the gain was nil), so such a seat used to start
like anybody's, about 1% on autopick, and its picks never brought the belief past a
tenth, because the fitted autopick style explains the computer poorly. In such a room
the live predictor now reads and simulates with the model's autopick style replaced by
the computer's own (`SLEEPER_CPU_STYLE`: the same free weights as in training, fitted
on the 600 computer picks of four real mocks from December 2026) and starts every seat
without an account at 98% on it (`model_for_room`, kept in `LiveState.model`); the
seats people hold start as always, and the user's word still wins. What the fit says
about the computer: it goes down the room's list for the draft's scoring but not
strictly (the first player left about one pick in four, one of the first five about
three in four), keeps kickers and defenses for the last rounds unless the list brings
them up, and seldom takes a spare quarterback or tight end early. Measured on those
four mocks, each scored with a style fitted only on the mocks of the other format
(10-team standard against 12-team PPR): availability odds at the person's turns, Brier
0.049 before, 0.042 with the start alone, 0.035 with the style as well, lower in each
mock; through the live predictor on the three mocks saved whole, two turns ahead,
0.054 to 0.041. For example, a defense the old odds gave 58% to last 17 picks in a
room of computers (the next defense went three rounds later) gets 98%. Sleeper league
drafts and the backtest (the corpus holds no mocks) are untouched. Four mocks of one
month are a small sample: the style should be refitted when the daily snapshots hold
more.

**ESPN rooms** use the same style for autopick, with every seat started as usual.
ESPN's computer goes down ESPN's own ranking much as Sleeper's goes down Sleeper's
list. The one recorded ESPN mock (eleven computer seats; it had no part in the fit)
is the check: the style alone takes the availability Brier at the person's turns
from 0.0550 to 0.0496 (-0.0055, 95% interval -0.0096 to -0.0020 over the 15 turns,
better at 14) and the others' picks from 2.56 to 2.39 nats, because seats that keep
taking the top of the ranking are now read as on autopick by the later rounds (belief
0.62 past round 8, where it was 0.43). An ESPN mock's computer seats also start at
98% on it, as Sleeper's do. A room from ESPN's mock lobby says so in its league
settings (`draftSettings.leagueSubType` is `MOCKDRAFT_LOBBY`) and its computer teams
have no owner; the extension sends the first as it is and, for each team, only
whether anybody owns it (`hasOwner`, never who), and the server sets
`Manager.has_account` from it in a mock lobby room alone (an ownerless team in a real
league is not the computer's, and an older extension sends neither). On the two
recorded ESPN mocks (12-team PPR, eleven computer seats each, neither in the fit) the
start takes the Brier from 0.0496 to 0.0386 and, in the second, from 0.0449 to 0.0343
(-0.0106, 95% interval -0.0182 to -0.0044 over its 15 turns, better at 12; the
others' picks from 2.38 to 2.06 nats). What was measured and left
alone: an empty team in a real Sleeper league does not draft like the computer (300
held-out 2026 league drafts: the style changes nothing, -0.0002 nats a pick, and
starting such seats at even odds of autopick costs 0.02 to 0.04 on their picks), so
league rooms on Sleeper keep the fitted style and start.

Not done yet: evidence from how fast a pick came in, the overlay's button for the
user's word, and ESPN's own autopick marker. Until a retrain on the real corpus adopts
it, live models are the one-style kind and behave as before.

**Availability** (`simulate.py`) is a Monte Carlo simulation of every pick up to the
user's next turn, thousands of runs at once as NumPy arrays (`state.py`). Each opponent's
style is drawn once per run from their current probabilities and kept for the run. With
switching rates the draw is of present, away or never there with a style, and within a
run a manager may leave or come back between his picks at the fitted rates.

**The availability correction** (`calibration.py`). On the first clean run over real
drafts (54,735 held-out picks of 2026) the simulated odds were right at the top and too
low at the bottom: players it gave a 4% chance of lasting to the user's next pick lasted
10% of the time, 15% was really 20%, 25% was 30%, and from 55% up the odds matched.
Some of that is built into simulating picks one by one. A room sometimes does not want
a player (news the ADP has not caught up with, an injury) and he lasts far longer than
the average room would let him; the pick models learn the average chance he is taken,
and average chances compounded over a dozen picks understate how often someone
survives them all. The correction does not model the cause. It is a lookup from
simulated odds to how often the player really was still there:

- It is fitted on training-side drafts that are **set aside before any model is
  fitted** (150 by default, at most a fifth of the training drafts,
  `--calibration-drafts`), so it is tested on the held-out season like everything else.
- It is monotone (weighted isotonic regression over narrow bins of the simulated odds),
  so it never reorders players; it changes how sure the odds are, not who is likelier.
- Simulated odds of 0 become "as rare as the rarest measured", and an exact 1.0 stays
  1.0. A window in which nobody picks is not simulated and not corrected.
- It is stored inside the model file (`availability_calibration`) and applied by
  `LivePredictor`, so the odds a user sees are the ones that were tested. The report
  says so (`oddsCorrected`). A model file with a damaged correction is refused, not
  loaded without it. Model files from before have none and keep working.
- With too few points (under 2,000 scored player-windows) none is fitted.

The training report shows the odds both ways on the held-out drafts, and says the
correction **HELPS** only if the Brier score improves by more than resampling the
drafts can explain. Models are still compared with each other as simulated. The report
also breaks availability down by how many picks ahead the window looks and by how far
past his usual slot the player already was, raw and corrected, because one lookup for
all cases may not be enough. On real drafts the correction **helps** (three retrains
of 2026-12-11; with 24 archetypes the Brier score goes from 0.1185 to 0.1183, interval
-0.0003 to -0.0001), and corrected odds are within two to four points of what happened
at every level. On synthetic drafts, whose managers behave exactly like the model
family, it has nothing to fix.

**Players already far past their usual pick** were the one group still off after
correction: of 13,870 scored points where the player was 18 or more picks past his
expected pick when the window opened, he was still there 72% of the time where the
corrected odds said 67%; every other group was within a point. Being passed over is
evidence that this room does not want him, and a lookup that sees only the simulated
odds cannot use it. So the correction may carry further maps for players at least
18 and at least 36 picks late (`calibration.LATE_FROM`), each fitted on such
players alone, from the same set-aside drafts and by the same rules, except that a
band needs 1,200 points of its own (`MIN_LATE_POINTS`), not 2,000. A player gets
the map of the latest band he has reached that has one, else the
general map. Within a band the map is monotone; between bands two players with the
same simulated odds can now get different corrected odds, which is the point. Live,
a player's delay is (the first pick the window simulates) - (his expected pick), as
when fitted. Old model files have no late maps and behave as before.

_The first retrain with late maps (K=24, 150 drafts set aside, 300 held out)_ showed
why a band needs fewer points. Players 18 to 36 picks late came out right (said 68%,
really 69%, 9,605 points). Players 36 or more late did not move: said 69%, really 77%
(4,267 points). The reason was not the method. The 150 set-aside drafts held about
4,500 points in the first band and just under 2,000 in the second, so at 2,000 "or
none" the second band got no map and its players were given the first band's. The
report said nothing of it. Now a band is fitted from 1,200 points (no fewer: in
simulation a map fitted on 600 points is about 5 points off by itself, as much as
the misses it is there to fix), and the report has a
line per model naming each band, its points and whether it got a map of its own ("NO
map of its own" is the thing to look for). **Whether the 36+ map closes that gap on
real drafts is not known yet**: the next retrain's "by how overdue" line will say.

**Training data** is the crawled Sleeper corpus. ADP is computed from the corpus itself
(`adp.py`), per season and scoring format, in 12-team units so league sizes pool.
`dataset.py` keeps the roles apart: half the drafts (by id hash) only produce ADP; the
other half is used to fit and test, with the latest season held out. The sealed
final-test drafts (`ontheclock/sealed.py`, docs/BACKTEST.md) have no role at all:
`predict train` neither fits nor scores them and counts them in its report, the split
its `report.json` records says so (`sealed_out`; a report without it is from before),
and `predict history` neither scores them nor reads them as anyone's earlier draft.

_The model for next season's drafts should have seen the latest season_, and the usual
run never fits it (it is the test). How much that matters was measured on the small
corpus (K=4, 600 training drafts, the same 300 held-out 2026 drafts, 55,129 picks):
fitted on 2025 drafts alone the pick log-loss is 3.187, on 2024 drafts alone 3.213
(0.026 worse, 95% interval 0.020 to 0.033 over drafts), on both 3.189. A year of
distance costs about half of what the board features gained, and weighting the newer
season more within a mix gains nothing reliable (2025 alone against both: -0.002,
interval -0.007 to +0.002). So `predict train --fit-latest-season` fits every earlier
season whole and the latest one too, holding out a fifth of the latest by draft id
(`PipelineConfig.fit_latest`; the split is recorded as `by_hash` with `earlier_train`).
On the fifth of 2026 it holds out (134 drafts, 24,364 picks) a model fitted that way
scores 3.201 against 3.214 for the usual run at the same 600 drafts (-0.013, interval
-0.019 to -0.008). That comparison is within one season, so it is the smaller and
less direct of the two; the year-apart figure above is the forward-looking one. A model
trained this way is for the server. Its held-out scores are not comparable with a run
that held the whole season out, and the advice backtest leaves out every draft it was
fitted on, and refuses to replay the model's own test season or the sealed drafts with it
(it has seen their season).
Each draft gets the
ADP as it stood before its own week (built from ADP drafts of earlier ISO weeks, which
the corpus records as `start_week`), so a draft is never scored with what later drafts
did, the same as live; a draft held before enough ADP drafts exist is left out and
counted in the report. The saved `adp.json` holds the whole-season tables a live draft
uses.

What counts as a usable draft is one function (`dataset.left_out_reason`), shared by
ADP, training, testing, the history check and the live history and profile readers:
finished snake or linear drafts of redraft or keeper leagues with 8 to 16 teams. The
league's type is not trusted on its own. The first real crawl (Dec 2026, 8,826 drafts)
came back 52% superflex with a third of the boards 23 rounds or deeper, which is what
dynasty startup drafts look like, and its log showed dynasty scoring labels and an
undocumented league type 3. So a draft is also left out if its own scoring label names
dynasty rankings or IDP, if its lineup has IDP slots, or if its league has a type number
Sleeper does not document (`dataset.format_problem`). The corpus records the platform's
league type number and best-ball flag as sent, so a rule like this can be changed later
without crawling again, and `predict stats` prints the format mix so a skewed corpus is
seen before it is trained on.

That table on the first corpus (after the rules above): 7,724 usable drafts, of which
only 28% are the ordinary case (redraft, one QB, up to 16 rounds) and 30% are superflex
boards of 23 rounds or more in leagues typed as redraft. Whether such a group belongs in
the same tables is measured, not assumed: `predict formats` (`formats.py`) compares each
group's ADP with the ordinary group of its season and scoring format, against what
chance alone gives at those sample sizes, and names the players that differ most. A
group that drafts the same players in the same order is more data; one that takes
rookies rounds earlier is a different kind of draft and gets left out or its own ADP.
The comparison is made week by week (a group's drafts against the ordinary drafts of the
same ISO week, averaged by the group's drafts per week), because the first run on the
real corpus compared whole seasons and mostly measured when groups draft: its biggest
differences were players who got hurt in September. Drafts with kept players are left
out, as they are from the ADP itself.

The week-by-week result on that corpus decided it. Boards of 17 to 22 rounds are 1 to 4
picks from ordinary ones and stay pooled. Superflex boards of 23 rounds or more are 5 to
12 picks away in all three seasons (4 to 6 times chance), with starting quarterbacks 20
to 30 picks later; a look at the group showed one league shape (26 rounds, 10 teams, no
kicker or defense, 15 bench spots, tight-end premium). So boards of more than 22 rounds
are left out of ADP, training and testing (`DatasetConfig.max_rounds`, `dataset.MAX_ROUNDS`,
`predict train --max-rounds`). Leaving them out costs nothing now, because training
samples 1,500 drafts and ordinary drafts fill that. Most of these boards look like
best-ball leagues, not dynasty startups (#395). The training report records the limit,
and the history check reads it from there.

Live prediction goes further, to 30 rounds (`live.LIVE_MAX_ROUNDS`), or the training
limit if that is larger. The served model predicts 23-30 round boards a little worse
than ordinary ones (chance a player lasts, Brier 0.121 and 0.141 against 0.117 and 0.124
in 2025 and 2026), and with those odds the advice gained 70 to 83 points a season on 288
held-back deep drafts (#511). Giving deep boards their own ADP table made no measurable
difference. The backtest and rewind follow the same rule.

The live path applies the same rules (`live.check_predictable`): a dynasty league, a
draft room on dynasty rankings (`ScoringSettings.platform_label`), an IDP draft, a
league smaller or larger than the models were fitted on (8 to 16 teams; `report.json`
records the sizes like the round limit), a board deeper than they were fitted on, or
reception scoring out of range is refused with the reason, not predicted from a model
that never saw one.

**Mock drafts list no bench.** A Sleeper mock's settings name its starting slots only,
so shards crawled before the adapter learned this hold nine or ten slots for a
fifteen-round draft. Read as stored, every team looks full once its starters are picked,
for the rest of the draft. Whatever reads a stored draft's roster spots (the training
spec, the backtest's replayed league) therefore goes through `CorpusDraft.lineup`, which
counts the rounds past the listed slots as bench spots, the same way a live draft is
read. Readers that only look at starting slots (the defensive-player check, the count of
starters, lineup scoring) stay on `roster_slots`. No re-crawl is needed.

**Keepers** are known before the first pick, so a replayed draft starts with every kept
player off the board and on their team's roster, and a keeper's slot is nobody's
decision (not a training example, not scored, not simulated). Drafts with keepers give no
ADP, because everyone else goes earlier once the best players are gone.

**Position limits** are hard rules, not features. Where the platform's draft room
refuses a pick past a limit (`RosterRequirements.position_limits`: on Sleeper the
draft's `position_limit_<position>` settings, and only when `enforce_position_limits`
is on), a team that has drafted that many players of a position has no chance of
taking another: `BatchState.open_to(team)` is the set a team chooses from, and every model,
the simulator and the training examples use it in place of "everyone available". Ranks
are counted inside that set, so the best player a full team may still take is its
number one, exactly as if the closed position were off the board (a test holds the two
equal).

Three guards keep a wrong limit from doing harm, because calling a possible pick
impossible is the worse mistake. Limits are taken only from a draft that says it
enforces them. Kept players are not counted towards a limit until it is confirmed that
the platform counts them (`BatchState.kept`): a team with two kept quarterbacks and a
limit of three is predicted as free to draft three, which errs on the side of leaving
a small chance on a pick that can't happen. And a limit the draft itself has broken
(some team has drafted more than it allows: a commissioner's pick, a setting changed after the fact, or the platform
counting differently than assumed) is dropped for every team (`state.limits_kept`),
live and in corpus drafts alike; the report lists the limits that were applied. The
corpus records each draft's limits from now on (`CorpusDraft.position_limits`, `None`
in older crawls), and `predict stats` counts drafts that kept to theirs and drafts
that broke them. The first real crawl predates the field, so the fitted models have
not seen limits in training; applying them when predicting needs no retraining.
Limits on defensive positions are not applied (those drafts are not predicted).

**Evaluation** (`evaluate.py`, `pipeline.py`) replays held-out drafts pick by pick:
log-loss of the real pick, top-1/top-5, the Brier score and calibration of the
availability probabilities (as simulated and corrected, see above), and checks after
position streaks of 2 to 5+. The build
order is enforced: baseline, choice model, archetypes, and a model only "beats" the one
before if its log-loss gain survives a paired bootstrap over drafts and its availability
score is not worse. `ontheclock predict train` runs all of it.

Scoring replays and simulates every held-out draft on its own, and it is about half of
a training run, so `predict train --workers N` scores the drafts in `N` processes.
Each draft has its own random streams and the totals are added up in the drafts'
order, so the report is the same for any `N`. (The fits themselves still run on one
core.)

Models are small JSON files (weights by feature name), so the backend loads them at
start-up and a model trained with a different feature set is refused instead of
misread.

**Live** (`live.py`): `LivePredictor` takes the draft engine and a manager and returns
an `AvailabilityReport`: for every player still on the board, the chance they are there
at that manager's next pick and at the pick after it, plus each opponent's current style
probabilities and the likeliest picks for the team on the clock. It rebuilds the same
state the models were trained on by replaying the engine's picks (a test holds the two
equal array by array, keepers included), and it accepts per-manager starting
probabilities (`priors`), which is where league history and profiles plug in.
`ontheclock sleeper predict <draft_id> --models models/ --slot N` prints the report for
a real Sleeper draft. It needs an ADP table for the draft's season, so a new season needs
a fresh crawl (or, later, the platform's own ADP).

**Starting points from history** (`priors.py`). With no history a manager starts from
the model's population shares. With past drafts by the same account, each one is
replayed through the same Bayes update to get the style it points to (its _leaning_),
and the start is a capped mixture: `(1 - W) x population + W x leaning`. One past season
of the same league pulls 0.3, halved for each season further back, scaled down when the
manager made fewer than 10 picks in it, and all of it together at most 0.6. Because it
is a mixture, every style keeps at least 40% of its population share, so the picks in
the draft being watched can always override the history. Nothing is fitted to a league
or a person. Managers are matched by platform account (`Manager.user_id`), never by team
name, team id or draft slot: a new manager starts from the population, a manager who
left is ignored, and a team that changed hands follows the person. A co-managed team
counts for its main owner. `starting_points` returns the priors and a `HistoryReport`
("10 of 12 managers matched in 1 past draft"), which travels in the
`AvailabilityReport` so a wrong join is visible before the draft.

For Sleeper, `adapters/sleeper/history.py` follows the league's `previous_league_id`
chain back up to three seasons (four calls a season) and returns each season's finished
draft in the corpus format, with raw account ids because they must match the live draft.
Those ids stay in memory for the request; nothing is written or logged. Each past draft
is replayed with its own season's ADP table, so history only works for seasons the
crawl covered. ESPN will supply the same thing through its adapter (owner member ids).

The weights are guesses until measured. `history_check.py` (`ontheclock predict
history`) measures them on the corpus, where the same hashed manager appears in several
drafts: on held-out drafts it scores each such manager's picks starting from the
population and starting from the blend built from their strictly earlier drafts, and
reports the log-loss difference with a paired bootstrap interval, overall and for the
first three rounds. It tries same-league history alone and all history at 0.5x, 1x and
2x the weights. An earlier draft counts as the same league when at least half of the
managers were in it (the corpus keeps no link between a league's seasons). On synthetic
drafts, where managers keep one style for life, history helps, and shuffling the accounts
makes the gain vanish; both are tests. Whether it helps on real drafts is an open
question for the first real corpus, and if it does not, the default should be off.
To try new weights before they go live, `--weights SCALE,CAP` checks those as the
current ones, `--baseline SCALE,CAP` (of the weights checked) holds them against fixed
other weights, such as the live ones, paired over every scored draft and inside the
strategy-switch breakdown (`history_recovery.py`, "vs base" columns), and
`--skip-drafts N` scores held-out drafts an earlier run never saw, so weights chosen on
one run are confirmed on fresh drafts.

**Cross-league profiles (Sleeper).** Many Sleeper players draft in several leagues a
year, so a manager's other drafts can say more about their style than one season of one
league. Sleeper lists every draft an account was in, and `adapters/sleeper/profiles.py`
reads a few of them for each manager of the draft being predicted: finished snake or
linear league drafts of this season and the one before, newest first, three per manager
by default. Mocks, auctions, dynasty leagues, drafts outside the trained team sizes and
drafts where most teams had no manager are left out. The drafts go through the same
`starting_points` as league history, with the lower weights: 0.15 for another league
with the same format (same scoring group, same redraft/keeper kind, not best ball), 0.06
for a different format, inside the same 0.6 cap. A draft that at least half of this
league's managers were in counts as league history (0.3): that is a league that was
created afresh instead of renewed, which has no `previous_league_id` link. The same rule
(`priors.closeness`) is what the held-out check uses, so the check measures what the
live path does.

Looking at people's other leagues needs rules, and the code enforces them itself:

- Only the managers of a draft one of our users is in, and only around draft time: the
  reader takes that draft's context and refuses unless the draft is running or is
  scheduled to start within a week. Mock drafts get no profiles. It is not a lookup tool.
- Only tendencies come out. A past draft lives in memory just long enough to be replayed
  into style probabilities. Nothing is written to disk, so there is nothing to expire
  or delete; a server that later caches profiles may cache only those probabilities and
  the number of drafts behind them, for the length of the draft.
- Other people are dropped on the way in. The account ids of everyone who is not in this
  draft are discarded when a past draft is converted, and the other league's draft and
  league ids are replaced by local labels. Logs carry counts and error types, never ids,
  and that does not depend on the caller: the reader runs its Sleeper calls inside
  `redacting_logs()`, which strips ids from the client's retry warnings, its error
  messages and httpx's own request log. Account lookups (`/user/...`) are redacted for
  every client, always, and the server keeps httpx's request log off.
- Opt-out for the user: `--no-profiles` (and `--no-history` for everything).
- Opt-out for anyone: `ontheclock sleeper exclude <username>` puts an account on the
  exclusion list (`privacy.py`). An excluded account is never looked up, is dropped from
  drafts read for others, gets nothing from league history either, and shows in the
  report exactly like a manager with no past drafts. The list stores only a keyed hash
  of the account id, with its own secret salt. If the list can't be read, nobody is
  profiled. That includes a list written with a different salt than the one in use (the
  file carries a check value for its salt): under another salt no entry would match, and
  the people on it would be profiled again without any sign of it. `--remove` takes an
  account off again.
- What the opt-out does not reach: the training corpus. Drafts the person was in may be
  in the crawl, with their account id replaced by a hash under the corpus's own salt.
  The exclusion list can't be matched against that (different salts, on purpose).
  Removing someone from the corpus (hash their id with the corpus salt, drop their
  drafts, retrain) is not built. It has to be decided before a public release.
- Bounded: at most 250 calls and 45 seconds per build, paced under Sleeper's limit, and
  the user's own account is skipped. A 12-team league costs about 120 calls.

ESPN has no lookup of a member's other leagues, so there a profile can only come from
leagues our own users have connected. Sleeper's terms need a check before a public
release: the public API is meant for personal use.

Still to build: ESPN's position limits (the model and the predictions are ready for
them; they arrive with the ESPN adapter); auction prediction.

### Player value (arithmetic Built): `backend/src/ontheclock/valuation`

Before the draft, agents research roughly the top 150 players, one agent per criterion
(injury risk, usage and role, scheme and team outlook, efficiency, age, off-field, upside,
and a list that can grow). During a draft, idle time between the user's picks goes to
deeper research on players likely to fall to them. Model use is mixed to control cost
(see Decisions). The run that does the research is planned, priced and capped in
`research/` (next section); **no model has been called yet, and nothing here calls one.**

What is built is the arithmetic the research feeds, so that the agents have a fixed
record to write and the recommender a fixed number to read:

- **Findings** (`findings.py`). A criterion does not grade a player from 0 to 100. It
  reports effects in real units: a change to season points (`points_pct`), expected
  games out of 17, extra uncertainty (`spread_pct`), how much better the season could go
  (`upside_pct`), and a confidence from 0 to 1, with a summary and links to the
  evidence. Every field is bounded, so a wild finding is refused, not averaged in.
- **Combining** (`combine.py`). `adjusted = base x games / 17 x (1 + change)`, where
  `change` is the sum over criteria of `weight x confidence x points_pct`, clipped to 25%
  either way. Games is the most pessimistic estimate (an injury and a suspension that
  describe the same missed weeks are not counted twice), pulled back towards a full
  season by low confidence. The newest finding per criterion counts.
- **Replacement level** (`replacement.py`). The best player at a position who would not
  start for anyone, when the league's open starting slots are filled with the best
  players left; flex and superflex slots go to whoever is best among the positions they
  take. Before a draft the open slots are every lineup; during one they are what each
  team has yet to fill and the players are those still on the board, so a position
  becomes scarce as it is drafted.
- **Value** (`value.py`). `value = (adjusted - replacement) - 0.5 x spread + 0.3 x upside`,
  per player, with the findings that moved the number kept beside it as the reasons.
  The findings are about players and shared by everyone; only this arithmetic is
  per league (its scoring comes in through the baseline, its lineup through the
  replacement level).
- **Checks** (`checks.py`). A board is compared with the market before it is used: rank
  correlation with the consensus order of at least 0.8, players more than 24 spots away
  flagged with the findings behind them, a fail if more than 15% are flagged, and a
  warning when the position mix of the top 50 is off by more than 3.

Choices made where the design did not say (all are settings or one-line changes):

- Confidence shrinks a change to points, a games estimate and upside, but **not**
  spread: thin evidence is no reason to call a player safer.
- Spreads from different criteria add in quadrature (as independent uncertainties);
  upside adds up and is capped at 100% of the player's points.
- A criterion with no weight still acts through games, spread and upside. If it reports
  a change to points, that change does not count and the board names the criterion
  (`unweighted_criteria`), so a new criterion is never ignored without a trace.
- The weights (usage 1.0, scheme 0.6, efficiency 0.5, age 0.4), the clip, the risk and
  upside factors and the check thresholds are the design's first guesses. They are to
  be tuned by backtesting on past seasons, which needs past projections and results.

The research jobs that write findings are the next section. The **baseline
projection** has a first source, further below.

### Drafts held before their season has data

A mock draft in December is for next season. Nobody has drafted for that season, so
the models folder has no draft positions for it, and the platform has not projected
it: in December 2026 Sleeper's 2027 payload is 3,307 players with draft positions and
games and no points. Both halves fall back, and both say so:

- **Predictions** use the latest earlier season's draft positions in the league's
  scoring format (`live.adp_for`), at most two seasons old and never a later season's.
  Every report's `adp_key` names the table used ("2026/ppr").
- **Advice** uses the projections of the season before when the draft's season has not
  started (before 1 September) and its payload cannot be read, has fewer than ten
  projected players, or has fewer than half as many as the season before (projections
  can come out in batches, and a board of the first batch is worse than last season's
  whole one) (`AdviceService._payload_for`). A payload with 300 projected players is
  used without reading the earlier one. `projections.stands_in_for` holds the draft's
  own season, and the panel prints "Using 2026 projections: 2027 projections are not out
  yet." Research findings are read for the season whose projections are used. A draft
  of a season under way with no projections is refused.
- **Injury statuses** come with the projections and are shown, never counted:
  `injuries` in the advice (player key to the source's word) and `projections.read_at`.
  The panel tags IR, PUP, Out, Doubtful, Suspended and, quietly, Questionable beside
  the name (`clients/src/core/injury.ts`). None are sent while the season before stands
  in. While a draft is being followed, projections an hour old are still served and
  read again behind the answer (`projections_live_ttl_seconds`); with no draft open the
  longer `advice_projections_hours` holds.
- **The draft season** (`draft_season`: what the cheat sheet, prep board, keeper
  calculator, dynasty chart and practice drafts are made for) is this calendar year
  until October, then next year.

What this does not do: rookies of the new season are in neither table (they count
as unknown players when drafted), and players who changed teams keep last season's
numbers. It is for trying the product and for early mocks, not for a real draft.

### Research runs (plan, cost cap, cache, runner, model client, prompts and run command Built; small paid runs made, no full pass yet): `backend/src/ontheclock/research`

A research run fills the cache of findings that player value reads. It costs real
money, so the part that decides what is called, what it may cost and what is kept is
built and tested with **no model behind it**. A run is handed a `ModelClient`; the
tests hand it a scripted one. The client that talks to a real model and the prompts
are built too (below) and tested against a fake API, and so is the command that
starts a run. **Nothing is spent until the owner says so:** the command spends only
when it is given `--spend` and a cap, on the machine and the account of whoever runs
it. The first paid runs (a three-player pilot and a few small runs, December 2026)
were started that way from the owner's PC; a full pass waits for preseason news.

- **Three tiers** (the design's): one _gathering_ call per player (the cheapest model,
  with web search) writes a source pack; _judges_ read the pack and return one finding
  each (the mid model for usage, injury, efficiency and upside; the cheapest for age
  and off-field); the team outlook is judged **once per team** from its players'
  packs and filed under each of them; a judge who is unsure (confidence under 0.5) about
  usage or injury is asked again of the strongest model (_escalation_), and the first
  answer stays if that fails.
- **Prices** (`costs.py`). List prices per model and per web search, with the date
  they were read and the page they came from (`LIST_PRICES`, read 2026-12-11). The
  cheapest model's higher rate for prompts over 100K tokens is in the table. Money is
  `Decimal`, never a float.
- **The plan** (`plan.py`). `build_plan` lists every call a run would make, best
  player first, and skips what the cache already has. `estimate` prices it twice:
  the **expected** cost (token counts per call are the design's guesses, held as
  settings) and the **ceiling** (every call uses all it may and is retried, every
  possible escalation happens).
- **The hard cap** (`Ledger` in `costs.py`, used by `run.py`). Every call has limits
  (input tokens, output tokens, searches). Before a call is sent, the most it could
  cost under those limits is _reserved_; if that does not fit under the cap with what
  is already spent and reserved, the call is not made. When the reply comes back the
  reservation is swapped for what the call really cost. So spending cannot pass the
  cap as long as calls keep to their limits. A call that fails without saying what it
  used, times out or is cancelled is charged its whole reservation, because it may
  have been billed. A reply that reports more than its limits is paid and **stops the
  run**.
- **How firm the limits are** is the client's side of the bargain, and it differs by
  call. A judge's limits can be enforced before and by the request: the prompt is
  counted before it is sent, and the output limit is a request parameter. A gathering
  call's searches and output are request parameters too, but **its input is not**:
  what the searches return is read by the model as input, and no parameter caps that.
  Its input limit (400K tokens, four times the expected use) is a planning figure. If
  a gathering call goes over it, the call is paid in full and the run stops, so the
  cap can be passed by the overshoot of the calls out at that moment (four at most),
  and by nothing after. A spend limit set on the API key at the provider is the outer
  stop for that case, and a pilot will show how much room the figure really has.
- A call that does not fit while other calls are still out waits for them to come
  back (they hold more than they will cost) and tries again; the run stops for budget
  only when a call does not fit with nothing else out. A run refuses to start when
  its expected cost is over the cap, unless told a partial run is wanted.
- **Replies are checked, not trusted** (`client.py`). A judge must return one JSON
  object with known keys. Who and what the finding is about come from the step, never
  from the reply. Effects its criterion may not move are removed and counted (an
  injury acts through games, not through a second cut to points). Evidence must be
  links that are in the source pack; others are removed and counted, and a finding
  that moves a number with no evidence left is refused. A reply that cannot be used
  is asked for once more (a setting), then the step is failed; five failed steps stop
  the run.
- **The cache** (`store.py`). Files under one folder:
  `<season>/packs/<player>.json`, `<season>/findings/<player or team_XX>/<criterion>.json`
  and `runs/<run id>.json`. Ids are checked against strict patterns before they
  become part of a path. Writes are atomic. A file that cannot be read, is too large
  or is filed under the wrong name counts as missing. A finding remembers the digest
  of the pack and the prompt version it was judged from, so a new pack or a new judge
  prompt re-runs exactly the judges it affects and nothing else. Packs are regathered
  after 7 days (a setting). Packs are dated in UTC; a run that crosses midnight, or is
  given a local date, still counts the packs it has just gathered.
- **A run can always be picked up.** Whatever stopped it (the cap, failures, an error,
  being cancelled), what was stored stays, the report is written, and the next run
  makes only the calls still missing.
- **The report** (`RunReport`): why the run stopped, the cap, what was spent in total
  and per model, how many calls had an unknown cost, and every step with its outcome,
  calls, cost, note, and the tokens in, tokens out and searches its calls reported
  (failed calls that said what they used are counted too). The printed summary adds
  one line per kind of step with the totals and the largest single step, which is the
  figure to hold against that kind's input limit. It is the record to check a bill
  against, and the measurement the plan's token guesses are corrected from.
- **Who is researched** (`players.py`): the top players by average draft position from
  a saved Sleeper projections payload, quarterbacks, running backs, receivers and
  tight ends only (kickers and defenses are not researched).

`ontheclock research plan --projections <file> --season 2027 --top 150 [--cap 40]`
prints the plan and its price and calls nothing. At the 2026-12-11 list prices, a
full pass of 150 players on 32 teams is counted at **about $44** (gathering $21.38,
team outlooks $1.18, judges $11.07, escalations $3.73, checks $0.77, findings given
again $5.54), with a ceiling of about $899 if every call ran to its limits
twice, and **the provider is likely to bill about $34 of it**. The token counts are
no longer the design's guesses: they are the means of the paid runs of 2026-12-11
(the largest: ten players, 200 calls), which recorded tokens per step. Judges turned
out far cheaper than guessed (about 6K tokens in and 350 out, against 10K and 1,500)
and gathering dearer. Second opinions were asked for 25% to 30% of the time, not the
15% first assumed. **Ten players are a thin measure, and both figures are estimates
still.** The likely figure has been checked against the provider's bill: four runs
counted at $5.50 came to $5.09 by the likely rule and were billed $5.08.

**Two figures, and why.** A gathering call reads what each of its searches returns,
and the usage it reports is the sum over those reads: 80K to 155K tokens over 5 to 7
searches. The cheapest model's price goes up five times for a prompt over 100K
tokens. The ledger cannot tell from a sum whether any single read was over the line,
so it charges the higher rate whenever the sum is (`ModelPrice.tokens`): that can
overstate the cost and never understates it, and the cap is held against it. The
provider does not bill that way. On the day both paid runs were made, its usage page
showed $0.99 where the two reports came to $1.13, and the $0.14 between them is
exactly the higher rate on the two calls that passed 100K. So beside what the ledger
counts, the plan and the run's report say what the provider is likely to bill
(`PriceList.likely_cost`, `CostEstimate.likely`, `RunReport.likely_spent`): a
searching call pays the higher rate there only if its largest read was probably over
the line, taking the last read as twice the average. That is an estimate checked
against one day's bill, so nothing is capped by it. The practical effect: a run
stops when the dear count reaches the cap, so a cap has to be set against the first
figure, and the bill comes in under it. The batch discount (50%) is not
used: batches answer within a day, and the tiers depend on each other.

Choices made where the design did not say (all are settings):

- Per-call limits: gathering 400K input / 24K output / 8 searches; a judge 40K / 6K;
  a team judge 150K / 6K; an escalation 45K / 12K. Expected use: 100K / 8K / 8, 10K /
  1.5K, 40K / 1.5K, 11K / 3K, and 15% of usage and injury judges escalated.
- A usage total over the long-prompt threshold pays the higher rate on all of it (the
  dearer reading of the price list).
- Four calls at a time; a call is given up after 10 minutes.
- A player without a team gets no team outlook. A team outlook is judged from
  whichever of its players have packs, and judged again when that set changes.
- A stored finding that was unsure and never escalated (the run stopped first) is
  escalated by the next run without paying for the first judge again.

**The model client** (`anthropic_client.py`) sends a run's calls to Claude through
Anthropic's SDK. What it does for the cap:

- The prompt is counted with the provider's free token counter before it is sent. A
  prompt over the call's input limit, less 5% because the count is an estimate, is
  refused without sending.
- `max_tokens` is the call's output limit. Thinking is billed as output and is inside
  it. How hard each kind of call thinks (`effort`) is a setting: low for gathering and
  judges, medium for escalations, so that a judge's expected 1,500 output tokens are
  not mostly thinking.
- A searching call gets the web search tool with `max_uses` set to its search limit,
  called directly. (The tool's default lets the model search from code it writes, and
  those searches stop counting against `max_uses` once a paused call is resumed.)
- A long search the API pauses is resumed at most three times, each time with what is
  left of the call's limits. Going on means sending the conversation back, which is
  read as input again, and then more is read on top. A call is resumed only if its
  input limit has room for twice what the last round read. That is a guess at the next
  round, not a bound on it (see "How firm the limits are").
- Searches are charged as the larger of the number the reply's usage reports and the
  number of searches that came back with results in the reply. (A missing count would
  otherwise read as none, at $10 per thousand.) Failed searches are not billed.
- All the text of a gathering reply is kept, including what the model wrote between
  searches. A stray "let me look that up" in the notes costs less than notes lost.
- The SDK's own retries are off: a retry the run cannot see could be billed twice.
  A request turned away for rate (not billed) is the one thing waited out and resent.
- A timeout, a dropped connection, a server error, or a reply that is not a message
  with usage in it, may have been billed: the error says its cost is unknown and the
  run charges the whole reservation. A request the API refuses outright was not
  billed. A refusal by the model is billed and not asked again.
- Nothing unpriced is sent: no prompt caching, no fast mode, no fallback to another
  model. Usage counts cache tokens as input in case a provider default ever adds them.
- Judges are held to a JSON schema built per criterion (`prompts.finding_schema`), so
  a model cannot return an effect its criterion may not move. Searching calls cannot
  have a schema (the API refuses one together with search citations), and do not
  need one: their reply is notes.
- Error text in logs and reports is the kind of error and its status, never the
  API's message, the request or the key.

**The prompts** (`prompts.py`): one to gather notes under fixed headings, one judge
prompt with a question per criterion and the meaning of each effect it may report, a
team version over several players' notes, and a second-opinion version that shows the
first finding without asking for agreement. Notes are fenced in tags they cannot
close and judges are told to treat them as information only; the real defence is the
schema, the reply checks and the bounds on every number. The schema cannot carry
ranges (the API refuses minimum and maximum), so the prompt says each number's range
in words, and a test holds those words to the ranges a finding is checked against. A
player's name comes from Sleeper's data: it is cut to one printable line when it is
read (`players.py`) and escaped where it sits inside a tag. **The wording is at version 2**, rewritten
after the first paid run (three players) read version 1; what changed and why is under
"What the first paid run showed" below, and no real model has read version 2 yet.
Changing the wording means bumping `GATHER_VERSION` or `JUDGE_VERSION`, or cached work
is taken for current.

**The run command** (`cli.py`): `ontheclock research run --projections <file> --season
2027 --top 10 --cap 5 [--spend]`. It is built so that money is hard to spend by
accident and the reason for every refusal is said:

- `--top` and `--cap` have no defaults. Without `--spend` it prints the plan and its
  price and calls nothing (a dry run), like `research plan`.
- With `--spend` it still calls nothing when: the cap is 0; the expected cost is over
  the cap (unless `--allow-partial`, which starts anyway and stops at the cap); or the
  price list is older than 45 days (the cap is kept in dollars worked out from that
  list, so old prices make it wrong: re-read the pricing page and update
  `LIST_PRICES`).
- **A free check comes before the first paid call.** For every model in the plan it
  counts the tokens of a one-word message, which costs nothing and fails the way a
  paid call would for a wrong key, a model the account may not use or a misspelt model
  name. Any failure ends the command with "nothing was spent" and what the API said
  was wrong (the error type and message of its reply, made one short line; a failed
  paid call's line in the run's report carries the same). The API answers 400 both
  for a request it cannot read and for an account without credit, so the status alone
  does not say which.
- The key is never read here. The SDK finds it (`ANTHROPIC_API_KEY`, or an
  `ant auth login` profile); this program does not read, print or store it, and the
  libraries under the SDK are held to warnings whatever `-v` says, because their debug
  lines hold requests.
- It ends: after `--max-minutes` (180 unless told, a day at most), on Ctrl-C, when the
  cap is reached, after five failed steps, or when the plan is done. Whatever ended it,
  what was finished is in the cache, the report is in `<dir>/runs/`, the command
  prints what was spent (read back from that report when the run was stopped from
  outside; a call that was still out then is counted at the most it could have cost),
  and the same command picks up from there without paying for finished work again.
- A terminate signal (what `kill` and most process managers send) is handled like
  Ctrl-C, so a run started in the background also winds up and saves its report.
  Windows has no such signal: a run that is killed there leaves no report, only what
  it had already stored, and the provider's console is the record of what it spent.
  `--max-minutes` and the cap are the stops that work everywhere.
- Exit code 0 means the plan was completed (or there was nothing to do, or it was a
  dry run); 2 means it stopped early; 130 means it was stopped by hand; 143 means it
  was stopped by a terminate signal.

**The check before findings are used** (`check.py`, `ontheclock research check
--projections <file> --season 2027 [--top 150] [--adp adp_ppr] [--teams 12]`). It
calls nothing and writes nothing. It applies the findings in the cache to the
projections, ranks the top of the draft board by the value that results (in a made-up
standard league: QB, 2 RB, 2 WR, TE, a flex, K, DEF, six on the bench, in the scoring
the chosen draft positions are for, with a superflex for Sleeper's two-quarterback
list), and compares that ranking with the market (the checks of "Player value" above).

It does all of that **twice, with and without the findings**, because projections
ranked by value do not match the market to begin with. Measured on Sleeper's 2026
payload as read in December 2026, with no findings at all: rank agreement 0.90 (PPR),
0.91 (half PPR), 0.85 (standard) and 0.91 (two quarterbacks), and 14%, 12%, 26% and 11%
of the top 150 more than 24 spots from their draft position. The design's 15% cap on
such players is used up, or passed, before any research. (That payload was read late
in its season, with draft positions from before it. One read before a season may
agree better; none has been measured.) So the findings are judged on what they
change, and they fail when:

- they move more than 15% of the players more than 24 spots **on our own board**
  (against the projections alone);
- they lower the rank agreement with the market by more than 0.05;
- they **add** more than 10% of the board to the players more than 24 spots from the
  market (the count with the findings less the count without them);
- they treat **a position as a whole** (positions with five or more listed players).
  Research is about players. When much of a position is moved the same way the prompt
  leans, and because ranks within the position stay put the rules above can miss it.
  A position fails when:
  - its players' points change by more than 10% on average;
  - more than a third of its players are raised by more than 10%, or more than a
    third lowered (the average alone lets a prompt raise just under half of a
    position by a quarter; the first version of this rule looked at the median
    player and let that through too);
  - its players are expected to miss more than 2 games on average, or more than a
    third of them more than 2 games each. A whole position can honestly be expected
    to miss a game or two. Every running back at 12 games is the position marked down
    by 29% under another name, and in a PPR ranking it moves nobody;
  - its players are given more than 35% of their points as extra spread on average,
    or more than 75% as upside: half of where one finding counts as near the edge
    (next rule). A pass that gives everyone nearly the largest numbers has no finding
    at the edge and says nothing about any one player;
- more than 10% of the players have a finding **near the edge of what a finding may
  say**: a change to points of half or more either way, three quarters of the points
  as extra spread, one and a half times the points as upside, or four games or fewer
  (points, upside and games after the finding's confidence, as they are applied).
  One such finding can be right (a season-ending injury). A pass full of them is a
  prompt gone wrong, and it can leave the order of the board alone: give every late
  pick the largest upside and spread and no rank moves, so the tests above see
  nothing;
- there are findings and the board has too few players to compare with the market at
  all (findings that cannot be checked are not findings that passed).

**Every limit is on a change, never on which side of a line the board ends up.** The
first version of this check failed findings when the board passed the market check
without them and failed it with them. Tried on the 2026 payload with made-up
findings, that rule was a knife edge. In PPR the projections alone have 21 of 150
players far from the market and the cap is 22, so random findings of about 1% each
(up to three per player) failed 14 times in 20. In standard scoring the projections
alone are already over the cap, the rule did not apply, and every running back raised
by a quarter passed. With the rules above, on the same payload in all four formats:
random findings of about 1% and of about 3% each pass 20 times in 20, of about 6%
pass 17 to 19 times in 20, and of about 10% pass 1 to 6 times in 20; a whole position
(or everyone) moved by a quarter fails every time, and so do thirty random players
moved by a quarter. Fifteen random players moved by a quarter (a tenth of the board
at the largest change a finding can make) pass in 2 cases of 8. The whole-position
rules, on the same payload in all four formats: just under half of the running backs
raised or lowered by a quarter fails, every running back at 12 games fails and at 15
passes, everyone given upside of 1.4 and spread of 0.7 fails; a third of the running
backs raised by a quarter passes, as the limit says. These trials show what the rules
do to made-up findings. They say nothing about whether real findings are right; only
results can. One thing they do show is not settled: made-up findings that give every
player his own modest spread, upside and missed game, at random, fail the agreement
and far-from-market limits more often than not, because random risk numbers reorder
a board as random points do. Whether real findings, which are not random, pass is
for the first full research pass to show.

**Only findings that today's notes and prompts stand behind are checked** (and so
used). A finding is stale when it was judged with an older version of the judge's
prompt, or from notes about the player that have been gathered again since (a run
would judge it again; until it has, the old answer is about old news). The check
leaves stale findings out and says how many. A team's finding (scheme) is judged from
several players' notes at once, and only a run's plan knows which, so for those the
prompt version alone decides.

A board that fails the market check on the projections alone is reported as a note:
the findings did not cause it, and advice built on the projections has the same gap.
A board that fails it only with the findings is a note too, as long as the limits
above hold: the projections were close to the line already.
The printed check lists every player the findings moved far with the findings'
summaries (or says that others were moved past him), and every player far from the
market with how far he was before the findings. Exit code 0 is a pass, 1 a fail. The
thresholds are first guesses until a pilot shows real findings.

A board of fewer than 30 valued players is not judged at all when there are findings
(`MIN_JUDGED_PLAYERS`): the check says the board is too short and fails. On ten
players one man changing places moves every measure (the first paid run's three
honest findings dropped a ten-player board's agreement from 0.96 to 0.89 and failed,
and passed untouched on 30 and on 150), so a verdict there says nothing. Findings
are checked on the board they will be used on.

**What the first paid run showed (2026-12-11, 3 players), and what changed for it.**
The API accepted every request as built, and no call failed or was cut off. The
findings themselves had faults, and the prompts are at version 2 because of them
(so everything cached from version 1 is judged again):

- _One injury was counted more than once._ The injury judge lowered games, and
  another judge lowered points and added spread for the same absence. Each
  judge is now told what its own subject is, what the other judges answer for, and
  that time missed is counted once, as games, by the injury judge alone. Points are
  "in the games he plays".
- _Findings mixed the weeks left with a whole season._ The run was made in December
  with the season under way, and notes about "the rest of the season" became
  findings. Both prompts now say the finding is about the whole 17-game regular
  season named in the request, and `research run` prints a note when the season it is
  asked about is being played (September to mid-January): research is for the weeks
  before a draft.
- _Numbers were worked out, wrongly._ A gathered note carried a pace the model had
  computed itself. Gathering and judging now copy numbers from sources and compute
  none.
- _A pack listed links nothing was taken from._ A pack's sources are now the links
  the notes cite; every link the searches returned is the fallback only when the
  notes cite none. Since a finding's evidence must be links from its pack, this
  narrows what a judge can point to.
- _A summary ended mid-word_ at the length limit. It now ends at a sentence, or at a
  word with "..." (`client.shorten`).
- _Team notes were thin._ Gathering is now told what to look for about the team and
  its scheme. A weak scheme finding is still not sent to the stronger model; only
  usage and injury are (unchanged, by the design).

**What the second paid run showed (the same three players, version 2), and what
changed for it.** The injury was counted once, no summary was cut, the packs' links
were the ones cited and the team notes were fuller. What was left is why the prompts
are at version 3:

- _Judges adjusted a consensus they could not see._ The player drafted first was
  given 6% more points for a strong season. A judge is now shown where the player is
  drafted (overall and at his position, among the players researched) and the points
  projected for him, and is told that this line already expects a top pick to be
  excellent (`ResearchPlayer.drafted`, `position_drafted`, `projected_points`, filled
  by `players_from_rows`). The gatherer is not shown it. The points on that line
  are always PPR points, and it says so, while the drafted place follows the list
  the run was planned on (`--adp`).
- _Numbers lost the words that say what they count._ "11 of 14 targets" became "11
  targets"; 19 touchdowns of every kind were set against 13 rushing ones. The rule is
  now to copy a number with what it counts and to compare two only when the notes say
  they count the same thing over the same span.
- _A judge counted games_ (played and left), wrongly. Judges are told not to.
- _One age was read two ways_ (24: "early prime" for one running back, "where running
  backs begin to fade" for another). The age question now carries ranges per
  position, and a player inside his position's prime gets no adjustment for age.
  The ranges are common knowledge put in round numbers, not something fitted.
- _Notes differed in kind from run to run._ One set had no season totals. The
  gatherer now opens with last season's totals and this season's so far, and keeps
  single games to the last two.

Prompts cannot make a model read correctly; they can only take away reasons to read
wrongly. So every finding about a player is also **checked against its notes**
(`ResearchSettings.review`, on unless turned off):

- After a finding is settled (judged, and given a second opinion if the judge was
  unsure), the cheapest model is shown the finding's summary and the notes, and asked
  one thing: which statements of fact in the summary do the notes not support? It is
  told what counts (a number without what it counts, two numbers compared that count
  different things, a count the judge worked out, a disputed report stated as fact,
  anything not in the notes) and what does not (the judge's opinion and numbers, a
  true statement that is not in the notes is still unsupported). Its reply is a list,
  empty when the summary stands (`parse_review`: at most five objections, each one
  printable line).
- With objections, whoever gave the finding gives it again, once, with the
  objections listed as pointers into the notes and nothing more (`prompts.revise`).
  The second answer replaces the first and is not checked again: a finding gets one
  round, so the cost is bounded and nothing loops.
- The stored finding says what happened: `reviewed`, `objections` (how many) and
  `revised`. If the second try fails, the finding objected to is kept but is _in
  dispute_ (objections above zero, not revised; `StoredFinding.disputed`): its
  numbers may rest on a misread fact, so nothing applies it. The server leaves it
  out of advice and counts it (`research.leftOutAsDisputed`), `research check`
  leaves it out and says how many, and each later run checks it once more and asks
  for the second answer again (one try a run, so nothing loops). If the check itself
  fails, the finding is left unchecked and the next run makes only the check. A
  stored finding that needs only its check is planned as a judge step marked
  `check_only`: the estimate expects no judge call for it, while the ceiling still
  allows one.
- A team's outlook is not checked (it is judged from several players' notes; the
  check would read them all again). The check does not see the finding's numbers:
  it compares words with words.

**What the first checked runs showed (2026-12-11, ten players, the same notes judged
twice), and what changed for it** (judge prompts version 4; the gatherer's were
left alone in that step, so those notes could be judged again):

- _The checker objected to four findings in five_ (87% and 77%), and to every one
  about age. It had been shown the notes and nothing else, and told that anything
  not in the notes is unsupported, so it objected to the age ranges the question
  itself sets and to the consensus line. The checker is now shown everything the
  judge was given besides the notes, under `<given>` (the player's line with the
  consensus and the age, and the whole question), and told that a statement that
  repeats or applies a given fact is supported.
- _An age was nobody's to work out._ Judges were told to take the age "as the notes
  state it" and never to do the sum; the notes mostly give a birth date. On the same
  notes one judge gave a 30-year-old running back 4% fewer points for age and the
  other refused to place him at all. The program now does the sum
  (`research/age.py`): it reads the one birth date the notes state (two different
  dates, or none, leave the age unknown), works out the age on 1 September of the
  season, and puts it on an `Age:` line for the judge, the reviser and the checker.
  A date that would make him an age no player is (his child's, his coach's) is
  passed over first. A teammate's date could still be taken for his when it is the
  only one in the notes, so the Age line says which date it used and the checker is
  told to object when the notes give the player another date or age: the one given
  fact it does check. With no Age line and no age stated in the notes, a judge is
  told to make no adjustment and say the age is unknown. Example: "Born June 7, 1996" and season
  2026 give "Age: 30 when the 2026 season starts".
- _Nobody could tell whether the checker had been right._ The objections went into
  the next prompt and were thrown away, and the first answer was overwritten. A
  stored finding now keeps the checker's words (`objection_notes`, at most ten lines
  of 300 characters) and the finding as first given (`before_revision`).
- _Half the cost of judging went on giving findings again_ (26% to 35% of a run),
  mostly for faults that changed nothing. The checker now sorts what it finds:
  `unsupported` for a statement the finding's numbers or conclusion could rest on,
  `minor` for a fault the finding would stand without (a fact credited to the wrong
  page, a year slightly off). Only the first has the finding given again; minor
  faults are stored and counted (`minor_objections`, and "with minor faults only" in
  the run's summary). If the checker is unsure which, it is told to call it
  unsupported. Which it is remains a model's call that no code can check, so
  `ontheclock research checks --season <year> --dir <folder>` prints, for every
  finding with an objection of either kind, the checker's words, the first summary
  and the one that stands: after a paid run, someone reads the minor ones to see
  whether any should have been serious.
- _Corrected summaries read as lists of what the sources dispute._ The judge is told
  to mention a disagreement only when the finding turns on it, to name a source only
  as the notes name it, and, when giving a finding again, not to mention the checker
  or the objections.

What those runs also measured, with identical notes judged twice: of 70 findings 25
were alike in every number; points differed in 10 (by 4 points of a percent at
most), confidence in 36 (0.05 on average). So a finding of "2% more" is inside the
judges' own noise. The least stable question was age for older running backs, which
the Age line is meant to settle. Not fixed here, because they are the gatherer's:
notes that order sources by date wrongly, a passage from an earlier season used as
current, and three of ten sets of notes with no birth date at all.

**The gatherer's share of those faults (gather prompt version 4).** No real model has
read this version yet. Notes gathered under version 3 are stale once it is in: the
next run gathers them again, which is the dear part of a run (about 14 cents a player
counted).

- _Every fact carries its outlet and its date, with the year_, and the date is the
  page's own. A page with no date is marked "(undated)". The checker and the judges
  had read an undated line as current.
- _A page about an earlier season is background_: last season's totals and his
  history only, with the season named in the same sentence.
- _Where reports disagree, both are given, the earlier first and the later last._ The
  gatherer does not settle it. A number given in two places must be the same in both
  (one set of notes gave two game counts).
- _The birth date has a line of its own_: `BORN: 1999-10-24 (Pro-Football-Reference)`
  opens AGE AND CONTRACT, or `BORN: not found`. `research/age.py` reads that line
  alone when the notes have one, so a teammate's date elsewhere in the notes can no
  longer be taken for his. The gatherer gives no age of its own and does not count
  games played or left.

- _Longer notes, so a higher output limit, and cut notes are marked._ Dated facts
  make notes longer, and the ten gathers already wrote up to 14K of the 16K tokens
  a reply was allowed (thinking counts). The limit is now 24K: that moves what a
  gathering call reserves under the cap by 2 cents and the ceiling of a full pass
  by $6, not the expected cost. A reply that still runs into its limit is kept (the
  searching is paid for) but filed as `cut`: judges and the checker are told after
  the notes that they stop early and that a missing section says nothing about the
  player, and the run's summary counts such players. Before, cut notes passed for
  whole ones for a week, with the birth date line among what they lose.

Not changed: gathering is not stopped short of 100K tokens of input. Four of the ten
calls passed that mark, but the provider's bill (checked against the Console twice)
does not charge a summed search loop at the long-prompt rate, so stopping early would
cost notes and save nothing. The cap still counts those calls at the dear rate.

**What the first run on those prompts showed (2026-12-11, ten players, $2.42 counted,
$2.27 likely), and what changed for it** (gather and judge prompts version 5; no real
model has read version 5 yet):

- _The age fix held._ The checker objected to none of the ten age findings (it had
  objected to all of them), and to 28 of 60 findings in all (47%, from 77% to 87%).
- _Three of ten sets of notes said "BORN: not found"._ The prompt said the date "is
  on his statistics page", and the gatherer passed over a page that had it because
  it was not that kind of page. Any page that states the date now counts, and one
  search for it is asked for before giving up.
- _About one serious entry in four objected to nothing._ The checker walked through
  the summary and listed statements with the verdict "so this is supported", and
  every entry counts as an objection, so findings were given again for nothing. The
  prompt now says to list faults only. Behind it, `client.concedes` drops an entry
  that _ends_ by saying the statement is fine ("which matches the notes", "this is
  judgment, not a fact claim") and names no fault on the way. Four things keep an
  entry: a denial anywhere before the ending ("do not match", "appears nowhere in
  the notes; the role text is supported"); a word that marks a fault or a turn
  earlier in it ("but", "only", "the rest"); the notes set against the summary
  with the concession in a later clause ("says 12, the notes say 8; the yards figure is correct"); and a denial
  inside "the notes support this ...". On that run's 99 stored entries it drops 9,
  all of them true concessions, and keeps every one that names a fault. It errs
  towards keeping: a kept non-objection costs one more answer, a dropped fault
  leaves a mistake standing. What is dropped is not thrown away: the run's summary
  counts it, the finding keeps the words in `conceded_notes`, and `research checks`
  prints each one as "not counted", so a wrong drop can be found by reading.
- _Judges wrote what the consensus "assumes", and the checker rightly found no source
  for it._ The Consensus line is a rank and a number of points. The usage question
  now compares this season's role with last season's as the notes give it, judges
  are told not to state what the consensus assumes about anything, nor to set a
  part-season number against its full-season points, and the checker is told that
  "his rank and points already expect much of him" is judgment, not a statement to
  check.
- _Notes were thinner_ (4.8 searches a player, from 5.7; one missed a contract
  extension, one left the quarterback unnamed, two had no totals for last season).
  The gatherer now has a short list of facts to check before writing, each worth a
  search when missing: last season's totals, this season's so far, the birth date,
  the quarterback and play caller by name, the contract.
- _A player past the age at which his position fades_ (a running back of 30) got no
  cut, and the question did not say whether he should. Decision: none for his age
  alone, because the projection knows how old he is; a change in points needs the
  notes to show the decline arriving or plainly not arriving, and extra spread of
  0.03 to 0.08 is allowed. The age is still the one on 1 September, so a player who
  turns 27 later that month is read as 26 all season: the ranges are coarse on
  purpose and one cutoff keeps two players of one age alike.

Not changed, and known: team findings are not checked against their notes (one used
last season's rush rate as this season's); a finding given again by the strongest
model costs about 3 cents, not the 1.2 the estimate assumes for all of them (the
estimate as a whole still ran 30% over what the run cost); and the projections
payload carries no birth dates, so a data feed for them would mean a second file to
fetch (Sleeper's player list may have them; not checked) and is left until the prompt
fix is measured.

Example: the summary says "drew 11 targets in Week 10" and the notes say "11-of-14
targets". The checker returns that sentence with what the notes say; the judge is
asked again, corrects it to "11 catches on 14 targets", and lowers the points it had
given if they rested on the wrong reading.

It costs about half a cent a player to check (six short calls to the cheapest model)
and, at a guessed half of findings given again, about four cents a player for those.
The share is a guess on the cautious side: the first checker asked for four in five,
mostly wrongly, and a reading of those runs found a real misread in about one
finding in ten. Whether the new checker lands near that is not known until a paid
run uses it; the report counts findings checked, objected to, given again and left
with minor faults.

**Noise is not measured yet.** Between the two runs one player's role finding went
from 3% fewer points to 6% more, with new notes and new prompts at once, so nobody
can say which caused it. `ontheclock research compare --season <year> --dir <a>
--other <b>` (`compare.py`) puts two research folders side by side: findings in
both, how many differ in each number, the mean and the largest difference, and each
difference by player. An effect left out counts as no change (17 games, 0%). To
measure the judges alone, copy a finished run's `packs` folder into an empty folder
and run again with that folder: the notes are reused, only judges are paid for
(about 16 cents a player on the ten-player run, checks and second answers
included), and what `compare` then shows is noise. A prompt change
has to move findings by more than that to be called an improvement.

Both paid runs were made in December for a season being played, which research is
not for: the notes were mostly about the last game and the next one. A fair trial is
a season that has not begun.

Still not verified: what share of findings the checker objects to, and whether its
objections are right; how
often a low-effort judge is cut off at its output limit on a larger board; a team's
call with several players' notes.

The server applies findings to its advice only through this check (see "Serving
advice"). Research between picks is the live news checks below.

### Live news checks between picks (Built, off; never run with real money yet): `research/live.py`, `sessions/news.py`

While the user waits for a turn, a cheap model (Haiku 5.5, web search) looks for news
from the last 7 days on the few players most likely to be the advice when the pick
comes (issue #307): an injury, a depth chart change, a holdout, a suspension, a trade.

- **Who.** Each time the live channel sends advice, `NewsChecks.observe` takes up to
  3 options by `pTop` (on the clock: the advice's order), at least a 5% chance, never a
  team defense and never a player already checked in this draft. It starts the checks
  as background tasks and returns at once: **advice never waits for one**. A check not
  back in 90 s is dropped.
- **What comes back.** One JSON object at the end of the reply (`news`, `severity`,
  `summary`, `evidence`). A flag must cite a page its own searches returned; the summary
  is cut to 300 printable characters. Pages can carry instructions aimed at the model;
  the most they can reach is the text of a badge.
- **What it does.** The channel sends `{"type": "news", "flags": [...]}` and the panel
  shows a "News: Injury" badge on the player, with the summary and its links. **It moves
  no value.** Whether it should can't be measured on past seasons (the models know
  them, and no pre-draft time-stamped news was saved: the projections payloads carry
  injury fields as of the day they were fetched, after the season), so that waits for
  the 2027 preseason test (#239).
- **Money.** Each check reserves its ceiling (100K input, 1.5K output, 2 searches: about
  $0.031 at list prices; about $0.025 expected) under three `Ledger`s before it is sent.
  A searching call's input is summed over its searches (the research pilot measured
  15K-22K per search), and 100K is Haiku's long-prompt price step. Read the first real
  night's `findings.jsonl` costs against these figures. The ledgers:
  per draft ($0.25, and at most 8 checks), per account a day ($0.50: the caller's key,
  so one account can't take the whole day by opening draft after draft), per day ($2)
  and per month ($20), UTC. A
  check whose cost is unknown (timeout, failure without usage, shutdown) is charged its
  whole reservation; one over its limits stops all checks. The day's, the month's and
  each account's day spend (under an HMAC of the caller's key, keyed by the random
  `spend.json.salt` beside it) is written to `spend.json`
  counting checks still out as spent, so a restart or a crash can't reset it; a spend
  file that can't be read or written stops the checks. Every check is logged to
  `findings.jsonl` (outcome, cost, finding). See docs/SECURITY.md, "Live news checks
  between picks".
- **Switch.** Off unless `ONTHECLOCK_LIVE_NEWS=true`, `ONTHECLOCK_LIVE_NEWS_DIR` is
  set and `ANTHROPIC_API_KEY` is in the environment (the SDK reads it; the code only
  checks it is there). It also stays off when the price list is over 45 days old.
  Caps: `ONTHECLOCK_LIVE_NEWS_DRAFT_CAP`, `_ACCOUNT_DAY_CAP`, `_DAY_CAP`, `_MONTH_CAP`. `/healthz` says
  `liveNews: on|off`.
- **Dry run.** `ontheclock research live --projections payload.json --season 2027
--pick 14` prints the players one turn would check, the first prompt, and the costs
  per check, per draft and per day. It calls nothing.

### Pick advice (Built, served by `/advice`): `backend/src/ontheclock/recommend`

Who to take, for one team at its next pick. It joins the three things built above: the
engine (who is on which team, which slots are open, which picks are left), player value
(points, risk, upside, replacement levels) and the availability odds from pick
prediction. Like player value it is arithmetic only: the caller brings the baselines
and findings. The server brings them from the projection source and serves the result
(see "Projection source" and "Serving advice" below).

- **Two levels** (`valuation/replacement.py`). The replacement level is the best player
  nobody would start; the **waiver level** is the best player nobody would roster at
  all, once the league's open bench spots are filled too. Bench spots are split between
  positions the way the lineup uses them (a RB/WR/TE flex is a third of a slot for
  each), with none for kickers and defenses. A starter is measured against the first
  level, a backup against the second.
- **No counting a player before he is drafted.** When nobody in the league has a
  position's starting slot open, its replacement level is the best player left there.
  An open slot would then count him already, so drafting him would add nothing and he
  was passed over for a defense or a backup. So in snake drafts, when there are pick
  predictions and a following pick, each position's replacement level is capped at what
  the position is expected to offer at that pick: each player left, best first, times
  his chance of being there, times the chance that everyone better is gone (a player
  without odds is taken to be there; at the first of two back-to-back picks the chances
  are for the pick after the pair). The waiver level is capped at the capped level.
  Measured on 393 replayed drafts (the tune part of 2025 and 2026), season points rose
  by 1.3 [0.8, 1.8] on simulated seasons and 1.8 [1.1, 2.4] on five past seasons.
  Replays with real weeks showed no clear change: -0.2 [-3.5, +3.1]. The ranges come
  from resampling drafts only, so they leave out season luck.
- **Team strength** (`team.py`). The season points a roster stands for: starters at
  their risk-adjusted points; an open starting slot at the replacement level while the
  team has a pick left to spend on it, and at the waiver level when it has not; a bench
  player at what he adds over the waiver level times the chance he is needed (the chance
  that enough of the starters he covers are out at once) as far as the wire would not
  have covered it, plus his upside, plus his **breakout** (below). A roster has only so many bench spots: players past that
  number will be let go to seat the starters the lineup still needs, so the ones worth
  least count for nothing (a third quarterback taken with the last pick while the
  kicker slot is open adds nothing). The lineup is found exactly for any mix of flex slots,
  and so is the use of the last picks: when the team has fewer picks left than open
  slots, who starts, which slots get the picks and which are left to the waiver wire
  is solved as one assignment (a pick goes where nobody on the team can cover, not
  simply where a pick beats a pickup by most).
- **What a player adds** is the team's strength with him minus without him. The same
  back is worth his full value over replacement to a team with an open RB slot, the
  difference to the starter he displaces to a team that has one, and a backup's share
  to a team that is set. With one pick left, taking a backup leaves the kicker slot to
  the waiver wire, and that cost is in the number.
- **Breakout and the wire.** Seasons land far from their projections. For players who
  played at least eight games in 2024 and 2025, the standard deviation of (points per
  game x 17 - projected) / projected was 0.14 to 0.37 by position (`OUTCOME_SPREAD`;
  per game, so that an injury is not counted as upside). So a bench player is also
  worth the chance that his season ends above a starter he could replace: the
  expected amount by which it does (`expected_over`), times how much of that a team
  can act on (`breakout_capture`, 0.3, a judgement), and only as far as the waiver
  wire would not have had a starter anyway. A slot can be bettered once: the bench
  players, best first, each aim at the weakest slot they can fill that none before
  them aims at, so a second spare quarterback in a one-quarterback lineup has no
  breakout to count.
- **Wire access** (`ReplacementLevels.wire_access`) is that last part: of the players
  outside the starters who can be expected to finish above the replacement level, the
  share that sits on the wire, not on a bench. Each such player counts by his chance
  of finishing above it; a player already on a bench counts as an even chance. It is
  worked out from the board, the same way for every position, and it cuts both the
  breakout and the cover for an absent starter. It comes out at 1 for kickers and
  defenses (nobody benches one, so every surprise is on the wire) and near 0.15 for
  running backs (benches hold nearly everyone who might break out). On the 2024 and
  2025 results the real shares were about 0.3 for quarterbacks, 0.4 for backs, 0.25
  for receivers, 0.5 for tight ends, 0.75 for kickers and 1 for defenses. So a spare
  defense is worth nothing and a deep back is worth his chance, with no rule about
  either position: a league that benched kickers would change the number.
- **Measured and left out** (`ABSENCE`, `LEAD_KEPT`). Two tables measured on 2024 and
  2025 are in the code and not in the live advice, because replays of real drafts
  said they cost points (see "What the replays decided" below). `ABSENCE` is the share
  of a season a starter misses by position (a bye plus the games projected starters
  missed: tight ends a quarter, defenses a bye only). With it, quarterback, receiver
  and tight end backups were worth more and their starters less, and teams ended
  with more of those backups and weaker starters; the live advice keeps one rate for
  every position (`TeamSettings.absence_rate`, 0.15). `LEAD_KEPT` shrinks a kicker's
  projected lead to 0.55 of itself (the slope of actual on projected kicker points,
  fifty kicker-seasons, a wide range). With it the kicker was taken later and was a
  weaker one, about 20 points a season at that slot.
- **Wait or take** (`picks.py`). Each option's score is what he adds now plus what the
  team can expect to add with its following picks if he is taken, up to eight of them
  (`AdviceSettings.ahead`). Turn by turn: every other player's worth on the roster as
  it would then stand, weighted by the chance he is still there and every better one
  is gone; the roster for the turn after adds the player who carries most of that
  expectation. The waits between a team's turns in a snake draft alternate, long and
  short (2 and 20 picks for the second seat of twelve), so the predictions give three
  chances per player: still there at the next pick, at the following one and at the
  one after (`pNext`, `pFollowing`, `pAfter`). A player's chance of lasting k turns
  is his chance of lasting the first wait and the second, taken in turn
  (`Candidate.lasts`); with only one wait known, that one k times over. At either end
  of the order the short wait is no wait: two picks back to back are one turn, and
  the first of them is advised by who would be gone at the pick after the pair
  (`recommend/live.py`; the option's `stays` then says that). Before this, everyone
  "lasted" to the following pick there, so the look ahead took every player to last
  forever, the scores tied and the tie rules picked: a kicker in round 6 in a
  simulated 14-team draft. A point from a later turn counts for 0.95 of a point
  today (`LATER_WEIGHT`, a judgement: the later turns rest on rougher odds), the
  same for every later turn. (Until 12-12 it was 0.95 per turn waited, and a defense
  who was sure to last five turns lost a quarter of his worth by waiting, which
  pulled him rounds forward.)
  **How the later turns are played.** Taking the best player still there at every
  later turn is not what a team would do: with a backup quarterback worth 25 and five
  more like him sure to last, it would not let the one good kicker (worth 19, gone a
  turn later) go for him. Played that way, "the receiver now, the kicker next turn"
  lost the kicker and scored 13 points below "the kicker now" in a simulated 23-round
  draft, and the kicker went a turn (at the corners, a round or two) sooner than he
  had to. So the later turns are played two ways (`URGENT_TURNS`): best first
  throughout, or with the first of them given to the player the team can least
  afford to pass on, which is a player's worth less what his position can be
  expected to offer at the turn after (`_urgency`). Each is something the team could
  do, and the higher total counts. (Urgency at every later turn does worse than best
  first: it spends a turn on a player worth a point who will be gone, and every
  20-point receiver after him comes a turn later.)
  Who a turn played by urgency ends up taking is open: a back for the open starting
  spot who is there one time in three, else the kicker, or nobody it wants. The turns
  after it are played out for each such case and counted by its chance (`_cases`:
  one per position taken, at most `MAX_CASES`, and one for finding nobody there; a
  case with less than `MIN_CASE` of the chance is counted as the others). In a case,
  everyone the team would have taken before that player was not there, and another
  player of his position is there later only as far as he was not the one taken
  instead. The first version followed the likeliest case alone, and that counted
  the open starting spot twice: at 38% at the urgent turn, then again in full at the
  next one. In a replay of a real 12-team mock that put a defense that was 97% to
  last on top in round 7, two points above the back the team needed. Against an
  exact solver on small made-up drafts (six players, three later turns, 150 drafts a
  seed) the look ahead's first choice is off by more than half a point in 0 to 2
  drafts, where the old play-out was in 8 to 9. A turn played best first
  follows one roster: there the choice is among players for the same spot, and a
  player the team may have taken is only there later as far as it did not (before,
  a defense that was the fallback of one turn was counted again in full at the
  next). A team's strength with a given set of players is worked out once per advice
  (`_Strengths`). In the replay of that mock the advice for a whole draft took 1.9
  times as long as before (two urgent turns with their cases: 3.4 times, with the
  same picks on top but for near ties). Played
  out this far, players who are sure to last wait however many
  of them there are: a defense and a kicker that add more today than a backup back
  rank below him as long as both will be there later and he will not. (One pick deep,
  the kicker filled the next pick and the defense went first.) Position limits
  rule players out, now and in the look ahead. They are the limits the pick prediction
  held teams to, and like there a limit any team has gone past is dropped for everyone.
- **The better of two first.** Of two players of one position, taking the one who
  adds less today first cannot come out ahead when he is also at least as likely to
  last: the same two can be had in the other order, with the better one safe and the
  second one likelier. The look ahead is an approximation that can say otherwise (the
  later turns played best first follow the likeliest roster only), so an option that scores above such
  a better player is given that player's score, and of equal scores the one who adds
  more today goes first.
- **Near ties** (`TOO_CLOSE`, one season point). In the last rounds everything left
  adds a fraction of a point, and by score alone whoever is 0.2 ahead is taken: with
  one quarterback starting, often a third quarterback (both ahead of him out in the
  same week) before a sixth back. On the 2025 board that was eleven seats of twelve
  in a 12-team, 15-round league, and a fourth quarterback in three of twelve with a
  nine-man bench. Two changes to the value itself did not separate those picks (a bar
  that rises with every bench player aiming at a slot; the wider spread measured on
  backups alone): by the model they are a wash. So scores less than a point apart
  are not told apart. Of bench options that close, the one whose position's bench
  would be **least crowded** goes first, then the one who adds more today. A first
  backup at a position is never crowded. A further one is as crowded as the bench
  players the team would then have at the position, per starter it has in the
  position's own slots (a flex is covered by any position's spare), as far as the
  wire would not replace one (`1 - wire access`): with one quarterback slot a third
  quarterback is 2 for 1 and comes after a fourth spare back (4 for 2), and a spare
  kicker comes after everyone. Of starters that close, the one who adds more today
  goes first. Starters and bench options are settled apart, so within the margin a
  bench option may come out ahead of a starter who scores a fraction more (and the
  other way round); except when the team has no more picks than open starting slots:
  then the starter goes first, so that no slot is left to the waiver wire for a
  fraction of a point. The scores shown stay as they are. This is a tie-break, not a
  rule about positions: one formula for every position, no count is capped, and no
  option moves past one that scores a point or more above it (a third quarterback
  still comes where he is worth more than that: every seat of a 12-team league with a
  nine-man bench).
- **What the replays decided.** 247 real late-August 2025 drafts, the advice in one
  seat without pick odds, the season scored three ways: weekly best ball; each
  week's lineup set from the preseason projections, no hindsight; and the same with
  an empty slot filled by the best undrafted player who played ("wire"). Against the
  advice before this work:
  - with `ABSENCE` and `LEAD_KEPT` in, the new value model was behind: -4, -17 and
    -24 points a team [-38, -11];
  - with both out it is level or ahead: +11 [-2, +23], +11 [0, +22] and -1 [-9, +7];
    with every new setting off it is the old advice again (+1, +1, +1), so nothing
    outside the settings moves points;
  - the first two tie-breaks (whoever more lineup slots can take; the least crowded
    bench with a first backup counted like any other) lost 34 and 21 points as best
    ball, the second also 11 with projected lineups: they passed over backup
    quarterbacks, and
    one team in nine ended with a single one. The rule above is level with score
    alone where teams have a wire (+0.6 [-2.9, +4.5]; +2 with projected lineups, -8
    [-17, +1] as best ball, which pays a third quarterback's best weeks without
    anyone starting him) and leaves 1% of teams with one quarterback.
    The settings were chosen on those 247 drafts and then run once on 589 others (1,178
    seats). There the live advice is ahead of the advice before this work by 16 points
    a team [10, 23] as best ball, 18 [13, 24] with projected lineups and 3 [-1, +7]
    with a wire; ahead of the real managers in the same seats by 70, 59 and 32 [20, 44]
    (better in 56% of seats with a wire); and holds as many kickers and defenses as
    they do (0.36 and 0.42 a team, many leagues having neither slot).
    These replays rank by what a player adds today, so they say nothing about the look
    ahead; a replay with pick odds needs a pick model that has not seen 2025.
- **Live** (`live.py`). The live advice uses `LIVE_TEAM` and `LIVE_ADVICE` (the
  later-turn weight and the near-tie margin); the plain defaults
  of `TeamSettings` and `AdviceSettings` leave them out. `advise_draft(engine, manager, baselines, findings, report)`
  builds all of it from a followed draft and an availability report. Before the team's
  turn it also gives each option's chance of being the best one left when the turn
  comes.

Limits of this first version, on purpose:

- The look ahead knows the odds for one turn only and compounds them for later ones.
  Turns alternate between short and long waits in a snake draft, so this is rough.
  It follows one likely line of picks, not every line.
- "Every better option is gone" multiplies single-player chances as if they were
  independent. They are not quite (one back going early makes the next one last
  longer). The simulation could give the exact figure; it does not return it yet.
- Without pick predictions (dynasty and the other formats prediction refuses) options
  are ranked by what they add today, and the advice says so. Auctions have advice of
  their own (below).
- A teammate with no projection is counted at his position's replacement level and
  named in the result.
- One advice takes about 0.3 s with the default settings on a full board (565
  players, eight turns ahead), and no more with the look ahead turned all the way up:
  the turns are cut so that options x players x turns stays within
  `MAX_LOOK_AHEAD_WORK`. Whatever serves it must run it off the event loop, as the
  prediction service does.
- The bench split, the bench's upside factor, the share of a breakout a team can act
  on and the number of turns looked ahead are first guesses, to be tuned with the
  backtest; so are the later-turn weight and the near-tie margin. Not modelled: the
  wire's weekly choice of matchup, which makes a streamed defense or quarterback better
  than its season line (there is no weekly data here), and outcomes that are not
  bell-shaped (a deep back's season is more often far above his projection than a
  normal curve says).
- Whole drafts are played out in the tests (`test_recommend_whole_draft.py`, with
  the live settings and a narrower look ahead for speed): from every seat of 8 x 13
  and 12 x 15 leagues and three seats each of 10 x 14, 10 x 16 and 12 x 18, the
  roster ends with one kicker and one defense, neither before round 9, at most two
  quarterbacks and two tight ends, and a full lineup. The sanity checker
  (`ontheclock sanity run`) plays many more league shapes.

**What each option carries for showing why** (for the panel): `nflTeam` (from the
projections, the freshest source of a player's team) and `findings`, at most three of
the research findings behind its numbers: those that change anything and say why,
ranked by how much they move him (the change to points, plus the share of the season
expected missed, plus swing and upside). Each has its criterion, its summary (plain
text, up to 600 characters, shown as text), its confidence, its own share of the
change to points, its games estimate and up to three source links. Only `http` and
`https` addresses with a host and no spaces are passed on; the client checks them
again before it makes a link.

**Auction advice** (`recommend/auction.py`, through `advise_draft`, which hands an
auction over to it): for the team asked about, every player still unsold with his
worth to the team, his likely price and the most to bid, the most any other team can
bid, and up to five players to nominate.

- _Prices_ come from draft position, not points: what rooms pay follows the ADP list
  for the league's format, the same list a Sleeper room shows and the pick predictions
  read for a team on autopick (`LIST_FIELDS`, read by `sessions/advice.auction_list`).
  A player's share of the spare money (budgets left, less $1
  for every open spot, of the teams with a spot open: a full team's leftover can buy
  nothing) falls off as `exp(-adp / (decay x teams x roster spots))`, over
  the players still unsold, with a decay of 0.215, or 0.24 where two quarterbacks can
  start (`price_decay`). The price to beat is what the other teams would pay: their
  spare money per open spot, spread that way, and never more than the most any of them
  can bid. The one-QB decay was fitted to two published 12-team expert auctions (CBS,
  2024 half PPR and 2025 PPR, 348 players sold, against Sleeper's ADP): within about
  $2 a player on a $100 budget, defenses at $1 to $2. The fit is a test
  (`tests/fixtures/auction/cbs_salary_cap.json`). Real Sleeper redraft auctions from the
  big crawl (2,724 finished rooms of at most 18 roster spots, 2024 to 2026, priced sale
  by sale against the corpus ADP tables; rooms with odd budgets, a team over its
  budget or under 85% of the money spent left out) agree for one-QB leagues: fitted to
  2024 and 2025 the decay is 0.215, within $5.81 of $200 a sale on 2026's rooms. Those
  rooms have drifted toward their first players (0.22, 0.205 and 0.20 fitted per
  season), but 2026's own best did only $0.22 better there. Superflex rooms spread
  their money flatter: 0.24 fitted to 2024 and 2025 (0.23 to 0.24 per season), within
  $5.88 a sale on 2026's rooms against $6.04 at 0.26 (fitted to 207 rooms before) and
  $6.17 with the one-QB decay. These rooms are a test too, as anonymous price curves
  (`tests/fixtures/auction/sleeper_rooms.json`). Deeper rosters (about a quarter of
  the rooms) look like dynasty startups and were left out.
  On Sleeper's 2026 PPR list a 12-team $200 room comes out at $57 for the first
  player, $44 for the 12th, $24 for the 36th and $6 for the 96th; Sleeper rooms take
  the first defenses and kickers around pick 90, so they come out at $5 to $7.
- _The room's heat_ (`room_heat`, `roomHeat` in the sheet) scales every price over $1
  by how far over or under these prices the room has paid so far. It replays the sales
  in order, prices each one as above from the money every team had then, and compares
  the money paid over $1 with the money the prices said. One team's budget is added to
  both, so a few sales move it little, and the ratio is raised to the power 1.3.
  A room keeps to its habits. Rooms that had paid over the prices went on paying over
  them, and rooms that had paid under went on paying under. In real Sleeper redraft
  auctions this mattered more than the stage of the draft, or than how many teams with
  money still needed the position. Fitted on 2024 and 2025 and tested on 2026's rooms,
  it cut the price error per sale from $5.81 to $4.77 of $200 in one-QB rooms, and from
  $5.88 to $5.32 in superflex rooms. For one-QB players priced at $30 or more it fell
  from $10.48 to $8.39. 495 of 577 one-QB and 409 of 507 superflex auctions came out
  closer. Most rooms run warm: in 2026 the median sale came at a heat of 1.15, a
  quarter of the sales at 1.3 or more, and 4% at 0.9 or less.
  The panel says so when the heat is 10% or more away from 1. The players to put up
  are still chosen at the usual prices. In simulated auctions the room runs at a heat
  of about 1.4, most likely because each sale goes at the second-highest of several
  noisy bids.
  There, choosing nominees at the heated prices left the advice seat with spare
  kickers and tight ends that nobody bid on: 2 absurd rosters and 20 second defenses
  in 144 made-up-board auctions, against none and 13 at the usual prices.
- _Worth, and the most to bid_ (`recommend/auction_plan.py`): the most money at which
  owning the player still leads to as good a final roster as passing on him. That is the
  usual answer for sequential auctions under a budget (Boutilier et al., 1999;
  Greenwald and Boyan, 2004).
  - The plan finds, for every whole amount of spare money, the best final roster the
    team can still buy. A player is planned to cost the room's likely price times one
    plus the headroom measured for his price band (`HEADROOM`, the one the fair replay
    uses). Starters count points over the waiver level. A bench player counts his
    points over it times the chance he is needed, plus his chance to break out.
  - Each position's table is `[starters][bench][money]`, exact, players best first; the
    tables are folded together over spots and flex places used, quarterbacks last
    because a superflex place is worth less to anyone else. A test checks the tables
    against trying every roster.
  - The bench of a position holds a set number of backups (QB 1, or 2 in superflex; RB and
    WR 4; TE 1; none for K and DEF). That is a limit of the plan, not a cap: a player who
    would start ahead of one already held still gets a bid, and past that room a backup
    is worth 0.
  - A bid is $1 plus the most `x` for which the plan with him, one spot and `x` less
    money, is at least as good as without him; $0 if owning him for $1 does not beat
    passing. Money the plan cannot use has no value, so it goes into the bids.
  - Prices are uncertain: the bid is averaged over 8 price draws (4 mirrored pairs,
    log-normal, as widely spread as one player's price between rooms, by price band),
    seeded from the player and the spots left, so a board always gets the same bids.
  - The best 45 unsold players of each position are planned (anyone past them is worth
    no bid), the money is counted in at most 120 steps, and a first sheet for a 12- or
    14-team superflex $200 room takes about 0.6 s on one core. Past 3 s of planning the
    price draws finished so far are averaged.
  - The server runs the plan in a process of its own (`recommend/plan_process.py`,
    started at the first auction sheet, about 85 MB). The plan is many small array
    operations, each giving up the interpreter lock: in threads, two sheets at once ran
    past the time limit, and one beside a busy thread took 38 s.
- _Where the plan does not reach_ (a flex that takes only some of RB, WR and TE, a
  defensive-player slot, more than 30 spots to fill, or not one pair of draws in 3 s),
  worth is the
  player's gain to the team's strength (the same `TeamModel` as the snake advice) at
  the team's price of a point: what the room's prices pay, per point above replacement,
  for the players its open starting slots will take, scaled to this team's spare money
  per open spot. There the price of a point is never less than the one at which the
  spare money would buy the best players for the open spots twice over
  (`SPEND_DOWN`, `spend_down_rate`).
- _The last spots_: once a team has no more spots than open starting slots, only a
  player who fills one is worth anything, and each at least $1 (the slot has to be
  bought). Without it the simulated auctions ended teams with no kicker: the bench
  players bought with the last spots each looked worth a dollar.
- _Position limits_: where a Sleeper room holds teams to them and the team is at one,
  players of that position are worth nothing to it and are not put up (`room_left`, as
  in snake drafts).
- _The most to bid_ is the worth, no more than the team can bid. In an auction the
  winner pays about the second-highest bid, so bidding up to the worth costs nothing
  when nobody values the player as much.
- _Nominate_: players priced at $3 or more whose price is above their worth to the
  team, the biggest gap first: put up, they take money from the others. The one who
  puts a player up opens the bidding and keeps him at $1 if nobody bids more, in a
  roster spot that the best player the room leaves at $1 could fill instead. So only a
  player who adds at least as much to the team as that one is put up.
  - Before (12-12), any player worth $1 to the team could be put up. Late in an
    auction that was often a quarterback the team had no use for: nobody bid, and
    about 1% of one-QB teams on the 2026 board ended with four quarterbacks (absurd).
    Over 640 paired simulated auctions (one-QB and superflex, 2025 and 2026 boards)
    absurd teams went from 7 to 1 and the team's own strength came out a little
    higher in all four sets. On real weeks (waiver lineups) the change scored +27 and
    −25 in one-QB leagues (2025, 2026) and +32 and −4 in superflex ones, each season
    decided by a few players (Nix and Hubbard in 2026): no measured gain or loss.
  - Tried first and dropped: putting up only players worth $2 or more. It kept one
    absurd team in 160 and gave up more points on 2026's real weeks (−16).
- No odds: an auction has no order of picks, and the pick model does not predict
  auctions. The panel picks the team by its board column: both adapters give an
  auction's teams columns (Sleeper's nomination order; ESPN's, or by team id), which
  carry no pick order.
- Tried and not kept (12-12): a greedy plan over the team's whole budget, unlike the
  exact one above (no headroom, and priced at the old price of a point). Each player was
  valued against the best plan for the open spots at the room's prices (bought one
  at a time, the most added for the money first) instead of against the roster as it
  is.
  - Over the whole auction it spread the money over mid-priced players and lost the
    stars. In four test auctions, teams ended with $11 to $23 unspent and starting
    lineups about 58 projected points weaker.
  - Kept to the last, cheap spots (spare money of $2 or less per open spot), it built
    lineups about 6 projected points stronger. On real weeks it came out ahead on 2025
    (+35 with waiver lineups) and behind on 2026 (−60), because a few players decided
    most of the gap (in 2026 it passed on Hubbard in 16 of 40 auctions). That is no
    clear gain, so it was dropped.
- Not yet: a real auction in either draft room (Sleeper's prices are read from
  `metadata.amount`; ESPN's live lines carry none that we know of).

The availability report likewise carries `upcomingPicks`: every other team's pick
before the manager's next turn, with the three players each took most often in the
same simulation that gives the odds (so a later pick's chances already count what the
picks before it may take). Players in the report carry the ADP table's `nflTeam`,
which is only as fresh as the drafts the table was built from; the panel prefers the
advice's team when it has one.

### Projection source (Built for Sleeper): `adapters/sleeper/projections.py`

Player value and pick advice start from a **baseline**: a player's projected season
points in the league's own scoring. The first source is Sleeper's own season
projections, the numbers its apps show (supplied to Sleeper by a stats company; the
payload names it).

- **Where it comes from.** `GET https://api.sleeper.com/projections/nfl/<season>` with
  `season_type=regular` and one `position[]=` per position. One call returns a row for
  every player (about 3,300 rows, 3 MB), of which about 650 carry a projection. This
  endpoint is **not part of Sleeper's published API**. It answered without a login when
  it was tried in December 2026, but it can change or disappear without notice, so
  everything read from it is validated in one module, the rest of the code only sees
  `Baseline`, and another source can be put in its place. The host is also a second one
  for the server's network rules (`api.sleeper.com`, next to `api.sleeper.app`).
- **A second source, for Sleeper lineups only.** The Lineup tab and the kickoff alert of a
  Sleeper league average Sleeper's number with ESPN's for the week
  (`adapters/espn/projections.py`, `waivers/sleeper_average.py`; docs/LINEUP.md). The server
  reads ESPN's public projections itself, one shared read for all leagues, from
  `lm-api-reads.fantasy.espn.com`, with a timeout and a fallback to Sleeper's number.
- **Scoring a league's own settings.** A row's `stats` use the same keys as a league's
  `scoring_settings`. League points start from Sleeper's own standard-scoring total and
  add, per stat, what the league pays differently:
  `pts_std + sum((league - standard) x stat)`. In a projections payload that equals
  scoring the stats outright; starting from Sleeper's total keeps it right for rows
  whose total is more than their stats show (a real season's defense).
- **The standard table is checked, not assumed.** `standard_check` scores each row's
  stats with the table and compares with the total Sleeper gives. On real payloads
  fetched once from a home computer (never committed: the numbers are not ours to
  publish) it matched 643 of 645 projected players for the 2026 season, defenses
  included, and 613 of 616 players' actual 2025 results at QB, RB, WR, TE and K. Half
  and full PPR from this code equalled Sleeper's own `pts_half_ppr` and `pts_ppr` on
  every row. The command prints the check every time, so a change on Sleeper's side
  shows.
- **What the projections get wrong.** In every payload from 2020 to 2026, first downs
  are yards / 10 (over twice the real number) and catches are split by length in fixed
  shares (a tenth of everyone's go 40 yards or more). `scorable_stats` replaces both
  with 2020 to 2024's real rates by position before a league is paid for them (on the
  top 150 players of those seasons, first downs went from 61 off per player to 11). It
  also derives Sleeper's by-position first-down bonus and drops a placeholder "1" under
  yards allowed on every defense. Rules with no projected stat are listed under the
  advice in the app.
- **What the projections leave out.** Kickers are projected for field goals of 40
  yards and more only, so their totals run 30 to 45 points under a real season's.
  Defenses are projected for sacks, interceptions, fumble recoveries and blocked kicks:
  no points allowed, no touchdowns. Both shortfalls are about the same across the
  position, so value over replacement within it is little affected, but raw kicker and
  defense points must not be compared with other positions' or with past seasons.
- **What it cannot score is named.** Season projections have no per-game counts, so a
  league bonus for a 100-yard game, points per sack taken, or a points-allowed scale
  moves nobody's points; the board lists those rules (`rules_not_applied`). It also
  lists standard stats the league's table does not mention at all
  (`standard_stats_unpaid`), which are counted as paying nothing. A league that pays
  long field goals by the split keys (`fgm_50_59`, `fgm_60p`) is paid at the 50-to-59
  rate for the projected `fgm_50p`. Rules for individual defensive players (`idp_*`)
  are never applied.
- **A draft with no league** (a mock) has only a scoring label; it gets standard scoring
  with the label's points per reception.
- `ontheclock sleeper projections <season> [--league <id> | --scoring std|half|ppr]`
  prints the board; `--save` keeps Sleeper's raw payload and `--from-file` reads one.

- **Dated copies for fair backtests** (`adapters/sleeper/snapshots.py`). Sleeper
  rewrites season projections during the season, so `ontheclock sleeper snapshot`
  keeps a gzipped copy of the payload (projections and ADP) once a day from 1 July to
  15 September, with a manifest, run by a Windows task on Caleb's PC. See
  docs/SNAPSHOTS.md.

Not built yet: a second source for when Sleeper has no projection (points implied by
draft position, from past seasons' results by positional finish); ESPN's projections
for ESPN leagues.

### Serving advice (Built, off by default): `sessions/advice.py`, `GET .../advice`

`GET /api/v1/sleeper/drafts/<id>/advice?slot=N` answers for one team of a followed
draft. It is the same shape of service as the predictions:

- **Off unless asked for.** `ONTHECLOCK_ADVICE_PROJECTIONS=sleeper` turns it on. The
  projection endpoint is outside Sleeper's published API, so a server never calls it
  on its own. The owner chose it as the baseline in December 2026 (research findings
  adjust it), and the deployed server turns it on.
- **Projections are read rarely** (`ProjectionStore`): once per season, kept for six
  hours, one read at a time however many requests wait for it. A failed refresh keeps
  the payload already held and is not retried for a minute; with nothing held the
  request is told to come back in a minute. Each league's scoring of a payload is
  worked out once and kept (a small table, safe to use from worker threads). The
  payload (3 MB, thousands of rows) is parsed and checked on a thread, not on the
  event loop.
- **The caller does not choose what is read.** The season comes from the draft, and
  any draft can be asked about. So advice is given for the season being played and the
  next one only (worked out from the date; January and February belong to the season
  before), and a draft of another season is refused with 409 before anything is read.
  The store holds two seasons and has a floor of its own: a read that would push a
  held season out happens at most once a minute.
- **Odds are optional.** The service asks the prediction service for the team's
  report (so one simulation serves `/availability` and `/advice`). A draft that
  can't be predicted, or a server without models, still gets advice, ranked by what
  each player adds today, and the answer says why there are no odds. Only "not ready
  yet" is passed on as _ask again_.
- **Off the event loop, bounded.** A calculation is 20 to 100 ms on a worker thread
  with its own copy of the engine. One per draft and team at a time; the last result
  is kept until the draft, the report or the projections change; at most
  `workers + 8` are running or waiting, 4 per client address; a request waits at most
  10 seconds and a calculation under way finishes for the retry.
- **Research is optional, and checked every time it is read** (`sessions/findings.py`,
  `FindingsSource`). With `ONTHECLOCK_RESEARCH_DIR` set to the folder a research run
  filled, the findings in it are applied to the projections: a player's points, games,
  risk and upside then come from "Player value" above instead of the projection alone.
  The server only reads that folder. It never runs research and never calls a model.
  - The gate is the check of a researched board (the section before this one), run by
    the server itself with the projections it is about to use, on the top 150 players
    by draft position in a standard 12-team league, once for each list of draft
    positions the payload has (PPR, half PPR, standard, two quarterbacks). The same
    findings are applied to leagues of any scoring, so they must pass in all of them:
    every running back at 12 games moves nobody in a PPR ranking and is plain in a
    standard one. A list with fewer than 30 players on it (the two-quarterback list
    months before a season, say) cannot judge findings and is passed over with the
    players only it names, so one thin list does not switch research off for every
    league; with no list long enough, no research is used. Findings that fail are not
    used at all: advice goes on from the projections alone and the answer says why.
    Nobody has to remember to run `research check`, and a research pass that went
    wrong cannot reach a draft. Example: a pass in which a prompt mistake gave thirty
    late-round players the largest possible upside would otherwise put all thirty at
    the top of every team's list; here it fails the "near the edge" rule and every
    answer carries `"used": false` with that reason.
  - Only what was checked is used: findings about players outside those top 150s,
    stale findings, findings dated more than `ONTHECLOCK_RESEARCH_MAX_AGE_DAYS` (21)
    ago and findings dated after tomorrow (they would never grow old) are left out. An injury note from June is wrong by August, and a run that was not
    repeated must not keep steering advice.
  - The check is of the research pass, not of one league: it uses one standard league
    whatever the draft's own scoring is. A league with unusual scoring gets the same
    findings on its own baseline.
  - The folder is read once per season and projections payload, and again after ten
    minutes, on a worker thread; everyone asking at once waits for one read. A read
    that finds the same findings keeps the advice already worked out; new findings
    mean new advice at the next request. A folder that cannot be read means advice
    without findings until the next read (tried again after a minute), never an error
    for the person asking.
  - Nobody waits long for the folder: 3 seconds at most, counted from when the read
    began, so a slow read costs the requests after the first nothing. A request that
    gives up gets the findings read before (for the same projections, for an hour at
    most) or none, with the reason "the research is still being read"; the read goes
    on and its result is used from the next request. A read that never returns (a
    volume that hangs) holds one worker thread, and at most two reads run at once.
  - Every answer has `research`: whether findings are used, how many about how many
    players, the newest one's date, how many were left out as old, misdated or stale,
    and the reason when none are used (for a failed check: the format, the first
    failure, and how many more there are). It is `null` on a server with no research folder.
- The live channel pushes the same body to clients that ask for it in their hello (see
  "The live channel").

### Whole-draft planner (Built): `recommend/planner.py`, `sessions/planning.py`

The advice weighs this pick and the turns after it with one formula and the chances each
player lasts. The planner instead plays out the rest of the draft. On 600 real Sleeper
boards no earlier test had used, scored on seasons made of real 2012 to 2024 results, the
team it drafted scored 3.1 points a season more [0.8, 5.4] than the live advice's (of
about 2,230; issue #682). No ESPN draft was replayed. That range resamples drafts; with
the result years resampled along with them it is [-0.7, 6.9], so season luck alone could
account for it. The gain is only there on a pick whose plan arrives: a plan that misses
the time limit adds nothing.

1. The other teams are simulated to the end of the draft, 100 runs, our seat taking
   nobody (`LivePredictor.room_to_the_end`, with the beliefs the served odds use: past
   drafts, who is picking, the room's list; no calibration).
2. For each option (the best 3 at each position) and run, we take him and play our later
   picks: the best gain in weekly lineup points over drawn weeks, less what the position
   will still offer a turn later. When we take a player, the team that would have had him
   takes the next at his position.
3. Each finished roster is scored by its best lineup over drawn season-weeks, free
   agents included. Every option is played on 40 runs, the best ones on all 100.
4. Options within 3 points of the best go to the least crowded bench.

The formulas and numbers are the tested ones (`tests/fixtures/planner/boards.npz` holds 24
boards with the tested code's answers). Change them only with a new test. The adjusted
points, position limits and replacement and waiver levels are the advice's.

**Serving.** Today's advice goes out as before. When it is for the pick on the clock, a
plan for that exact board is started on the planner's one thread (one plan per draft and
team, one running and four waiting at most, and none while the container uses more than
85% of its memory). While a plan runs or waits, pick odds and advice for teams more than
one pick from their turn wait for it (`sessions/urgency.py`), so it gets the processor. A
busy server also takes turns between accounts: among requests equally near, the account
with the fewest running goes first; each account has one plan running or waiting (its next
draft is told to ask again when that ends); and one who has waited 6 s or more gets every
fifth place, or, while a plan is wanted, a free one at most every 5 s. Once it is in, the draft's watchers are
woken and the advice they ask for is today's with the options in the planner's order: its
options first, by its score, then the rest in today's order, `score` and `behindBest`
agreeing with that order and `orderedBy` saying `planner`. Nothing else changes, and
nothing waits for a plan. A client that only polls `/advice` with `since` sees today's.

**Fallback.** Today's advice stands, and the log says why, when the plan is not in within
`ONTHECLOCK_PLANNER_SECONDS` (12; 0 turns the planner off), fails, numba is missing, the
draft has no pick odds, or it is not a snake redraft (auction, linear, keeper, dynasty,
guillotine and best ball were not tested). A plan stops itself at its next check when it
is late or the board has moved on.

**numba** compiles the inner loops. The image build compiles them into
`NUMBA_CACHE_DIR` for a generic processor, and the server loads them at start on the
planner's thread ("whole-draft planner ready ... compiled code from the cache" in the
log), so no draft waits for the compiler. The pick odds' inner loop
(`prediction/_pickloop.py`, chosen in `prediction/pickkernel.py`) is loaded in the same
warm-up, so numba is imported only where the planner runs; a server without it
(`ONTHECLOCK_PLANNER_SECONDS=0`) runs the same sums in numpy (1.8 times slower than
compiled, still faster than before), with the same reports.

### Draft report (Built): `backend/src/ontheclock/report`, `sessions/report.py`

When a draft ends, the panel and phone page open a **Report** tab: every team's grade,
power rank, projected points, weekly win rate, playoff and title odds, its lineup slot
by slot against the league, and the market's view of its picks. It is graded against
the league, not against our own advice, and the tab says so.

- **Season simulation** (`report/simulate.py`): `play_seasons` plays each finished
  roster through 2,000 seasons. Each player gets a season-long multiplier
  (`1 + OUTCOME_SPREAD[position] * z`, the spread advice already uses), a block of
  missed games drawn from `MISSED` (games missed by 344 drafted player-seasons in
  2024-25, mean 2.4), a bye week shared by NFL team (weeks 5-14) and gamma weekly
  noise (`WEEKLY_CV` per position). Each week the best lineup is set by expected
  rate (fixed slots, then flex slots narrowest first); an empty slot gets the
  waiver rate (`wire_rates`: the median of the best undrafted players at the
  position, one per team). Weekly win rate is all-play; playoffs and titles come from
  200 random round-robin schedules per season and the platforms' fixed bracket
  (`backtest/season.py`: 1 plays the last seed, the top seeds rest while the field is
  short of a power of two; a tied game goes to the higher seed). A 16-team league
  takes under a second.
- **The league's own season** (`DraftContext.season_settings`, a `SeasonSettings`):
  regular weeks, playoff teams (2 to 16), weeks per playoff round, re-seeding and a
  game against the league median each week, read by the adapters. Sleeper: league
  `settings.playoff_week_start` minus `start_week`, `playoff_teams`,
  `playoff_round_type` (1 a two-week final, 2 two weeks every round, as the community
  documents it), `playoff_seed_type` 1 (re-seed), `league_average_match` 1 (median).
  ESPN: `scheduleSettings.matchupPeriodCount`, `playoffTeamCount`,
  `playoffMatchupPeriodLength` (or `...ByRound` when variable), `playoffReseed`, and
  `scoringSettings.scoringEnhancementType` `WIN_BONUS_TOP_HALF` (median); a league
  with regular matchups longer than a week is left to the common format. Anything no
  season can be (no regular week, past NFL week 18) is logged and left out. Without
  settings (mock drafts, a platform that doesn't say) the report assumes the common
  format (6 playoff teams with 10+ teams, else 4; 14 regular weeks; under 5 teams no
  playoffs) and the tab says which it used (`DraftReport.league_settings`). A league
  whose settings are the common ones gets exactly the same odds as before: at least
  17 weeks are always simulated and the random draws are unchanged. Not modelled:
  consolation brackets. Season fields that make no sense read as "not said" and never
  stop a draft from being read (Sleeper's are `LenientInt`).
- **Divisions** (`Manager.division`): both platforms give each division's winner one
  of the top seeds, ahead of every wild card, the winners in record order (Sleeper
  and ESPN help pages). Sleeper: league `settings.divisions` (2 or more) and each
  roster's `settings.division` (from 1); ESPN: each team's `divisionId` (the
  extension forwards it; a league without divisions puts every team in 0). A team
  only counts when the league has two or more divisions with teams in them. The
  report seeds by wins then points, then moves each division's best team ahead
  (`backtest/season.py` `division_winners_first`), with the league's own season or
  the common one; `DraftReport.divisions` says how many. Division record is not a
  tiebreak here. A league without divisions plays exactly as before.
- **Guillotine leagues** (`DraftReport.guillotine`, from the draft's `league_kind`): the
  lowest score is out each week, so there are no weekly games, playoffs or titles. Those
  odds are left out, a team's range of places goes by points alone, and the tab and its
  copied text say how much of the league it beats in a week. Grades, points and the
  ranking are worked out as in any league; how long a team survives is not estimated.
- **Grades** (`report/build.py`, `GRADES`) are bands of expected weekly win rate
  (0.575 and up is A+, under 0.425 is F), so a league full of good drafts can all get
  Bs and a lopsided one gets the full range. Strengths and weak spots are lineup
  slots in the league's top or bottom quarter by expected points; bench depth is the
  bench's points over waiver pickups.
- **Market view**: snake picks against ADP (the gain per pick clipped at two rounds,
  so one late-round flier does not dominate), auction prices against the expected
  price from ADP money shares (`money_shares`, as auction advice prices). Shown beside the grade, not in
  it: it measures how the draft looked to the market, which predicts real wins much
  less well (see below).
- **Calibration** (fair: tune part first, then the test part once; small corpus,
  W35-36 drafts, real weekly scores with wire lineups as in `docs/BACKTEST.md`):
  on 388 test drafts of 2025 (4,326 teams) the slope of real on predicted was 0.98
  for weekly win rate, 1.00 for playoffs and 1.12 for titles; the top fifth by
  predicted playoff odds averaged 0.675 predicted vs 0.686 real. On 381 drafts of
  2026 (13 weeks played) the slopes were 1.02, 1.00 and 0.87. The 80% points range
  covered 84-88% of real seasons. ADP market gain correlates 0.05-0.13 with the real
  win rate; our predicted win rate 0.29-0.30. Scripts:
  `/mnt/project-files/draft-report/cal.py`, `an.py` (not in the repo; they read the
  corpus, which is never committed).
- **Serving** (`sessions/report.py`): `ReportService` reuses the advice service's
  projections, research and board (`AdviceService.inputs`), runs on one worker
  thread, keeps the last 50 reports by draft and board version, queues at most 4
  and gives up after 20 s (busy: 503 on the API, a retry on the channel). Route
  `GET /api/v1/sleeper/drafts/{id}/report` (409 while the draft is on). On the live
  channel a hello with `"report": true` gets a `report` (or `reportUnavailable`)
  message after the final board, before the socket closes (at most
  `ChannelLimits.report_seconds`, beats sent while waiting). Off whenever advice is
  off.
- **Generous for advice followers**: the person's own team carries a line (`GENEROUS`
  in `clients/src/core/report-view.ts`) saying its grade runs generous if they followed
  the advice, since both use the same projections. Measured on 600 real test drafts
  (advice without odds replayed in one seat): the advice's team got A- or better 74-89%
  of the time (13% of all teams) and ranked first in 64-86% of leagues; it made the
  playoffs 62-68% of the time vs 51-52% for real managers, its odds reading about 9 points
  high in 2025 and right in 2026. Across all real teams the bands spread A+ 1.5%, A
  range 13%, D/F 9%; playoff odds stay within 25-75% for about 97% of teams and each
  bucket came true at its stated rate. Bands unchanged
  (`/mnt/project-files/draft-report/grade-spread.md`).
- **Sharing** is "Copy as text" only (the power ranking as plain lines). There is no
  public link or image: that waits for the security steps before anyone else gets
  access.
- Not done: keeper costs, trade and waiver suggestions.

### Clients (Sleeper and ESPN overlay and dashboard page Built): `clients/`

One TypeScript package (Preact, Vite) holds everything a client needs, so the overlay
and the dashboard share all of it. `clients/README.md` has the commands and the layout.

- **Core** (`src/core`, no browser or framework in it): the types, generated from the
  backend's OpenAPI document; a reader that checks every message off the live channel
  before anything else sees it; the channel client; the state (last board,
  predictions and advice); and the view, a pure function from state, the person's
  team and the time to every word and number the panel shows.
- **Panel** (`src/ui`): renders a view. It decides nothing, so each of its states can
  be built in a test without a server.
- **Extension** (`src/extension`, Manifest V3): the overlay on the Sleeper draft page
  and in ESPN's draft room, where it also captures the picks (see "ESPN" above).
- **Dashboard** (`src/dashboard`; the page and serving it are Built): the same
  panel as a web page for phones and other devices. A form takes the draft's link and
  the access token; the page then holds the live channel itself, to the origin it was
  loaded from, so it needs no CORS and no configuration. It remembers the token and
  the team per draft in that browser's local storage. The backend serves the built
  files at `/app/` from its own origin when `ONTHECLOCK_DASHBOARD_DIR` is set (the
  Docker image sets it), with the page's own strict headers (`api/web.py`).

How the extension is built, and why:

- **The background worker owns the connection.** It holds the server address, the
  API token and one websocket per open draft page, and passes the channel's messages
  to the page's content script over a `chrome.runtime` port. A content script runs
  inside a page we don't control, and a page's own rules can block its connections
  (CORS for requests); the worker has neither problem, and the token never has to be
  where page code runs. The worker checks every message a page sends it, takes only
  four requests (follow this draft for this team, try again, open the settings, a
  keep-alive), and serves at most 8 pages.
- **The browser stops an idle worker.** The content script therefore says something
  every 20 seconds while a draft page is open, and connects again when the worker was
  restarted anyway (1, 2, 4 ... 30 seconds apart, at most 10 tries in a row before the
  panel says it is offline and offers a button).
- **The overlay is one element in a closed shadow root**, so the page's styles can't
  reach the panel, the panel's can't reach the page, and the page's script can neither
  read the panel nor press its buttons. It reads the draft's id from the
  page's address (Sleeper is a single-page app, so the address is looked at once a
  second) and nothing else. It never touches the page's elements, cookies or
  requests, with one exception: on ESPN the open panel is **docked**. A single
  `<style id="ontheclock-dock">` gives the page's `<body>` a right margin as wide as the
  panel, and ESPN's draft room reflows into the rest. Floating, the panel covered the
  salary cap room's offer button, the manual offer box and the "Picks" column
  (measured in a live mock, issue #261). ESPN's room stops shrinking at about
  1,004 px, so in a narrower window the panel narrows first (400 px down to 320 px;
  1,366 px window: 326 px). Below a 1,024 px window, or folded, it floats as on
  Sleeper and the style is removed (`src/extension/dock.ts`).
- **Even the extension's own content script cannot read the token.** The server's
  address and token are in `chrome.storage.local`, which the worker closes to content
  scripts (`setAccessLevel` `TRUSTED_CONTEXTS`); the panel's own memory (team per
  draft, folded or not) is in `chrome.storage.sync`, apart from it.
- **The person says which team is theirs** (a picker, remembered per draft). Reading
  it from the page would mean depending on Sleeper's markup or storage.
- **Other people's words are text.** Team names, player names and the server's reasons
  are rendered as text nodes only; lint forbids every way of turning a string into
  HTML, and nothing received is used as a link except a finding's checked source
  address (below).
- **The channel client never waits or retries without an end.** A socket that does
  not open in 10 seconds is dropped. What a close code means follows the table in
  `backend/README.md`: a finished draft, a wrong token, a missing draft or a refused
  hello stop it; a restart is retried in 2 seconds, a full server after a minute,
  anything else after 1, 2, 4 ... 30 seconds, each with ±25% of randomness so a room
  does not come back in the same instant. After 12 tries in a row that did not hold
  it stops and the panel offers "Try again" (asked again within 3 seconds, it does nothing). A try holds only if the server answered
  and the connection then lasted 30 seconds, so a server that accepts and hangs up
  at once is backed off from like one that is down.
- **The clock is an estimate.** The server passes on no clock of the platform's, so
  the panel counts from when the last pick was made (`pickedAt`, when the platform
  timed it) or else seen, plus the draft's pick timer, and shows nothing when that
  can't be right (past zero, or a time in the future).
- **Research findings are text, and their links are checked twice.** A finding's
  summary is rendered as text like every other string. Its source links are the one
  thing from the server the panel turns into a link, and only plain `http(s)`
  addresses with no user name in them; the person sees the host name, and the link
  opens in a new tab with no referrer and no `opener`.

**The contract.** `clients/api/openapi.json` is the backend's OpenAPI document and
`src/core/api.gen.ts` the types generated from it; both are committed. The types say
that every property of a response is present, which is what the server does (it writes
every field, defaults included) and which a test holds recorded channel messages to.
CI regenerates both files from the backend in the same commit and fails when they
differ, and runs the clients' contract tests on a fresh recording of the channel. A
response shape can therefore not change without the clients' type-check seeing it.

### Beyond the draft room (Built): the other pages and the League page

The same server and dashboard build serve pages around the draft. Each has its own doc
where one exists; [README.md](README.md) indexes them all. They share one look (colour
tokens, page header and menu, buttons, tabs, chart colours): see
[DESIGN-SYSTEM.md](DESIGN-SYSTEM.md) before adding a page.

| Page                                                           | What it does                                                                                                                            | Code                                                          | Doc                                                              |
| -------------------------------------------------------------- | --------------------------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------- | ---------------------------------------------------------------- |
| League rules (under More)                                      | The league's lineup, scoring, pickups, trades and season in plain words; nothing is guessed, a rule with no words is listed under Other | `league_rules.py`, `league_facts.py`, `api/league_rules.py`   |                                                                  |
| `/app/practice/`                                               | A whole draft (snake or auction, Sleeper or ESPN settings) against computer leaguemates                                                 | `practice/`, `api/practice.py`                                | [PRACTICE.md](PRACTICE.md)                                       |
| `/app/start/`                                                  | Who to start of two to four players, with no league                                                                                     | `api/start.py`                                                | [LINEUP.md](LINEUP.md)                                           |
| `/app/touchdowns/`                                             | Touchdown luck: who scored more or fewer touchdowns than expected                                                                       | `waivers/own_week/touchdowns.py`, `api/touchdowns.py`         | [PROJECTIONS.md](PROJECTIONS.md)                                 |
| `/app/keepers/`                                                | Which keepers to keep, from surplus value over the round they cost                                                                      | `recommend/keepers*.py`, `api/keepers.py`                     | [KEEPERS.md](KEEPERS.md)                                         |
| `/app/board/`                                                  | The pre-draft prep board: value tiers, ADP sleepers and movers, notes shown as panel badges                                             | `board/`, `api/board.py`                                      | [PREP_BOARD.md](PREP_BOARD.md)                                   |
| `/app/scouting/`                                               | The pre-draft scouting report: which leaguemate habits repeat                                                                           | `scouting/`, `api/scouting.py`                                | [SCOUTING.md](SCOUTING.md)                                       |
| `/app/rewind/`                                                 | A past draft replayed against the advice, scored on the real season                                                                     | `rewind/`, `api/rewind.py`                                    | [REWIND.md](REWIND.md)                                           |
| `/app/dynasty/`                                                | The dynasty trade value chart and trade checker                                                                                         | `dynasty/`, `api/dynasty.py`                                  | [DYNASTY_TRADES.md](DYNASTY_TRADES.md)                           |
| `/app/cheatsheet/`                                             | A printable backup cheat sheet for any league                                                                                           | `api/sheet.py`                                                |                                                                  |
| `/app/strategies/`, `/app/stats/`                              | Draft strategies tested on real drafts; the measured numbers as charts                                                                  | `showcase/`                                                   | [STRATEGIES.md](STRATEGIES.md), [SCOREBOARD.md](SCOREBOARD.md)   |
| `/app/account/`, `/app/privacy/`, `/app/terms/`, `/app/guide/` | Delete-my-data, the policy pages, the user guide                                                                                        | `api/account.py`, `account_data.py`                           | [SECURITY.md](SECURITY.md), [STORE_LISTING.md](STORE_LISTING.md) |
| `/app/league/`                                                 | The League page, for a Sleeper league or an ESPN league the extension read                                                              | `clients/src/league/` (one file per tab, listed in `tabs.ts`) | below                                                            |

The League page's tabs, in button order, and the code behind each:

| Tab                                                                     | Code                                           | Doc                                    |
| ----------------------------------------------------------------------- | ---------------------------------------------- | -------------------------------------- |
| Waivers (adds, drops, FAAB bids, trending players, news)                | `waivers/`, `api/waivers.py`                   | [WAIVERS.md](WAIVERS.md)               |
| Lineup advice with win odds (holes, changes, upside)                    | `lineups/`, `api/lineup.py`                    | [LINEUP.md](LINEUP.md)                 |
| Trades and pickups (the transaction report card)                        | `transactions/`, `api/transactions.py`         | [TRANSACTIONS.md](TRANSACTIONS.md)     |
| What if (standings with and without each trade)                         | `transactions/whatif.py`                       | [TRANSACTIONS.md](TRANSACTIONS.md)     |
| Lineup regret (points left on the bench)                                | `transactions/regret.py`                       |                                        |
| Luck (schedule luck)                                                    | `luck/`                                        | [LUCK.md](LUCK.md)                     |
| Season recap (awards, worked out in the page from the other tabs' data) | `clients/src/league/recap-text.ts`             |                                        |
| Managers (profiles)                                                     | `transactions/profiles.py`                     |                                        |
| Playoff odds (week by week)                                             | `playoffodds/`, `api/playoff_odds.py`          | [PLAYOFF_ODDS.md](PLAYOFF_ODDS.md)     |
| Draft vs reality (each draft graded on the real season)                 | `transactions/draft.py`, `api/draft_report.py` |                                        |
| Power rankings                                                          | `powerrank/`, `api/powerrank.py`               | [POWER_RANKINGS.md](POWER_RANKINGS.md) |
| Trade analyzer (a proposed trade's value to both teams)                 | `trades/`, `api/trades.py`                     | [TRADES.md](TRADES.md)                 |
| Rivalries (head-to-head across seasons)                                 | `rivalry/`, `api/rivalries.py`                 | [RIVALRIES.md](RIVALRIES.md)           |

Every ESPN League page feature is checked on a real league's data before merge
([REAL-LEAGUE-TEST.md](REAL-LEAGUE-TEST.md)), and the hourly in-season captures that
the waiver backtest needs are in [CAPTURES.md](CAPTURES.md).

## Repository layout

```
backend/            Python service
  src/ontheclock/   the draft: domain/, adapters/ (sleeper/, espn/), engine/, sessions/,
                      prediction/, valuation/, research/, recommend/ (with the keeper
                      calculator), report/ (the draft report), dynasty/, practice/
                    the season: waivers/, inseason/ (hourly captures), transactions/,
                      luck/, playoffodds/, powerrank/
                    checks: backtest/, sanity/, sealed.py (the sealed final-test drafts)
                    serving: api/ (one module per area), main.py, config.py, accounts.py,
                      signin.py (Google), account_data.py, imports.py, sealing.py
                      (encryption at rest), privacy.py, monitor.py, model_upload.py,
                      showcase/ (the stats and strategies pages' numbers), workers.py
                      (the process pool advice, the backtest and the sanity check share)
                    commands: cli.py with sleeper_cli.py, admin_cli.py, models_cli.py and
                      each package's cli.py; jobs/ (the PC job queue)
  tests/            unit/ (no network), live/ (opt-in), espn_live/ (the nightly ESPN
                    mock's server), chaos/ (server restarts and outages mid-draft),
                    load/ (drafts per server),
                    fixtures/ (Sleeper and ESPN; real mock drafts among them)
  Dockerfile
docs/               this document and the rest: README.md is the index
clients/            TypeScript: the browser extension (overlay) and the dashboard pages
  src/              core/ (types, channel, state, view), ui/ (the panel), extension/,
                    dashboard/ (phone page, guide, League page pieces), league/,
                    practice/, keepers/, cheatsheet/, strategies/, stats/, account/,
                    demo/
  tests/            Vitest; fixtures/ holds messages recorded from the backend's channel
  api/              the backend's OpenAPI document the types are generated from
  store/            the Chrome Web Store upload (docs/STORE_LISTING.md)
deploy/             PC scripts (deploy, setup, job runner, model promote, snapshots),
                    the CI deploy and alert scripts, smoke test, bundle/, tests/
.railway/           Railway settings as code
.github/workflows/  CI on pull requests and main: backend (lint, type-check, tests,
                    real-draft replay on one CPU, sanity grid, chaos, Docker build and
                    smoke test), clients (format, lint, type-check, tests, build,
                    browser tests, contract with the backend), deploy-scripts (deploy and
                    PC scripts, Windows job runner, Railway settings; on pull requests only
                    when what they test changes), docs (links, paths and commands in the
                    docs; pull requests only), audit (dependency advisories, also
                    weekly), webstore (packages the extension; uploads it from main).
                    After main's checks: deploy. Scheduled: server-health and captures-health
                    (docs/MONITORING.md), espn-mock (docs/ESPN_MOCK_TEST.md)
```

## Testing strategy

- **Unit tests** run the real code paths with HTTP mocked by `respx`: the Sleeper client,
  mapping, and the polling loop, driven by a fake clock so a whole draft (catch-up, new
  picks, undo, pause, trades, outages, completion) runs in milliseconds.
- **Fixtures** are Sleeper JSON responses, one folder per scenario, and ESPN draft-room
  recordings. Most are synthetic because the build environment cannot reach Sleeper or
  ESPN; some are real mock drafts (ids replaced), and `ontheclock sleeper record` adds
  more recordings of real drafts.
- **Real-draft replay** (`pytest -m replay`, its own CI job pinned to one CPU as on
  Railway's free plan): the real Sleeper and ESPN mocks replayed through the whole
  server (feed, channel, pick odds, advice), failing on a silly team or on advice slower
  than its time budget.
- **Live tests** (`tests/live`, opt-in) check the adapter against a real draft.
- **Clients** (`clients/tests`): unit tests with fake sockets, timers, ports and
  storage, so reconnects, back-off and giving up run in milliseconds; panel tests
  that render every state; contract tests on messages recorded from the backend's
  channel; and two browser tests in Chromium against a stand-in server: the built
  extension on a stand-in draft page, and the built dashboard on a phone-sized
  screen (nothing wider than the screen, nothing to tap under 40 px). CI holds them to 90% line coverage.
- **Draft sanity check** (`backend/src/ontheclock/sanity`, `docs/SANITY.md`): whole
  simulated drafts with the live advice in one seat and the pick model's draws in the
  others (and simulated auctions, the room bidding by the advice's price model), over a
  grid of league settings; fails CI on absurd rosters (a third kicker,
  four quarterbacks in a one-QB league, an empty starting slot) and on odd ones that are
  clearly too common. A test of the value calculation, never a rule inside it.
- CI enforces formatting, lint, strict mypy, and coverage: at least 95% of the backend's
  lines and branches, and 90% of the clients' lines. It runs the tests
  on every core (`pytest -n auto --dist loadfile`: a test file stays on one worker, so
  what a file's tests share is built once). Tests must therefore pass in any order and
  on a busy machine: a wait in a test is for a condition, with a generous bound, never
  for an amount of time that "should be enough".
- **Function size** (`backend/tests/unit/test_function_size.py`,
  `clients/tests/function-size.test.ts`): no function past a complexity of 15, nor past
  50 statements (backend) or 80 lines (clients). The functions already past a limit in
  December 2026 are listed with their size then, which may shrink but never grow.

## API access (Built): `backend/src/ontheclock/api/security.py`

Each API request costs several Sleeper calls from the server's one address, so the API
is never open and unlimited:

- **Token.** With `ONTHECLOCK_API_TOKEN` set, every `/api` request needs
  `Authorization: Bearer <token>` (compared in constant time; wrong or missing: 401). In
  production the API answers 503 until a token is set, so a fresh deploy is closed, not
  open. A token left blank counts as none, and production refuses to start with one
  shorter than 32 characters (wrong guesses are not slowed by the per-client limit, so
  the token has to be long). `/healthz` needs no token. Invite-only accounts with their
  own keys are built too (see Deployment); this shared token remains for the operator.
- **Per-client limit.** 240 requests a minute per client address (a token bucket; 429
  with `Retry-After`). It was 60 before the live endpoints; a client following a draft
  asks for the board every second or two and for predictions after each pick. Lookups
  that cost Sleeper calls are held back by the background share of the Sleeper budget
  whatever this limit is. Memory is bounded: at most 10,000 addresses are tracked. The
  address comes from the proxy's headers, which a client can forge unless the host
  overwrites them, so this is a courtesy limit; the token and the Sleeper budget above
  are the guards that hold regardless.
- **Ids.** Draft and league ids in the path must be numbers (422 otherwise), so nothing
  a caller types can change the URL we call on Sleeper.
- **Board size.** `DraftSettings` caps teams at 64 and rounds at 100, which bounds every
  loop over the board whatever a platform or (for ESPN) a user's browser sends.

## Deployment

Step by step: `docs/DEPLOY.md`. The decisions:

- **One image** (`backend/Dockerfile`, built from the repository root): a Node stage
  builds the phone dashboard, a uv stage the virtualenv, and the runtime stage holds
  Python, the virtualenv and the static files, all owned by root. The entrypoint
  starts as root only to hand the `/data` volume to the `app` user (Railway mounts
  volumes as root) and then runs the server as that user with `no_new_privs`. The
  image runs in production mode: no `/docs` or `/openapi.json`, HSTS, and the API
  closed (503) until accounts or a token are set up.
- **Code deploys itself; models come from the operator's PC.** After a merge to main,
  `.github/workflows/deploy.yml` (`deploy/ci-deploy.sh`) waits for every check on the
  commit and for no draft under way, uploads the code with the Railway CLI, reads
  `/healthz` and rolls back if the new server is not right. Railway's own GitHub builds
  stay off. The trained models and research findings live on the operator's PC and
  never go into the public repository: a deploy from the PC
  (`deploy/railway-deploy.ps1`, `railway up`) uploads one commit (`git archive`) plus a
  bundle folder (`deploy/bundle/`) that the entrypoint keeps on the volume
  (`/data/bundle`) for every later code-only deploy, and new models can be swapped in
  without a deploy through `/api/v1/admin/models` (`model_upload.py`; the PC's model
  promote task does it). Settings point at what the bundle holds unless a variable says
  otherwise (docs/DEPLOY.md). Railway settings as Infrastructure as Code:
  `.railway/railway.ts` (Dockerfile path, `/healthz` health check, restart on failure,
  draining, one replica, the volume at `/data`), applied with `railway config apply`; the deploy script
  refuses to upload while the service differs from it. It replaced `railway.json`,
  which Railway stops reading on 2027-01-01.
- **Accounts are invite only** (`ontheclock/accounts.py`). People sign in with Google
  when the email is on the operator's invite list (`signin.py`, `api/auth.py`: `/auth/google/start` and `/auth/google/callback`, a session cookie; docs/DEPLOY.md, "Sign in with Google"), or use a
  key. The operator creates key accounts
  through the admin API (`/api/v1/admin/accounts`, on only when
  `ONTHECLOCK_ADMIN_TOKEN` is set, left out of the OpenAPI document) with
  `ontheclock admin accounts ...`. A key is `otc_` plus 256 random bits, shown once;
  the SQLite file on the volume keeps its SHA-256 (a slow hash buys nothing against
  256 bits). Accounts are held in memory; a change by another process is picked up
  through SQLite's `data_version` before the next lookup, so disabling takes effect on
  the next request. Wrong keys are counted per address (429 past 20 a minute).
- **Limits are per account** once a caller is let in: requests per minute, simulations
  and advice waiting, channels, and live drafts followed (`DraftAllowance`: a draft
  counts while one of the account's channels is open on it and for the idle time after
  its last request; a draft that can't be read gives its place back). The operator's
  shared token, and a local server without keys, count by client address as before.
- **One process, one replica.** Sessions, limits and the platform budget live in memory
  (see "Live sessions"), and the accounts file is SQLite on one volume.
- **Headers** (`api/web.py`): every response gets `nosniff`, `no-referrer`,
  `X-Frame-Options: DENY` and a same-origin opener/resource policy; API responses
  `Cache-Control: no-store` and a CSP that allows nothing; the dashboard the CSP its
  build was made for (own scripts and connections, inline styles, `data:` images, no
  framing, no `<base>`), a year on hashed assets and `no-cache` on everything else but
  the five pages of the bottom bar: a browser may keep one of those for five minutes
  (`PAGE_CACHE`), so a tap on the bar draws the page it fetched ahead without asking first.
  A browser that takes brotli gets each script as the build packed it (`api/packed.py`,
  `NAME.js.br` beside the script); any other gets the script as built.
- CI builds the image and runs `deploy/smoke-test.sh` against it, the way Railway runs
  it, on every change to `backend/`, `clients/` or `deploy/`.

## Open questions

These need a check against real Sleeper drafts (run a mock and use the live tests):

- `reversal_round` semantics. We assume `3` means the third round repeats the second
  round's direction (standard 3RR). The adapter logs a warning whenever Sleeper's
  `round`/`draft_slot` disagree with our computed board position.
- Auction field names: `settings.budget` for the budget and `metadata.amount` for the
  price.
- How keepers appear in a Sleeper draft's picks (`is_keeper` and the round they occupy).
- How often `picked_by` is empty on autopicks. Seen so far: a mock's CPU picks carry none;
  in the league corpus only about 1.6% of picks carry none. The prediction does not
  assume an answer: it fits how much the flag says (see "Autopick that switches on and
  off").
- Position limits: that `enforce_position_limits` and `position_limit_<position>` in a
  draft's settings mean what we take them to mean, whether kept players count towards
  a limit (not counted until a recorded keeper draft settles it), and what a limit of 0
  means (read as "no limit"). Sleeper's help pages say
  that a league's positional limits are enforced during the draft unless the
  commissioner switches that off; the field names come from other projects' recorded
  Sleeper payloads, not from Sleeper's API documentation. `predict stats` on a new
  crawl shows how many drafts kept to their limits and how many broke them, which
  answers most of this.
- ESPN, still unchecked: a private league (the content script reading ESPN's API with
  the page's login there), `mDraftDetail` for keepers and traded picks, and auction
  lines. A real mock draft (December 2026) settled the rest: the draft page's address,
  `INIT`'s layout and the pick lines, and the player match (Sleeper's `espn_id` covers
  only about a third of drafted players, so name and position match the rest: 191 of
  192 in that draft).
- What stands in if Sleeper's projections go away. The owner chose them as the
  baseline (December 2026), but they come from an endpoint Sleeper does not publish
  (see "Projection source"). The alternatives: a consensus of public
  projections, or points implied by ADP from past seasons. For ESPN leagues, ESPN's
  league API is believed to carry season projections in the league's scoring; that has
  not been checked.
- Whether a real Sleeper league's `scoring_settings` always lists every stat it pays
  for, zeros included (the projection scoring reads an unlisted stat as paying
  nothing). Sleeper's documented example does; `sleeper projections --league` on a real
  league prints any standard stat the table leaves out.
- Whether the season projections endpoint already has the coming season's numbers
  before draft season (it was tried in December, for the season in progress).
- Whether a manager's past drafts improve predictions at all, and at what weight
  (`ontheclock predict history` on the first real corpus). On that corpus twice the
  weights was the best tried and the largest tried; `--scales` and `--caps` try
  others (a higher cap matters from there on: one draft from the same league reaches
  the cap of 0.6 at twice the weights), and the verdict holds the best against the
  weights as they are. The best of many variants looks better than it is on the drafts
  it was chosen on, so the held-out drafts are in two halves by draft id: the best is
  chosen on one and held against the current weights on the other, pick for pick. The
  weights change only on a reliable gain there.
- Whether Sleeper keeps `draft_order` (account per slot) on finished league drafts of
  earlier seasons; the history reader falls back to roster owners when it is missing.
- What `/user/<id>/drafts/nfl/<season>` really lists per draft (the profile reader needs
  only the draft id and league id, and checks everything else on the draft itself), and
  whether `settings.best_ball` marks a best-ball league.
- Whether cross-league profiles help beyond league history (`predict history` compares
  "same league only" with "all history"); if not, turn them off by default.

To check at the first Railway deploy:

- ~~Whether Railway's edge overwrites `X-Forwarded-For`~~ Settled (security review,
  Dec 2026): with `FORWARDED_ALLOW_IPS="*"` the web server takes the header's first
  entry, which the client writes, whatever the edge does. The limits that count by
  address now read `X-Real-IP` (`ONTHECLOCK_CLIENT_IP_HEADER`), which Railway's edge
  always overwrites.
