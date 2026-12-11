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

| Area | Decision | Why |
|---|---|---|
| Shape | Hosted backend + thin clients | Research and prediction are heavy and shared across users; clients should only capture picks and display results. Keeps the door open to a public release. |
| Backend | Python 3.13, FastAPI, Pydantic v2, uv | Best ecosystem for the modelling and LLM-agent work; async fits polling and websockets. |
| Live updates | Websockets from backend to clients | Picks and recommendations change every few seconds during a draft. |
| Storage | Postgres (players, research cache, draft history); Redis optional | One relational store is enough at this scale; Redis only if pub/sub or caching needs it. |
| Background work | Job queue for research agents | Research runs for minutes and must not block the request path. |
| Clients | TypeScript browser extension with an **in-page overlay** first; **web dashboard** as the fallback (e.g. drafting on a phone) | The overlay puts advice where the draft happens; the dashboard covers devices without extensions. |
| Hosting | Railway, deployed from the backend Dockerfile | Simple managed hosting with Postgres; Docker keeps it portable. |
| Draft types | Snake, linear, auction and keeper, with settings read from the platform | Never ask the user to type in league settings. Dynasty is read but out of scope for v1. |
| Research models | Mixed: Haiku 5.5 gathers, Sonnet 5.5 judges, Opus 5.5 escalates hard cases; results cached per player and shared by all users | Keeps per-pass cost low while using strong judgment where it matters. |
| Prediction | Choice model with manager archetypes trained on crawled Sleeper drafts, updated live; league history matched by account id | See "Pick prediction" below. |
| v1 scope | Sleeper first (adapter, draft engine, prediction, research, overlay), ESPN second | Sleeper's API is public and easy to test with mock drafts. |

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
            │                         research jobs (queue) ──► LLMs     │
            └───────────────┬──────────────────────────────────────────┘
                            ▼
                Postgres: players, research cache, draft history
```

### Domain model (Built): `backend/src/ontheclock/domain`

The contract between the adapters and everything else. Nothing downstream of the
adapters imports platform code.

* **`DraftContext`**: loaded when a draft is attached and reloaded when the platform
  reports a change. Holds platform, ids, season, league kind (redraft / keeper / dynasty /
  mock), status, `DraftSettings` (type, teams, rounds, timers, reversal round, auction
  budget), managers, the slot-to-manager map, traded picks, keepers, roster requirements
  and scoring. It answers the questions prediction needs: `owner_of_pick(n)`,
  `picks_owned_by(manager)`, `next_pick_for(manager, after)`.
* **`DraftPick`**: one pick in the shared format. Overall `pick_no`, `round`,
  `round_pick`, `draft_slot`, the owning `Manager`, a `PlayerRef` (platform id, our
  cross-platform `player_key`, name, normalized position and NFL team), keeper flag,
  auction price, who clicked, and `observed_at`.
* **Events**: `ContextLoaded`, `PickMade`, `PicksInvalidated` (commissioner undo),
  `StatusChanged`, `SourceDegraded` / `SourceRecovered`. The draft engine consumes only
  these.
* **`draft_order`**: pure snake/linear/reversal-round arithmetic.

Models are immutable and serialize to **camelCase JSON**, matching the TypeScript type
the extension and dashboard will use:

```ts
type DraftPick = {
  platform: "sleeper" | "espn";
  draftId: string;
  pickNo: number;          // overall, 1-based
  round: number;
  roundPick: number;       // 1..teams within the round
  draftSlot: number;       // board column
  manager: { platformId: string; userId: string | null; displayName: string | null;
             teamName: string | null; draftSlot: number | null };
  player: { platformId: string; playerKey: string; name: string;
            position: "QB" | "RB" | "WR" | "TE" | "K" | "DEF" | "DL" | "LB" | "DB" | null;
            nflTeam: string | null };
  isKeeper: boolean;
  auctionAmount: number | null;
  pickedByUserId: string | null;
  observedAt: string;      // ISO 8601, when our adapter first saw the pick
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

| Layer | File | Job |
|---|---|---|
| HTTP | `sleeper/client.py` | Typed endpoints; retries timeouts, 429 and 5xx with backoff; Sleeper's `200 null` becomes `NotFoundError`. |
| Raw schemas | `sleeper/schemas.py` | Lenient Pydantic models of Sleeper's JSON (string or number ids, blank strings, nulls). API changes fail here. |
| Mapping | `sleeper/mapping.py` | Pure functions from raw payloads to `DraftContext` / `DraftPick`. |
| Live source | `sleeper/source.py` | Polling loop that diffs picks and emits events. |

Polling: picks every 3 s while drafting; the draft (status, order, traded picks) every
30 s while drafting and every 15 s before the start or while paused; an immediate status
check once the board is full. That is about 22 calls a minute per draft against Sleeper's
limit of 1,000 a minute per IP. League, users and rosters load once per draft. Failures
back off exponentially (capped at 60 s); two failed polls in a row emit `SourceDegraded` so the UI can
warn that data is stale.

The loop always terminates: when the draft completes, when the consumer stops or
cancels, after 30 failed polls in a row (raises), or after a 24-hour watch cap
(raises). Every request has a 10 s timeout and at most 3 attempts. Tests prove each exit
path, pytest-timeout fails any test that runs over 30 s, and CI jobs have time limits.

**ESPN (Next, after Sleeper).** ESPN publishes picks only after the draft ends, so the
extension captures them in the draft room: a script in the page wraps the draft
websocket and reads the pick frames (it never sends on or opens a socket). The extension
forwards frames to the backend, where an ESPN adapter maps them into the same events.
League settings come from ESPN's REST API; private leagues use the user's ESPN login
cookies, which stay in the browser. See the ESPN extension design doc.

### Draft engine (Built): `backend/src/ontheclock/engine`

`DraftEngine` holds the live state of one attached draft. Adapters feed it domain events
(`apply`); it does no I/O, so it can't hang. It answers:

* every pick so far, with commissioner undos applied and anomalies (a player drafted
  twice, a pick past the board) recorded instead of crashing;
* each team's roster, position counts, open lineup slots (`engine/lineup.py`, a
  most-specific-slot-first fill) and, in auctions, budget spent, budget left and max bid;
