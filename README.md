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

Early development, used in mock drafts. Built so far:

* the shared draft model and draft engine, and adapters that follow a live draft:
  **Sleeper** through its public API (league or mock), and **ESPN** through the
  browser extension, which listens to the draft room (checked end to end in a real ESPN
  mock draft in December 2026);
* pick prediction: models trained on finished public Sleeper drafts (a crawler collects
  them), a live availability report, and starting points for each manager from the
  league's past drafts and their drafts in other Sleeper leagues (with an opt-out and
  an exclusion list);
* pick advice from Sleeper's projections, with paid player research that adjusts them
  (tried on small runs so far), a backtest on past drafts and a sanity checker that
  drafts whole simulated leagues;
* the panel: in the draft page as a browser extension (Sleeper and ESPN), and as a
  phone page that the server serves at `/app/`;
* a deployed server (Railway) with invite-only accounts.

Not checked yet in a real draft room: keepers, and a draft in a private ESPN league
(its read is checked; auctions are checked in Sleeper and ESPN mock rooms).

## Repository

| Path | What |
|---|---|
| [`backend/`](backend/) | Python / FastAPI service. Setup and commands in [`backend/README.md`](backend/README.md). |
| [`clients/`](clients/) | TypeScript: the browser extension (the panel in a Sleeper or ESPN draft room) and the phone dashboard. Setup and commands in [`clients/README.md`](clients/README.md). |
| [`deploy/`](deploy/) | Deploying to Railway from a PC, and the daily projections snapshot task. |
| [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) | Components, decisions, data model. |
| [`docs/DEPLOY.md`](docs/DEPLOY.md) | The Railway deploy, accounts and per-account limits. |
| [`docs/BACKTEST.md`](docs/BACKTEST.md) | Replaying past drafts with the advice, and how the data is kept fair. |
| [`docs/SCOREBOARD.md`](docs/SCOREBOARD.md) | The current numbers: advice edge per season, pick prediction accuracy, advice speed. |
| [`docs/SANITY.md`](docs/SANITY.md) | The sanity checker: simulated drafts that flag silly advice rosters. |
| [`docs/SNAPSHOTS.md`](docs/SNAPSHOTS.md) | Keeping dated copies of Sleeper's projections and ADP through draft season. |
| [`docs/BACKLOG.md`](docs/BACKLOG.md) | How work is planned: backlog items as GitHub Issues, labels, claiming an item. |
| [`docs/SCOUTING.md`](docs/SCOUTING.md) | The pre-draft scouting report: which leaguemate habits repeat year to year, predicted round 1-2 picks, ESPN from the league page. |

## Quick start

```bash
cd backend
uv sync
uv run pytest
uv run ontheclock sleeper watch <sleeper_draft_id>   # follow a real Sleeper draft
```
