# OnTheClock backend

Python 3.13 + FastAPI. See [`docs/ARCHITECTURE.md`](../docs/ARCHITECTURE.md) for how this
fits with the browser extension and dashboard.

## Setup

Install [uv](https://docs.astral.sh/uv/) (it manages Python, the virtualenv and the
lockfile; think of it as NuGet + `dotnet` CLI for Python):

```bash
cd backend
uv sync            # creates .venv with runtime + dev dependencies from uv.lock
```

## Everyday commands

| Task | Command |
|---|---|
| Run the API with reload | `uv run uvicorn ontheclock.main:app --reload` then open http://127.0.0.1:8000/docs |
| Tests | `uv run pytest` |
| Tests with coverage | `uv run pytest --cov` |
| Format | `uv run ruff format .` |
| Lint | `uv run ruff check .` (`--fix` to auto-fix) |
| Type-check | `uv run mypy` |
| Add a dependency | `uv add <package>` (or `uv add --dev <package>`) |
| Build the Docker image | `docker build -t ontheclock-backend .` |
| Run the Docker image | `docker run --rm -p 8000:8000 ontheclock-backend` |

CI runs format, lint, type-check, tests (coverage must stay at 90% or more) and a Docker
build on every pull request that touches `backend/`.

## Trying it against a real Sleeper draft

Sleeper's API is public, so the easiest end-to-end check is a mock draft:

1. Start a mock draft on sleeper.com and copy the draft id from the URL
   (`sleeper.com/draft/nfl/<draft_id>`).
2. Watch it live:

   ```bash
   uv run ontheclock sleeper watch <draft_id>
   ```

   ```
   [context] Mock Draft: snake draft, 12 teams x 15 rounds, mock, status drafting, ...
   1.01 (#1) Team 1: Ja'Marr Chase WR CIN
   1.02 (#2) Team 2: Bijan Robinson RB ATL
   ```

3. Or through the API: `GET /api/v1/sleeper/drafts/<draft_id>/context` and `/picks`, or
   `GET /api/v1/sleeper/leagues/<league_id>/draft` for a league's current draft.
4. Run the live test suite against it to check our assumptions about Sleeper's data:

   ```bash
   ONTHECLOCK_LIVE_TESTS=1 ONTHECLOCK_LIVE_DRAFT_ID=<draft_id> uv run pytest tests/live
   ```

5. Save it as a test fixture: `uv run ontheclock sleeper record <draft_id> tests/fixtures/sleeper/<name>`.

## Layout

```
src/ontheclock/
  domain/            platform-independent model: DraftPick, DraftContext, events, pick order math
  adapters/
    base.py          DraftSource protocol every platform implements
    sleeper/         client (HTTP) -> schemas (raw JSON) -> mapping (to domain) -> source (live polling)
  api/               FastAPI routes
  main.py            app factory, /healthz
  config.py          settings from ONTHECLOCK_* environment variables
  cli.py             `ontheclock` command
tests/
  unit/              fast tests, no network (Sleeper is mocked with respx)
  live/              opt-in tests against the real Sleeper API
  fixtures/sleeper/  Sleeper JSON responses, one folder per scenario
```

## Configuration

All settings are environment variables with the `ONTHECLOCK_` prefix (a local `.env`
file works too). See `src/ontheclock/config.py`.

| Variable | Default | |
|---|---|---|
| `ONTHECLOCK_ENVIRONMENT` | `local` | `local`, `test` or `production` |
| `ONTHECLOCK_LOG_LEVEL` | `INFO` | |
| `ONTHECLOCK_SLEEPER_BASE_URL` | `https://api.sleeper.app/v1` | |
| `PORT` | `8000` | Set by Railway; only read by the Docker image |
