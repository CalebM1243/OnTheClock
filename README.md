# OnTheClock

A live fantasy football draft assistant for **Sleeper** and **ESPN**. When you're on
the clock it tells you who is likely to still be there at your next pick, and who to
take now.

* **Pick prediction**: models how each manager in your draft has been picking
  (positions filled and ignored, reaches) to estimate who will be gone before your next
  turn.
* **Pick evaluation**: ranks the players likely to be available using cached,
  multi-criterion research on the top players, plus deeper research that runs live
  between your picks.
* **Every draft type**: snake (including third-round reversal), linear, auction and
  keeper leagues, with settings read straight from the platform.

## Status

In development, used in mock drafts; the server is deployed and updates itself on each
merge. Built so far:

* the shared draft model and draft engine, and adapters that follow a live draft:
  **Sleeper** through its public API (league or mock, with picks also fed by the
  extension), and **ESPN** through the browser extension, which listens to the draft
  room (checked end to end in real ESPN mock drafts, and every night by a CI mock);
* pick prediction: models trained on finished public Sleeper drafts (a crawler collects
  them), a live availability report, autopick detection, and starting points for each
  manager from the league's past drafts (Sleeper, and private ESPN leagues through the
  extension) and their drafts in other Sleeper leagues (with an opt-out and an
  exclusion list);
* pick advice for snake and auction drafts from Sleeper's projections (ESPN's ranking
  prices ESPN auctions), with paid player research that adjusts them (tried on small
  runs so far), optional live news checks between picks (off by default, capped), a
  backtest on past drafts with a sealed final test, and a sanity checker that drafts
  whole simulated leagues;
* dynasty startup and rookie drafts, a keeper calculator, practice drafts against
  computer leaguemates, a printable backup cheat sheet, and a post-draft report;
* the panel: in the draft page as a browser extension (Sleeper and ESPN), and as a
  phone page that the server serves at `/app/` (an ESPN draft is followed on a phone
  through the extension on the computer);
* in the panel, injury tags beside players; on ESPN, sharing a league's past drafts;
* the League page (`/app/league/`) for Sleeper and ESPN leagues: waivers, trades and
  pickups graded, what-if standings, lineup regret, schedule luck, season recap,
  manager profiles, playoff odds week by week, draft vs reality, power rankings, a trade
  analyzer and a defense to stream; ESPN guillotine leagues are recognized (the tabs that
  need head-to-head games say so);
* a deployed server (Railway) with invite-only accounts and Google sign-in, automatic
  deploys after every check passes, and alerts when it is in trouble.

Not checked yet in a real draft room: keepers, and a draft in a private ESPN league
(its read is checked; auctions are checked in Sleeper and ESPN mock rooms).

## Repository

| Path | What |
|---|---|
| [`backend/`](backend/) | Python / FastAPI service. Setup and commands in [`backend/README.md`](backend/README.md). |
| [`clients/`](clients/) | TypeScript: the browser extension (the panel in a Sleeper or ESPN draft room) and the dashboard pages. Setup and commands in [`clients/README.md`](clients/README.md). |
| [`deploy/`](deploy/) | Deploying to Railway, and the PC's scheduled tasks (job runner, model promote, projections snapshot). |
| [`docs/`](docs/README.md) | The developer docs, indexed in [`docs/README.md`](docs/README.md). Start with [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md). |
| [`docs/CLAIMS.md`](docs/CLAIMS.md) | What public pages may claim about the numbers. |
| [`docs/SCOREBOARD.md`](docs/SCOREBOARD.md) | The current numbers: advice edge per season, pick prediction accuracy, advice speed. |

## Quick start

```bash
cd backend
uv sync
uv run pytest
uv run ontheclock sleeper watch <sleeper_draft_id>   # follow a real Sleeper draft
```

Checking the docs (links, repository paths, commands and server paths against the
code; CI runs it on pull requests):

```bash
cd backend
uv run python ../.github/scripts/check_docs.py --backend
```