* who is on the clock and every remaining pick in order, from `DraftContext` (snake,
  reversal round, linear, traded picks);
* `picks_until_next_turn(manager)`: the picks other teams make before that manager's
  next pick, which is the window pick prediction simulates;
* the available player pool (the pool minus picks and keepers).

Keepers: a keeper whose round is known occupies that round's pick of its team (so it is
skipped in the pick order); a keeper without a round, or whose round's pick was traded
away, sits on the roster before the draft. A keeper that also appears on the board as an
`is_keeper` pick (Sleeper's way) counts once.

`snapshot()` returns an immutable `DraftSnapshot` (camelCase JSON) for clients and
prediction. Fanning snapshots out over websockets comes with the wiring step.

### Pick prediction (Next)

A softmax choice model over the available players (features: ADP value and rank among
those available, roster need, the manager's recent positions, league-wide position runs)
with latent draft **archetypes** plus a fixed autopick archetype. After every pick each
manager's archetype probabilities update by Bayes' rule, and a Monte Carlo simulation up
to the user's next pick gives each player's chance of being available. Trained on
crawled public Sleeper drafts. Build order: ADP-plus-noise baseline, then the choice
model, then archetypes, each required to beat the previous on held-out drafts. Past
seasons of the same league nudge starting archetypes when they exist, matched by account
id. Cross-league opponent profiles on Sleeper are limited to tendencies, capped in
weight, opt-out, and expire each season. Auction prediction comes later.

### Research and recommendations (Next)

Before the draft, agents research roughly the top 150 players, one agent per criterion
(injury risk, usage and role, scheme and team outlook, positional scarcity, and an
open-ended list that can grow). Findings become per-criterion scores cached in Postgres
per player and shared by all users. During a draft, idle time between the user's picks
goes to deeper research on players likely to fall to them. The recommender combines
cached scores with league scoring, roster needs and availability probabilities. Model
use is mixed to control cost (see Decisions).

### Clients (Later)

* **Extension** (TypeScript, Manifest V3): the overlay on the Sleeper and ESPN draft
  pages, plus ESPN pick capture.
* **Dashboard**: the same live view as a web page for phones and other devices.

Both receive the camelCase JSON above over a websocket.

## Repository layout

```
backend/            Python service (this is where everything lives today)
  src/ontheclock/   domain/, adapters/, api/, main.py, config.py, cli.py
  tests/            unit/ (no network), live/ (opt-in), fixtures/
  Dockerfile
docs/               architecture and design notes
.github/workflows/  CI: lint, type-check, tests, Docker build
extension/          (Later) browser extension
dashboard/          (Later) web dashboard
```

## Testing strategy

* **Unit tests** run the real code paths with HTTP mocked by `respx`: the Sleeper client,
  mapping, and the polling loop, driven by a fake clock so a whole draft (catch-up, new
  picks, undo, pause, trades, outages, completion) runs in milliseconds.
* **Fixtures** are Sleeper JSON responses, one folder per scenario. The current set is
  synthetic because the build environment cannot reach Sleeper; `ontheclock sleeper
  record` replaces them with recordings of real drafts.
* **Live tests** (`tests/live`, opt-in) check the adapter against a real draft.
* CI enforces formatting, lint, strict mypy, and at least 90% coverage.

## Deployment

The backend ships as one Docker image (multi-stage, uv-built virtualenv, non-root user,
`/healthz` health check, listens on `$PORT`). On Railway: create a service from this
repo with root directory `backend`, so Railway builds `backend/Dockerfile`, then add a
Postgres plugin when the draft engine needs storage. Configuration is all `ONTHECLOCK_*`
environment variables.

## Open questions

These need a check against real Sleeper drafts (run a mock and use the live tests):

* `reversal_round` semantics. We assume `3` means the third round repeats the second
  round's direction (standard 3RR). The adapter logs a warning whenever Sleeper's
  `round`/`draft_slot` disagree with our computed board position.
* Auction field names: `settings.budget` for the budget and `metadata.amount` for the
  price.
* How keepers appear in a Sleeper draft's picks (`is_keeper` and the round they occupy).
* Whether `picked_by` is empty for autopicks, which prediction wants to know (autopick is
  its own archetype).
* Whether Sleeper's player database carries an ESPN id for cross-platform matching.
