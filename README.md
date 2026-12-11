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

Early development. Built so far: the shared draft model; the Sleeper adapter, which
follows a live Sleeper draft (league or mock) and streams picks; the draft engine; a
crawler that collects finished public drafts for training; and the pick-prediction
models with their training and evaluation pipeline, a live availability report for a
running Sleeper draft, and starting points for each manager from the league's past
drafts and from their drafts in other Sleeper leagues (with an opt-out and an exclusion
list), pick advice, and the panel for Sleeper drafts: in the page as a browser extension, and
as a web page for a phone (not served by the backend yet).
Next: serving the dashboard, research in the panel, then ESPN.

## Repository

| Path | What |
|---|---|
| [`backend/`](backend/) | Python / FastAPI service. Setup and commands in [`backend/README.md`](backend/README.md). |
| [`clients/`](clients/) | TypeScript browser extension: the in-page panel on a Sleeper draft. Setup and commands in [`clients/README.md`](clients/README.md). |
| [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) | Components, decisions, data model. |

## Quick start

```bash
cd backend
uv sync
uv run pytest
uv run ontheclock sleeper watch <sleeper_draft_id>   # follow a real Sleeper draft
```
